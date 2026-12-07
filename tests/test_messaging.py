import json
import socket
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest

from src import messaging, targets, worker
from src.analyzer import build_report
from src.targets import InvalidTarget


def test_publisher_validates_and_normalizes_custom_target(monkeypatch):
    monkeypatch.setattr(targets.socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443)),
    ])
    connection = MagicMock()
    connection.__enter__.return_value = connection
    monkeypatch.setattr(messaging, "connect_broker", Mock(return_value=connection))
    event_id = messaging.publish_monitoring_request("DOCS.PYTHON.ORG:443/")
    call = connection.channel.return_value.basic_publish.call_args
    assert json.loads(call.kwargs["body"]) == {
        "event": "monitoring.requested", "event_id": event_id, "url": "https://docs.python.org",
    }


def test_publisher_rejects_private_dns_before_opening_broker(monkeypatch):
    monkeypatch.setattr(targets.socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443)),
    ])
    broker = Mock()
    monkeypatch.setattr(messaging, "connect_broker", broker)
    with pytest.raises(InvalidTarget):
        messaging.publish_monitoring_request("private.example.org")
    broker.assert_not_called()


def test_worker_saves_custom_target_and_deduplicates_events(test_db, monkeypatch):
    collector = Mock(return_value={"status_code": 200, "response_time_ms": 38, "error": None})
    monkeypatch.setattr(worker, "check_website", collector)
    channel = Mock()
    method = SimpleNamespace(delivery_tag=7)
    body = json.dumps({"event": "monitoring.requested", "event_id": str(uuid4()), "url": "DOCS.PYTHON.ORG/"}).encode()
    worker.handle_message(channel, method, None, body)
    worker.handle_message(channel, method, None, body)
    assert collector.call_args.args == ("https://docs.python.org",)
    assert build_report("https://docs.python.org")["total_checks"] == 1
    assert channel.basic_ack.call_count == 2
    channel.basic_reject.assert_not_called()


def test_worker_rejects_target_that_becomes_private_after_enqueue(test_db, monkeypatch):
    collector = Mock(side_effect=InvalidTarget("DNS changed to a private address"))
    monkeypatch.setattr(worker, "check_website", collector)
    channel = Mock()
    body = json.dumps({"event": "monitoring.requested", "event_id": str(uuid4()), "url": "docs.python.org"}).encode()
    worker.handle_message(channel, SimpleNamespace(delivery_tag=9), None, body)
    channel.basic_reject.assert_called_once_with(delivery_tag=9, requeue=False)
    channel.basic_ack.assert_not_called()
    assert build_report("https://docs.python.org")["total_checks"] == 0
