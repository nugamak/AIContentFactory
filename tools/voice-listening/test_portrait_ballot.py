import hashlib
import json

import pytest

from portrait_ballot import CRITERIA, build, score


def test_motion_sheet_masks_methods_and_enforces_identical_speech(tmp_path):
    takes = []
    for language in ("ru", "en"):
        versions = []
        for mode in ("held", "blend"):
            directory = tmp_path / (language + mode)
            render, daily = directory/"render", directory/"daily"
            render.mkdir(parents=True)
            daily.mkdir()
            raw = (language+mode).encode()
            (daily/"daily.mp4").write_bytes(raw)
            (daily/"receipt.json").write_text(json.dumps({"sha256": hashlib.sha256(raw).hexdigest(),
                "frames": [{"sha256": "source"}], "narration": {"sha256": language},
                "dimensions": [480, 854], "fps": 24, "duration_s": 15, "reference_video_crf": 18}))
            receipt = {"voice": language+"_test", "wav_sha256": language, "mp4_sha256": "source",
                       "alignment_sha256": "clock", "shapes": "X"*360, "frames": 360, "fps": 24,
                       "mouth_assets": ["teeth_base", "tongue01"]}
            if mode == "blend":
                receipt["articulation"] = mode
            (render/"receipt.json").write_text(json.dumps(receipt))
            versions.append((render, daily))
        takes.append((language, *versions))

    packet = build(takes, tmp_path/"review", "held")
    key = json.loads((tmp_path/"review/operator/scoring-key.json").read_bytes())
    sheet = (tmp_path/"review/review.html").read_text(encoding="utf-8")
    assert "data:video/mp4;base64," in sheet and '"engines"' not in sheet
    assert [row["engines"]["A"] for row in key["pairs"]] == ["held", "blended"]
    ballot = {"packet": packet, "answers": {lang: {"naturalness": "A", "lip_sync": "tie"} for lang in ("ru", "en")}}
    scores = score(key, ballot, criteria=CRITERIA)
    assert scores["en"]["naturalness"]["blended"] == 1 and scores["ru"]["lip_sync"]["tie"] == 1
    daily_path = takes[1][2][1]/"receipt.json"
    original = daily_path.read_bytes()
    daily_path.write_text(json.dumps({**json.loads(original), "reference_video_crf": 23}))
    with pytest.raises(ValueError, match="master settings"):
        build(takes, tmp_path/"mismatched-quality", "blended")
    daily_path.write_bytes(original)
    source = takes[1][2][0]/"receipt.json"
    receipt = json.loads(source.read_bytes())
    receipt["alignment_sha256"] = "changed"
    source.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="same speech"):
        build(takes, tmp_path/"bad", "blended")
    assert not (tmp_path/"bad").exists()
