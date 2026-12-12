"""Rebind the moved trial's verified media to the native editor OTIO export."""

import argparse
import json
from pathlib import Path

import opentimelineio as otio

from prepare_otio_audio_trial import digest, materialize


def repack(root):
    source = root / "reopened" / "project"
    expected = json.loads((source / "editor.json").read_bytes())["edited"]
    hashes = {row["file"]: row["sha256"] for row in expected}
    timeline = otio.adapters.read_from_file(str(source / "editor-roundtrip.otio"))
    stale = set()
    seen = set()
    for clip in timeline.find_clips():
        reference = clip.media_reference
        prior = Path(reference.target_url)
        actual = source / "media" / prior.name
        assert digest(actual) == hashes[prior.name]
        if not prior.is_file():
            stale.add(prior.name)
        seen.add(prior.name)
        reference.target_url = actual.as_uri()
    assert seen == hashes.keys()

    departure = root / "editor-departure"
    arrival = root / "editor-arrival"
    assert not arrival.exists()
    departure.mkdir()
    otio.adapters.write_to_file(timeline, str(departure / "edited.otioz"))
    departure.rename(arrival)
    assert not departure.exists()
    reopened = materialize(arrival / "edited.otioz", arrival / "project", hashes)
    for track in reopened.audio_tracks():
        clip = track[-1]
        expected = {"narration": (0, 3), "dialogue-02": (6, 8)}[clip.name]
        value = track.range_of_child(clip)
        assert (value.start_time.to_seconds(), value.end_time_exclusive().to_seconds()) == expected
    (arrival / "repacked.json").write_text(json.dumps({
        "unresolved_before_rebind": sorted(stale), "otioz_sha256": digest(arrival / "edited.otioz"),
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=lambda p: Path(p).resolve(strict=True))
    repack(parser.parse_args().run_directory)
