# MCP receipt recovery on Windows

2026-12-22 · [Measurements](MCP_RECOVERY.json) · [Existing ports](DAILY_TOOL_PORTS.md) · [Local dispatcher](../WORKFLOW_CONTRACT.md#k-dispatch-one-local-finalizer)

**ADAPT the probe. Do not enable a production MCP connection.** Base `a3af12f72975ffe178beae164c7b99e3da747567`. The runtime in this path still uses the trusted local FFmpeg finalizer. No product dependency or permission changes.

## Reproduction and limits

Use Windows and two independent Python 3.11.14 virtual environments. Pin mcp and mcp-types together at 2.3.0 in one and 2.4.0 in the other. The 27 other package versions are identical and listed in the JSON. In each environment run from the project root without optimization:

```text
python -I -B tools/oss-probes/receipt_transports.py
python -I -B tools/oss-probes/receipt_recovery.py
```

Record stdout separately per version. The first script checks the earlier legacy fixture on stdio and Streamable HTTP. Run the second in both orders, 2.3 then 2.4, then 2.4 then 2.3. The JSON contains both observations of each stdio timing and the outcome shared by each pair of runs. A 6 s stdio initialization timed out on 2.3 during development before the held call. The final paired runs allow 20 s for initialization, keeping the tool timeout at one second in both. The observation includes polling for handler exit. Do not benchmark speed from these few runs.

The original probe code starts ephemeral loopback listeners and a bounded child in a fresh directory. The HTTP probe cuts a real local TCP connection during a synthetic handler. The only effect is recording the fixed receipt inside a temporary directory. The known ID, lookup function and persistence are supplied by the fixture. The fresh client does not resubmit the operation. This verifies recovery after connection loss only. No desktop API, real remote service, executable supplied by a workflow, new account, OAuth, Skills, model, media transfer, production queue or power-loss recovery. External cost USD 0.

## Results

* Both legacy transports returned the same expected 22-byte fixture receipt. Both SDKs accepted a spare argument on the raw test server. Keep the explicit argument whitelist. 2.4 omitted the root and two property titles in discovery. The sorted JSON hashes differ. Validate the entire approved schema and version the trusted projection independently. Never promote changed discovery by silently ignoring arbitrary fields.
* Explicit stdio call cancellation reached the handler, which exited before its internal deadline. A subsequent health call still worked. Timeout on 2.3 raised MCPError and on 2.4 RequestTimeoutError, both with REQUEST_TIMEOUT. Catch the shared base and check the code. Closing each client context ended the server and its sleeping descendant, verified with process handles. This does not mean cancelling one tool terminates all its descendants.
* For **each** paired run, every dropped HTTP response produced one handler entry. A fresh client read only status. A wrong ID remained UNKNOWN. Every saved marker was found with the expected digest and size.

| JSON transport and option | Drop before marker | Drop after marker |
|---|---|---|
| Both SDKs, legacy or 2026-07-28, defaults | Handler finished, marker verified | Marker verified |
| 2.4 legacy, json_cancel_on_disconnect | Handler still finished, marker verified | Marker verified |
| 2.4 protocol 2026-07-28, json_cancel_on_disconnect | Handler cancelled, no marker, client status UNKNOWN | Handler cancelled after commit, marker verified |
| 2.4 protocol 2026-07-28, keep_open_on_network_error | Not tested | ConnectionClosedError, same client read verified status, fresh client agreed |

The modern cancellation behavior is conditional on the server and protocol. A request to stop is not a rollback. A missing marker cannot prove remote cancellation. Keeping the transport open did not resume computation.

## Integration boundary

Persist account, entry, saved version and digest, run and node, authorized tool and schema, source digest, operation key and remote job ID before treating transport recovery as possible. On loss stop automatic side effects. Query authoritative status for that identity. Validate the actual artifact bytes, size and digest under the same account before passing to Review. No match means UNKNOWN, not permission to rerun. Do not make a local stop look like confirmed remote cancellation. The primary team owns any future dispatcher change.

Use of the [2.3 SDK](https://github.com/modelcontextprotocol/python-sdk/tree/2118f14f8a19bc158d8a1cf90af58d85d187f849) and [2.4 SDK](https://github.com/modelcontextprotocol/python-sdk/tree/4e6c17e5f16069c97778cdffe673e6fe2fafcaf7) was isolated. Compare the [MIT license](https://github.com/modelcontextprotocol/python-sdk/blob/4e6c17e5f16069c97778cdffe673e6fe2fafcaf7/LICENSE), [Windows startup](https://github.com/modelcontextprotocol/python-sdk/blob/4e6c17e5f16069c97778cdffe673e6fe2fafcaf7/src/mcp/os/win32/utilities.py#L153-L202), [modern JSON path](https://github.com/modelcontextprotocol/python-sdk/blob/4e6c17e5f16069c97778cdffe673e6fe2fafcaf7/src/mcp/server/_streamable_http_modern.py#L488-L515) and [transport option](https://github.com/modelcontextprotocol/python-sdk/blob/4e6c17e5f16069c97778cdffe673e6fe2fafcaf7/src/mcp/client/streamable_http.py#L838-L870). New probes are original. No SDK or other third-party code bundled.
