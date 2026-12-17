from __future__ import annotations

import pytest
from tests.loopback_client import TestClient
from pydantic import ValidationError

from factory.backend.api.app import create_app
from factory.backend.core.ids import new_ulid
from factory.backend.core.logging import REDACTED, redact_secrets
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.services.config_service import seed_from_files
from factory.backend.settings import Settings
from factory.cli import build_parser


def test_ulids_are_unique_sortable_and_26_chars():
    ids = [new_ulid() for _ in range(2000)]
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids)
    assert all(len(i) == 26 for i in ids)


def test_secrets_are_redacted_in_logs():
    event = {
        "event": "calling provider with Bearer abcdef1234567890 and key sk-ant-abcdefghijklmnopqrstu",
        "api_key": "AIzaSyA-very-secret-google-key-1234567890",
        "nested": {"refresh_token": "1//abc", "count": 3},
    }
    out = redact_secrets(None, "info", event)
    assert "abcdef1234567890" not in out["event"]
    assert "sk-ant-" not in out["event"]
    assert out["api_key"] == REDACTED
    assert out["nested"]["refresh_token"] == REDACTED
    assert out["nested"]["count"] == 3


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com"])
def test_non_loopback_host_is_refused(host):
    with pytest.raises(ValidationError, match="loopback"):
        Settings(host=host)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_loopback_hosts_are_allowed(host):
    assert Settings(host=host).host == host


def test_api_health_and_accounts(migrated):
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    engine.dispose()

    with TestClient(create_app(migrated)) as client:
        assert client.get("/api/health").json()["database"] is True
        slugs = {a["slug"] for a in client.get("/api/accounts").json()}
        assert slugs == {"food", "gaming"}
        preview = client.get("/api/accounts/gaming/effective-config").json()
        assert preview["config"]["discovery"]["mode"] == "AUTO_DISCOVERY"
        assert client.get("/api/accounts/nope/effective-config").status_code == 404


def test_cli_parses_all_commands():
    parser = build_parser()
    for argv in (["doctor", "--quick"], ["init", "--ffmpeg-from", "C:\\x"], ["db", "upgrade"], ["db", "status"],
                 ["db", "seed"], ["config", "show", "gaming", "--freeze"], ["serve"], ["test"]):
        assert parser.parse_args(argv).func is not None
