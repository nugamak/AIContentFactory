"""Exercise one read-only synthetic receipt tool through the official in-memory transport."""
import asyncio
import hashlib
import json

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

server = MCPServer("factory-fixture")
digest = hashlib.sha256(b"synthetic immutable review artifact").hexdigest()
calls = 0


@server.tool()
def review_receipt(version: int, expected_sha: str) -> str:
    global calls
    calls += 1
    if version != 2 or expected_sha != digest:
        raise ToolError("Artifact revision mismatch")
    return json.dumps({"version": version, "sha256": digest, "media": "local fixture"})


async def probe():
    async with Client(server, mode="legacy") as client:
        tools = await client.list_tools()
        assert [tool.name for tool in tools.tools] == ["review_receipt"]
        result = await client.call_tool("review_receipt", {"version": 2, "expected_sha": digest})
        assert json.loads(result.content[0].text)["sha256"] == digest
        stale = await client.call_tool("review_receipt", {"version": 1, "expected_sha": digest})
        assert stale.is_error
        assert "Artifact revision mismatch" in stale.content[0].text
    return {"tool_names": ["review_receipt"], "same_frozen_sha": True, "stale_version_rejected": True,
            "tool_invocations": calls, "transport": "in-memory only"}


print(json.dumps(asyncio.run(probe()), indent=2))
