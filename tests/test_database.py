from src.database import connect_db, save_check


def test_saved_timeout_can_be_read_from_new_connection(test_db):
    url = "https://example.com"

    save_check(
        url,
        {
            "status_code": None,
            "response_time_ms": None,
            "error": "The request timed out.",
        },
    )

    with connect_db() as connection:
        row = connection.execute(
            """
            SELECT url, status_code, response_time_ms, error, checked_at
            FROM checks
            """
        ).fetchone()

    assert row is not None
    assert row[:4] == (url, None, None, "The request timed out.")
    assert row[4].endswith("+00:00")