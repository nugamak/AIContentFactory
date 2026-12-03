"""Bounded PCM validation shared by the API and the local execution process."""
import io
import wave

MAX_WAV_BYTES = 4 * 1024 * 1024


def pcm(data: bytes, seconds: int) -> tuple[bytes, int, int]:
    if len(data) > MAX_WAV_BYTES:
        raise ValueError("WAV exceeds the upload limit")
    try:
        with wave.open(io.BytesIO(data), "rb") as track:
            rate, channels, count = track.getframerate(), track.getnchannels(), track.getnframes()
            if (not 8000 <= rate <= 48000 or channels not in (1, 2)
                    or track.getsampwidth() != 2 or not rate // 2 <= count <= seconds * rate):
                raise ValueError("Use 16-bit PCM WAV, mono or stereo, within the selected duration")
            samples = track.readframes(count)
    except (wave.Error, EOFError) as exc:
        raise ValueError("The WAV header or payload is invalid") from exc
    if len(samples) != count * channels * 2:
        raise ValueError("The WAV is truncated")
    return samples, rate, channels
