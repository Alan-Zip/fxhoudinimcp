# Security policy and threat model

FXHoudini MCP can modify scenes, write files, start cooks/renders, and—when
explicitly enabled—execute code inside Houdini. Treat access to it like access
to the logged-in desktop account running Houdini.

## Secure defaults in this fork

- The external bridge accepts only loopback Houdini hosts.
- Every `mcp.*` HTTP request requires a random shared token.
- The token is generated atomically and stored at
  `~/.fxhoudinimcp/auth-token` with restrictive file mode where supported.
- Direct Python, HScript, expression, and environment-variable tools are
  disabled unless `FXHOUDINIMCP_ENABLE_CODE_EXECUTION=1` is present in both
  processes.
- Network-facing MCP transports are disabled unless
  `FXHOUDINIMCP_ALLOW_NETWORK_MCP=1` is explicitly set. That opt-in does not
  provide authentication for the MCP transport itself.
- Requests default to 1 MiB, responses to 8 MiB, and main-thread operations to
  one in flight. A timed-out Houdini operation retains the execution gate until
  it actually finishes.
- Handler tracebacks are logged locally with an error ID and are not returned
  over HTTP unless `FXHOUDINIMCP_EXPOSE_TRACEBACKS=1` is explicitly set.
- Stopping the shelf tool disables command dispatch even when Houdini's shared
  web server must remain running for another feature.

## Trust boundary and limitations

This is not a sandbox. Even without the four direct code tools, Houdini node
graphs can read and write files, launch render or PDG work, load HDAs, and may
contain Python or shell-capable nodes. Only connect an MCP client you trust, and
review destructive or expensive actions just as you would review commands in a
terminal.

This fork configures Houdini 22's named-port settings to bind the bridge to
`127.0.0.1` and restrict accepted `Host` headers to `127.0.0.1` and
`localhost`. The endpoints independently reject non-loopback source addresses
and require the token as defense in depth. If another Houdini feature has
already started a server on the configured port, startup fails instead of
silently sharing an unknown listener. The plugin also enforces its own
content-length check before dispatch.

For remote work, use an authenticated SSH tunnel whose local endpoint is
loopback. Do not expose port 8100 directly and do not send the token over a
plaintext LAN connection.

## Token handling and rotation

Do not commit the token or pass it in command-line arguments. To rotate it:

1. Stop the MCP shelf tool and the external MCP process.
2. Delete `~/.fxhoudinimcp/auth-token` (or the configured token file).
3. Restart Houdini, then restart the MCP process. A new token is created.

An explicit `FXHOUDINIMCP_AUTH_TOKEN` is supported for controlled automation,
must be at least 32 characters, and should come from a secret manager.

## Reporting

Report a suspected vulnerability through a private GitHub security advisory on
the relevant repository. Do not include live tokens, scene contents, or other
secrets in a public issue.
