"""S1.2c-B B1: the ASR_AUDIO reader and the faster-whisper backend (DECISIONS S1.2c-B-DECODE, -ERRORS, -OFFLINE,
-REJECTED, -AUDIO). The engine is a recording fake here, so these tests need no ASR package; the real-runtime tests
run the pinned faster-whisper in a child process (``asr_real_check.py``) and skip without the asr extra."""

from __future__ import annotations

import gc
import importlib.util
import json
import os
import subprocess
import sys
import wave
import weakref
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace

import pytest

from asr_helpers import S, config, interval, segment, words_run
from factory.backend.asr import audio as au
from factory.backend.asr import backend as be
from factory.backend.asr import faster_whisper_backend as fwb
from factory.backend.asr import gpu_runtime
from factory.backend.asr.coverage import CoverageParams, recover_uncovered
from factory.backend.asr.models import LocalModel
from factory.backend.asr.types import DetectedLanguage, Interval
from factory.backend.settings import Settings
from factory.backend.workers.context import JobCancelled

ROOT = Path(__file__).resolve().parent.parent
CHECK = Path(__file__).resolve().parent / "asr_real_check.py"
CFG = config()
OPTIONS = CFG.decode_options()
PINNED = {"ctranslate2": "4.8.3", "faster-whisper": "1.2.1", "onnxruntime": "1.31.0", "numpy": "2.4.6",
          "tokenizers": "0.23.3"}


# -- the ASR_AUDIO reader -------------------------------------------------------------------------------------------


def write_wav(path: Path, frames: int, *, rate: int = 16000, channels: int = 1, width: int = 2) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(bytes(frames * channels * width))
    return path


def test_a_prepared_wav_is_read_as_pcm_with_its_exact_duration(tmp_path):
    pcm = au.read_asr_audio(write_wav(tmp_path / "a.wav", 24000), expected_frames=24000)
    assert (pcm.frames, len(pcm.data), pcm.duration_us) == (24000, 48000, 1_500_000)
    assert au.read_asr_audio(tmp_path / "a.wav", expected_frames=None).frames == 24000


@pytest.mark.parametrize("layout", [dict(rate=44100), dict(channels=2), dict(width=1)])
def test_a_wav_in_another_layout_is_unavailable(tmp_path, layout):
    with pytest.raises(be.AudioUnavailable, match="16 kHz mono"):
        au.read_asr_audio(write_wav(tmp_path / "a.wav", 1600, **layout), expected_frames=None)


def test_a_frame_count_other_than_the_recorded_one_is_unavailable(tmp_path):
    with pytest.raises(be.AudioUnavailable, match="prepare recorded"):
        au.read_asr_audio(write_wav(tmp_path / "a.wav", 1600), expected_frames=1601)


def test_an_empty_garbage_or_truncated_wav_is_unavailable(tmp_path):
    with pytest.raises(be.AudioUnavailable, match="no audio"):
        au.read_asr_audio(write_wav(tmp_path / "e.wav", 0), expected_frames=None)
    (tmp_path / "g.wav").write_bytes(b"RIFF" + bytes(range(200)))
    with pytest.raises(be.AudioUnavailable, match="readable"):
        au.read_asr_audio(tmp_path / "g.wav", expected_frames=None)
    raw = write_wav(tmp_path / "t.wav", 1600).read_bytes()
    (tmp_path / "t.wav").write_bytes(raw[:-1000])                 # the header still says 1600 frames
    with pytest.raises(be.AudioUnavailable, match="shorter"):
        au.read_asr_audio(tmp_path / "t.wav", expected_frames=None)


def test_sample_and_time_conversions_are_exact_integer_arithmetic():
    assert [au.sample_at(t) for t in (0, 62, 63, 1_000_000)] == [0, 0, 1, 16000]
    assert [au.sample_after(t) for t in (0, 62, 63, 1_000_000)] == [0, 1, 2, 16000]
    assert [au.time_of_sample(n) for n in (0, 1, 2, 16000)] == [0, 62, 125, 1_000_000]
    assert all(isinstance(au.time_of_sample(n), int) for n in range(5))


