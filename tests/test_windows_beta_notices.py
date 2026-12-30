"""Check kit inputs without a Windows host, network access or a build."""
import json
from pathlib import Path
import runpy

import pytest


_builder = Path(__file__).resolve().parents[1] / "tools/windows_beta/build.py"
frontend_notices = runpy.run_path(str(_builder))["frontend_notices"]


def test_dist_alone_is_not_a_complete_frontend_for_packaging(tmp_path):
    packages = {
        "": {"dependencies": {"react": "19.3.0"}},
        "node_modules/react": {"version": "19.3.0", "license": "MIT"},
        "node_modules/react-compiler-runtime": {"version": "1.0.0", "license": "MIT"},
        "node_modules/@vendor/graph": {"version": "1.2.3"},
        "node_modules/other-platform": {"version": "1.0.0", "optional": True},
    }
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/index.html").write_text("built", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": packages}), encoding="utf-8")
    with pytest.raises(SystemExit, match="node_modules/react"):
        frontend_notices(tmp_path)

    for name, spec in packages.items():
        if not name or spec.get("optional"):
            continue
        folder = tmp_path / name
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(json.dumps(spec), encoding="utf-8")
    react = tmp_path / "node_modules/react/LICENSE"
    react.write_text("shared notice", encoding="utf-8")
    graph = tmp_path / "node_modules/@vendor/graph/LICENSE.md"
    graph.touch()
    with pytest.raises(SystemExit, match="Missing license for node_modules/@vendor/graph"):
        frontend_notices(tmp_path)

    graph.write_text("graph notice", encoding="utf-8")
    assert dict(frontend_notices(tmp_path)) == {
        react: Path("notices/react/LICENSE"),
        graph: Path("notices/@vendor/graph/LICENSE.md"),
    }
    graph.with_name("package.json").write_text('{"version":"0.0.1"}', encoding="utf-8")
    with pytest.raises(SystemExit, match="mismatched node_modules/@vendor/graph"):
        frontend_notices(tmp_path)
