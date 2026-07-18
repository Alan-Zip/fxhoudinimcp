"""MCP tool modules for FXHoudini-MCP.

Importing this package registers all MCP tools with the FastMCP server.
Each submodule uses the `@mcp.tool()` decorator at import time.
"""

from __future__ import annotations

import importlib
import json

# Third-party
from mcp.types import ImageContent, TextContent

from fxhoudinimcp.config import code_execution_enabled


def result_with_image(result: dict) -> list[TextContent | ImageContent]:
    """Convert a handler result dict into MCP content blocks.

    If the result contains ``image_base64``, an ``ImageContent`` block is
    appended so that MCP clients (e.g. Claude Desktop) can display the
    image inline.  The base64 key is removed from the metadata text.
    """
    image_data = result.pop("image_base64", None)
    mime_type = result.pop("mime_type", "image/png")

    content: list[TextContent | ImageContent] = [
        TextContent(type="text", text=json.dumps(result)),
    ]

    if image_data:
        content.append(
            ImageContent(type="image", data=image_data, mimeType=mime_type)
        )

    return content


_TOOL_MODULES = (
    "scene",
    "nodes",
    "graph",
    "help",
    "parameters",
    "dops",
    "animation",
    "rendering",
    "viewport",
    "tops",
    "cops",
    "hda",
    "vex",
    "geometry",
    "lops",
    "context",
    "workflows",
    "materials",
    "chops",
    "cache",
    "takes",
)

for _module_name in _TOOL_MODULES:
    importlib.import_module(f"fxhoudinimcp.tools.{_module_name}")

if code_execution_enabled():
    # Raw interpreter access is intentionally absent from the advertised MCP
    # surface unless both the user and the in-Houdini dispatcher opt in.
    importlib.import_module("fxhoudinimcp.tools.code")