# -- a recording fake engine ---------------------------------------------------------------------------------------


def piece(start, end, text="hi", words=(), **scores):
    values = {"avg_logprob": -0.2, "no_speech_prob": 0.01, "compression_ratio": 1.3, **scores}
    return SimpleNamespace(start=start, end=end, text=text, words=list(words), **values)


def fword(start, end, text, probability=0.9):
    return SimpleNamespace(start=start, end=end, word=text, probability=probability)


class Script:
    """What the fake engine does, call by call, and everything it was asked."""

    def __init__(self, *runs):
        self.runs = list(runs)              # per transcribe call: (pieces | exception, language, probability)
        self.events: list[tuple] = []
        self.models: list[FakeModel] = []
        self.devices = 1
        self.vad_chunks: list[dict] = []
        self.vad_error: Exception | None = None
        self.load_error: Exception | None = None


class FakeModel:
    def __init__(self, script: Script, path: str, **kwargs):
        if script.load_error is not None:
            raise script.load_error
        self.script, self.path, self.kwargs = script, path, kwargs
        script.events.append(("model", path, kwargs))
        script.models.append(self)

    def transcribe(self, audio, **kwargs):
        self.script.events.append(("transcribe", list(audio), kwargs))
        result, language, probability = self.script.runs.pop(0)
        if isinstance(result, Exception):
            raise result
        events = self.script.events

        def pieces():
            for item in result:
                events.append(("next",))
                if isinstance(item, Exception):
                    raise item
                yield item

        return pieces(), SimpleNamespace(language=language, language_probability=probability)


def fake_runtime(script: Script) -> fwb.Runtime:
    class VadOptions:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    def speech(samples, options, sampling_rate):
        script.events.append(("vad", options.kwargs, sampling_rate))
        if script.vad_error is not None:
            raise script.vad_error
        return list(script.vad_chunks)

    ct2 = SimpleNamespace(get_cuda_device_count=lambda: script.devices,
                          set_random_seed=lambda seed: script.events.append(("seed", seed)))
    fw = SimpleNamespace(WhisperModel=lambda path, **kw: FakeModel(script, path, **kw))
    vad = SimpleNamespace(VadOptions=VadOptions, get_speech_timestamps=speech)
    return fwb.Runtime(fw, vad, ct2, None, {"backend": fwb.BACKEND_VERSION})


def model_dir(tmp_path: Path) -> LocalModel:
    directory = tmp_path / "small" / "536b0662742c"
    directory.mkdir(parents=True)
    return LocalModel("small", directory, "Systran/faster-whisper-small", "5" * 40, {}, hashes_verified=True)


def make(tmp_path, script, *, device="CPU", compute="int8") -> fwb.FasterWhisperBackend:
    spec = fwb.EngineSpec(model_dir(tmp_path), device, compute, cpu_threads=4, seed=CFG.decode.seed)
    return fwb.FasterWhisperBackend(spec, fake_runtime(script))


def kwargs_of(script, nth=0) -> dict:
    return [e for e in script.events if e[0] == "transcribe"][nth][2]


# -- the runtime import (offline, pinned, cuBLAS first) ----------------------------------------------------------


def fake_modules(order: list[str], env: dict, *, offline=True):
    modules = {"ctranslate2": SimpleNamespace(), "numpy": SimpleNamespace(), "faster_whisper": SimpleNamespace(),
               "faster_whisper.vad": SimpleNamespace(),
               "huggingface_hub.constants": SimpleNamespace(HF_HUB_OFFLINE=offline)}

    def import_module(name):
        order.append(f"import:{name}:{env.get('HF_HUB_OFFLINE')}")
        return modules[name]
    return import_module


def versions(table):
    def version_of(dist):
        if dist not in table:
            raise metadata.PackageNotFoundError(dist)
        return table[dist]
    return version_of


def cublas_ok(order):
    def prepare():
        order.append("cublas")
        return gpu_runtime.CublasRuntime(Path("c"), (), (12, 9, 2))
    return prepare


