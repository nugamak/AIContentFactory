import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from audit_context import git, public_map, stage_files


class AuditContextTest(unittest.TestCase):
    def test_only_approved_text_from_the_pinned_tree_reaches_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkout, dest = root / "repo", root / "stage"
            checkout.mkdir()
            dest.mkdir()
            git(checkout, "init", "-q")
            for name in (
                "src/main.py", "src/filtered.py", "tests/test_main.py", ".env",
                "configs/production.json", "data/studio.db", "logs/trace.log",
                "assets/clip.mp4", "weights/test.gguf", "node_modules/sample/index.js",
                "src/contains_key.py", "src/cover.mp4", "src/large.py",
            ):
                file = checkout / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"print('pinned')\n")
            (checkout / "src/contains_key.py").write_text(
                f"api_key = '{'a' * 24}'\n", encoding="utf-8"
            )
            (checkout / "src/large.py").write_bytes(b"a" * 160)
            git(checkout, "-c", "core.autocrlf=false", "add", "--force", ".")
            blob = git(checkout, "hash-object", "src/main.py").decode().strip()
            git(checkout, "update-index", "--add", "--cacheinfo", f"120000,{blob},src/symlink.py")
            git(checkout, "-c", "user.name=Audit Test", "-c", "user.email=audit@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "Pin snapshot")
            sha = git(checkout, "rev-parse", "HEAD").decode().strip()
            (checkout / "src/main.py").write_bytes(b"print('dirty')\n")
            (checkout / "src/untracked.py").write_bytes(b"print('untracked')\n")

            included, excluded, outside = stage_files(checkout, sha, dest, ["*"], ["src/filtered.py"], 128)

            self.assertEqual(outside, 0)
            self.assertEqual([x["path"] for x in included], ["src/main.py", "tests/test_main.py"])
            self.assertIn(b"pinned", (dest / "src/main.py").read_bytes())
            rejects = {entry["path"]: entry["reason"] for entry in excluded}
            self.assertEqual(rejects["src/symlink.py"], "symlink or submodule")
            self.assertEqual(rejects["src/contains_key.py"], "credential-like content")
            self.assertEqual(rejects["src/cover.mp4"], "outside text source and build manifest allowlist")
            self.assertEqual(rejects["src/large.py"], "above file size limit")
            self.assertEqual(rejects["src/filtered.py"], "operator exclusion")
            self.assertEqual(len(rejects), 12)

    def test_public_map_never_queries_factory(self):
        with patch("audit_context.urlopen") as request:
            with self.assertRaisesRegex(ValueError, "outside Factory"):
                public_map(Namespace(repository="nuGamak/AIContentFactory"))
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
