from time import perf_counter

import requests


def check_website(url: str) -> dict:
    started_at = perf_counter()

    try:
        with requests.get(
            url, timeout=5, allow_redirects=False, stream=True
        ) as response:
            return {
                "status_code": response.status_code,
                "response_time_ms": round((perf_counter() - started_at) * 1000),
                "error": None,
            }
    except requests.Timeout:
        error = "The request timed out."
    except requests.RequestException:
        error = "The request failed."

    return {
        "status_code": None,
        "response_time_ms": None,
        "error": error,
    }