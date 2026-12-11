"""Compare Factory pause cuts and Silero vetoes on real stereo Russian calls."""

import argparse
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import subprocess
import time
import wave

import numpy as np
import webrtcvad

from ami_overlap import ROOT, US, WINDOW, asr, digest, intersection, union, veto_frames

from factory.backend.asr import transcript
from factory.backend.asr.audio import read_asr_audio
from factory.backend.asr.config import asr_config
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_local_model
from factory.backend.pipeline.prepare import ASR_ALIGN_FILTER
from factory.backend.review import pause_cuts
from factory.backend.review.master import AUDIO_FILTER
from factory.backend.selection.transcript_view import view_of

DATASET = "datahiveai/russian-conversations-sample"
REVISION = "1d22534f5a9ef4a377bc42faeb456d456ce29850"
RECORDINGS = {
    "ru_000002": "89fa89a61b8564b6261498f4c1ee3cf8cc5982f122caa126ca9cae0a2a64415d",
    "ru_000005": "c86ceb01cef6337f2738d45fcca703ddc88c82bceab5be8195d7dbff0cad4a45",
    "ru_000004": "52cd538d26671160492657e54b4cb70dc7f454e15cdd3dd01f679afd7a4b5d21",
}
RATE = 48_000
QUIET_DB = -18
FRAME_US = 20_000
FRAME_SAMPLES = RATE * FRAME_US // US
WINDOW_SAMPLES = RATE * WINDOW // US


def pcm16(samples):
    return np.clip(np.rint(samples), -32768, 32767).astype("<i2")


def gain(samples, db):
    return pcm16(samples.astype(np.float64) * 10 ** (db / 20))


def dbfs(samples):
    rms = math.sqrt(float(np.mean(np.square(samples.astype(np.float64)))))
    return round(20 * math.log10(max(1, rms) / 32768), 2)


def write_wave(path, samples):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((samples.shape[1], 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())


def decode_stereo(ffmpeg, path):
    result = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0",
                             "-t", "240", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"],
                            capture_output=True, check=True, timeout=30)
    return np.frombuffer(result.stdout, dtype="<i2").reshape(-1, 2)


def prepare_asr(ffmpeg, source, output):
    subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", source, "-map", "0:a:0",
                    "-af", ASR_ALIGN_FILTER, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", output],
                   capture_output=True, check=True, timeout=30)


def reference_channel(samples):
    """Derive activity from one original channel with a VAD independent of Silero."""
    peak = float(np.percentile(np.abs(samples.astype(np.float64)), 99.5))
    boost = min(24, max(0, 20 * math.log10((32768 * 10 ** (-12 / 20)) / max(peak, 1))))
    signal = gain(samples, boost).tobytes()
    frame_bytes = FRAME_SAMPLES * 2
    vad = webrtcvad.Vad(2)
    spans = []
    for index, offset in enumerate(range(0, len(signal), frame_bytes)):
        if not vad.is_speech(signal[offset:offset + frame_bytes], RATE):
            continue
        start = index * FRAME_US
        if spans and start - spans[-1][1] <= 100_000:
            spans[-1] = spans[-1][0], start + FRAME_US
        else:
            spans.append((start, start + FRAME_US))
    return [(start, end) for start, end in spans if end - start >= 100_000]


def inside_both(left, right):
    return union((max(a, c), min(b, d)) for a, b in left for c, d in right if a < d and c < b)


def duration(spans):
    return sum(end - start for start, end in spans)


