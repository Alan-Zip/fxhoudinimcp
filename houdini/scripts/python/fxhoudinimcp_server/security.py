"""Local authentication and request policy for Houdini's web endpoint."""

from __future__ import annotations

import hmac
import ipaddress
import os
import secrets
from pathlib import Path
from typing import Any

from fxhoudinimcp_server.config import code_execution_enabled, max_request_bytes

AUTH_HEADER = "X-FXHoudini-Token"
AUTH_TOKEN_ENV = "FXHOUDINIMCP_AUTH_TOKEN"  # noqa: S105 - variable name, not a secret
AUTH_TOKEN_FILE_ENV = "FXHOUDINIMCP_TOKEN_FILE"  # noqa: S105 - variable name
_MIN_TOKEN_LENGTH = 32


def token_file_path() -> Path:
    """Return the shared per-user token path used by both bridge processes."""
    configured = os.environ.get(AUTH_TOKEN_FILE_ENV)
    if configured:
        return Path(os.path.expandvars(os.path.expanduser(configured))).resolve()
    return Path.home() / ".fxhoudinimcp" / "auth-token"


def _validate_token(token: str) -> str:
    token = token.strip()
    if len(token) < _MIN_TOKEN_LENGTH:
        raise RuntimeError(
            f"{AUTH_TOKEN_ENV} must contain at least {_MIN_TOKEN_LENGTH} characters"
        )
    return token


def _read_token(path: Path) -> str:
    token = _validate_token(path.read_text(encoding="ascii"))
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return token


def get_or_create_auth_token() -> str:
    """Load or atomically create the per-user authentication secret."""
    explicit = os.environ.get(AUTH_TOKEN_ENV)
    if explicit is not None:
        return _validate_token(explicit)

    path = token_file_path()
    try:
        return _read_token(path)
    except FileNotFoundError:
        pass

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    candidate = secrets.token_urlsafe(32)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read_token(path)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as token_file:
            token_file.write(candidate)
            token_file.flush()
            os.fsync(token_file.fileno())
        try:
            path.chmod(0o600)
        except OSError:
            pass
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return candidate


def _client_host(value: Any) -> str:
    if isinstance(value, (tuple, list)) and value:
        return str(value[0])
    text = str(value or "").strip()
    if text.startswith("[") and "]" in text:
        return text[1 : text.index("]")]
    if text.count(":") == 1:
        host, possible_port = text.rsplit(":", 1)
        if possible_port.isdigit():
            return host
    return text


def is_loopback_client(address: Any) -> bool:
    """Return whether a request client address is local loopback."""
    host = _client_host(address).lower()
    if host == "localhost":
        return True
    try:
        parsed = ipaddress.ip_address(host)
    except ValueError:
        return False
    if parsed.is_loopback:
        return True
    mapped = getattr(parsed, "ipv4_mapped", None)
    return bool(mapped and mapped.is_loopback)


def _request_header(request: Any, name: str) -> str | None:
    try:
        headers = request.headers()
    except Exception:
        return None
    if not hasattr(headers, "items"):
        return None
    wanted = name.lower()
    for key, value in headers.items():
        if str(key).lower() == wanted:
            return str(value)
    return None


def validate_request(request: Any) -> tuple[int, str, str] | None:
    """Validate method, size, loopback origin, and shared token.

    Returns ``(http_status, error_code, message)`` when rejected.
    """
    try:
        method = str(request.method()).upper()
    except Exception:
        method = ""
    if method != "POST":
        return 405, "METHOD_NOT_ALLOWED", "Only POST requests are accepted"

    try:
        content_length = int(request.contentLength() or 0)
    except (TypeError, ValueError, AttributeError):
        content_length = 0
    if content_length > max_request_bytes():
        return 413, "REQUEST_TOO_LARGE", "Request body exceeds the configured limit"

    try:
        client_address = request.clientAddress()
    except Exception:
        client_address = None
    if not is_loopback_client(client_address):
        return 403, "REMOTE_CLIENT_DENIED", "Only loopback clients are allowed"

    supplied = _request_header(request, AUTH_HEADER)
    expected = get_or_create_auth_token()
    if supplied is None or not hmac.compare_digest(supplied, expected):
        return 401, "AUTHENTICATION_FAILED", "Invalid local bridge token"
    return None


def command_denial(command: str) -> str | None:
    """Return a denial reason for opt-in-only command families."""
    if command.startswith("code.") and not code_execution_enabled():
        return (
            "Direct Python, HScript, expression, and environment access is disabled. "
            "Set FXHOUDINIMCP_ENABLE_CODE_EXECUTION=1 in both processes only for a "
            "trusted local session."
        )
    return None
