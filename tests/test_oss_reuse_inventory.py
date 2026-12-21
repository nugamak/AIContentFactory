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
    assert len(view["requested"]) == 38
    assert all(r["status"] in {"CHECK_SCOPE", "NEEDS_VERIFY"} for r in view["requested"])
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
