from src.database import DATABASE_URL, connect_db


def build_report(url):
    placeholder = "%s" if DATABASE_URL else "?"

    with connect_db() as connection:
        total, successful, average_ms = connection.execute(
            f"""
            SELECT
                COUNT(*),
                COUNT(CASE WHEN status_code BETWEEN 200 AND 299 THEN 1 END),
                AVG(response_time_ms)
            FROM checks
            WHERE url = {placeholder}
            """,
            (url,),
        ).fetchone()

        cursor = connection.execute(
            f"""
            SELECT id, status_code, response_time_ms, error, checked_at
            FROM checks
            WHERE url = {placeholder}
            ORDER BY id DESC
            LIMIT 10
            """,
            (url,),
        )
        columns = [column[0] for column in cursor.description]
        recent_checks = [dict(zip(columns, row)) for row in cursor.fetchall()]

    return {
        "url": url,
        "total_checks": total,
        "successful_checks": successful,
        "failed_checks": total - successful,
        "availability_percent": round(successful * 100 / total, 2) if total else None,
        "average_response_time_ms": round(float(average_ms), 2) if average_ms is not None else None,
        "recent_checks": recent_checks,
    }