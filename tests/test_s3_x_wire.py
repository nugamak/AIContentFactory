"""Exercise the actual X transport independently of a real credential or provider."""

import base64
import hashlib
import http.client
import json
import socket
import threading
from contextlib import closing
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest

from factory.backend.services.x_wire import Processing, XClient, XWireError, obtain_token


MEDIA_ID = "1880028106020515840"
SCOPES = "tweet.read tweet.write users.read media.write"


def test_chunked_video_and_exact_post_over_mock_x():
    chunks = [b"test\x00\xff", b"final chunk"]
    state = {"phase": "identity", "segments": 0}

    def handle(request):
        assert request.url.scheme == "https" and request.url.host == "api.x.com"
        assert request.headers["Authorization"] == "Bearer synthetic-token"
        assert "cookie" not in request.headers
        path, phase = request.url.path, state["phase"]
        if phase == "identity":
            assert (request.method, path) == ("GET", "/2/users/me")
            state["phase"] = "init"
            return httpx.Response(200, json={"data": {"id": "1234"}})
        if phase == "init":
            assert (request.method, path) == ("POST", "/2/media/upload/initialize")
            assert json.loads(request.content) == {
                "total_bytes": sum(map(len, chunks)), "media_type": "video/mp4", "media_category": "tweet_video",
            }
            state["phase"] = "append"
            return httpx.Response(200, json={"data": {"id": MEDIA_ID}})
        if phase == "append":
            assert (request.method, path) == ("POST", f"/2/media/upload/{MEDIA_ID}/append")
            mime = BytesParser(policy=policy.default).parsebytes(
                b"Content-Type: " + request.headers["Content-Type"].encode() + b"\r\n\r\n" + request.content
            )
            parts = {p.get_param("name", header="Content-Disposition"): p for p in mime.iter_parts()}
            index = state["segments"]
            assert parts["segment_index"].get_payload(decode=True) == str(index).encode()
            assert parts["media"].get_payload(decode=True) == chunks[index]
            state["segments"] += 1
            if state["segments"] == len(chunks):
                state["phase"] = "finalize"
            return httpx.Response(200, json={"data": {"expires_at": 123}})
        if phase == "finalize":
            assert (request.method, path, request.content) == ("POST", f"/2/media/upload/{MEDIA_ID}/finalize", b"")
            state["phase"] = "in_progress"
            info = {"state": "pending", "check_after_secs": 3}
        elif phase in ("in_progress", "succeeded"):
            assert (request.method, path) == ("GET", "/2/media/upload")
            assert dict(request.url.params) == {"command": "STATUS", "media_id": MEDIA_ID}
            state["phase"] = "succeeded" if phase == "in_progress" else "post"
            info = {"state": phase}
        else:
            assert phase == "post" and (request.method, path) == ("POST", "/2/tweets")
            assert json.loads(request.content) == {"text": "Тест", "media": {"media_ids": [MEDIA_ID]}}
            state["phase"] = "done"
            return httpx.Response(201, json={"data": {"id": "1982112345678901234"}})
        return httpx.Response(200, json={"data": {"id": MEDIA_ID, "processing_info": info}})

    with XClient("synthetic-token", httpx.MockTransport(handle)) as client:
        assert client.me() == "1234"
        assert client.initialize(sum(map(len, chunks))) == MEDIA_ID
        for idx, chunk in enumerate(chunks):
            client.append(MEDIA_ID, idx, chunk)
        assert client.finalize(MEDIA_ID) == Processing("pending", 3)
        assert client.status(MEDIA_ID) == Processing("in_progress", 1)
        assert client.status(MEDIA_ID) == Processing("succeeded")
        assert client.create_post("Тест", MEDIA_ID) == "1982112345678901234"
    assert state["phase"] == "done"


@pytest.mark.parametrize(("payload", "expected"), [
    ({"id": MEDIA_ID}, "succeeded"),
    ({"id": MEDIA_ID, "processing_info": {"state": "failed"}}, "failed"),
    ({"id": "123", "processing_info": {"state": "succeeded"}}, None),
    ({"id": MEDIA_ID, "processing_info": {"state": "unknown"}}, None),
    ({"id": MEDIA_ID, "processing_info": None}, None),
    ({"id": MEDIA_ID, "processing_info": {"state": "pending", "check_after_secs": True}}, None),
    ({"id": MEDIA_ID, "processing_info": {"state": "succeeded", "error": {"code": 1}}}, None),
])
def test_finalize_requires_consistent_evidence(payload, expected):
    with XClient("test", httpx.MockTransport(lambda _: httpx.Response(200, json={"data": payload}))) as client:
        if expected:
            assert client.finalize(MEDIA_ID).state == expected
        else:
            with pytest.raises(XWireError):
                client.finalize(MEDIA_ID)


def test_status_cannot_infer_success_from_missing_processing_info():
    with XClient("test", httpx.MockTransport(lambda _: httpx.Response(200, json={"data": {"id": MEDIA_ID}}))) as client:
        with pytest.raises(XWireError, match="X_INVALID_PROCESSING"):
            client.status(MEDIA_ID)


