"""Runtime configuration flags for the in-Houdini MCP server."""

from __future__ import annotations

# Built-in
import os

# Third-party
import hou

_FALSY = {"0", "false", "off", "no"}
_TRUTHY = {"1", "true", "on", "yes"}


def _env(name: str, default: str | None = None) -> str | None:
    value = hou.getenv(name)
    if value is None:
        value = os.environ.get(name, default)
    return value


def env_flag(name: str, default: bool = False) -> bool:
    """Read a strict boolean flag from Houdini/process environment."""
    value = _env(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in _TRUTHY:
        return True
    if normalized in _FALSY:
        return False
    return default


def env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    """Read and clamp an integer environment setting."""
    raw = _env(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return min(max(value, minimum), maximum)


def auto_layout_enabled() -> bool:
    """Whether handlers may auto-arrange nodes in the network editor.

    Reads ``FXHOUDINIMCP_AUTO_LAYOUT`` via ``hou.getenv`` first (so it can
    be set in houdini.env or toggled at runtime with ``hou.putenv``), then
    falls back to the process environment. Defaults to enabled; set to
    ``0`` to preserve existing node layouts.
    """
    value = _env("FXHOUDINIMCP_AUTO_LAYOUT", "1") or "1"
    return value.strip().lower() not in _FALSY


def layout_if_enabled(node: hou.Node) -> None:
    """Lay out *node*'s children unless auto-layout is disabled."""
    if auto_layout_enabled():
        node.layoutChildren()


def code_execution_enabled() -> bool:
    """Whether direct code, expression, and environment handlers may run."""
    return env_flag("FXHOUDINIMCP_ENABLE_CODE_EXECUTION", default=False)


def expose_tracebacks() -> bool:
    """Whether handler tracebacks may cross the HTTP boundary."""
    return env_flag("FXHOUDINIMCP_EXPOSE_TRACEBACKS", default=False)


def command_timeout_seconds() -> int:
    """Maximum wait for a main-thread command before returning timeout."""
    return env_int("FXHOUDINIMCP_COMMAND_TIMEOUT", 120, 5, 600)


def max_request_bytes() -> int:
    """Maximum request body accepted by this plugin endpoint."""
    return env_int(
        "FXHOUDINIMCP_MAX_REQUEST_BYTES",
        1024 * 1024,
        64 * 1024,
        16 * 1024 * 1024,
    )