def test_the_runtime_is_imported_offline_and_only_after_the_pinned_versions_were_checked():
    order, env = [], {}
    rt = fwb.import_runtime("CPU", prepare_cublas=cublas_ok(order), import_module=fake_modules(order, env),
                            version_of=versions(PINNED), environ=env)
    assert env["HF_HUB_OFFLINE"] == "1"
    assert order == ["import:ctranslate2:1", "import:numpy:1", "import:faster_whisper:1", "import:faster_whisper.vad:1",
                     "import:huggingface_hub.constants:1"]                         # offline before anything imports
    assert "cublas" not in order and "cublas" not in rt.versions                   # the CPU path never touches cuBLAS
    assert rt.versions == {"backend": "1", "ctranslate2": "4.8.3", "faster_whisper": "1.2.1", "onnxruntime": "1.31.0",
                           "numpy": "2.4.6", "tokenizers": "0.23.3"}


def test_the_gpu_runtime_preloads_the_pinned_cublas_before_anything_imports():
    order, env = [], {}
    rt = fwb.import_runtime("GPU", prepare_cublas=cublas_ok(order), import_module=fake_modules(order, env),
                            version_of=versions(PINNED), environ=env)
    assert order[0] == "cublas" and order[1].startswith("import:ctranslate2") and rt.versions["cublas"] == "12.9.2"


@pytest.mark.parametrize("error", [gpu_runtime.CublasMissing("absent"), gpu_runtime.CublasLoadFailed("126"),
                                   gpu_runtime.CublasUntrusted("other"), gpu_runtime.GpuRuntimeUnsupported("linux")])
def test_a_gpu_runtime_failure_is_gpu_unusable_and_nothing_is_imported(error):
    order, env = [], {}

    def prepare():
        raise error
    with pytest.raises(be.GpuUnusable, match=error.code):
        fwb.import_runtime("GPU", prepare_cublas=prepare, import_module=fake_modules(order, env),
                           version_of=versions(PINNED), environ=env)
    assert order == [] and env == {}


@pytest.mark.parametrize("table", [{**PINNED, "ctranslate2": "4.8.2"}, {**PINNED, "faster-whisper": "1.2.0"},
                                   {k: v for k, v in PINNED.items() if k != "faster-whisper"}])
def test_an_unpinned_or_missing_runtime_is_refused_before_anything_imports(table):
    order, env = [], {}
    with pytest.raises(be.RuntimeMissing):
        fwb.import_runtime("CPU", prepare_cublas=cublas_ok(order), import_module=fake_modules(order, env),
                           version_of=versions(table), environ=env)
    assert order == []


def test_a_runtime_that_is_not_offline_is_refused():
    order, env = [], {}
    with pytest.raises(be.RuntimeMissing, match="offline"):
        fwb.import_runtime("CPU", prepare_cublas=cublas_ok(order), import_module=fake_modules(order, env, offline=False),
                           version_of=versions(PINNED), environ=env)


def test_an_import_failure_is_runtime_missing():
    def broken(name):
        raise ImportError(name)
    with pytest.raises(be.RuntimeMissing, match="cannot be imported"):
        fwb.import_runtime("CPU", import_module=broken, version_of=versions(PINNED), environ={})


# -- loading -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("device,compute,engine_device", [("GPU", "float16", "cuda"), ("CPU", "int8", "cpu")])
def test_the_model_loads_once_from_the_validated_directory_with_local_files_only(tmp_path, device, compute,
                                                                                 engine_device):
    script = Script()
    backend = make(tmp_path, script, device=device, compute=compute)
    backend.load()
    seed = [e for e in script.events if e[0] == "seed"]
    (model,) = [e for e in script.events if e[0] == "model"]
    assert script.events.index(seed[0]) < script.events.index(model) and seed[0][1] == CFG.decode.seed
    assert model[1] == str(backend.spec.model.directory)
    assert model[2] == {"device": engine_device, "device_index": 0, "compute_type": compute, "cpu_threads": 4,
                        "num_workers": 1, "local_files_only": True}
    with pytest.raises(RuntimeError, match="once"):
        backend.load()
    assert len(script.models) == 1


