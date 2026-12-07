from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from urllib3.exceptions import HTTPError, ReadTimeoutError

from src import collector
from src.targets import InvalidTarget, TargetResolutionError

TARGET = "https://example.com"
PUBLIC_IP = "93.184.216.34"


def resolved(url=TARGET, *, hostname="example.com", scheme="https", port=443,
             addresses=(PUBLIC_IP,)):
    return SimpleNamespace(
        url=url, hostname=hostname, scheme=scheme, port=port, addresses=addresses
    )


@pytest.fixture
def transport(monkeypatch):
    pools = []

    def next_pool(**kwargs):
        assert pools, "Unexpected outbound request"
        return pools.pop(0)

    https = Mock(side_effect=next_pool)
    http = Mock(side_effect=next_pool)
    resolver = Mock(return_value=resolved())
    monkeypatch.setattr(collector.urllib3, "HTTPSConnectionPool", https)
    monkeypatch.setattr(collector.urllib3, "HTTPConnectionPool", http)
    monkeypatch.setattr(collector, "resolve_target", resolver)

    def add(status=200, location=None, error=None):
        response = Mock(status=status, headers={"Location": location} if location else {})
        pool = MagicMock()
        pool.__enter__.return_value = pool
        pool.urlopen.return_value = response
        if error:
            pool.urlopen.side_effect = error
        pools.append(pool)
        return pool, response

    return SimpleNamespace(add=add, http=http, https=https, resolver=resolver)


@pytest.mark.parametrize("status_code", [200, 503])
def test_collects_headers_without_reading_body(monkeypatch, transport, status_code):
    pool, response = transport.add(status=status_code)
    times = iter([10.0, 10.001, 10.042])
    monkeypatch.setattr(collector, "perf_counter", lambda: next(times))

    assert collector.check_website(TARGET) == {
        "status_code": status_code,
        "response_time_ms": 42,
        "error": None,
    }
    call = pool.urlopen.call_args
    assert call.args == ("GET", "/")
    assert call.kwargs["redirect"] is False
    assert call.kwargs["retries"] is False
    assert call.kwargs["preload_content"] is False
    assert call.kwargs["decode_content"] is False
    response.close.assert_called_once_with()
    response.read.assert_not_called()
    pool.__exit__.assert_called_once()


def test_pins_ip_but_preserves_https_identity_and_ignores_proxy_env(monkeypatch, transport):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:8080")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:8080")
    target_url = "https://example.com:8443/status?ready=1"
    transport.resolver.return_value = resolved(target_url, port=8443)
    pool, _ = transport.add()

    assert collector.check_website(target_url)["status_code"] == 200

    transport.resolver.assert_called_once_with(target_url)
    transport.https.assert_called_once_with(
        host=PUBLIC_IP,
        port=8443,
        server_hostname="example.com",
        assert_hostname="example.com",
        cert_reqs="CERT_REQUIRED",
        ca_certs=collector.requests.certs.where(),
    )
    transport.http.assert_not_called()
    assert pool.urlopen.call_args.args == ("GET", "/status?ready=1")
    assert pool.urlopen.call_args.kwargs["headers"]["Host"] == "example.com:8443"


def test_http_and_ipv6_host_header(transport):
    target_url = "http://[2606:4700:4700::1111]:8080/health"
    transport.resolver.return_value = resolved(
        target_url, hostname="2606:4700:4700::1111", scheme="http", port=8080,
        addresses=("2606:4700:4700::1111",),
    )
    pool, _ = transport.add()

    assert collector.check_website(target_url)["status_code"] == 200
    transport.http.assert_called_once_with(host="2606:4700:4700::1111", port=8080)
    transport.https.assert_not_called()
    assert pool.urlopen.call_args.kwargs["headers"]["Host"] == "[2606:4700:4700::1111]:8080"


