# :material-cog:{.scale-in-center} Configuration

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `HOUDINI_HOST` | `127.0.0.1` | Loopback Houdini address; remote hosts are rejected |
| `HOUDINI_PORT` | `8100` | Houdini hwebserver port |
| `FXHOUDINIMCP_PORT` | `8100` | Port for the Houdini plugin to listen on |
| `FXHOUDINIMCP_AUTOSTART` | `1` | Set to `0` to disable auto-start |
| `FXHOUDINIMCP_AUTO_LAYOUT` | `1` | Set to `0` to disable automatic node layout |
| `FXHOUDINIMCP_TOKEN_FILE` | `~/.fxhoudinimcp/auth-token` | Shared per-user authentication token |
| `FXHOUDINIMCP_ENABLE_CODE_EXECUTION` | `0` | Enable direct Python/HScript/expression/env tools |
| `FXHOUDINIMCP_MAX_REQUEST_BYTES` | `1048576` | Maximum request body |
| `FXHOUDINIMCP_MAX_RESPONSE_BYTES` | `8388608` | Maximum response body |
| `FXHOUDINIMCP_HTTP_TIMEOUT` | `120` | Standalone bridge HTTP timeout (5-600 seconds) |
| `FXHOUDINIMCP_COMMAND_TIMEOUT` | `120` | Main-thread command timeout (5-600 seconds) |
| `FXHOUDINIMCP_EXPOSE_TRACEBACKS` | `0` | Include local handler tracebacks in authenticated errors |
| `FXHOUDINIMCP_ALLOW_NETWORK_MCP` | `0` | Allow non-stdio MCP; does not add MCP authentication |
| `MCP_TRANSPORT` | `stdio` | Network transports require a separate explicit opt-in |
| `LOG_LEVEL` | `INFO` | Logging level |

## Auto-Start

The Houdini plugin auto-starts when the UI is ready via `uiready.py`, which
stacks cleanly with other Houdini packages. Startup registers the MCP endpoints,
rejects an authenticated endpoint owned by another Houdini process, and starts
Houdini's web server on `127.0.0.1`. Disable auto-start by setting:

``` shell
export FXHOUDINIMCP_AUTOSTART=0
```

You can still toggle the server manually using the **MCP Server** shelf tool.

If an assistant cannot reach Houdini, use `get_houdini_connection_status` to
return structured diagnostics without raising a tool error. If port `8100` is
owned by a different Houdini process, either close that process or set both
`FXHOUDINIMCP_PORT` and `HOUDINI_PORT` to a matching free port.

## Auto-Layout

By default, tools tidy the network editor as they work: node-creation handlers
and workflow tools call `layoutChildren()` on the parent network, and the
server instructions tell assistants to call `layout_children` frequently. This
re-arranges *all* nodes in the affected network — including ones you placed by
hand.

To preserve your manual layouts, disable auto-layout:

``` shell
export FXHOUDINIMCP_AUTO_LAYOUT=0
```

Set it both in the MCP client environment (where `python -m fxhoudinimcp`
runs) and in the Houdini environment (e.g. `houdini.env`), since each process
reads it independently. Inside a running Houdini session you can also toggle
it without restarting:

``` python
hou.putenv("FXHOUDINIMCP_AUTO_LAYOUT", "0")
```

When disabled, the server instructions tell assistants never to move nodes,
the `layout_children` tool becomes a no-op, and the Houdini-side handlers skip
every automatic `layoutChildren()` call. Newly created nodes keep the position
Houdini assigns at creation time.

## Transport Modes

### stdio (Default)

The AI client spawns the MCP server as a child process. Communication happens over stdin/stdout. This is the simplest setup, no ports or networking required on the MCP side.

### streamable-http

Network MCP transports are disabled by default and are outside the protection
of the Houdini bridge token. Prefer `stdio`. If a separately secured local MCP
gateway requires streamable HTTP, opt in explicitly:

``` shell
export FXHOUDINIMCP_ALLOW_NETWORK_MCP=1
export MCP_TRANSPORT=streamable-http
python -m fxhoudinimcp
```

## Authentication and remote access

The MCP process and Houdini automatically share a random token at
`~/.fxhoudinimcp/auth-token`. Override its location with
`FXHOUDINIMCP_TOKEN_FILE`; avoid placing the token itself in checked-in config.
Stop both processes and delete the file to rotate it.

The hardened package configures Houdini 22's web server to bind to
`127.0.0.1`, restricts accepted host headers, rejects non-loopback clients in
the endpoint itself, and requires the shared token. For remote work, tunnel the
remote port to a local loopback port with SSH and keep
`HOUDINI_HOST=127.0.0.1`.

Direct Python, HScript, expression, and environment access is disabled by
default. For a fully trusted local session only, set
`FXHOUDINIMCP_ENABLE_CODE_EXECUTION=1` in both Houdini and the MCP client, then
restart both. Normal Houdini node tools are still powerful and are not a
sandbox; see `SECURITY.md` in the repository root.

## Custom Port

If Houdini's hwebserver is already bound to port 8100, configure a different port:

1. Set `FXHOUDINIMCP_PORT` in your Houdini environment
2. Set `HOUDINI_PORT` in your MCP client config to match