def test_a_missing_model_directory_is_not_prepared_and_never_reaches_the_engine(tmp_path):
    script = Script()
    backend = make(tmp_path, script)
    backend.spec.model.directory.rmdir()
    with pytest.raises(be.ModelNotPrepared, match="nothing is downloaded"):
        backend.load()
    assert not [e for e in script.events if e[0] == "model"]


def test_cuda_without_a_device_is_gpu_unusable_before_a_model_is_built(tmp_path):
    script = Script()
    script.devices = 0
    backend = make(tmp_path, script, device="GPU", compute="float16")
    with pytest.raises(be.GpuUnusable, match="CUDA_DEVICE_NOT_VISIBLE"):
        backend.load()
    assert not script.models


# -- decoding arguments ------------------------------------------------------------------------------------------


TUNED = {"beam_size": 5, "best_of": 5, "patience": 1.0, "temperature": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
         "compression_ratio_threshold": 2.4, "log_prob_threshold": -1.0, "no_speech_threshold": 0.6,
         "prompt_reset_on_temperature": 0.5, "word_timestamps": True, "language_detection_threshold": 0.5,
         "language_detection_segments": 1}
VAD = {"threshold": 0.5, "neg_threshold": None, "min_speech_duration_ms": 0, "max_speech_duration_s": 15,
       "min_silence_duration_ms": 500, "speech_pad_ms": 400}


def test_the_main_pass_passes_every_decoding_argument_explicitly(tmp_path):
    script = Script(([], "ru", 0.97))
    backend = make(tmp_path, script)
    backend.load()
    backend.transcribe([0.0] * 10, OPTIONS, language=None, on_segment=lambda s: None)
    (_, audio, kwargs) = [e for e in script.events if e[0] == "transcribe"][0]
    assert kwargs.pop("language") is None and audio == [0.0] * 10
    vad = kwargs.pop("vad_parameters")
    assert vad.kwargs == VAD
    assert kwargs == {**fwb.FIXED_TRANSCRIBE_ARGS, **TUNED, "condition_on_previous_text": True, "vad_filter": True}


def test_a_g12_span_fixes_the_language_and_drops_the_vad_and_the_conditioning(tmp_path):
    samples = [float(i) for i in range(32000)]                          # two seconds, each sample its own index
    script = Script(([], "ru", 0.97), ([piece(0.1, 0.5, words=[fword(0.1, 0.5, " da")])], "ru", 1.0))
    backend = make(tmp_path, script)
    backend.load()
    backend.transcribe(samples, OPTIONS, language=None, on_segment=lambda s: None)
    span = backend.transcribe_span(samples, Interval(1_000_000, 1_500_000), OPTIONS, language="ru")
    (_, clip, kwargs) = [e for e in script.events if e[0] == "transcribe"][1]
    assert clip == samples[16000:24000]
    assert kwargs.pop("language") == "ru" and kwargs.pop("vad_parameters") is None
    assert kwargs == {**fwb.FIXED_TRANSCRIBE_ARGS, **TUNED, "condition_on_previous_text": False, "vad_filter": False}
    (seg,) = span.segments
    assert (seg.start_us, seg.end_us, seg.words[0].start_us) == (1_100_000, 1_500_000, 1_100_000)  # SOURCE time
    assert span.rejected_by_thresholds is False


def test_an_empty_span_is_empty_never_rejected_by_thresholds(tmp_path):
    script = Script(([], "ru", 1.0))
    backend = make(tmp_path, script)
    backend.load()
    before = words_run(10.0, 4, step_s=0.5, length_s=0.45)
    result = recover_uncovered(backend, [0.0] * (30 * 16000), [segment(0, before)], speech=[interval(10, 20)],
                               params=CoverageParams.from_config(CFG.g12), options=OPTIONS, language="ru",
                               duration_us=30 * S, min_word_us=CFG.ar1.min_word_ms * 1000, guard=CFG.hallucination,
                               clock=lambda: 0.0)
    assert [a.outcome for a in result.attempts] == ["EMPTY"]


