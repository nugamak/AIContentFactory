"""Loopback HTTP boundary and sanitized diagnostics. All requests stay in the ASGI transport."""
import json
import subprocess
import sys

import pytest

from factory.backend.api.app import create_app
from factory.backend.settings import Settings
from factory.backend.services.logs_service import recent_logs
from tests.loopback_client import TestClient

UI = {"X-Factory-Request": "1"}
PROBE = "ONLY_AN_INERT_TEST_VALUE"


@pytest.fixture
def local(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, port=4771, ui_dev_port=0)
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.mark.parametrize("route", ["/api/openapi.json", "/api/access-demo/status", "/index.html", "/api/docs"])
def test_authority_checked_before_dispatch(local, route):
    assert local.get(route, headers={"Host": "outside.invalid:4771", "X-Forwarded-Host": "localhost:4771"}).status_code == 400
    assert local.get(route, headers={"Host": "localhost:4772"}).status_code == 400
    assert local.get(route, headers=[("Host", "localhost:4771"), ("Host", "127.0.0.1:4771")]).status_code == 400


@pytest.mark.parametrize("origin", ["null", "", "http://127.0.0.1:5173", "http://localhost:4771/",
                                    "http://user@localhost:4771", "http://[::1", "http://localhost:bad"])
def test_noncanonical_origin_is_rejected_without_exception(local, origin):
    assert local.post("/api/access-demo/status", headers={**UI, "Origin": origin}).status_code == 403


def test_desktop_loopback_allows_no_csrf_shortcuts(local):
    path = "/api/access-demo/status"
    for host in ("127.0.0.1:4771", "LOCALHOST:4771", "[::1]:4771"):
        res = local.post(path, headers={**UI, "Host": host, "Origin": "http://" + host})
        assert res.status_code == 200 and res.json()["sandbox"] is True
    assert local.post(path).status_code == 403
    assert local.post(path, headers={**UI, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert local.post(path, headers=list(UI.items()) * 2).status_code == 403
    assert local.post(path, headers=[*UI.items(), ("Origin", "http://localhost:4771"), ("Origin", "null")]).status_code == 403


def test_invalid_access_data_not_echoed(local):
    res = local.post("/api/access-demo/exchange", headers=UI, json={"code": PROBE, "verifier": PROBE, PROBE: "x"})
    assert res.status_code == 422 and PROBE not in res.text
    assert res.headers["cache-control"] == "no-store"
    assert all("input" not in err and "ctx" not in err for err in res.json()["detail"])


def test_diagnostics_scrub_query_credentials_and_formatted_exceptions(tmp_path):
    # Use a subprocess so process-wide logging changes never leak to other tests.
    source = """
from pathlib import Path
import sys
from factory.backend.core.logging import configure_logging, get_logger
configure_logging(Path(sys.argv[1]))
try:
    raise ValueError("https://example.invalid/path?code=" + sys.argv[2] + "&section=public")
except ValueError:
    get_logger("acceptance").exception("invalid response", nested={"access_token": sys.argv[2]})
"""
    run = subprocess.run([sys.executable, "-B", "-c", source, str(tmp_path), PROBE], check=True,
                         capture_output=True, timeout=40)
    assert PROBE.encode() not in run.stderr + run.stdout
    raw = (tmp_path / "factory.jsonl").read_text(encoding="utf-8")
    assert PROBE not in raw and "REDACTED" in raw
    old = {"event": "refresh_token=" + PROBE, "nested": [{"key": "x", "detail": "api_key: " + PROBE}]}
    (tmp_path / "older.jsonl").write_text(json.dumps(old) + "\n", encoding="utf-8")
    assert PROBE not in json.dumps(recent_logs(tmp_path))