@pytest.mark.parametrize(
    ("exception", "message"),
    [
        (HTTPError("connection failed"), "The request failed."),
        (ReadTimeoutError(None, "/", "slow response"), "The request timed out."),
    ],
)
def test_collects_request_error(transport, exception, message):
    pool, _ = transport.add(error=exception)
    assert collector.check_website(TARGET) == {
        "status_code": None, "response_time_ms": None, "error": message,
    }
    pool.__exit__.assert_called_once()


def test_tries_another_vetted_address_after_connection_failure(transport):
    transport.resolver.return_value = resolved(addresses=(PUBLIC_IP, "93.184.216.35"))
    transport.add(error=HTTPError("connection failed"))
    transport.add(status=200)

    assert collector.check_website(TARGET)["status_code"] == 200
    assert [call.kwargs["host"] for call in transport.https.call_args_list] == [
        PUBLIC_IP, "93.184.216.35",
    ]
    transport.resolver.assert_called_once()


def test_follows_redirect_only_after_resolving_new_destination(transport):
    destination = "https://www.example.com/health"
    transport.resolver.side_effect = [
        resolved(),
        resolved(destination, hostname="www.example.com", addresses=("93.184.216.35",)),
    ]
    _, first = transport.add(status=302, location=destination)
    second_pool, second = transport.add(status=204)

    assert collector.check_website(TARGET)["status_code"] == 204
    assert [call.args[0] for call in transport.resolver.call_args_list] == [TARGET, destination]
    assert transport.https.call_args.kwargs["host"] == "93.184.216.35"
    assert second_pool.urlopen.call_args.kwargs["headers"]["Host"] == "www.example.com"
    first.close.assert_called_once()
    second.close.assert_called_once()


def test_relative_redirect_uses_original_hostname(transport):
    transport.resolver.side_effect = [resolved(), resolved(TARGET + "/health")]
    transport.add(status=301, location="/health")
    transport.add(status=200)
    assert collector.check_website(TARGET)["status_code"] == 200
    assert transport.resolver.call_args.args == (TARGET + "/health",)


@pytest.mark.parametrize("location", ["http://127.0.0.1/private", "http://169.254.169.254/", "file:///etc/passwd"])
def test_rejects_private_or_non_http_redirect_without_connecting(transport, location):
    transport.add(status=302, location=location)
    result = collector.check_website(TARGET)
    assert result["error"] == "The website redirected to an unsupported address."
    assert result["status_code"] is None
    assert transport.https.call_count == 1
    transport.http.assert_not_called()


def test_redirect_hostname_resolving_private_is_rejected(transport):
    transport.resolver.side_effect = [resolved(), InvalidTarget("Private address")]
    transport.add(status=302, location="https://private.example.org/secret")
    assert collector.check_website(TARGET)["error"] == "The website redirected to an unsupported address."
    assert transport.https.call_count == 1


def test_limits_redirect_chain(transport):
    for _ in range(collector.MAX_REDIRECTS + 1):
        transport.add(status=302, location=TARGET)
    result = collector.check_website(TARGET)
    assert result["error"] == "The website redirected too many times."
    assert transport.https.call_count == collector.MAX_REDIRECTS + 1


def test_total_budget_prevents_another_connection(monkeypatch, transport):
    times = iter([10.0, 20.01])
    monkeypatch.setattr(collector, "perf_counter", lambda: next(times))
    assert collector.check_website(TARGET)["error"] == "The request timed out."
    transport.https.assert_not_called()


def test_initial_private_resolution_propagates_for_api_validation(transport):
    transport.resolver.side_effect = InvalidTarget("Private address")
    with pytest.raises(InvalidTarget):
        collector.check_website(TARGET)
    transport.https.assert_not_called()


def test_unresolvable_site_becomes_failed_check(transport):
    transport.resolver.side_effect = TargetResolutionError("DNS lookup failed")
    result = collector.check_website(TARGET)
    assert result["error"] == "The website address could not be resolved."
    transport.https.assert_not_called()
