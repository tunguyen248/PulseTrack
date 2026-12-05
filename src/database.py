import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "pulsetrack.db"


def init_db():
    with closing(sqlite3.connect(DB_PATH)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY,
                url TEXT NOT NULL,
                status_code INTEGER,
                response_time_ms INTEGER,
                error TEXT,
                checked_at TEXT NOT NULL
            )
        """)


def save_check(url, result):
    with closing(sqlite3.connect(DB_PATH)) as connection, connection:
        connection.execute(
            """
            INSERT INTO checks (
                url, status_code, response_time_ms, error, checked_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                url,
                result["status_code"],
                result["response_time_ms"],
                result["error"],
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )