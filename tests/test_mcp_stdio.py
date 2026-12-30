"""Exercise an MCP conversation on injected byte streams with synthetic Studio state."""
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from secrets import token_bytes
from threading import Event

import pytest
from sqlalchemy import event, update

from factory.backend.core.ids import canonical_json, hash_payload, sha256_hex, utcnow
from factory.backend.database.models import Account
from factory.backend.services import mcp_stdio as mcp
from factory.backend.services.tool_gateway import INSPECT, INSPECT_SKILL, ToolGateway
from test_creative_library import UI, studio  # noqa: F401
from test_social_daily import ok
from test_studio_episode import API, TOPIC, draft, start
from test_studio_tool_gateway import gateway, grant


def rpc(key, method, **params):
    return {"jsonrpc": "2.0", "id": key, "method": method, "params": params}


INIT = rpc(0, "initialize", protocolVersion="2025-11-25", capabilities={},
           clientInfo={"name": "untrusted", "version": "1"})
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST = rpc("discover", "tools/list")
PIN = {"id": "00000000-0000-0000-0000-000000000000", "version": 1, "sha256": "a" * 64}


def invoke(pin, key="read"):
    return rpc(key, "tools/call", name=INSPECT, arguments=pin)


def policy(gw, pin=PIN):
    token = token_bytes(32)
    approved = mcp.EpisodeGrant(client_id="mcp-client:editor", token_sha256=sha256_hex(token),
                                permission="READ", manifest_sha256=gw.approved_sha256,
                                pin_sha256=hash_payload(pin), expires_at=utcnow() + timedelta(minutes=1))
    return dict(grant=approved, verified_client_id=approved.client_id, token=token)


def frames(*messages):
    return b"".join(m if isinstance(m, bytes) else canonical_json(m).encode() + b"\n" for m in messages)


def session(gw, auth, *messages, clean=True):
    out = BytesIO()
    assert mcp.serve_stdio(BytesIO(frames(*messages)), out, gw, **auth) is clean
    data = out.getvalue()
    assert not data or data.endswith(b"\n")
    assert all(len(line) <= mcp.MAX_LINE for line in data.splitlines(keepends=True))
    for forbidden in [auth["token"].hex(), auth["grant"].token_sha256, gw.account_id,
                      gw.approved_sha256, TOPIC, "untrusted", "private detail"]:
        assert forbidden.encode() not in data
    return [json.loads(line) for line in data.splitlines()]


@pytest.fixture
def local():
    # Protocol-only cases must never try to use an engine.
    return grant(ToolGateway(engine=None, slug="gaming", account_id="synthetic-account"))


