"""Start the authenticated local bridge when Houdini 22's UI is ready."""

import os

if os.environ.get("FXHOUDINIMCP_AUTOSTART", "1") == "1":
    try:
        import fxhoudinimcp_server.startup

        fxhoudinimcp_server.startup.ensure_running()
    except Exception as exc:
        print(f"[fxhoudinimcp] Auto-start failed: {exc}")
