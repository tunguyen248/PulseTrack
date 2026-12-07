"""Canonical public website targets shared by the API, publisher, and worker."""

from dataclasses import dataclass
from ipaddress import ip_address, ip_network
import re
import socket
from urllib.parse import quote, urlsplit, urlunsplit

DEFAULT_TARGET = "https://example.com"
MAX_URL_LENGTH = 2048
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_LOCAL_SUFFIXES = ("localhost", "local", "internal", "lan", "home", "test", "invalid", "example", "onion")
# Transition mechanisms can embed a non-public IPv4 destination in a global IPv6 address.
_TRANSITION_NETWORKS = tuple(ip_network(value) for value in (
    "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32",
))


class InvalidTarget(ValueError):
    """The target is malformed or could reach a non-public destination."""


class TargetResolutionError(Exception):
    """A syntactically valid website could not be resolved."""


@dataclass(frozen=True)
class ResolvedTarget:
    url: str
    hostname: str
    port: int
    scheme: str
    addresses: tuple[str, ...]


def _public_address(value):
    address = ip_address(value)
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if address.version == 6:
        if address.ipv4_mapped is not None:
            return _public_address(str(address.ipv4_mapped))
        if any(address in network for network in _TRANSITION_NETWORKS):
            return False
    return True


def normalize_target(value):
    """Validate URL syntax without DNS; keep existing root-URL history keys."""
    if not isinstance(value, str) or not value.strip():
        raise InvalidTarget("Enter a website address, such as example.com.")
    value = value.strip()
    if len(value) > MAX_URL_LENGTH:
        raise InvalidTarget("Website addresses must be 2,048 characters or fewer.")
    if any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value) or "\\" in value:
        raise InvalidTarget("Enter a website address without spaces or backslashes.")
    if value.startswith("//"):
        value = "https:" + value
    elif "://" not in value:
        value = "https://" + value

    try:
        parts = urlsplit(value)
        hostname = parts.hostname
        port = parts.port
    except ValueError as error:
        raise InvalidTarget("Enter a valid website address and port.") from error
    if parts.scheme not in {"http", "https"}:
        raise InvalidTarget("Use an HTTP or HTTPS website address.")
    if parts.username is not None or parts.password is not None:
        raise InvalidTarget("Website addresses cannot include a username or password.")
    if not hostname or "%" in hostname or (port is not None and not 1 <= port <= 65535):
        raise InvalidTarget("Enter a valid public website address.")

    hostname = hostname.rstrip(".").lower()
    try:
        address = ip_address(hostname)
    except ValueError:
        try:
            hostname = hostname.encode("idna").decode("ascii")
        except UnicodeError as error:
            raise InvalidTarget("Enter a valid website domain name.") from error
        if (len(hostname) > 253 or "." not in hostname
                or not all(_HOST_LABEL.fullmatch(label) for label in hostname.split("."))):
            raise InvalidTarget("Enter a full public domain name, such as example.com.")
        if any(hostname == suffix or hostname.endswith("." + suffix) for suffix in _LOCAL_SUFFIXES):
            raise InvalidTarget("Use a public website. Local and internal addresses are not supported.")
    else:
        if not _public_address(str(address)):
            raise InvalidTarget("Use a public website. Local and internal addresses are not supported.")
        hostname = str(address)

    authority = f"[{hostname}]" if ":" in hostname else hostname
    default_port = 443 if parts.scheme == "https" else 80
    if port is not None and port != default_port:
        authority += f":{port}"
    try:
        path = "" if parts.path in {"", "/"} else quote(parts.path, safe="/%:@!$&'()*+,;=-._~")
        query = quote(parts.query, safe="=&?/:;+,%@!$'()*~-._")
    except UnicodeError as error:
        raise InvalidTarget("The website address contains invalid characters.") from error
    normalized = urlunsplit((parts.scheme, authority, path, query, ""))
    if len(normalized) > MAX_URL_LENGTH:
        raise InvalidTarget("Website addresses must be 2,048 characters or fewer.")
    return normalized


def resolve_target(value):
    """Validate every DNS answer and return the exact addresses safe to connect to."""
    url = normalize_target(value)
    parts = urlsplit(url)
    hostname = parts.hostname
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        literal = ip_address(hostname)
    except ValueError:
        try:
            answers = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        except OSError as error:
            raise TargetResolutionError("The website's domain could not be resolved.") from error
        addresses = {answer[4][0] for answer in answers}
    else:
        addresses = {str(literal)}
    if not addresses:
        raise TargetResolutionError("The website's domain could not be resolved.")
    try:
        public = all(_public_address(address) for address in addresses)
    except ValueError:
        public = False
    if not public:
        raise InvalidTarget("This website resolves to a private or reserved address. Use a public website.")
    # Prefer IPv4 on hosts without IPv6 routing; every fallback was checked above.
    return ResolvedTarget(url, hostname, port, parts.scheme, tuple(sorted(addresses, key=lambda address: (":" in address, address))))
