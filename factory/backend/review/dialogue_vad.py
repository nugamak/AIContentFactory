"""Freeze channel-level speech for an opt-in dialogue edit using the local CPU Silero model."""

from __future__ import annotations

import json
import os
import sys
import wave
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from factory.backend.asr.audio import SAMPLE_RATE, time_of_sample
from factory.backend.core import ffmpeg as ff
from factory.backend.core.atomic import sha256_file
from factory.backend.review import editdoc, pause_cuts

MODEL_SHA256 = "4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2"
CONTEXT_US = 2_000_000
# Silero's time windows contain 512 samples. Align bounded seeks to its source-clock grid.
VAD_WINDOW_US = 32_000
TIMEOUT_S = 45
MAX_ANALYSIS_US = editdoc.MAX_US + 2 * CONTEXT_US + VAD_WINDOW_US


class AnalysisUnavailable(Exception):
    """Source-channel evidence could not be collected within the local edit request."""


def has_stereo_audio(info: dict) -> bool:
    return any(s.get("index") == info.get("audio_stream_index") and s.get("channels") == 2
               for s in info.get("streams") or () if isinstance(s, dict))


def analyze_stereo(tools: ff.FFmpegTools, source: Path, info: dict, start_us: int,
                   end_us: int) -> pause_cuts.DialogueProtection:
    """Use the master seek clock and S1's aligned resampler, preserving the original stereo channels."""
    from factory.backend.pipeline.prepare import ASR_ALIGN_FILTER
    from factory.backend.review.master import seconds

    if info["duration_us"] <= MAX_ANALYSIS_US:
        analysis_start, analysis_end = 0, info["duration_us"]
    else:
        analysis_start = max(0, start_us - CONTEXT_US) // VAD_WINDOW_US * VAD_WINDOW_US
        analysis_end = min(info["duration_us"], end_us + CONTEXT_US)
    with TemporaryDirectory(prefix="factory-dialogue-") as directory:
        wav = Path(directory) / "stereo.wav"
        decoded = ff.run(tools.ffmpeg, ["-hide_banner", "-nostdin", "-loglevel", "error",
                                       "-ss", seconds(analysis_start), "-t", seconds(analysis_end - analysis_start),
                                       "-i", str(source), "-map", f"0:{info['audio_stream_index']}",
                                       "-vn", "-sn", "-dn", "-af", ASR_ALIGN_FILTER,
                                       "-c:a", "pcm_s16le", str(wav)], timeout=TIMEOUT_S)
        if decoded.returncode == ff.TIMEOUT_RC:
            raise AnalysisUnavailable("Stereo audio extraction timed out.")
        if not decoded.ok or not wav.is_file():
            raise AnalysisUnavailable("The stereo audio could not be decoded.")
        analyzed = ff.run(Path(sys.executable),
                          ["-m", "factory.backend.review.dialogue_vad", str(wav)],
                          cwd=Path(__file__).resolve().parents[3],
                          timeout=TIMEOUT_S, env={**os.environ, "HF_HUB_OFFLINE": "1"})
    if analyzed.returncode == ff.TIMEOUT_RC:
        raise AnalysisUnavailable("Local stereo speech analysis timed out.")
    if not analyzed.ok:
        raise AnalysisUnavailable("Stereo speech analysis requires the local ASR runtime.")
    try:
        evidence = pause_cuts.DialogueProtection.from_payload(
            json.loads(analyzed.stdout), analysis_end - analysis_start + time_of_sample(1) + 1)
        if evidence.model_sha256 != MODEL_SHA256:
            raise ValueError("Unexpected stereo model provenance")
    except ValueError as exc:
        raise AnalysisUnavailable("Stereo speech analysis returned unusable timings.") from exc
    offset = start_us - analysis_start
    duration = end_us - start_us
    channels = tuple(tuple(pause_cuts.merge_spans(
        (max(0, begin - offset), min(duration, end - offset)) for begin, end in side))
        for side in evidence.channel_speech_us)
    return pause_cuts.DialogueProtection(channels, evidence.model_sha256)


def _analyze_wave(wav: Path) -> pause_cuts.DialogueProtection:
    """Run only the existing Faster Whisper Silero adapter in a disposable process."""
    from factory.backend.asr.faster_whisper_backend import FASTER_WHISPER_VERSION

    if version("faster-whisper") != FASTER_WHISPER_VERSION:
        raise AnalysisUnavailable("The pinned ASR runtime is required.")
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps, get_assets_path

    model_sha = sha256_file(Path(get_assets_path()) / "silero_vad_v6.onnx")
    if model_sha != MODEL_SHA256:
        raise AnalysisUnavailable("The bundled Silero model differs from its pinned revision.")
    with wave.open(str(wav), "rb") as stream:
        frames = stream.getnframes()
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getcomptype()) != (
                2, 2, SAMPLE_RATE, "NONE") or not 0 < time_of_sample(frames) <= MAX_ANALYSIS_US + time_of_sample(1) + 1:
            raise AnalysisUnavailable("The stereo analysis input has an invalid format or duration.")
        stereo = np.frombuffer(stream.readframes(frames), dtype="<i2").reshape(-1, 2)
    # These are the qualified v1 options. The worker replays the frozen intervals, independent of live ASR settings.
    options = VadOptions(threshold=0.5, neg_threshold=None, min_speech_duration_ms=0,
                         min_silence_duration_ms=500, max_speech_duration_s=15, speech_pad_ms=400)
    channels = []
    for channel in stereo.T:
        speech = get_speech_timestamps(channel.astype(np.float32) / 32768.0, options, sampling_rate=SAMPLE_RATE)
        channels.append(tuple(pause_cuts.merge_spans(
            (time_of_sample(int(span["start"])), time_of_sample(int(span["end"]))) for span in speech)))
    return pause_cuts.DialogueProtection(tuple(channels), model_sha)


if __name__ == "__main__":
    print(json.dumps(_analyze_wave(Path(sys.argv[1])).payload()))
