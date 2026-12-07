from time import perf_counter
from urllib.parse import urljoin, urlsplit

import requests
import urllib3
from urllib3.exceptions import HTTPError, TimeoutError as HTTPTimeoutError

from src.targets import (
    InvalidTarget,
    TargetResolutionError,
    normalize_target,
    resolve_target,
)

MAX_REDIRECTS = 3
REQUEST_TIMEOUT_SECONDS = 5
CHECK_BUDGET_SECONDS = 10
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


def _failure(message):
    return {"status_code": None, "response_time_ms": None, "error": message}


def _fetch_headers(target, deadline):
    """Connect to a vetted address without resolving the hostname a second time."""
    parsed = urlsplit(target.url)
    request_target = parsed.path or "/"
    if parsed.query:
        request_target += "?" + parsed.query
    host_header = f"[{target.hostname}]" if ":" in target.hostname else target.hostname
    default_port = 443 if target.scheme == "https" else 80
    if target.port != default_port:
        host_header += f":{target.port}"

    # Prefer IPv4 on hosts without IPv6 egress, then try other vetted addresses.
    addresses = sorted(target.addresses, key=lambda address: ":" in address)
    last_error = None
    for address in addresses:
        remaining = deadline - perf_counter()
        if remaining <= 0:
            raise HTTPTimeoutError("The check exceeded its time budget.")
        attempt_timeout = min(REQUEST_TIMEOUT_SECONDS, remaining)
        pool_options = {"host": address, "port": target.port}
        if target.scheme == "https":
            pool_class = urllib3.HTTPSConnectionPool
            pool_options.update(
                server_hostname=target.hostname,
                assert_hostname=target.hostname,
                cert_reqs="CERT_REQUIRED",
                ca_certs=requests.certs.where(),
            )
        else:
            pool_class = urllib3.HTTPConnectionPool

        # Direct pools do not inherit HTTP(S)_PROXY environment variables.
        try:
            with pool_class(**pool_options) as pool:
                response = pool.urlopen(
                    "GET",
                    request_target,
                    headers={
                        "Host": host_header,
                        "User-Agent": "PulseTrack/1.0",
                        "Connection": "close",
                    },
                    timeout=urllib3.Timeout(
                        total=attempt_timeout,
                        connect=attempt_timeout,
                        read=attempt_timeout,
                    ),
                    redirect=False,
                    retries=False,
                    preload_content=False,
                    decode_content=False,
                )
                try:
                    return response.status, response.headers.get("Location")
                finally:
                    # Never download or drain an unbounded response body.
                    response.close()
        except (HTTPError, OSError) as exc:
            last_error = exc

    if last_error is not None:
        raise last_error
    raise HTTPError("No public address was available.")


def check_website(url: str) -> dict:
    current_url = normalize_target(url)
    started_at = perf_counter()
    deadline = started_at + CHECK_BUDGET_SECONDS

    for redirect_count in range(MAX_REDIRECTS + 1):
        try:
            # Revalidate every redirect, and re-resolve queued jobs at execution.
            target = resolve_target(current_url)
        except InvalidTarget:
            if redirect_count == 0:
                raise
            return _failure("The website redirected to an unsupported address.")
        except TargetResolutionError:
            return _failure("The website address could not be resolved.")

        try:
            status_code, location = _fetch_headers(target, deadline)
        except (HTTPTimeoutError, TimeoutError):
            return _failure("The request timed out.")
        except (HTTPError, OSError):
            return _failure("The request failed.")

        if status_code not in REDIRECT_STATUSES or not location:
            return {
                "status_code": status_code,
                "response_time_ms": round((perf_counter() - started_at) * 1000),
                "error": None,
            }
        if redirect_count == MAX_REDIRECTS:
            return _failure("The website redirected too many times.")
        try:
            current_url = normalize_target(urljoin(current_url, location))
        except (InvalidTarget, ValueError):
            return _failure("The website redirected to an unsupported address.")

    return _failure("The request failed.")
