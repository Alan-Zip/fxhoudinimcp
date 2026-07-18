"""Entry point for the FXHoudini MCP server."""

from __future__ import annotations

# Built-in
import logging
import os

from fxhoudinimcp.config import network_mcp_enabled


def main() -> None:
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=getattr(logging, log_level, logging.INFO))

    # Force import all tool modules to register them
    from fxhoudinimcp import prompts as _prompts  # noqa: F401
    from fxhoudinimcp import resources as _resources  # noqa: F401
    from fxhoudinimcp import tools as _tools  # noqa: F401
    from fxhoudinimcp.server import mcp

    transport = os.getenv("MCP_TRANSPORT", "stdio").strip().lower()
    if transport != "stdio" and not network_mcp_enabled():
        raise SystemExit(
            "Network MCP transports are disabled by default. "
            "Use stdio, or explicitly set FXHOUDINIMCP_ALLOW_NETWORK_MCP=1 "
            "after securing the MCP transport itself."
        )
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
