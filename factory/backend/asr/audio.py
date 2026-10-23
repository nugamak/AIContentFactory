"""The prepared ASR_AUDIO as PCM bytes (DECISIONS S1.2-AUDIO, S1.2c-B-AUDIO). Standard library only.

``s1.prepare`` writes a 16 kHz mono 16-bit PCM WAV whose sample 0 is SOURCE 0. The stage reads it with ``wave``
and checks the header against what prepare recorded; the backend turns the bytes into float32 itself (numpy), so
this module and the stage import no numpy and run in the base CI without the asr extra.

Sample <-> microsecond conversion is exact integer arithmetic (one sample is 62.5 µs): a time maps to the sample
that contains it, a sample to the time its first instant has, rounded down.
"""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

from factory.backend.asr.backend import AudioUnavailable

SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_WIDTH = 2                         # bytes: signed 16-bit little-endian
US_PER_SECOND = 1_000_000


@dataclass(frozen=True)
class PcmAudio:
    data: bytes                          # the WAV's PCM frames, unchanged
    frames: int

    @property
    def duration_us(self) -> int:
        return time_of_sample(self.frames)


def sample_at(time_us: int) -> int:
    """The index of the sample that holds ``time_us`` (floor)."""
    return time_us * SAMPLE_RATE // US_PER_SECOND


def sample_after(time_us: int) -> int:
    """The first sample index at or after ``time_us`` (ceiling): an exclusive end."""
    return -(-time_us * SAMPLE_RATE // US_PER_SECOND)


def time_of_sample(index: int) -> int:
    """The SOURCE time of sample ``index`` in µs (floor)."""
    return index * US_PER_SECOND // SAMPLE_RATE


def read_asr_audio(path: Path, *, expected_frames: int | None) -> PcmAudio:
    """The PCM of a prepared ASR_AUDIO WAV. Raises AudioUnavailable when the file is not exactly 16 kHz mono
    16-bit PCM, holds no audio, is shorter than its header says or differs from the frame count prepare recorded.
    OSError (the file cannot be opened) is left to the caller."""
    try:
        with wave.open(str(path), "rb") as wav:
            layout = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype())
            frames = wav.getnframes()
            if layout != (CHANNELS, SAMPLE_WIDTH, SAMPLE_RATE, "NONE"):
                raise AudioUnavailable(f"ASR_AUDIO is not 16 kHz mono 16-bit PCM ({layout[:3]})")
            if frames <= 0:
                raise AudioUnavailable("ASR_AUDIO holds no audio")
            if expected_frames is not None and frames != expected_frames:
                raise AudioUnavailable(f"ASR_AUDIO has {frames} frames, prepare recorded {expected_frames}")
            data = wav.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise AudioUnavailable(f"ASR_AUDIO is not a readable WAV ({type(exc).__name__})") from None
    if len(data) != frames * SAMPLE_WIDTH * CHANNELS:
        raise AudioUnavailable("ASR_AUDIO is shorter than its header says")
    return PcmAudio(data, frames)
