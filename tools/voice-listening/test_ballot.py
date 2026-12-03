"""Run with python -m unittest discover -s tools/voice-listening."""
import copy
import unittest

from ballot import packet_id, score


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
