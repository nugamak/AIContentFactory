"""Bounded PCM validation shared by the API and the local execution process."""
import io
import wave

MAX_WAV_BYTES = 4 * 1024 * 1024


class AudioTooLong(ValueError):
    """The complete PCM payload is valid but exceeds its allotted time."""


def pcm(data: bytes, seconds: int) -> tuple[bytes, int, int]:
    if len(data) > MAX_WAV_BYTES:
        raise ValueError("WAV exceeds the upload limit")
    try:
        with wave.open(io.BytesIO(data), "rb") as track:
            rate, channels, count = track.getframerate(), track.getnchannels(), track.getnframes()
            if (not 8000 <= rate <= 48000 or channels not in (1, 2)
                    or track.getsampwidth() != 2 or count < rate // 2):
                raise ValueError("Use 16-bit PCM WAV, mono or stereo, within the selected duration")
            if count * channels * 2 > MAX_WAV_BYTES:
                raise ValueError("The WAV declares too much audio")
            samples = track.readframes(count)
    except (wave.Error, EOFError) as exc:
        raise ValueError("The WAV header or payload is invalid") from exc
    if len(samples) != count * channels * 2:
        raise ValueError("The WAV is truncated")
    if count > seconds * rate:
        raise AudioTooLong("Use 16-bit PCM WAV, mono or stereo, within the selected duration")
    return samples, rate, channels
