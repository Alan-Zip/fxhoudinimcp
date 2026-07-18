"""hwebserver endpoint registration for the FXHoudini-MCP plugin.

Registers API functions on Houdini's built-in HTTP server that the
external MCP server communicates with over HTTP.

Calling convention (JSON-encoded RPC):
    POST /api
    Body: json=["mcp.execute", [], {"command": "...", "params": {...}, "request_id": "..."}]

hwebserver auto-serialises the returned dict/list to JSON.
"""

from __future__ import annotations

# Built-in
import os

# Third-party
import hwebserver

# Internal
from fxhoudinimcp_server import dispatcher
from fxhoudinimcp_server.security import validate_request


def _rejection_response(request):
    rejection = validate_request(request)
    if rejection is None:
        return None
    status, code, message = rejection
    return hwebserver.errorResponse(
        request,
        {"code": code, "message": message},
        status,
        False,
    )


@hwebserver.apiFunction(namespace="mcp")
def execute(request, command="", params=None, request_id=""):
    """Single entry point for all MCP tool calls.

    Args:
        request: hwebserver.Request (always first arg).
        command: Dotted command name (e.g. "scene.get_scene_info").
        params: Tool-specific parameters dict.
        request_id: Correlation ID echoed back in the response.
    """
    rejection = _rejection_response(request)
    if rejection is not None:
        return rejection

    from fxhoudinimcp_server import startup

    if not startup.is_running():
        return hwebserver.errorResponse(
            request,
            {"code": "SERVICE_STOPPED", "message": "FXHoudini MCP is stopped"},
            503,
            False,
        )

    if params is None:
        params = {}

    result = dispatcher.dispatch(command, params)
    result["request_id"] = request_id
    return result


@hwebserver.apiFunction(namespace="mcp")
def health(request):
    """Health check endpoint. Returns Houdini version and session info."""
    rejection = _rejection_response(request)
    if rejection is not None:
        return rejection

    import hou

    from fxhoudinimcp_server import startup
    from fxhoudinimcp_server.config import code_execution_enabled

    return {
        "status": "ok",
        "houdini_version": hou.applicationVersionString(),
        "hip_file": hou.hipFile.name(),
        "pid": os.getpid(),
        "service_running": startup.is_running(),
        "loopback_only": True,
        "code_execution_enabled": code_execution_enabled(),
    }


@hwebserver.apiFunction(namespace="mcp")
def list_commands(request):
    """List all registered command names for introspection."""
    rejection = _rejection_response(request)
    if rejection is not None:
        return rejection
    return {"commands": dispatcher.list_commands()}
