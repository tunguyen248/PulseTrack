from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from src import analyzer

TARGET = "https://example.com"


@pytest.mark.parametrize(
    ("totals", "expected"),
    [
        ((3, 2, 35.555), (3, 2, 1, 66.67, 35.55)),
        ((2, 0, None), (2, 0, 2, 0.0, None)),
        ((0, 0, None), (0, 0, 0, None, None)),
    ],
)
def test_build_report(monkeypatch, totals, expected):
    summary_cursor = Mock()
    summary_cursor.fetchone.return_value = totals

    history_cursor = Mock()
    history_cursor.description = [("id",), ("status_code",)]
    history_cursor.fetchall.return_value = [(7, 200)] if totals[1] else []

    connection = Mock()
    connection.execute.side_effect = [summary_cursor, history_cursor]
    monkeypatch.setattr(
        analyzer, "connect_db", lambda: nullcontext(connection)
    )

    report = analyzer.build_report(TARGET)

    assert (
        report["total_checks"],
        report["successful_checks"],
        report["failed_checks"],
        report["availability_percent"],
        report["average_response_time_ms"],
    ) == expected
    assert report["url"] == TARGET
    assert report["recent_checks"] == (
        [{"id": 7, "status_code": 200}] if totals[1] else []
    )