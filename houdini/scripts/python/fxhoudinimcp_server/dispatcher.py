"""Serialized, bounded main-thread dispatch for Houdini commands."""

from __future__ import annotations

import logging
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from typing import Any

try:
    import hdefereval

    HAS_HDEFEREVAL = True
except ImportError:
    HAS_HDEFEREVAL = False

from fxhoudinimcp_server.config import command_timeout_seconds, expose_tracebacks
from fxhoudinimcp_server.security import command_denial

logger = logging.getLogger(__name__)

_handler_registry: dict[str, Callable] = {}
_command_gate = threading.Lock()


def register_handler(command: str, handler: Callable) -> None:
    """Register a handler function for a dotted command name."""
    _handler_registry[command] = handler


def list_commands() -> list[str]:
    """Return all registered command names."""
    return sorted(_handler_registry.keys())


def _error(code: str, message: str, **details: Any) -> dict[str, Any]:
    payload = {"code": code, "message": message}
    payload.update(details)
    return {"status": "error", "error": payload}


def _handler_error(command: str, exc: Exception) -> dict[str, Any]:
    error_id = uuid.uuid4().hex[:12]
    trace = traceback.format_exc()
    logger.error("Command '%s' failed [%s]:\n%s", command, error_id, trace)
    details: dict[str, Any] = {"error_id": error_id}
    if expose_tracebacks():
        details["traceback"] = trace
    return _error(type(exc).__name__, str(exc), **details)


def dispatch(command: str, params: dict[str, Any]) -> dict[str, Any]:
    """Execute one authorized command, never concurrently with another."""
    started = time.monotonic()

    if not isinstance(command, str) or not command or len(command) > 128:
        result = _error("INVALID_REQUEST", "command must be a non-empty string")
    elif not isinstance(params, dict):
        result = _error("INVALID_REQUEST", "params must be an object")
    else:
        denial = command_denial(command)
        if denial is not None:
            result = _error("PERMISSION_ERROR", denial)
        else:
            handler = _handler_registry.get(command)
            if handler is None:
                result = _error(
                    "UNKNOWN_COMMAND",
                    f"No handler registered for command: {command}",
                    available_commands=list_commands(),
                )
            elif not _command_gate.acquire(blocking=False):
                result = _error(
                    "SERVER_BUSY",
                    "Another Houdini command is still running; retry after it completes",
                )
            else:
                result = _dispatch_acquired(command, handler, params)

    result["timing_ms"] = round((time.monotonic() - started) * 1000, 2)
    return result


def _dispatch_acquired(
    command: str,
    handler: Callable,
    params: dict[str, Any],
) -> dict[str, Any]:
    """Dispatch after acquiring ``_command_gate`` and release it safely."""

    def execute_handler() -> dict[str, Any]:
        try:
            return {"status": "success", "data": handler(**params)}
        except Exception as exc:
            return _handler_error(command, exc)

    if not HAS_HDEFEREVAL:
        try:
            return execute_handler()
        finally:
            _command_gate.release()

    container: dict[str, Any] = {}

    def run_on_main_thread() -> None:
        try:
            container["result"] = hdefereval.executeInMainThreadWithResult(execute_handler)
        except Exception as exc:
            container["result"] = _handler_error(command, exc)
        finally:
            # If the caller timed out, the gate remains held until the actual
            # Houdini operation finishes. This prevents a pile-up of uncancellable
            # main-thread work.
            _command_gate.release()

    worker = threading.Thread(
        target=run_on_main_thread,
        name=f"fxhoudinimcp-{command[:40]}",
        daemon=True,
    )
    try:
        worker.start()
    except Exception as exc:
        _command_gate.release()
        return _handler_error(command, exc)

    timeout = command_timeout_seconds()
    worker.join(timeout=timeout)
    if worker.is_alive():
        logger.error("Command '%s' timed out after %s seconds", command, timeout)
        return _error(
            "TIMEOUT_ERROR",
            f"Command '{command}' did not complete within {timeout} seconds",
        )
    return container.get(
        "result",
        _error("DISPATCH_ERROR", "Command worker exited without a result"),
    )
