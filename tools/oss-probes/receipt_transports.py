"""Read a synthetic completed receipt through two local MCP transports. No production endpoint."""
import asyncio
from hashlib import sha256
from importlib.metadata import version
import json
import re
from pathlib import Path
import socket
import sys
import tempfile
from typing import Annotated

import httpx2
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
import uvicorn

# The approved fixture is already account-scoped. No tool parameter can select a path or an account.
JOB = "0123456789ABCDEFGHJKMNPQRS"
SOURCE = sha256(b"synthetic authorized source").hexdigest()
RESULT = b"synthetic receipt only"
SHA = r"^[0-9a-f]{64}$"
ULID = r"^[0-9A-HJKMNP-TV-Z]{26}$"
PROBE = "read_fixture_receipt"
server = MCPServer("oss-offline", log_level="ERROR")


@server.tool()
def read_fixture_receipt(source_job_id: Annotated[str, Field(pattern=ULID)],
                         source_sha256: Annotated[str, Field(pattern=SHA)]) -> str:
    """Get two fields of a synthetic completed receipt. No job creation."""
    if (source_job_id, source_sha256) != (JOB, SOURCE):
        raise ToolError("RECEIPT_UNAVAILABLE")
    return json.dumps({"sha256": sha256(RESULT).hexdigest(), "size_bytes": len(RESULT)})


def require_schema(names):
    if len(names) != 1 or names[0].name != PROBE:
        raise ValueError("Unexpected tool list")
    schema = names[0].input_schema
    props = schema["properties"]
    expected = {"source_job_id": ULID, "source_sha256": SHA}
    if (schema.get("type") != "object" or set(props) != set(expected)
            or set(schema["required"]) != set(expected) or len(schema["required"]) != len(expected)):
        raise ValueError("Unexpected port")
    if any(props[k]["type"] != "string" or props[k]["pattern"] != pat for k, pat in expected.items()):
        raise ValueError("Unexpected field")


def checked(tool, arguments):
    if (tool != PROBE or type(arguments) is not dict or set(arguments) != {"source_job_id", "source_sha256"}
            or any(type(v) is not str for v in arguments.values())
            or not re.fullmatch(ULID, arguments["source_job_id"])
            or not re.fullmatch(SHA, arguments["source_sha256"])):
        raise ValueError("Invalid fixture request")
    return dict(arguments)


async def exercise(target, transport):
    async with Client(target, mode="legacy", raise_exceptions=False, read_timeout_seconds=6) as client:
        tools = (await client.list_tools()).tools
        require_schema(tools)
        for changed in ([], tools + tools):
            try:
                require_schema(changed)
            except ValueError:
                continue
            raise AssertionError("Unexpected catalog accepted")
        args = {"source_job_id": JOB, "source_sha256": SOURCE}
        # Only the constant name and explicitly projected fields can cross the boundary.
        for change in ({"source_job_id": "0"*26}, {"source_sha256": "0"*64},
                       {"source_job_id": "invalid"}, {"source_sha256": "not a digest"}):
            rejected = await client.call_tool(PROBE, {**args, **change})
            assert rejected.is_error and sha256(RESULT).hexdigest() not in str(rejected.content)
        # Characterize SDK behaviour on an inert unknown argument in our fixture only.
        extra = await client.call_tool(PROBE, {**args, "unexpected": "inert"})
        invalid = [(PROBE, {**args, "unexpected": "inert"}), ("unlisted", args),
                   (PROBE, {**args, "source_sha256": SOURCE + "\n"}),
                   (PROBE, {**args, "source_job_id": 1}), (PROBE, {})]
        for name, data in invalid:
            try:
                checked(name, data)
            except ValueError:
                continue
            raise AssertionError("Invalid request passed the local guard")
        valid = await client.call_tool(PROBE, checked(PROBE, args))
        assert not valid.is_error and len(valid.content) == 1
        row = json.loads(valid.content[0].text)
        assert row == {"sha256": sha256(RESULT).hexdigest(), "size_bytes": len(RESULT)}
        assert type(row["size_bytes"]) is int
        return {"transport": transport, "tool": PROBE, "mode": "legacy", "remote_refusals": 4,
                "catalog_refusals": 2, "sdk_extra_field_rejected": bool(extra.is_error),
                "local_request_refusals": len(invalid), "output": row, "narrow_schema": tools[0].input_schema}


async def local_http():
    # A private temporary loopback listener for this fixture only. No desktop API or live credentials.
    api = server.streamable_http_app(json_response=True, stateless_http=True, max_request_body_size=8192)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
        host = uvicorn.Server(uvicorn.Config(api, access_log=False, log_level="error", ws="none",
                                             proxy_headers=False, timeout_graceful_shutdown=2))
        task = asyncio.create_task(host.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(6):
                while not host.started:
                    if task.done():
                        raise RuntimeError("local fixture failed to bind")
                    await asyncio.sleep(.02)

            async def local_only(request):
                if str(request.url) != url or request.method != "POST":
                    raise RuntimeError("unexpected outbound request")

            async with httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=5,
                                          event_hooks={"request": [local_only]}) as http:
                transport = streamable_http_client(url, http_client=http, max_sse_event_size=8192)
                return await exercise(transport, "streamable-http-loopback")
        finally:
            host.should_exit = True
            await asyncio.wait_for(task, timeout=5)


async def main():
    if not __debug__ or version("mcp") not in {"2.3.0", "2.4.0"} or version("mcp-types") != version("mcp"):
        raise RuntimeError("Use matching MCP and mcp-types 2.3.0 or 2.4.0 without -O")
    with tempfile.TemporaryDirectory() as work:
        target = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(Path(__file__).resolve()), "--fixture"],
                                       cwd=work)
        a = await asyncio.wait_for(exercise(target, "stdio"), timeout=25)
        b = await asyncio.wait_for(local_http(), timeout=25)
        assert a["output"] == b["output"] and a["narrow_schema"] == b["narrow_schema"]
        print(json.dumps({"sdk": version("mcp"), "python": sys.version.split()[0], "cases": [a, b],
                          "live_account": False, "actual_media": False, "external_cost_usd": 0}, indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        server.run(transport="stdio")
    elif not sys.argv[1:]:
        asyncio.run(main())
    else:
        raise SystemExit("No parameters expected")
