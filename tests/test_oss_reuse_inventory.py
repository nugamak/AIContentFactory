"""Contract of the evidence projection, independent of branch history or network access."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "oss-probes"


@pytest.fixture
def inventory(monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    spec = importlib.util.spec_from_file_location("reuse_inventory", TOOLS / "reuse_inventory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reuse_view_preserves_evidence_and_does_not_promote_pending_sources(inventory):
    view = inventory.build()
    rows = {r["key"]: r for r in view["candidates"]}
    assert len(rows) == view["counts"]["indexed"]
    assert view["counts"]["normalized_records"] >= 450
    assert {r["action"] for r in rows.values()} == inventory.ACTIONS
    assert rows["gh:sirlifehacker/open-story"]["github_id"] != rows["gh:openstory-so/openstory"]["github_id"]
    assert rows["gh:langchain-ai/langgraph"]["action"] == "SKIP"
    assert "RUNTIME_VERIFIED" in rows["gh:langchain-ai/langgraph"]["current_method"]
    assert rows["gh:tengbot/aiads-skills"]["action"] == "SKIP"
    assert rows["gh:genmoai/mochi"]["current_method"] == "DOCS_ONLY"
    assert rows["gh:phantom-video/omniinsert"]["current_method"] == "DOCS_ONLY"
    assert rows["service:skillers"]["action"] == "REFERENCE"
    assert "RUNTIME" not in rows["gh:ahmedkhaleel2004/gitdiagram"]["current_method"]
    assert view["counts"]["original_requested"] == 38
    assert len(view["requested"]) == 78
    assert all(r["status"] in {"CHECK_SCOPE", "NEEDS_VERIFY", "RELATED_PAGE", "ADDED"} for r in view["requested"])
    assert view["open_pr"]["316"][2] is True  # at snapshot only
    assert all(len(value[0]) == 40 for value in view["open_pr"].values())


@pytest.mark.parametrize("error", ["repeat", "override", "decision"])
def test_inventory_refuses_shadow_records(inventory, monkeypatch, tmp_path, error):
    snapshot = json.loads(inventory.SNAPSHOT.read_text("utf8"))
    row = snapshot["supplement"]["gh:tengbot/aiads-skills"]
    if error == "repeat":
        row["github_id"] = snapshot["supplement"]["gh:tryvinci/vinci"]["github_id"]
    elif error == "override":
        snapshot["supplement"]["gh:ffmpeg/ffmpeg"] = row
    else:
        row["decision"] = "DEPLOY"
    path = tmp_path / "test.json"
    path.write_text(json.dumps(snapshot), "utf8")
    monkeypatch.setattr(inventory, "SNAPSHOT", path)
    with pytest.raises(ValueError):
        inventory.build()


def test_new_scope_qualifications_leave_old_evidence_intact(inventory):
    view = inventory.build()
    scope = {s["url"]: s["qualification"] for s in view["requested"]}
    assert len(scope) == len(view["requested"]) == 78
    assert scope["https://neirochat.io/blog/prompts/prompty-dlya-video"]["evidence"] == "UNKNOWN"
    rss = scope["https://github.com/ZiChuanLan/freebie-radar"]
    assert rss["github_id"] == 1455066549 and "normalize.ts only" in rss["limitation"]
    old = next(r for r in view["candidates"] if r["key"] == "gh:librosa/librosa")
    new = scope["https://github.com/librosa/librosa"]
    assert old["revision"] != new["revision"] and new["evidence"] == "SOURCE_REVIEWED"
    assert all(len(s["revision"]) == 40 for s in scope.values() if "github_id" in s and s["evidence"] != "METADATA")


def test_new_media_scope_links_history_by_identity(inventory):
    view = inventory.build()
    records = {row["key"]: row for row in view["candidates"]}
    assert len(records) == view["counts"]["indexed"] == 485
    assert view["counts"]["media_urls"] == 40
    media = view["requested"][38:]
    assert sum(r["status"] == "CHECK_SCOPE" for r in media) == 16
    assert sum(r["status"] == "ADDED" for r in media) == 23
    assert len({r["inventory_key"] for r in media}) == 39
    for row in media:
        q = row["qualification"]
        item = records[row["inventory_key"]]
        assert int(item["github_id"]) == q["github_id"]
        if row["status"] != "RELATED_PAGE":
            assert q["paths"] and q["code"] and q["assets"] and q["dependencies"]
    ace = next(r for r in media if r["url"].endswith("/ACE-Step/ACE-Step"))
    assert records[ace["inventory_key"]]["canonical_url"] == "https://github.com/ACE-Music/ACE-Step"
    assert records["hf:bytedance/latentsync"]["revision"] != records["gh:bytedance/latentsync"]["revision"]
    om = records["gh:openmontageinc/openmontage"]
    assert om["revision"].startswith("816c0f8a") and "RUNTIME_VERIFIED" in om["current_method"]
    assert next(r["qualification"] for r in media if r["inventory_key"] == om["key"])["evidence"] == "SOURCE_REVIEWED"
    assert records["gh:hkchengrex/mmaudio"]["action"] == "SKIP"
    cards = [c for r in media for c in r["qualification"].get("cards", [])]
    assert len({c["url"] for c in cards}) == len(cards) == 14
    rvc = next(r["qualification"] for r in media if r["url"].endswith("Voice-Conversion-WebUI"))
    assert rvc["cards"][0]["license_tag"] == "mit" and "research use only" in rvc["weights"]


@pytest.mark.parametrize("error", ["repeat", "swap", "alias", "unpin", "orphan", "wrong_repository", "weight_pin"])
def test_media_scope_rejects_bad_links(inventory, monkeypatch, tmp_path, error):
    snapshot = json.loads(inventory.ADDENDUM.read_text("utf8"))
    rows = snapshot["repositories"]
    if error == "repeat":
        rows.append(rows[0])
    elif error == "swap":
        rows[0]["github_id"] = 1
    elif error == "alias":
        rows[-1]["alias"] = "OpenMontageInc/OpenMontage"
    elif error == "unpin":
        rows[1]["revision"] = "latest"
    elif error == "weight_pin":
        rows[-1]["cards"][0]["revision"] = "main"
    elif error == "wrong_repository":
        snapshot["viewer"]["github_id"] = rows[0]["github_id"]
    else:
        snapshot["viewer"]["github_id"] = 1
    path = tmp_path / "edited.json"
    path.write_text(json.dumps(snapshot), "utf8")
    monkeypatch.setattr(inventory, "ADDENDUM", path)
    with pytest.raises(ValueError):
        inventory.build()
