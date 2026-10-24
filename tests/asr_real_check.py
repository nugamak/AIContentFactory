"""Real-runtime checks of the faster-whisper backend for the S1.2c-B tests: ``python asr_real_check.py <mode> ...``.

Run as a child process so the pinned ASR runtime never loads into the test process, and every engine run starts
from a fresh process, as a one-shot ASR job does. Prints one JSON document and ends with ``os._exit``.

* ``defaults``: the pinned faster-whisper's own defaults of every argument the backend passes;
* ``engine <models_dir> [wav]``: the CPU small int8 engine with the network blocked: the VAD on silence and, with a
  WAV, VAD + one model load + the main pass + one G12 span.
"""

from __future__ import annotations

import inspect
import json
import os
import socket
import sys
from pathlib import Path

ATTEMPTS: list[str] = []


def _blocked(*_args, **_kwargs):
    ATTEMPTS.append("network")
    raise OSError("network access is disabled in this check")


def block_network() -> None:
    for owner, name in ((socket.socket, "connect"), (socket.socket, "connect_ex"), (socket, "create_connection"),
                        (socket, "getaddrinfo")):
        setattr(owner, name, _blocked)


def defaults() -> dict:
    os.environ["HF_HUB_OFFLINE"] = "1"
    from faster_whisper import WhisperModel
    from faster_whisper.vad import VadOptions

    params = inspect.signature(WhisperModel.transcribe).parameters
    vad = VadOptions()
    return {"transcribe": {name: p.default for name, p in params.items()
                           if p.default is not inspect.Parameter.empty and name != "self"},
            "vad": {"threshold": vad.threshold, "neg_threshold": vad.neg_threshold,
                    "min_speech_duration_ms": vad.min_speech_duration_ms, "speech_pad_ms": vad.speech_pad_ms}}


def engine(models_dir: Path, wav: Path | None) -> dict:
    block_network()
    from factory.backend.asr.audio import read_asr_audio
    from factory.backend.asr.config import load_asr_config
    from factory.backend.asr.faster_whisper_backend import EngineSpec, FasterWhisperBackend, import_runtime
    from factory.backend.asr.models import validate_local_model
    from factory.backend.asr.types import Interval

    root = Path(__file__).resolve().parent.parent
    config = load_asr_config(root / "configs" / "asr.toml")
    profile = config.profile("CPU_SMALL_INT8")
    model = validate_local_model(profile.model, config.models[profile.model], models_dir)
    backend = FasterWhisperBackend(EngineSpec(model, "CPU", profile.compute_type, 4, config.decode.seed),
                                   import_runtime("CPU"))
    options = config.decode_options()
    np = backend.runtime.numpy
    out: dict = {"silence_speech": [[i.start_us, i.end_us] for i in
                                    backend.detect_speech(np.zeros(32000, dtype=np.float32), options)],
                 "versions": backend.versions}
    if wav is not None:
        samples = backend.samples(read_asr_audio(wav, expected_frames=None))
        speech = backend.detect_speech(samples, options)
        backend.load()
        seen: list[int] = []
        main = backend.transcribe(samples, options, language=None, on_segment=lambda s: seen.append(s.id))
        span = backend.transcribe_span(samples, Interval(speech[0].start_us, speech[0].end_us), options,
                                       language=main.language.code)
        backend.close()

        def dump(segments):
            return [[s.id, s.start_us, s.end_us, s.text, s.avg_logprob, s.no_speech_prob, s.compression_ratio,
                     [[w.start_us, w.end_us, w.text, w.probability] for w in s.words]] for s in segments]

        out.update(speech=[[i.start_us, i.end_us] for i in speech], language=main.language.code,
                   language_probability=main.language.probability, language_source=main.language.source,
                   segments=dump(main.segments), callbacks=seen, span=dump(span.segments),
                   span_rejected=span.rejected_by_thresholds)
    out["network_attempts"] = len(ATTEMPTS)
    return out


def main(argv: list[str]) -> int:
    if argv[0] == "defaults":
        doc = defaults()
    else:
        doc = engine(Path(argv[1]), Path(argv[2]) if len(argv) > 2 else None)
    sys.stdout.write(json.dumps(doc, sort_keys=True) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    os._exit(main(sys.argv[1:]))
