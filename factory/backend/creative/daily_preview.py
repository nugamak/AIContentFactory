"""Local story-timing preview. Only fixed filters and hashed colours reach FFmpeg."""
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload
from factory.backend.jobs.retry import PermanentJobError


class DailyPreviewProvider(Protocol):
    def render(self, settings, brief: dict, cancel) -> bytes: ...


class TimingPreview:
    """Produce a small playable stand-in. The plan's authoring data is never sent to a model."""
    def render(self, settings, brief: dict, cancel) -> bytes:
        tools = ffmpeg.locate(settings.ffmpeg_candidates())
        if not tools or not tools.ffprobe:
            raise PermanentJobError("DAILY_FFMPEG_REQUIRED")
        args = ["-hide_banner", "-nostdin", "-loglevel", "error", "-n"]
        shots = brief["shots"]
        durations = [shot["end_s"] - shot["start_s"] for shot in shots]
        if not durations or any(type(d) is not int or d < 1 for d in durations) or sum(durations) != 15:
            raise PermanentJobError("DAILY_INVALID_TIMING")
        for index, duration in enumerate(durations):
            colour = hash_payload([brief["key"], index])[:6]
            args += ["-f", "lavfi", "-i", f"color=c=0x{colour}:s=180x320:r=24:d={duration}"]
        # A silent audio stream makes the clip usable by normal media players and Ingest.
        args += ["-f", "lavfi", "-i", "anullsrc=sample_rate=48000:channel_layout=mono"]
        concat = "".join(f"[{i}:v]" for i in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0[out]"
        args += ["-filter_complex_threads", "1", "-filter_complex", concat, "-map", "[out]",
                 "-map", f"{len(shots)}:a", "-t", "15", "-c:v", "libx264", "-threads", "1",
                 "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "32k",
                 "-movflags", "+faststart"]
        settings.temp_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="daily-", dir=settings.temp_dir) as work:
            path = Path(work) / "timing.mp4"
            result = ffmpeg.run(tools.ffmpeg, [*args, str(path)], timeout=45, cancel=cancel)
            if not result.ok or not path.exists() or not 0 < path.stat().st_size <= 512 * 1024:
                raise PermanentJobError("DAILY_PREVIEW_RENDER_FAILED")
            probe = ffmpeg.run(tools.ffprobe, ["-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=codec_name,duration", "-of", "csv=p=0", str(path)], timeout=8, cancel=cancel)
            if not probe.ok or probe.stdout.strip() != "h264,15.000000":
                raise PermanentJobError("DAILY_PREVIEW_INVALID_MEDIA")
            return path.read_bytes()
