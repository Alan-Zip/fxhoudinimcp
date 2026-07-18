"""Authentication and local-transport security helpers.

The bridge and Houdini plugin share a random token stored in the current
user's profile.  This authenticates the client even though Houdini's
``hwebserver`` is also configured to bind only to the IPv4 loopback interface.
"""

from __future__ import annotations

import ipaddress
import os
import secrets
from pathlib import Path

AUTH_HEADER = "X-FXHoudini-Token"
AUTH_TOKEN_ENV = "FXHOUDINIMCP_AUTH_TOKEN"  # noqa: S105 - variable name, not a secret
AUTH_TOKEN_FILE_ENV = "FXHOUDINIMCP_TOKEN_FILE"  # noqa: S105 - variable name
_MIN_TOKEN_LENGTH = 32


class SecurityConfigurationError(ValueError):
    """Raised when local bridge security configuration is unsafe."""


def token_file_path() -> Path:
    """Return the shared per-user token file path."""
    configured = os.getenv(AUTH_TOKEN_FILE_ENV)
    if configured:
        return Path(os.path.expandvars(os.path.expanduser(configured))).resolve()
    return Path.home() / ".fxhoudinimcp" / "auth-token"


def _validate_token(token: str) -> str:
    token = token.strip()
    if len(token) < _MIN_TOKEN_LENGTH:
        raise SecurityConfigurationError(
            f"{AUTH_TOKEN_ENV} must contain at least {_MIN_TOKEN_LENGTH} characters"
        )
    return token


def _read_token(path: Path) -> str:
    token = _validate_token(path.read_text(encoding="ascii"))
    try:
        path.chmod(0o600)
    except OSError:
        # Windows primarily relies on the user's profile ACL.
        pass
    return token


def get_or_create_auth_token() -> str:
    """Load the configured token or atomically create a per-user token."""
    explicit = os.getenv(AUTH_TOKEN_ENV)
    if explicit is not None:
        return _validate_token(explicit)

    path = token_file_path()
    try:
        return _read_token(path)
    except FileNotFoundError:
        pass

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    candidate = secrets.token_urlsafe(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        descriptor = os.open(path, flags, 0o600)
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
            # Windows primarily relies on the user's profile ACL.
            pass
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return candidate


def normalize_loopback_host(host: str) -> str:
    """Validate and normalize a loopback-only Houdini host value."""
    normalized = host.strip().lower()
    if normalized == "localhost":
        # Avoid trusting name resolution or a modified hosts file for this
        # security boundary.
        return "127.0.0.1"

    candidate = (
        normalized[1:-1]
        if normalized.startswith("[") and normalized.endswith("]")
        else normalized
    )
    try:
        address = ipaddress.ip_address(candidate)
    except ValueError as exc:
        raise SecurityConfigurationError(
            "HOUDINI_HOST must be localhost or a numeric loopback address. "
            "Use an SSH tunnel for remote Houdini sessions."
        ) from exc

    if not address.is_loopback:
        raise SecurityConfigurationError(
            "Remote Houdini hosts are disabled by this hardened fork. "
            "Use an SSH tunnel terminating on loopback."
        )
    return address.compressed


def url_host(host: str) -> str:
    """Format a validated host for use inside an HTTP URL."""
    normalized = normalize_loopback_host(host)
    return f"[{normalized}]" if ":" in normalized else normalized
