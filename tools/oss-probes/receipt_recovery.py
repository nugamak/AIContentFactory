"""Windows-only offline MCP comparison. No application server or real projects."""
import asyncio
from contextlib import asynccontextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx2
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from mcp.shared.exceptions import MCPError
from mcp_types import REQUEST_TIMEOUT
import uvicorn

SDK = version("mcp")
JOB = "0123456789ABCDEFGHJKMNPQRS"
DATA = b"synthetic receipt only"
EXPECTED = {"sha256": sha256(DATA).hexdigest(), "size_bytes": len(DATA)}
LOOP = "127.0.0.1"
MODERN = "2026-07-28"


def child_server():
    """Only invoked by the harness. The sentinel exits on its own even if the SDK leaks it."""
    # A direct invocation must never write probe markers into a checkout.
    if not (Path.cwd() / "fixture-created").is_file() or Path.cwd().parent.parent != Path(tempfile.gettempdir()).resolve():
        raise RuntimeError("Run the harness without arguments")
    server = MCPServer("cancel-fixture", log_level="ERROR")

    @server.tool()
    async def hold() -> str:
        Path("started").touch(exist_ok=False)
        try:
            await asyncio.sleep(15)
            Path("expired").touch()
            return "timed out"
        finally:
            Path("finished").touch()

    @server.tool()
    async def health() -> str:
        return "ok"

    sentinel = subprocess.Popen([sys.executable, "-I", "-B", "-c", "import time; time.sleep(45)"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Path("pids").write_text(f"{os.getpid()} {sentinel.pid}")
    server.run(transport="stdio")


class ProcessHandles:
    """Hold the exact process objects, even if Windows reuses a PID."""
    def __init__(self):
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.open = api.OpenProcess
        self.open.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.open.restype = wintypes.HANDLE
        self.wait = api.WaitForSingleObject
        self.wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.wait.restype = wintypes.DWORD
        self.close = api.CloseHandle
        self.close.argtypes = [wintypes.HANDLE]
        self.handles = []

    def watch(self, pid):
        handle = self.open(0x00100000, False, pid)  # SYNCHRONIZE only
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.handles.append(handle)
        assert self.wait(handle, 0) == 258  # WAIT_TIMEOUT: alive

    def exits(self):
        result = [self.wait(h, 3000) for h in self.handles]
        assert all(r in (0, 258) for r in result)
        return [r == 0 for r in result]

    def release(self):
        for handle in self.handles:
            self.close(handle)


async def file_seen(f, limit=3):
    async with asyncio.timeout(limit):
        while not f.exists():
            await asyncio.sleep(.02)


async def cancel(cwd, by_timeout):
    target = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(Path(__file__).resolve()),
                                                                  "--fixture"], cwd=str(cwd))
    (cwd / "fixture-created").touch(exist_ok=False)
    handles = ProcessHandles()
    start_session = time.monotonic()
    try:
        async with Client(target, mode="legacy", read_timeout_seconds=20) as client:
            handshake = round(1000 * (time.monotonic() - start_session))
            assert {t.name for t in (await client.list_tools()).tools} == {"health", "hold"}
            for pid in (cwd / "pids").read_text().split():
                handles.watch(int(pid))
            assert len(handles.handles) == 2
            call = asyncio.create_task(client.call_tool("hold", {}, read_timeout_seconds=1 if by_timeout else 6))
            await file_seen(cwd / "started")
            start = time.monotonic()
            if not by_timeout:
                call.cancel()
            try:
                await call
            except (asyncio.CancelledError, MCPError) as ex:
                error = type(ex).__name__
                if by_timeout:
                    assert isinstance(ex, MCPError) and ex.code == REQUEST_TIMEOUT
                else:
                    assert isinstance(ex, asyncio.CancelledError)
            else:
                raise AssertionError("Unexpected successful held call")
            try:
                await file_seen(cwd / "finished")
            except TimeoutError:
                pass
            acknowledged = (cwd / "finished").exists() and not (cwd / "expired").exists()
            elapsed = round(1000 * (time.monotonic() - start))
            ok = await client.call_tool("health", {})
            assert not ok.is_error and ok.content[0].text == "ok"
        parent, child = handles.exits()
        assert acknowledged and parent and child
        return dict(case="timeout" if by_timeout else "cancel", client=error, handler_exited=acknowledged,
                    initialize_ms=handshake, observation_ms=elapsed, same_client_usable=True, parent_exited=parent, sentinel_exited=child)
    finally:
        handles.release()


@asynccontextmanager
async def serve(api):
    """Fixed loopback app behind a disposable, loopback-only TCP link."""
    connections = set()
    with socket.socket() as sock:
        sock.bind((LOOP, 0))
        port = sock.getsockname()[1]
        host = uvicorn.Server(uvicorn.Config(api, access_log=False, log_level="error", ws="none",
                                             proxy_headers=False, timeout_graceful_shutdown=2))
        task = asyncio.create_task(host.serve(sockets=[sock]))

        async def copy(reader, writer):
            try:
                while data := await reader.read(16384):
                    writer.write(data)
                    await writer.drain()
            except ConnectionError:
                pass
            finally:
                writer.close()

        async def relay(reader, writer):
            upstream, back = await asyncio.open_connection(LOOP, port)
            connections.update([writer, back])
            try:
                await asyncio.gather(copy(reader, back), copy(upstream, writer))
            finally:
                connections.difference_update([writer, back])

        def disconnect():
            assert connections
            for w in tuple(connections):
                w.transport.abort()

        try:
            async with asyncio.timeout(7):
                while not host.started:
                    if task.done():
                        raise RuntimeError("fixture failed to start")
                    await asyncio.sleep(.02)
            async with await asyncio.start_server(relay, LOOP, 0) as proxy:
                yield f"http://{LOOP}:{proxy.sockets[0].getsockname()[1]}/mcp", disconnect
        finally:
            host.should_exit = True
            await asyncio.wait_for(task, timeout=5)


