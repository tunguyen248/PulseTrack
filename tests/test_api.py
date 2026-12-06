from importlib import import_module
from unittest.mock import Mock

from src.database import save_check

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


def test_rejects_unapproved_target(client, monkeypatch):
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