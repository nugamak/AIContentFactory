import io
import json
from argparse import Namespace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from factory import x_pilot_cli as cli
from factory import x_operator
from factory.backend.services import x_wire
from factory.cli import build_parser


@pytest.mark.parametrize(("state", "inflight", "expected"), [
    ("COMPLETED", None, {"phase": "POST_CONFIRMED", "post_id": "1900000000000000543"}),
    ("PUBLISH_STATUS_UNKNOWN", "POST", {"inflight": "POST"}),
    ("PUBLISH_STATUS_UNKNOWN", "APPEND", {"inflight": "APPEND"}),
    ("FAILED", "unexpected", {}),
])
def test_queue_presents_only_matching_public_receipt(state, inflight, expected):
    from factory.backend.api.routes.queue import job_view

    now = datetime.now(timezone.utc)
    row = dict.fromkeys(("priority", "attempts", "max_attempts", "pipeline_id", "account_id", "lease_owner",
                         "error_class", "started_at", "finished_at", "heartbeat_at"))
    row.update(stage="s3.x.publish", id="fixture-job", resource_class="PUB", state=state,
               result={"phase": "POST_CONFIRMED", "post_id": "1900000000000000543", "inflight": inflight,
                       "claim": "private-claim", "media_id": "private-media"},
               last_error="private-error", created_at=now, updated_at=now, next_attempt_at=now)
    view = job_view(row)
    assert view["pipeline_step"] == "publish" and view["result"] == expected
    assert "private-" not in json.dumps(view)


@pytest.fixture
def quote(tmp_path):
    path = tmp_path / "rates.json"
    path.write_text(json.dumps(dict.fromkeys(cli.MAX_CALLS, "0.00")), encoding="utf-8")
    return path


def test_bounded_whole_attempt_quote(quote):
    prices = dict.fromkeys(cli.MAX_CALLS, "0.00")
    prices.update(oauth="0.04", append="0.01", status="0.005")
    quote.write_text(json.dumps(prices), encoding="utf-8")
    assert str(cli.quote_total(quote, "0.42")) == "0.420"
    with pytest.raises(ValueError):
        cli.quote_total(quote, "0.419")


@pytest.mark.parametrize("data", [
    {}, {"me": "0.01"}, dict.fromkeys(cli.MAX_CALLS, "NaN"), dict.fromkeys(cli.MAX_CALLS, "-1"),
    dict.fromkeys(cli.MAX_CALLS, 0), {**dict.fromkeys(cli.MAX_CALLS, "0"), "unexpected": "0"},
])
def test_unknown_or_incomplete_prices_block_consent(quote, data):
    quote.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        cli.quote_total(quote, "1")


def test_registers_local_status_without_oauth_args():
    args = build_parser().parse_args(["x-pilot", "status", "--account", "gaming", "--job-id", "job"])
    assert args.func is cli.run and args.x_action == "status"


class Console(io.StringIO):
    def isatty(self):
        return True


def test_window_launch_uses_one_fixed_command_and_the_same_database(monkeypatch, tmp_path):
    starts = []
    def popen(argv, **options):
        starts.append((argv, options))
        return SimpleNamespace(poll=lambda:None)
    monkeypatch.setattr(x_operator, "available", lambda:True)
    monkeypatch.setattr(x_operator, "_window", None)
    monkeypatch.setattr(x_operator.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    monkeypatch.setattr(x_operator.subprocess, "Popen", popen)
    settings = SimpleNamespace(data_dir=tmp_path, configs_dir=tmp_path/"configs")
    receipt = {"state":"QUEUED", "phase":"PREPARED", "job_id":"job", "manifest_sha256":"a"*64, "user_id":"123"}
    for field, value in [("state","PUBLISH_STATUS_UNKNOWN"),("phase","UPLOADING")]:
        with pytest.raises(x_operator.ReviewError, match="Check the existing attempt"):
            x_operator.launch(settings,"gaming",{**receipt,field:value})
    assert not starts
    x_operator.launch(settings, "gaming", receipt)
    with pytest.raises(x_operator.ReviewError, match="already open"):
        x_operator.launch(settings, "gaming", receipt)
    assert len(starts) == 1
    argv, options = starts[0]
    assert argv == [cli.sys.executable,"-m","factory.cli","x-pilot","operator-window","--account","gaming",
                    "--job-id","job","--manifest-sha256","a"*64,"--user-id","123"]
    assert options["creationflags"] == 16 and options["env"]["FACTORY_DATA_DIR"] == str(tmp_path.resolve())


def test_dismissed_desktop_window_never_enters_publish(monkeypatch):
    monkeypatch.setattr(cli, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(cli.sys,"stdin",Console())
    monkeypatch.setattr(cli.sys,"stdout",Console())
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr(cli, "_publish", lambda *_: pytest.fail("No publication consent"))
    service = SimpleNamespace(preflight=lambda *args,**kw: {"user_id":"42", "state":"QUEUED",
                              "phase":"PREPARED","text":"Example","sha256":"0"*64})
    args = Namespace(account="gaming",user_id="42",job_id="job",manifest_sha256="a"*64)
    with pytest.raises(cli.OperatorError, match="without authorizing"):
        cli._operator_window(args,None,None,"account",service)


@pytest.mark.parametrize("scenario", ["wrong_user", "wrong_confirmation", "low_cap", "noninteractive", "no_claim", "run"])
def test_consent_after_exact_confirmation_and_engine_claim(monkeypatch, quote, scenario):
    events = []
    manifest = "a" * 64
    args = Namespace(job_id="job-id", manifest_sha256=manifest, user_id="42", max_cost_usd="1",
                     console_rates=quote, client_id="public-client", redirect_uri="http://127.0.0.1:8765/callback")
    if scenario == "low_cap":
        args.max_cost_usd = "0.01"

    def preflight(engine, paths, **bound):
        assert bound == dict(account="account-id", job_id="job-id", manifest_sha256=manifest)
        return {**bound, "user_id": "17" if scenario == "wrong_user" else "42", "text": "fixture"}

    def execute(engine, paths, *, client, **bound):
        events.append("claim")
        if scenario != "no_claim":
            client.authorize()
            assert client.me() == "42"
        return {"state": "COMPLETED"}

    class Client:
        def __init__(self, token):
            assert token == "fixture"
        def __enter__(self):
            return self
        def __exit__(self, *args):
            events.append("close")
        def me(self):
            events.append("identity")
            return "42"

    def consent(client_id, redirect_uri):
        events.append("consent")
        assert (client_id, redirect_uri) == (args.client_id, args.redirect_uri)
        return "fixture"

    monkeypatch.setattr(x_wire, "obtain_token", consent)
    monkeypatch.setattr(x_wire, "XClient", Client)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO() if scenario == "noninteractive" else Console())
    monkeypatch.setattr(cli.sys, "stdout", Console())
    monkeypatch.setattr("builtins.input", lambda _: "no" if scenario == "wrong_confirmation"
                        else f"PUBLISH job-id {manifest} TO 42")
    service = SimpleNamespace(preflight=preflight, execute=execute)
    if scenario in ("no_claim", "run"):
        cli._publish(args, None, None, "account-id", service)
        assert events == (["claim"] if scenario == "no_claim" else ["claim", "consent", "identity", "close"])
    else:
        with pytest.raises(ValueError):
            cli._publish(args, None, None, "account-id", service)
        assert events == []