@pytest.mark.parametrize("outcome", [
    "lost", "redirect", "429", "bad_id", "200", "large", "invalid_json", "mixed", "duplicate_id",
])
def test_ambiguous_post_does_not_retry_or_echo_private_data(outcome, caplog, capsys):
    caplog.set_level("INFO")
    sent = []
    secret_text = "private operator text"

    def handle(request):
        sent.append(request.url.path)
        if outcome == "lost":
            raise httpx.ReadTimeout(secret_text)
        if outcome == "redirect":
            return httpx.Response(307, headers={"Location": "https://other.invalid/token"})
        if outcome == "429":
            return httpx.Response(429, json={"detail": secret_text}, headers={"retry-after": "0"})
        if outcome == "bad_id":
            return httpx.Response(201, json={"data": {"id": 123}})
        if outcome == "200":
            return httpx.Response(200, json={"data": {"id": "123"}})
        if outcome == "large":
            return httpx.Response(201, content=b"x" * 65537)
        if outcome == "mixed":
            return httpx.Response(201, json={"data": {"id": "123"}, "errors": [{"detail": secret_text}]})
        if outcome == "duplicate_id":
            return httpx.Response(201, content=b'{"data":{"id":"123","id":"456"}}')
        return httpx.Response(201, text=secret_text)

    with XClient("private-token", httpx.MockTransport(handle)) as client, pytest.raises(XWireError) as raised:
        client.create_post(secret_text, MEDIA_ID)
    assert sent == ["/2/tweets"]
    assert secret_text not in str(raised.value) + caplog.text + capsys.readouterr().err


def test_invalid_ids_and_segments_never_leave_the_client():
    def unexpected(_):
        pytest.fail("invalid request reached the wire")

    with XClient("test", httpx.MockTransport(unexpected)) as client:
        for value in ("0001", "１２", "123?test=1", "https://outside.invalid/"):
            with pytest.raises(XWireError, match="X_INVALID_ID"):
                client.finalize(value)
        for index, data in [(-1, b"x"), (10000, b"x"), (True, b"x"), (0, b""), (0, bytes(4194305))]:
            with pytest.raises(XWireError):
                client.append(MEDIA_ID, index, data)


def free_callback():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{listener.getsockname()[1]}/callback"


@pytest.mark.parametrize("mode", ["success", "denied", "duplicate", "wrong_scope", "overbroad"])
def test_native_pkce_loopback_and_token_contract(mode, caplog, capsys):
    caplog.set_level("INFO")
    redirect = free_callback()
    authorization = {}
    threads, statuses, token_calls = [], [], []
    entered_code = "code-used-only-in-mock"

    def browser(url):
        parsed = urlsplit(url)
        assert parsed.scheme == "https" and parsed.netloc == "x.com" and parsed.path == "/i/oauth2/authorize"
        q = parse_qs(parsed.query)
        assert q["scope"] == [SCOPES] and q["redirect_uri"] == [redirect]
        assert q["code_challenge_method"] == ["S256"] and "code_verifier" not in q
        authorization.update(q)

        def callback():
            address = urlsplit(redirect)
            final = {"state": q["state"][0], "code": entered_code}
            if mode == "denied":
                final = {"state": q["state"][0], "error": "access_denied"}
            if mode == "duplicate":
                final["code"] = [entered_code, "another"]
            for params in ({"state": "wrong", "code": "spoof"}, final):
                with closing(http.client.HTTPConnection("127.0.0.1", address.port, timeout=2)) as conn:
                    conn.request("GET", address.path + "?" + urlencode(params, doseq=True))
                    response = conn.getresponse()
                    statuses.append(response.status)
                    assert entered_code.encode() not in response.read()

        thread = threading.Thread(target=callback, daemon=True)
        threads.append(thread)
        thread.start()
        return True

    def exchange(request):
        token_calls.append(request.url.path)
        assert str(request.url) == "https://api.x.com/2/oauth2/token"
        form = parse_qs(request.read().decode())
        verifier = form["code_verifier"][0]
        check = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        assert authorization["code_challenge"] == [check]
        assert form == {"grant_type": ["authorization_code"], "client_id": ["test-client"], "code": [entered_code],
                        "redirect_uri": [redirect], "code_verifier": [verifier]}
        scope = "users.read" if mode == "wrong_scope" else SCOPES
        if mode == "overbroad":
            scope += " offline.access"
        return httpx.Response(200, json={"access_token": "mock-access", "token_type": "bearer", "scope": scope})

    kwargs = dict(opener=browser, timeout=3, transport=httpx.MockTransport(exchange))
    if mode == "success":
        assert obtain_token("test-client", redirect, **kwargs) == "mock-access"
    else:
        with pytest.raises(XWireError, match="X_CONSENT_DENIED|X_SCOPE_MISMATCH"):
            obtain_token("test-client", redirect, **kwargs)
    for thread in threads:
        thread.join(timeout=3)
    assert statuses == [400, 200]
    assert token_calls == ([] if mode in ("denied", "duplicate") else ["/2/oauth2/token"])
    log = caplog.text + capsys.readouterr().err
    assert entered_code not in log and "mock-access" not in log


@pytest.mark.parametrize("redirect", ["https://example.invalid/callback", "http://localhost:9000/callback",
                                     "http://127.0.0.1:8000/cb?next=outside", "http://127.0.0.1:65536/cb"])
def test_rejects_nonregistered_callback_shapes_before_opening_browser(redirect):
    with pytest.raises(XWireError, match="X_INVALID_REDIRECT"):
        obtain_token("public-client", redirect, opener=lambda _: pytest.fail("browser opened"))
