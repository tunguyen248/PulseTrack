from importlib import import_module
from unittest.mock import Mock
import socket

import pytest

from src.database import save_check
from src import targets

TARGET = "https://example.com"
OTHER_TARGET = "https://www.google.com"


def test_create_check_and_read_report(client, monkeypatch):
    app_module = import_module("src.app")
    result = {"status_code": 200, "response_time_ms": 42, "error": None}
    collector = Mock(return_value=result)
    monkeypatch.setattr(app_module, "check_website", collector)

    save_check(
        OTHER_TARGET,
        {"status_code": 503, "response_time_ms": 80, "error": None},
    )

    created = client.post("/api/checks", json={"url": TARGET})
    assert created.status_code == 201
    assert created.get_json() == {"url": TARGET, **result}
    collector.assert_called_once_with(TARGET)

    history = client.get("/api/checks", query_string={"url": TARGET})
    assert history.status_code == 200
    checks = history.get_json()["checks"]
    assert len(checks) == 1
    assert checks[0]["status_code"] == 200
    assert checks[0]["response_time_ms"] == 42

    response = client.get("/api/report", query_string={"url": TARGET})
    assert response.status_code == 200
    report = response.get_json()
    assert report["total_checks"] == 1
    assert report["successful_checks"] == 1
    assert report["failed_checks"] == 0
    assert report["availability_percent"] == 100.0
    assert report["average_response_time_ms"] == 42.0


def test_rejects_reserved_target(client, monkeypatch):
    app_module = import_module("src.app")
    collector = Mock()
    monkeypatch.setattr(app_module, "check_website", collector)
    invalid_url = "https://invalid.example"

    assert client.post(
        "/api/checks", json={"url": invalid_url}
    ).status_code == 400

    for endpoint in ("/api/checks", "/api/report"):
        response = client.get(endpoint, query_string={"url": invalid_url})
        assert response.status_code == 400

    collector.assert_not_called()


def test_custom_website_is_normalized_and_history_is_separate(client, monkeypatch):
    app_module = import_module("src.app")
    result = {"status_code": 200, "response_time_ms": 27, "error": None}
    collector = Mock(return_value=result)
    monkeypatch.setattr(app_module, "check_website", collector)
    save_check(TARGET, result)

    created = client.post("/api/checks", json={"url": "  DOCS.PYTHON.ORG:443/3/?view=all#intro  "})
    normalized = "https://docs.python.org/3/?view=all"
    assert created.status_code == 201
    assert created.get_json()["url"] == normalized
    collector.assert_called_once_with(normalized)
    report = client.get("/api/report", query_string={"url": normalized}).get_json()
    assert report["total_checks"] == 1
    assert report["average_response_time_ms"] == 27
    assert client.get("/api/report", query_string={"url": TARGET}).get_json()["total_checks"] == 1
    page = client.get("/", query_string={"url": normalized})
    assert page.status_code == 200
    assert b'docs.python.org' in page.data


@pytest.mark.parametrize("payload", [None, [], {}, {"url": ""}, {"url": 12}, {"url": "file:///etc/passwd"}, {"url": "http://127.0.0.1"}, {"url": "https://example.com/\ud800"}, {"url": "https://example.com?q=\ud800"}])
def test_invalid_inputs_never_trigger_collection_or_queue(client, monkeypatch, payload):
    app_module = import_module("src.app")
    collector = Mock()
    publisher = Mock()
    monkeypatch.setattr(app_module, "check_website", collector)
    monkeypatch.setattr(app_module, "publish_monitoring_request", publisher)
    for endpoint in ("/api/checks", "/api/check-jobs"):
        response = client.post(endpoint, json=payload)
        assert response.status_code == 400
        assert response.get_json()["error"]
    collector.assert_not_called()
    publisher.assert_not_called()


def test_private_dns_target_is_rejected_without_saving(client, monkeypatch):
    monkeypatch.setattr(targets.socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.1", 443)),
    ])
    response = client.post("/api/checks", json={"url": "private.example.org"})
    assert response.status_code == 400
    assert "private" in response.get_json()["error"]
    assert client.get("/api/report", query_string={"url": "private.example.org"}).get_json()["total_checks"] == 0


def test_native_form_check_and_view_report(client, monkeypatch):
    app_module = import_module("src.app")
    collector = Mock(return_value={"status_code": 204, "response_time_ms": 12, "error": None})
    monkeypatch.setattr(app_module, "check_website", collector)
    created = client.post("/api/check", data={"url": "docs.python.org", "action": "check"})
    assert created.status_code == 303
    assert "url=https://docs.python.org" in created.headers["Location"]
    assert client.get(created.headers["Location"]).status_code == 200

    viewed = client.post("/api/check", data={"url": "https://DOCS.PYTHON.ORG/", "action": "report"})
    assert viewed.status_code == 303
    collector.assert_called_once_with("https://docs.python.org")
    assert client.get("/api/report", query_string={"url": "docs.python.org/"}).get_json()["total_checks"] == 1


def test_native_invalid_input_preserves_current_report_and_escapes_input(client):
    save_check(OTHER_TARGET, {"status_code": 200, "response_time_ms": 21, "error": None})
    response = client.post("/api/check", data={
        "url": '"><script>alert(1)</script>', "current_url": OTHER_TARGET,
    })
    assert response.status_code == 400
    assert b'<script>alert(1)</script>' not in response.data
    assert b'www.google.com' in response.data
    assert b'Last check successful' in response.data
    assert b'aria-invalid="true"' in response.data


def test_background_api_accepts_custom_website(client, monkeypatch):
    app_module = import_module("src.app")
    publisher = Mock(return_value="queued-event-id")
    monkeypatch.setattr(app_module, "publish_monitoring_request", publisher)
    response = client.post("/api/check-jobs", json={"url": "docs.python.org/"})
    assert response.status_code == 202
    assert response.get_json() == {"event_id": "queued-event-id", "status": "queued"}
    publisher.assert_called_once_with("https://docs.python.org")
