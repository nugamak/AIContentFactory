# Interactive episode inspection over MCP

This isolated [§147C](MASTER_PROMPT.md#147c-tool-gateway-and-mcp) adapter
exposes one [ToolGateway](WORKFLOW_TOOL_GATEWAY.md) READ through a host-owned
pair of binary streams. It has no executable, process launch, CLI command,
HTTP route, startup hook, scheduler, model call or network transport.
The scene skill and all write operations stay outside this session.

## Host contract

Use `factory.backend.services.mcp_stdio.serve_stdio(source, sink, gateway,
grant=grant, verified_client_id=actor, token=token)` only after a trusted
host identifies the local client, authorizes the interaction and associates
the streams with that client. The host supplies three independent inputs.

* The gateway has READ permission and an independently approved episode
  manifest SHA-256 for the account ID and slug.
* A trusted, unexpired `EpisodeGrant` carries the `mcp-client:<id>` actor,
  `permission="READ"`, that same `manifest_sha256`, an aware `expires_at`,
  `pin_sha256=hash_payload(pin)` for the exact saved episode pin, and
  `token_sha256=sha256_hex(token)` from the host's approved token record.
* The host passes the verified identity and the presented 32 random token
  bytes out of band. Never build a grant from the presented token or the
  MCP request. Neither clientInfo nor request metadata authenticates anyone.

Both permissions default to OFF. Missing or inconsistent credentials stop
processing before reading any frame. The adapter checks expiry again after
each blocking read and before writing replies. The host owns issuance,
single-use grant tracking across sessions, revocation, timeouts and closing
the streams. It must close them on any change of authorization. There is no
product token issuer or external client integration in this change.

## Supported exchange

The pinned [MCP 2025-11-25 stdio framing](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
uses UTF-8 JSON-RPC messages, one per line. This implementation accepts
up to 8,192 bytes per line in each direction including the newline. It
closes the session at 32 incoming messages. It handles messages synchronously.

Follow [initialization](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
with `notifications/initialized`. The only negotiated revision is 2025-11-25.
[Request IDs](https://modelcontextprotocol.io/specification/2025-11-25/basic)
must be unique per session. Here they are nonempty strings up to 128
characters or integers in the safe JSON range. `ping` returns an empty result.

[Tool discovery and invocation](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
use `tools/list` and `tools/call`. Discovery returns only
`inspect_studio_episode` with its approved JSON Schema 2020-12 contracts.
Supply the exact `{id, version, sha256}` pin as arguments. A single read
attempt consumes the session allowance even on a pin mismatch. Success
returns the same closed, bounded summary as structured content and JSON
text. A denied read yields a fixed tool error. A malformed request or
unknown tool yields a protocol error. Stream failure, expiry or an
oversized frame terminates the exchange. A true return from the adapter
means clean EOF after initialization. Inspect each reply for the read result.

`tests/test_mcp_stdio.py` exercises the wire format with in-memory streams
and a synthetic migrated Studio database. This covers the session adapter
only. A deployed client, a launched server and production credentials
remain outside this test.
