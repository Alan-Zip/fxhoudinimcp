"""Server startup and lifecycle management.

Handles starting/stopping the hwebserver and loading handler modules.
"""

from __future__ import annotations

# Built-in
import json
import os
import urllib.parse
import urllib.request

from fxhoudinimcp_server.config import max_request_bytes
from fxhoudinimcp_server.security import AUTH_HEADER, get_or_create_auth_token

_server_started = False
_hwebserver_started = False
_port = 8100


def _health_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/api"


def _hwebserver_settings(port: int) -> dict:
    """Return the restrictive named-port settings for Houdini's server."""
    return {
        "PORT": port,
        "ADDRESS": "127.0.0.1",
        "IPV6": False,
        "ALLOWED_HOSTS": ["127.0.0.1", "localhost"],
        "USE_X_FORWARDED_HOST": False,
    }


def _health_body() -> bytes:
    return urllib.parse.urlencode(
        {"json": json.dumps(["mcp.health", [], {}])}
    ).encode("utf-8")


def _query_health(port: int, timeout: float = 0.5) -> dict | None:
    request = urllib.request.Request(  # noqa: S310 - fixed loopback HTTP URL
        _health_url(port),
        data=_health_body(),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json, */*",
            AUTH_HEADER: get_or_create_auth_token(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(  # noqa: S310 - fixed loopback HTTP URL
            request, timeout=timeout
        ) as response:
            payload = response.read().decode("utf-8")
    except Exception:
        return None

    try:
        data = json.loads(payload)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def start(port: int | None = None) -> None:
    """Start the FXHoudini-MCP server.

    Registers all command handlers and ensures hwebserver is running.

    Args:
        port: Port for hwebserver. Defaults to FXHOUDINIMCP_PORT env var or 8100.
    """
    global _hwebserver_started, _server_started, _port

    if _server_started:
        print("[fxhoudinimcp] Server already running")
        return

    # ``stop()`` intentionally leaves Houdini's shared web server alive. In
    # that case starting again only needs to reopen the command-dispatch gate.
    if _hwebserver_started:
        _server_started = True
        print(f"[fxhoudinimcp] Server resumed on port {_port}")
        return

    _port = (
        int(port)
        if port is not None
        else int(os.environ.get("FXHOUDINIMCP_PORT", "8100"))
    )
    if not 1 <= _port <= 65535:
        raise ValueError("FXHOUDINIMCP_PORT must be between 1 and 65535")

    import hwebserver

    # Import handlers and hwebserver_app to register commands/API functions.
    from fxhoudinimcp_server import handlers as _handlers  # noqa: F401
    from fxhoudinimcp_server import hwebserver_app as _hwebserver_app  # noqa: F401

    # Detect another authenticated FXHoudini endpoint before asking Houdini to
    # bind. This request is safe here because our own web server has not been
    # started yet, so it cannot deadlock Houdini's UI-ready callback.
    existing = _query_health(_port)
    if existing is not None:
        health_pid = existing.get("pid")
        if health_pid != os.getpid():
            raise RuntimeError(
                f"hwebserver port {_port} is owned by another Houdini process "
                f"(pid {health_pid}), current pid {os.getpid()}"
            )
        _hwebserver_started = True
        _server_started = True
        print(f"[fxhoudinimcp] Server resumed on port {_port}")
        return

    # API handlers can be called as soon as hwebserver begins accepting
    # connections. Set the gate before run(): in graphical Houdini run()
    # returns after starting a background thread, while in hython it blocks and
    # serves requests on this call.
    _server_started = True
    _hwebserver_started = True
    try:
        hwebserver.run(
            _port,
            debug=False,
            max_num_threads=2,
            max_in_memory_file_upload_size=64 * 1024,
            max_request_size=max_request_bytes(),
            settings=_hwebserver_settings(_port),
        )
    except Exception as exc:
        _server_started = False
        _hwebserver_started = False
        raise RuntimeError(
            f"hwebserver failed to start on port {_port}: "
            f"{type(exc).__name__}: {exc!r}"
        ) from exc

    import hou

    print(
        f"[fxhoudinimcp] Server ready on port {_port} "
        f"(Houdini {hou.applicationVersionString()}, pid {os.getpid()})"
    )


def stop() -> None:
    """Stop the FXHoudini-MCP server."""
    global _server_started
    if not _server_started:
        return

    # Note: we don't call hwebserver.requestShutdown() because that would
    # kill Houdini's built-in web server too. We just mark ourselves as stopped.
    _server_started = False
    print("[fxhoudinimcp] Server stopped")


def is_running() -> bool:
    """Check if the server is currently running."""
    return _server_started


def get_port() -> int:
    """Get the port the server is running on."""
    return _port


def ensure_running() -> None:
    """Start the server if it's not already running."""
    if _server_started:
        return
    start()
