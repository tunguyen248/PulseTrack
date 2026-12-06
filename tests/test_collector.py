from unittest.mock import MagicMock

import pytest
import requests

from src import collector

TARGET = "https://example.com"


@pytest.mark.parametrize("status_code", [200, 503])
def test_collects_http_response(monkeypatch, status_code):
    response = MagicMock()
    response.__enter__.return_value.status_code = status_code

    get = MagicMock(return_value=response)
    monkeypatch.setattr(collector.requests, "get", get)

    times = iter([10.0, 10.042])
    monkeypatch.setattr(collector, "perf_counter", lambda: next(times))

    assert collector.check_website(TARGET) == {
        "status_code": status_code,
        "response_time_ms": 42,
        "error": None,
    }
    get.assert_called_once_with(
        TARGET, timeout=5, allow_redirects=False, stream=True
    )


@pytest.mark.parametrize(
    ("exception", "message"),
    [
        (requests.ConnectionError, "The request failed."),
        (requests.Timeout, "The request timed out."),
    ],
)
def test_collects_request_error(monkeypatch, exception, message):
    monkeypatch.setattr(
        collector.requests, "get", MagicMock(side_effect=exception)
    )

    assert collector.check_website(TARGET) == {
        "status_code": None,
        "response_time_ms": None,
        "error": message,
    }