def active_rms(samples, spans):
    selected = np.concatenate([samples[start * RATE // US:end * RATE // US] for start, end in spans])
    return dbfs(selected)


def choose_windows(pcm):
    candidates = []
    controls = []
    for start in range(0, len(pcm) - WINDOW_SAMPLES + 1, WINDOW_SAMPLES):
        samples = pcm[start:start + WINDOW_SAMPLES]
        left, right = (reference_channel(samples[:, channel]) for channel in (0, 1))
        speech = union(left + right)
        if min(duration(left), duration(right)) < 3 * US or duration(speech) < 10 * US:
            continue
        overlap = inside_both(left, right)
        window = (start, samples, (left, right), overlap)
        candidates.append(window)
        if any(next_start - end >= 600_000 for (_, end), (next_start, _) in zip(speech, speech[1:])):
            controls.append(window)
    if len(candidates) < 3 or not controls:
        raise ValueError("Recording does not have two substantial overlap windows and a control")
    control = min(controls, key=lambda window: (duration(window[3]), window[0]))
    ranked = sorted(candidates, key=lambda window: (-duration(window[3]), window[0]))
    high = [window for window in ranked if window[0] != control[0]][:2]
    if duration(high[-1][3]) < US // 2:
        raise ValueError("Recording has insufficient overlap")
    return [("overlap", *window) for window in high] + [("control", *control)]


def score(timeline, references, overlap, quiet):
    cuts = [(start * US // pause_cuts.FPS, end * US // pause_cuts.FPS) for start, end in timeline.cuts]

    def removed(spans):
        return sum(intersection(a, b, start, end) for a, b in cuts for start, end in spans)

    return {"cuts_frames": timeline.cuts, "cuts": len(cuts), "removed_us": WINDOW - timeline.relative_us(WINDOW),
            "reference_speech_removed_us": removed(union(references[0] + references[1])),
            "reference_overlap_removed_us": removed(overlap),
            "quiet_side_speech_removed_us": removed(references[quiet]),
            "quiet_side_solitary_speech_removed_us": removed(references[quiet]) - removed(overlap),
            "cuts_touching_ge_100ms_quiet_side": sum(
                sum(intersection(a, b, start, end) for start, end in references[quiet]) >= 100_000
                for a, b in cuts)}


def render_stereo(ffmpeg, source, output, timeline):
    graph = timeline.audio_graph(0, AUDIO_FILTER)
    subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", source, "-filter_complex", graph,
                    "-map", "[a]", "-c:a", "pcm_s16le", output], capture_output=True, check=True, timeout=30)
    with wave.open(str(output), "rb") as rendered:
        expected = WINDOW_SAMPLES - sum(b - a for a, b in timeline.cuts) * RATE // pause_cuts.FPS
        assert (rendered.getnchannels(), rendered.getframerate(), rendered.getnframes()) == (2, RATE, expected)


def evaluate(ffmpeg, output, engine, config, options, samples, reference, overlap, quiet):
    now = time.perf_counter()
    source = output / "source.wav"
    write_wave(source, samples)
    mono = output / "asr.wav"
    prepare_asr(ffmpeg, source, mono)
    doc = asr(engine, config, options, mono, language="ru")
    transcript_sha = hashlib.sha256(transcript.dumps(doc)).hexdigest()
    view = view_of(doc, transcript_sha256=transcript_sha)
    mono_elapsed = round(time.perf_counter() - now, 3)
    current = pause_cuts.plan(view, 0, WINDOW)
    mono_veto = veto_frames(current, view.speech_us)

    separate = []
    now = time.perf_counter()
    for channel in (0, 1):
        side_source = output / f"channel-{channel}.wav"
        side_asr = output / f"channel-{channel}-asr.wav"
        write_wave(side_source, samples[:, channel:channel + 1])
        prepare_asr(ffmpeg, side_source, side_asr)
        pcm = read_asr_audio(side_asr, expected_frames=None)
        spans = engine.detect_speech(engine.samples(pcm), options)
        separate.extend((span.start_us, span.end_us) for span in spans)
    stereo_veto = veto_frames(current, union([*view.speech_us, *separate]))
    stereo_elapsed = round(time.perf_counter() - now, 3)

    modes = {}
    for label, timeline in (("factory", current), ("mono_veto", mono_veto), ("stereo_veto", stereo_veto)):
        for start, end in timeline.cuts:
            assert any(left <= start < end <= right for left, right in current.cuts)
        rendered = output / f"{label}.wav"
        render_stereo(ffmpeg, source, rendered, timeline)
        modes[label] = {**score(timeline, reference, overlap, quiet), "stereo_wav_sha256": digest(rendered)}
    assert modes["stereo_veto"]["removed_us"] <= modes["mono_veto"]["removed_us"] <= modes["factory"]["removed_us"]
    return {"source_pcm_sha256": hashlib.sha256(samples.tobytes()).hexdigest(),
            "mono_wav_sha256": digest(mono), "transcript_sha256": transcript_sha,
            "asr_words": len(view.words), "asr_s": mono_elapsed, "separate_channel_vad_s": stereo_elapsed,
            "active_rms_dbfs": [active_rms(samples[:, index], spans) for index, spans in enumerate(reference)],
            "modes": modes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("assets", "models", "ffmpeg", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    for recording, expected in RECORDINGS.items():
        if digest(args.assets / f"{recording}.mp3") != expected:
            raise ValueError(f"{recording} does not match the pinned DataHive release")
    args.output.mkdir()
    config = asr_config(ROOT / "configs")
    model = validate_local_model("small", config.models["small"], args.models)
    options = config.decode_options()
    engine = open_backend(EngineSpec(model=model, device="CPU", compute_type="int8", cpu_threads=4, seed=0))
    engine.load()
    receipt = {"dataset": DATASET, "dataset_revision": REVISION, "audio_sha256": RECORDINGS,
               "platform": platform.platform(), "python": platform.python_version(),
               "ffmpeg_sha256": digest(args.ffmpeg), "asr_repo": model.repo, "asr_revision": model.revision,
               "asr_versions": engine.versions, "asr_device": "CPU int8, 4 threads, seed 0, ru",
               "reference_vad": importlib.metadata.version("webrtcvad-wheels"),
               "selection": "first 240 s, complete 30 s windows, lowest overlap with 600 ms gap and top two remaining",
               "input_hz": RATE, "quiet_gain_db": QUIET_DB, "cut_fps": pause_cuts.FPS, "windows": []}
    try:
        for recording in RECORDINGS:
            pcm = decode_stereo(args.ffmpeg, args.assets / f"{recording}.mp3")
            for role, offset, samples, reference, overlap in choose_windows(pcm):
                tag = f"{recording}-{offset // RATE}"
                quiet = min(range(2), key=lambda index: active_rms(samples[:, index], reference[index]))
                row = {"recording": recording, "start_s": offset // RATE, "role": role,
                       "quiet_side": ("L", "R")[quiet], "reference_overlap_us": duration(overlap),
                       "reference_speech_us": duration(union(reference[0] + reference[1])),
                       "reference_side_activity_us": reference}
                quieter = samples.copy()
                quieter[:, quiet] = gain(quieter[:, quiet], QUIET_DB)
                for label, audio in (("original", samples), ("quieter", quieter)):
                    destination = args.output / f"{tag}-{label}"
                    destination.mkdir()
                    row[label] = evaluate(args.ffmpeg, destination, engine, config, options,
                                          audio, reference, overlap, quiet)
                receipt["windows"].append(row)
                (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
                print(tag, role, row["quiet_side"], row["quieter"]["active_rms_dbfs"], flush=True)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
