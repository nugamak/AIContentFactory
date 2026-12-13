"""Build the separate-picture OTIO variant for the three-cut synthetic Kdenlive fixture."""

import argparse
from pathlib import Path

import opentimelineio as otio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    project = parser.parse_args().project.resolve()
    target = project / "segments-control.otio"
    if target.exists():
        parser.error(f"{target.name} already exists")

    timeline = otio.adapters.read_from_file(str(project / "edit.otio"))
    segment_files = sorted((project / "segments").glob("shot-*.mp4"))
    for clip, source in zip(timeline.video_tracks()[0], segment_files, strict=True):
        duration = clip.source_range.duration
        local_range = otio.opentime.TimeRange(otio.opentime.RationalTime(0, duration.rate), duration)
        clip.media_reference = otio.schema.ExternalReference(target_url=str(source), available_range=local_range)
        clip.source_range = local_range
    otio.adapters.write_to_file(timeline, str(target))


if __name__ == "__main__":
    main()