def test_the_language_is_reported_before_any_segment_is_decoded(tmp_path):
    script = Script(([piece(0.0, 1.0)], "ru", 0.42))
    backend = make(tmp_path, script)
    backend.load()
    seen = []

    def on_language(detected):
        seen.append(("language", detected, len([e for e in script.events if e[0] == "next"])))
    backend.transcribe([0.0], OPTIONS, language=None, on_segment=lambda s: seen.append(("segment", s.id)),
                       on_language=on_language)
    assert seen == [("language", DetectedLanguage("ru", 0.42, "DETECTED"), 0), ("segment", 0)]


def test_engine_seconds_become_integer_source_microseconds(tmp_path):
    pieces = [piece(1.23, 2.5, " Привет мир", [fword(1.23, 1.6, " Привет", 0.8), fword(1.6, 2.5, " мир", 0.7)],
                    avg_logprob=-0.31),
              piece(3.0, 3.005, " a", [fword(3.0, 3.005, " a")])]
    script = Script((pieces, "ru", 1.0))
    backend = make(tmp_path, script)
    backend.load()
    result = backend.transcribe([0.0], OPTIONS, language="ru", on_segment=lambda s: None)
    first, second = result.segments
    assert (first.id, first.start_us, first.end_us, first.text, first.avg_logprob) == (0, 1_230_000, 2_500_000,
                                                                                      " Привет мир", -0.31)
    assert [(w.start_us, w.end_us, w.text, w.probability) for w in first.words] == [
        (1_230_000, 1_600_000, " Привет", 0.8), (1_600_000, 2_500_000, " мир", 0.7)]
    assert (second.id, second.start_us, second.end_us) == (1, 3_000_000, 3_005_000)
    assert result.language == DetectedLanguage("ru", 1.0, "CONFIGURED")
    assert all(isinstance(v, int) for s in result.segments for v in (s.start_us, s.end_us))


@pytest.mark.parametrize("bad", [dict(start=float("nan")), dict(avg_logprob=float("inf"))])
def test_a_non_finite_engine_value_is_a_backend_failure(tmp_path, bad):
    script = Script(([piece(**{"start": 0.0, "end": 1.0, **bad})], "ru", 1.0))
    backend = make(tmp_path, script)
    backend.load()
    with pytest.raises(be.BackendFailure, match="non-finite"):
        backend.transcribe([0.0], OPTIONS, language="ru", on_segment=lambda s: None)


# -- VAD ---------------------------------------------------------------------------------------------------------------


def test_the_vad_runs_with_the_configured_options_and_returns_source_microseconds(tmp_path):
    script = Script()
    script.vad_chunks = [{"start": 16000, "end": 40001}, {"start": 48000, "end": 64000}]
    backend = make(tmp_path, script)
    assert backend.detect_speech([0.0], OPTIONS) == [Interval(1_000_000, 2_500_062), Interval(3_000_000, 4_000_000)]
    (_, options, rate) = [e for e in script.events if e[0] == "vad"][0]
    assert options == VAD and rate == 16000
    assert not script.models                                             # the VAD needs no model


def test_a_vad_failure_is_a_backend_failure_and_never_poisons_the_gpu(tmp_path):
    script = Script()
    script.vad_error = RuntimeError("onnx")
    backend = make(tmp_path, script, device="GPU", compute="float16")
    with pytest.raises(be.BackendFailure):
        backend.detect_speech([0.0], OPTIONS)
    assert not backend.poisoned


# -- classification by type, poisoning, callbacks ---------------------------------------------------------------------