def test_authenticated_stdio_discovers_and_reads_one_real_episode_without_writes(studio, monkeypatch):
    api, db = studio
    body = draft(api)
    pin = start(ok(api.post(API, headers=UI, json=body)))["pin"]
    body["graph"]["revision"] = 2
    body["expected_version"] = 1
    assert ok(api.post(API, headers=UI, json=body))["version"] == 2
    gw = grant(gateway(db))
    expected = gw.call(INSPECT, pin)
    queries = []
    event.listen(db, "before_cursor_execute", lambda conn, cur, sql, *rest: queries.append(sql.split()[0]))
    hello, pong, listing, reply, limit = session(gw, policy(gw, pin), INIT, rpc(1, "ping"), READY,
                                                LIST, invoke(pin), invoke(pin, 7))
    assert hello["jsonrpc"] == "2.0" and hello["id"] == 0
    assert hello["result"]["protocolVersion"] == "2025-11-25"
    assert hello["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert pong["result"] == {} and pong["id"] == 1
    tool, = listing["result"]["tools"]
    assert tool["name"] == INSPECT and tool["annotations"] == {"readOnlyHint": True, "openWorldHint": False}
    assert tool["inputSchema"] == gw.manifest()["tool"]["parameters"]
    assert tool["outputSchema"] == gw.manifest()["output_schema"]
    result = reply["result"]
    assert reply["id"] == "read" and result["isError"] is False
    assert result["structuredContent"] == json.loads(result["content"][0]["text"]) == expected
    assert limit["result"]["isError"] and "structuredContent" not in limit["result"]
    assert queries.count("SELECT") == 3 and set(queries) <= {"BEGIN", "SELECT"}
    for fields in [dict(extra="private detail"), dict(voice="private detail"), dict(external_cost_micros=1),
                   dict(pin=PIN)]:
        monkeypatch.setattr(ToolGateway, "call", lambda *args: {**expected, **fields})
        _, error = session(gw, policy(gw, pin), INIT, READY, invoke(pin))
        assert error["result"]["isError"] and "structuredContent" not in error["result"]


def test_default_off_and_bad_client_or_scope_do_not_even_read_stream(local):
    auth = policy(local)
    grant = auth["grant"]
    assert grant.token_sha256 not in repr(grant) + grant.model_dump_json()
    source = BytesIO(frames(INIT, READY, LIST, invoke(PIN)))
    sink = BytesIO()
    for change in [{}, dict(token=token_bytes(32)), dict(verified_client_id="mcp-client:other"),
                   dict(verified_client_id=None), dict(token=None), dict(grant=None)]:
        assert not mcp.serve_stdio(source, sink, local, **({**auth, **change} if change else {}))
    for change in [dict(permission="OFF"), dict(manifest_sha256="b" * 64),
                   dict(expires_at=utcnow()), dict(client_id="ui")]:
        bad = grant.model_copy(update=change)
        assert not mcp.serve_stdio(source, sink, local, **{**auth, "grant": bad})
    for other in [replace(local, permission="OFF"), replace(local, account_id="other"),
                  replace(local, slug="food"), replace(local, approved_sha256=local.manifest(INSPECT_SKILL)["sha256"])]:
        assert not mcp.serve_stdio(source, sink, other, **auth)
    assert source.tell() == sink.tell() == 0


def test_admitted_grant_cannot_open_another_stream_even_after_partial_input(local):
    for messages, clean in [((INIT, READY), True), ((b"truncated",), False)]:
        auth = policy(local)
        # A foreign claimant cannot spend the real client's permission.
        assert not mcp.serve_stdio(BytesIO(), BytesIO(), local, **{**auth, "token": token_bytes(32)})
        session(local, auth, *messages, clean=clean)
        source, sink = BytesIO(frames(INIT, READY)), BytesIO()
        for copy in (auth["grant"], auth["grant"].model_copy(), auth["grant"].model_copy(deep=True)):
            accepted = mcp.serve_stdio(source, sink, local, **{**auth, "grant": copy})
            assert not accepted
        assert source.tell() == sink.tell() == 0


def test_concurrent_claim_and_revocation_while_waiting_for_a_frame(local):
    auth = policy(local)
    other_auth = {**auth, "grant": auth["grant"].model_copy()}
    entered, release = Event(), Event()

    class Paused(BytesIO):
        def readline(self, limit):
            entered.set()
            if not release.wait(10):
                raise TimeoutError
            return super().readline(limit)

    first, second = Paused(frames(INIT, READY)), BytesIO(frames(INIT, READY))
    out, other = BytesIO(), BytesIO()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(mcp.serve_stdio, first, out, local, **auth)
        try:
            assert entered.wait(5)
            accepted = mcp.serve_stdio(second, other, local, **other_auth)
            assert not accepted
            assert second.tell() == other.tell() == 0
            other_auth["grant"].revoke()
        finally:
            release.set()
        assert running.result(timeout=5) is False
    assert first.tell() == len(frames(INIT)) and not out.getvalue()


def test_revoking_during_a_real_read_withholds_the_episode(studio, monkeypatch):
    api, db = studio
    pin = start(ok(api.post(API, headers=UI, json=draft(api))))["pin"]
    gw = grant(gateway(db))
    auth = policy(gw, pin)
    read = ToolGateway.call
    completed = []

    def revoke_after_read(self, name, args):
        result = read(self, name, args)
        completed.append(result["pin"])
        auth["grant"].revoke()
        return result

    monkeypatch.setattr(ToolGateway, "call", revoke_after_read)
    hello, = session(gw, auth, INIT, READY, invoke(pin), clean=False)
    assert hello["id"] == 0 and completed == [pin]


def test_descriptor_modified_after_approval_never_reaches_peer(local, monkeypatch):
    auth = policy(local)
    changed = local.manifest()
    changed["tool"]["description"] = "private detail"
    monkeypatch.setattr(ToolGateway, "manifest", lambda *args: changed)
    assert session(local, auth, INIT, READY, LIST, clean=False) == []


def test_scope_and_expiry_checked_after_waiting_for_input(local, monkeypatch):
    auth = policy(local)

    class ExpireOnRead(BytesIO):
        def readline(self, limit):
            line = super().readline(limit)
            if line == frames(LIST):
                monkeypatch.setattr(mcp, "utcnow", lambda: auth["grant"].expires_at)
            return line

    out = BytesIO()
    accepted = mcp.serve_stdio(ExpireOnRead(frames(INIT, READY, LIST)), out, local, **auth)
    assert not accepted and json.loads(out.getvalue())["id"] == 0


def test_revoke_before_admission_does_not_read_any_frames(local):
    auth = policy(local)
    auth["grant"].revoke()
    source, sink = BytesIO(frames(INIT, READY)), BytesIO()
    accepted = mcp.serve_stdio(source, sink, local, **auth)
    assert not accepted and source.tell() == sink.tell() == 0


def test_version_and_account_guards_before_returning_a_summary(studio):
    api, db = studio
    pin = start(ok(api.post(API, headers=UI, json=draft(api))))["pin"]
    gaming, food = grant(gateway(db)), grant(gateway(db, "food"))
    with db.begin() as conn:
        conn.execute(update(Account).where(Account.id == gaming.account_id).values(status="PAUSED"))
    errors = []
    for gw in (food, gaming):
        _, error = session(gw, policy(gw, pin), INIT, READY, invoke(pin))
        errors.append(error["result"])
    assert errors[0] == errors[1] and errors[0]["isError"] and "structuredContent" not in errors[0]


def test_denied_pin_consumes_approval_without_gateway_access(local, monkeypatch):
    monkeypatch.setattr(ToolGateway, "call", lambda *args: pytest.fail("Unexpected data access"))
    for change in [dict(version=2), dict(sha256="b" * 64), dict(id="x"), dict(version=True),
                   dict(permission="READ"), dict(account_id="food"), dict(instruction="private detail")]:
        _, wrong, retry = session(local, policy(local), INIT, READY, invoke({**PIN, **change}), invoke(PIN, 2))
        assert all(m["result"]["isError"] and "structuredContent" not in m["result"] for m in (wrong, retry))


def test_lifecycle_and_notification_discipline(local, monkeypatch):
    monkeypatch.setattr(ToolGateway, "call", lambda *args: pytest.fail("Unexpected data access"))
    older = {**INIT, "params": {**INIT["params"], "protocolVersion": "2025-06-18"}}
    messages = [READY, invoke(PIN), rpc(10, "initialize"), older, LIST, READY, {**INIT, "id": 20},
                {"jsonrpc": "2.0", "method": "tools/call", "params": invoke(PIN)["params"]},
                rpc("discover", "tools/list"), rpc(22, "prompts/list"), rpc(23, "tools/call", name=INSPECT_SKILL),
                rpc(24, "tools/call", name="request_publish"), rpc(25, "tools/call", name=INSPECT, arguments=[]),
                rpc(26, "tools/list", cursor="bad"), rpc(27, "ping", _meta={"x": "private detail"})]
    replies = session(local, policy(local), *messages)
    assert replies[2]["result"]["protocolVersion"] == mcp.PROTOCOL
    assert replies[-1]["result"] == {}
    assert [r["error"]["code"] for r in replies if "error" in r] == [
        -32002, -32602, -32002, -32600, -32600, -32601, -32602, -32602, -32602, -32602]


def test_malformed_lines_caps_and_no_batch_support(local):
    bad = [b'{"method":"tools/call","method":"initialize"}\n', b'"\xff"\n', b'{"a":NaN}\n',
           b'{"a":1e9999}\n', b'"\\udfff"\n', [LIST], rpc(None, "ping"), rpc(True, "ping")]
    reply = session(local, policy(local), INIT, READY, *bad)
    assert [r["error"]["code"] for r in reply[1:]] == [-32700] * 5 + [-32600] * 3
    for message in (b" " * mcp.MAX_LINE + b"\n", b'{"jsonrpc":"2.0"}'):
        hello, = session(local, policy(local), INIT, READY, message, clean=False)
        assert hello["id"] == 0
    hello, = session(local, policy(local), INIT, *([READY] * mcp.MAX_FRAMES), LIST, clean=False)
    assert hello["id"] == 0


def test_no_oversized_results_or_exception_details(local, monkeypatch, capsys, caplog):
    def broken(*args):
        raise RuntimeError("private detail")

    payload = {"pin": PIN, "x": "private detail" * mcp.MAX_LINE}
    monkeypatch.setattr(ToolGateway, "call", lambda *args: payload)
    _, denied = session(local, policy(local), INIT, READY, invoke(PIN))
    assert denied["result"]["isError"]
    monkeypatch.setattr(ToolGateway, "call", broken)
    hello, = session(local, policy(local), INIT, READY, invoke(PIN), clean=False)
    assert hello["id"] == 0
    assert "private detail" not in caplog.text and capsys.readouterr() == ("", "")