@asynccontextmanager
async def session(url, mode, keep=False):
    async def local(request):
        if str(request.url) != url or request.method != "POST":
            raise RuntimeError("unexpected outbound request")

    async with httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=5,
                                  event_hooks={"request": [local]}) as http:
        kw = {"keep_open_on_network_error": True} if keep else {}
        transport = streamable_http_client(url, http_client=http, max_sse_event_size=8192, **kw)
        async with Client(transport, mode=mode, read_timeout_seconds=6) as client:
            yield client


def errors(e):
    if isinstance(e, BaseExceptionGroup):
        return [v for inner in e.exceptions for v in errors(inner)]
    return [type(e).__name__]


async def loss(folder, mode, when, *, opt_cancel=False, keep=False):
    """The *fixture* has a durable operation key. Never send the effect again on loss."""
    server = MCPServer("receipt-fixture", log_level="ERROR")
    receipt = folder / "result.json"
    events = []
    done = asyncio.Event()
    calls = 0

    @server.tool()
    async def apply_once(operation: str) -> str:
        nonlocal calls
        assert operation == JOB
        calls += 1
        assert calls == 1
        events.append("started")
        try:
            if when == "before":
                disconnect()
                events.append("wire_closed")
                await asyncio.sleep(.45)
            # Write an inert test marker only, never a production job.
            stage = folder / "result.tmp"
            stage.write_text(json.dumps(EXPECTED))
            stage.replace(receipt)
            events.append("committed")
            if when == "after":
                disconnect()
                events.append("wire_closed")
                await asyncio.sleep(.15)
            return "finished"
        except asyncio.CancelledError:
            events.append("handler_cancelled")
            raise
        finally:
            done.set()

    @server.tool()
    async def status(operation: str) -> str:
        if operation != JOB or not receipt.exists():
            return "UNKNOWN"
        return receipt.read_text()

    opts = {"json_cancel_on_disconnect": True} if opt_cancel else {}
    api = server.streamable_http_app(json_response=True, stateless_http=True, max_request_body_size=8192, **opts)
    caught = []
    returned = False
    same = False
    async with serve(api) as (url, disconnect):
        try:
            async with session(url, mode, keep) as client:
                assert {x.name for x in (await client.list_tools()).tools} == {"apply_once", "status"}
                try:
                    reply = await client.call_tool("apply_once", {"operation": JOB})
                    returned = not reply.is_error
                except Exception as exc:
                    caught.extend(errors(exc))
                if keep:
                    await asyncio.wait_for(done.wait(), 4)
                    check = await client.call_tool("status", {"operation": JOB})
                    same = not check.is_error and check.content[0].text == receipt.read_text()
        except Exception as exc:
            caught.extend(errors(exc))
        assert not returned and calls == 1 and "wire_closed" in events
        assert ("ConnectionClosedError" if keep else "RemoteProtocolError") in caught, caught
        assert not keep or same
        await asyncio.wait_for(done.wait(), 4)
        async with session(url, mode) as fresh:
            other = await fresh.call_tool("status", {"operation": "0"*26})
            assert not other.is_error and other.content[0].text == "UNKNOWN"
            state = await fresh.call_tool("status", {"operation": JOB})
            assert not state.is_error
            data = state.content[0].text
            if receipt.exists():
                assert json.loads(data) == EXPECTED
            else:
                assert data == "UNKNOWN" and "handler_cancelled" in events
        assert calls == 1 and (when != "after" or receipt.exists())
        if mode == MODERN and opt_cancel:
            assert "handler_cancelled" in events and receipt.exists() == (when == "after")
        else:
            assert receipt.exists()
        return dict(case=when, mode=mode, opt_cancel=opt_cancel, keep=keep, events=events, errors=caught,
                    recovered="VERIFIED" if receipt.exists() else "UNKNOWN", same_client_verified=same if keep else None,
                    wrong_id="UNKNOWN", effects=int(receipt.exists()), calls=calls)


async def main():
    if not __debug__ or sys.platform != "win32" or SDK not in ("2.3.0", "2.4.0") or version("mcp-types") != SDK:
        raise RuntimeError("Requires Windows, matching SDK and mcp-types, assertions enabled")
    cases = []
    with tempfile.TemporaryDirectory(prefix="MCP тест ") as tmp:
        def directory():
            path = Path(tmp) / str(len(cases))
            path.mkdir()
            return path

        for timeout in (False, True):
            cases.append(await asyncio.wait_for(cancel(directory(), timeout), 50))
        for mode in ("legacy", MODERN):
            for point in ("before", "after"):
                cases.append(await asyncio.wait_for(loss(directory(), mode, point), 25))
        if SDK == "2.4.0":
            for mode in ("legacy", MODERN):
                for point in ("before", "after"):
                    cases.append(await asyncio.wait_for(loss(directory(), mode, point, opt_cancel=True), 25))
            cases.append(await asyncio.wait_for(loss(directory(), MODERN, "after", keep=True), 25))
    print(json.dumps({"sdk": SDK, "python": sys.version.split()[0], "cases": cases}, indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        child_server()
    elif not sys.argv[1:]:
        asyncio.run(main())
    else:
        raise SystemExit("No parameters expected")