@pytest.mark.parametrize("error,device,kind", [
    (MemoryError(), "GPU", be.OutOfMemory), (MemoryError(), "CPU", be.OutOfMemory),
    (RuntimeError("CUDA failed with error unspecified launch failure"), "GPU", be.GpuUnusable),
    (RuntimeError("CUDA failed with error out of memory"), "GPU", be.GpuUnusable),     # a type, never a message
    (OSError("load"), "GPU", be.GpuUnusable), (SystemError("x"), "GPU", be.GpuUnusable),
    (IndexError("list index out of range"), "GPU", be.BackendFailure),
    (ValueError("CUDA out of memory"), "GPU", be.BackendFailure),                       # the text does not count
    (RuntimeError("CUDA failed"), "CPU", be.BackendFailure), (OSError("x"), "CPU", be.BackendFailure),
])
def test_engine_errors_are_classified_by_their_type_only(error, device, kind):
    assert type(be.classify_engine_error(error, device=device)) is kind


def test_an_asr_error_passes_through_the_classification_unchanged():
    error = be.NoSpeech("none")
    assert be.classify_engine_error(error, device="GPU") is error


def test_a_gpu_failure_poisons_the_backend_and_keeps_the_native_objects(tmp_path):
    script = Script(([piece(0.0, 1.0), RuntimeError("CUDA failed with error an illegal memory access")], "ru", 1.0))
    backend = make(tmp_path, script, device="GPU", compute="float16")
    backend.load()
    seen = []
    with pytest.raises(be.GpuUnusable):
        backend.transcribe([0.0], OPTIONS, language="ru", on_segment=seen.append)
    assert backend.poisoned and len(seen) == 1
    calls = len(script.events)
    for attempt in (lambda: backend.transcribe([0.0], OPTIONS, language="ru", on_segment=seen.append),
                    lambda: backend.transcribe_span([0.0] * 16000, Interval(0, 500_000), OPTIONS, language="ru"),
                    backend.load):
        with pytest.raises(be.GpuUnusable, match="already failed"):
            attempt()
    assert len(script.events) == calls                                  # no further engine call of any kind
    model = weakref.ref(script.models[0])
    backend.close()
    script.models.clear()
    gc.collect()
    assert model() is not None                                           # never torn down after a GPU failure


@pytest.mark.parametrize("where", ["load", "call"])
def test_a_gpu_failure_at_load_or_at_the_call_is_gpu_unusable(tmp_path, where):
    script = Script((RuntimeError("cuBLAS failed"), "ru", 1.0))
    if where == "load":
        script.load_error = RuntimeError("CUDA failed with error no kernel image")
    backend = make(tmp_path, script, device="GPU", compute="float16")
    with pytest.raises(be.GpuUnusable):
        backend.load()
        backend.transcribe([0.0], OPTIONS, language="ru", on_segment=lambda s: None)
    assert backend.poisoned


def test_a_cpu_failure_is_classified_but_poisons_nothing(tmp_path):
    script = Script(([IndexError("bad input")], "ru", 1.0), ([], "ru", 1.0))
    backend = make(tmp_path, script)
    backend.load()
    with pytest.raises(be.BackendFailure, match="IndexError"):
        backend.transcribe([0.0], OPTIONS, language="ru", on_segment=lambda s: None)
    assert not backend.poisoned
    assert backend.transcribe([0.0], OPTIONS, language="ru", on_segment=lambda s: None).segments == ()


def test_exceptions_from_our_own_callbacks_pass_through_and_poison_nothing(tmp_path):
    script = Script(([piece(0.0, 1.0), piece(1.0, 2.0)], "ru", 1.0), ([piece(0.0, 1.0)], "xx", 0.1))
    backend = make(tmp_path, script, device="GPU", compute="float16")
    backend.load()

    def cancel(_segment):
        raise JobCancelled("job cancelled")
    with pytest.raises(JobCancelled):
        backend.transcribe([0.0], OPTIONS, language=None, on_segment=cancel)

    def undetected(_language):
        raise be.LanguageUndetected("unsure")
    with pytest.raises(be.LanguageUndetected):
        backend.transcribe([0.0], OPTIONS, language=None, on_segment=lambda s: None, on_language=undetected)
    assert not backend.poisoned and not [e for e in script.events if e[0] == "next"][1:]


