"""Run with python -m unittest discover -s tools/voice-listening."""
import copy
import hashlib
import json
import tempfile
import unittest
import wave
from pathlib import Path

from ballot import SLT_JOE, build, packet_id, prompt_rows, score
from compare_slt_joe import normalize_format


class BallotTest(unittest.TestCase):
    def setUp(self):
        pairs = [{"id": f"{lang}-{i}", "engines": {"A": "piper", "B": "espeak"}} for lang in ("ru", "en")
                 for i in range(1, 6)]
        self.key = {"pairs": pairs, "packet": packet_id(pairs)}
        self.ballot = {"packet": self.key["packet"], "answers": {
            pair["id"]: {"naturalness": "B", "intelligibility": "A"} for pair in pairs
        }}

    def test_axes_languages_and_nonpreference(self):
        self.ballot["answers"]["en-1"] = {"naturalness": "tie", "intelligibility": "unsure"}
        result = score(self.key, self.ballot)
        self.assertEqual(result["ru"], {"naturalness": {"espeak": 5}, "intelligibility": {"piper": 5}})
        self.assertEqual(result["en"]["naturalness"], {"espeak": 4, "tie": 1})
        self.assertEqual(result["en"]["intelligibility"], {"piper": 4, "unsure": 1})

    def test_wrong_sheet_and_changed_key(self):
        changed = copy.deepcopy(self.key)
        changed["pairs"][0]["engines"]["A"] = "espeak"
        with self.assertRaises(ValueError):
            score(changed, self.ballot)
        self.ballot["packet"] = "old-sheet"
        with self.assertRaises(ValueError):
            score(self.key, self.ballot)

    def test_missing_extra_or_invalid_answers(self):
        for change in (lambda rows: rows.pop("en-2"), lambda rows: rows.update(other={}),
                       lambda rows: rows["en-3"].pop("naturalness"),
                       lambda rows: rows["en-4"].update(naturalness="")):
            with self.subTest(change=change):
                ballot = copy.deepcopy(self.ballot)
                change(ballot["answers"])
                with self.assertRaises(ValueError):
                    score(self.key, ballot)

    def test_five_english_pairs_and_source_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            english = prompt_rows(("en",))
            (root / "prompts.json").write_text(json.dumps(english), encoding="utf-8")
            for row in english:
                for i, engine in enumerate(SLT_JOE, 1):
                    with wave.open(str(root / f"{row['id']}-{engine}.wav"), "wb") as track:
                        track.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
                        track.writeframes(i.to_bytes(2, "little") * 440)
            dest = root / "packet"
            build(root, dest, 91, engines=SLT_JOE, languages=("en",))
            key = json.loads((dest / "scoring-key.json").read_text(encoding="utf-8"))
            self.assertEqual(len(key["pairs"]), 5)
            self.assertIn(sum(pair["engines"]["A"] == "slt" for pair in key["pairs"]), (2, 3))
            for pair in key["pairs"]:
                self.assertEqual(set(pair["engines"].values()), set(SLT_JOE))
                for side, engine in pair["engines"].items():
                    raw = (root / f"{pair['id']}-{engine}.wav").read_bytes()
                    self.assertEqual(pair["sha256"][side], hashlib.sha256(raw).hexdigest())
            with self.assertRaisesRegex(ValueError, "synthesis receipt"):
                normalize_format("unused", root / "en-1-slt.wav", root / "unused.wav",
                                 {"wav_sha256": "wrong", "sample_rate": 22050}, 22050, 440)
            self.assertFalse((root / "unused.wav").exists())
