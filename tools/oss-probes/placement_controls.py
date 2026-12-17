"""Run with the same optional analysis environment as placement_check.py."""
import unittest
import numpy as np

from placement_trial import splice
from placement_check import issues, similarity


def good_row():
    return dict(max_frame_mae=0.1, max_caption_band_mae=0.2, true_peak=-2, lufs=-16,
                seam_step_dbfs=[-70], lines=[dict(lag_samples=0, snr_db=32)])


class PlacementTest(unittest.TestCase):
    def test_exact_half_open_boundaries(self):
        graph = splice(5, True)
        for token in ("end_frame=150", "start_frame=150", "end_sample=240000", "start_sample=240000",
                      "ss=95040:ns=960", "end_sample=96000"):
            self.assertIn(token, graph)
        self.assertIn("anullsrc", splice(5, False))
        self.assertNotIn("start_frame=150", splice(15, False))
        with self.assertRaises(ValueError):
            splice(4, True)

    def test_audio_controls(self):
        rng = np.random.default_rng(42)
        voice = rng.normal(0, .05, (48000, 2))
        self.assertEqual(similarity(voice, voice)["lag_samples"], 0)
        self.assertEqual(similarity(voice, np.roll(voice, 1600, axis=0))["lag_samples"], -1600)
        dropped = voice.copy()
        dropped[-4800:] = 0
        self.assertLess(similarity(voice, dropped)["snr_db"], 20)
        with self.assertRaises(ValueError):
            similarity(voice*0, voice*0)

    def test_diagnostics(self):
        rows = {name: good_row() for name in ("master", "silent", "stereo", "end")}
        self.assertFalse(list(issues(rows)))
        rows["silent"]["max_caption_band_mae"] = 4
        rows["end"]["lines"][0]["lag_samples"] = 1600
        rows["stereo"]["seam_step_dbfs"] = [-10]
        rows["stereo"]["lufs"] = -8
        self.assertEqual(len(list(issues(rows))), 4)


if __name__ == "__main__":
    unittest.main()