def test_a_healthy_close_releases_the_model(tmp_path):
    script = Script()
    backend = make(tmp_path, script, device="GPU", compute="float16")
    backend.load()
    model = weakref.ref(script.models[0])
    script.models.clear()
    backend.close()
    gc.collect()
    assert model() is None


def test_the_new_domain_errors_fail_the_run_with_their_own_codes():
    for error, code in ((be.NoSpeech("x"), "NO_SPEECH_DETECTED"),
                        (be.LanguageUndetected("x"), "LANGUAGE_DETECTION_FAILED"),
                        (be.AudioUnavailable("x"), "ASR_AUDIO_UNAVAILABLE")):
        for profile in ("GPU_TURBO_FP16", "CPU_SMALL_INT8"):
            decision = be.next_action(error, config=CFG, profile=profile)
            assert (decision.action, decision.outcome_code) == (be.Action.FAIL, code)


def test_the_backend_and_the_reader_import_no_runtime():
    code = ("import sys\n"
            "import factory.backend.asr.audio, factory.backend.asr.faster_whisper_backend\n"
            "heavy = [m for m in ('faster_whisper','ctranslate2','onnxruntime','av','numpy','torch','nvidia',"
            "'huggingface_hub') if m in sys.modules]\n"
            "assert not heavy, heavy\n")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr


# -- the pinned runtime itself (child process; skipped without the asr extra) ----------------------------------------


def _has_runtime() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None and importlib.util.find_spec("ctranslate2") is not None


needs_runtime = pytest.mark.skipif(not _has_runtime(), reason="needs the asr extra (faster-whisper)")


def _check(*args: str, timeout: float = 600) -> dict:
    env = {**os.environ, "PYTHONUTF8": "1"}
    result = subprocess.run([sys.executable, str(CHECK), *args], capture_output=True, timeout=timeout, cwd=ROOT,
                            env=env)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")[-3000:]
    return json.loads(result.stdout.decode("ascii").strip().splitlines()[-1])


@needs_runtime
def test_the_fixed_and_tuned_arguments_are_the_pinned_librarys_own_defaults():
    found = _check("defaults")
    library = found["transcribe"]
    for name, value in fwb.FIXED_TRANSCRIBE_ARGS.items():
        assert library[name] == value, name
    # Every tuned value is still faster-whisper 1.2.1's own (the spikes ran with them), except what S1 sets on purpose:
    # word timestamps and the VAD filter on, and two VAD values of G12 (min_silence_duration_ms, max_speech_duration_s).
    assert {k: library[k] for k in TUNED if k != "word_timestamps"} == {k: v for k, v in TUNED.items()
                                                                        if k != "word_timestamps"}
    assert library["condition_on_previous_text"] is True
    assert found["vad"] == {k: VAD[k] for k in ("threshold", "neg_threshold", "min_speech_duration_ms", "speech_pad_ms")}


def _small_model_dir() -> Path | None:
    from factory.backend.asr.models import validate_local_model

    models = Settings().asr_models_dir
    try:
        validate_local_model("small", CFG.models["small"], models, verify_hashes=False)
    except be.AsrError:
        return None
    return models


@needs_runtime
def test_the_real_cpu_engine_runs_offline_and_a_fresh_process_repeats_it_exactly():
    models = _small_model_dir()
    if models is None:
        pytest.skip("the small model is not prepared in this checkout (factory asr prepare-model small)")
    wav = os.environ.get("FACTORY_ASR_SPEECH_WAV")
    args = ["engine", str(models), *([wav] if wav else [])]
    first = _check(*args)
    assert first["network_attempts"] == 0 and first["silence_speech"] == []
    assert first["versions"]["faster_whisper"] == "1.2.1" and first["versions"]["ctranslate2"] == "4.8.3"
    if not wav:
        return
    assert first["segments"] and first["callbacks"] == list(range(len(first["segments"])))
    words = [w for s in first["segments"] for w in s[7]]
    assert words and all(isinstance(v, int) for w in words for v in w[:2])
    assert first["span"] and first["span_rejected"] is False
    assert _check(*args) == first                                        # a fresh process repeats it exactly
