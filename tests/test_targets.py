import socket
from unittest.mock import Mock

import pytest

from src import targets
from src.targets import InvalidTarget, TargetResolutionError, normalize_target, resolve_target


@pytest.fixture(autouse=True)
def no_real_dns(monkeypatch):
    monkeypatch.setattr(
        targets.socket,
        "getaddrinfo",
        Mock(side_effect=AssertionError("Tests must provide their own DNS answers.")),
    )


def dns_answers(*addresses):
    return [
        (
            socket.AF_INET6 if ":" in address else socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            (address, 443, 0, 0) if ":" in address else (address, 443),
        )
        for address in addresses
    ]


@pytest.mark.parametrize(
    ("entered", "canonical"),
    [
        ("example.com", "https://example.com"),
        ("  EXAMPLE.COM  ", "https://example.com"),
        ("HTTPS://ExAmPlE.COM./", "https://example.com"),
        ("https://example.com:443/#section", "https://example.com"),
        ("HTTP://Example.COM:80/", "http://example.com"),
        ("//example.com", "https://example.com"),
        ("example.com:8443/status", "https://example.com:8443/status"),
        ("https://example.com/status?region=us&verbose=1#details", "https://example.com/status?region=us&verbose=1"),
        ("https://example.com/?q=one%20two", "https://example.com?q=one%20two"),
        ("https://BÜCHER.de/café?q=naïve", "https://xn--bcher-kva.de/caf%C3%A9?q=na%C3%AFve"),
        ("https://example.com/a%2Fb?q=%2F", "https://example.com/a%2Fb?q=%2F"),
    ],
)
def test_normalizes_user_input_without_splitting_existing_history(entered, canonical):
    assert normalize_target(entered) == canonical
    assert normalize_target(canonical) == canonical


@pytest.mark.parametrize(
    "value",
    [
        None, 123, {}, "", "   ", "not a website", "https://", "https:///path",
        "https://example.com:bad", "https://example.com:0", "https://example.com:65536",
        "https://user@example.com", "https://user:password@example.com",
        "ftp://example.com", "file:///etc/passwd", "javascript:alert(1)",
        "https://example.com\\@127.0.0.1", "https://example.com/\nsecret",
        "https://example.com/\x00secret", "https://example.com/\x7fsecret",
        "https://-example.com", "https://example..com", "https://exam_ple.com",
        "https://[broken", "https://example.com/" + "a" * 2048,
        "https://localhost", "https://sub.localhost", "https://printer.local",
        "https://host.internal", "https://router.lan", "https://device.home",
        "https://sample.test", "https://sample.invalid", "https://sample.example",
        "https://hidden.onion", "https://singlelabel",
    ],
)
def test_rejects_malformed_or_non_public_website_names(value):
    with pytest.raises(InvalidTarget):
        normalize_target(value)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1", "http://0.0.0.0", "http://10.0.0.1",
        "http://172.16.0.1", "http://192.168.0.1", "http://169.254.169.254",
        "http://100.64.0.1", "http://224.0.0.1", "http://255.255.255.255",
        "http://192.0.2.1", "http://[::1]", "http://[::]", "http://[fc00::1]",
        "http://[fe80::1]", "http://[ff02::1]", "http://[2001:db8::1]",
        "http://[::ffff:127.0.0.1]", "http://[64:ff9b::7f00:1]",
        "http://[2002:7f00:1::]", "http://[fe80::1%25eth0]",
    ],
)
def test_rejects_private_reserved_and_transition_ip_destinations(url):
    with pytest.raises(InvalidTarget):
        resolve_target(url)


@pytest.mark.parametrize(
    ("url", "hostname", "port", "scheme"),
    [
        ("https://8.8.8.8", "8.8.8.8", 443, "https"),
        ("http://[2606:4700:4700::1111]:8080/status", "2606:4700:4700::1111", 8080, "http"),
    ],
)
def test_accepts_public_ip_literals_without_dns(url, hostname, port, scheme):
    target = resolve_target(url)
    assert target.url == url
    assert target.hostname == hostname
    assert target.port == port
    assert target.scheme == scheme
    assert target.addresses == (hostname,)


def test_resolves_public_domain_to_validated_addresses(monkeypatch):
    lookup = Mock(return_value=dns_answers("8.8.8.8", "2606:4700:4700::1111", "8.8.8.8"))
    monkeypatch.setattr(targets.socket, "getaddrinfo", lookup)

    target = resolve_target("Example.COM:8443/status?verbose=1")

    assert target.url == "https://example.com:8443/status?verbose=1"
    assert (target.hostname, target.port, target.scheme) == ("example.com", 8443, "https")
    assert set(target.addresses) == {"8.8.8.8", "2606:4700:4700::1111"}
    assert len(target.addresses) == 2
    assert lookup.call_args.args == ("example.com", 8443)


@pytest.mark.parametrize("unsafe_address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "fc00::1", "not-an-ip"])
def test_rejects_entire_domain_when_any_dns_answer_is_not_public(monkeypatch, unsafe_address):
    monkeypatch.setattr(targets.socket, "getaddrinfo", Mock(return_value=dns_answers("8.8.8.8", unsafe_address)))

    with pytest.raises(InvalidTarget):
        resolve_target("https://example.com")


@pytest.mark.parametrize("alias", ["127.1", "0177.0.0.1", "0x7f.0.0.1"])
def test_rejects_numeric_ipv4_aliases_that_resolve_to_loopback(monkeypatch, alias):
    monkeypatch.setattr(targets.socket, "getaddrinfo", Mock(return_value=dns_answers("127.0.0.1")))

    with pytest.raises(InvalidTarget):
        resolve_target(f"http://{alias}")


def test_dns_failure_has_a_distinct_resolution_error(monkeypatch):
    monkeypatch.setattr(targets.socket, "getaddrinfo", Mock(side_effect=socket.gaierror("No such host")))

    with pytest.raises(TargetResolutionError):
        resolve_target("https://missing-domain.com")


def test_empty_dns_response_has_a_distinct_resolution_error(monkeypatch):
    monkeypatch.setattr(targets.socket, "getaddrinfo", Mock(return_value=[]))

    with pytest.raises(TargetResolutionError):
        resolve_target("https://example.com")
