"""Render the five English trial lines with pinned RHVoice SLT and native caption timing."""
import argparse
import ast
import ctypes
import hashlib
from html import escape
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice-listening"))
from generate import PROMPTS


def load_binding(directory, linux_library):
    wrapper = (directory / "__init__.py").read_bytes()
    if hashlib.sha256(wrapper).hexdigest() != "355b3144a899e62567f8a892a62843d0b8ec80a614cefcf8318b817cc51776f1":
        raise ValueError("Expected the RHVoice 1.18.201 NVDA binding")
    library = (linux_library or directory / "lib/x64/RHVoice.dll").resolve()
    expected = ("08e923e4714a99fe0ff7c36c1f54dbce54a82791f68c32f82480c21d8166ce68" if linux_library else
                "4a8f760719aaebeac87dc98c3bd777138f53cf8be52278c1d86b7b123e190d84")
    if hashlib.sha256(library.read_bytes()).hexdigest() != expected:
        raise ValueError("Expected the pinned platform library")
    # Use the upstream ABI declarations without initializing NVDA or an audio device.
    module = ast.parse(wrapper)
    declarations = []
    for node in module.body:
        if isinstance(node, ast.ImportFrom) and node.module == "ctypes":
            declarations.append(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("RHVoice_"):
            declarations.append(node)
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in (
                "RHVoice_message", "RHVoice_tts_engine"):
            declarations.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name == "load_tts_library":
            declarations.append(node)
    names = {"ctypes": ctypes, "getLibraryPath": lambda: str(library)}
    exec(compile(ast.Module(declarations, type_ignores=[]), "<pinned RHVoice binding>", "exec"), names)
    return SimpleNamespace(**names)


def check_resources(root):
    files = sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.relative_to(root).as_posix())
    manifest = "".join(f"{p.relative_to(root).as_posix()} {hashlib.sha256(p.read_bytes()).hexdigest()}\n" for p in files)
    if hashlib.sha256(manifest.encode()).hexdigest() != "0a78d39421a25f905652b3a1d03abd882c291ef4a97995d2d7686be42b71ee2c":
        raise ValueError("Expected the pinned SLT voice and English language directory")


def captions(prompt, starts, ends, rate, count, *, format="vtt"):
    """Combine native word events into single-line WebVTT or SubRip cues."""
    if format not in ("vtt", "srt"):
        raise ValueError("Choose WebVTT or SubRip")
    separator = "," if format == "srt" else "."

    def timestamp(sample):
        seconds, ms = divmod(round(sample * 1000 / rate), 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{ms:03}"

    cues = []
    phrase = []
    previous_end = 0
    text_end = 0
    for (pos, length, start), (last_pos, last_length, end) in zip(starts, ends, strict=True):
        if (pos, length) != (last_pos, last_length) or not previous_end <= start <= end <= count:
            raise ValueError("Word callbacks disagree on offsets or order")
        if not text_end <= pos < pos+length <= len(prompt) or prompt[text_end:pos].strip():
            raise ValueError("Word callbacks disagree with the source text")
        previous_end = end
        text_end = pos + length
        token = prompt[pos:pos+length]
        if not phrase:
            first = start
        phrase.append(token)
        if token.endswith((".", "!", "?", ",")) or len(" ".join(phrase)) >= 30:
            cues.append((first, end, " ".join(phrase)))
            phrase.clear()
    if phrase:
        cues.append((first, previous_end, " ".join(phrase)))
    if " ".join(line for _, _, line in cues) != prompt or any(a >= b for a,b,_ in cues):
        raise ValueError("Caption cues do not cover the original prompt")
    # SubRip serialization adapted from OpenScene under its MIT license.
    # See licenses/OpenScene-MIT.txt. Escape literal markup in both formats.
    blocks = []
    for index, (a, b, line) in enumerate(cues, 1):
        prefix = f"{index}\n" if format == "srt" else ""
        blocks.append(f"{prefix}{timestamp(a)} --> {timestamp(b)}\n{escape(line, quote=False)}")
    header = "WEBVTT\n\n" if format == "vtt" else ""
    return header + "\n\n".join(blocks) + "\n"


def run(binding, data, config, output, prompts):
    lib = binding.load_tts_library()
    api = binding.RHVoice_callback_types
    pcm = bytearray()
    rates, starts, ends = [], [], []

    @api.set_sample_rate
    def set_rate(rate, _):
        rates.append(rate)
        return 1

    @api.play_speech
    def receive(samples, count, _):
        pcm.extend(ctypes.string_at(samples, count * 2))
        return 1

    @api.word_starts
    def word_start(position, length, _):
        starts.append([position, length, len(pcm) // 2])
        return 1

    @api.word_ends
    def word_end(position, length, _):
        ends.append([position, length, len(pcm) // 2])
        return 1

    callbacks = binding.RHVoice_callbacks(set_sample_rate=set_rate, play_speech=receive, word_starts=word_start,
                                          word_ends=word_end)
    init = binding.RHVoice_init_params(str(data.resolve()).encode(), str(config.resolve()).encode(), None, callbacks, 0)
    engine = lib.RHVoice_new_tts_engine(ctypes.byref(init))
    if not engine:
        raise RuntimeError("RHVoice could not initialize")
    try:
        if lib.RHVoice_get_number_of_voices(engine) != 1 or lib.RHVoice_get_voices(engine)[0].name != b"Slt":
            raise ValueError("Expected one English SLT voice")
        synth = binding.RHVoice_synth_params(voice_profile=b"Slt", relative_rate=1, relative_pitch=1, relative_volume=1)
        report = {"version": lib.RHVoice_get_version().decode(), "voice": "Slt", "samples": {}}
        for name, prompt in prompts.items():
            rates.clear()
            starts.clear()
            ends.clear()
            pcm.clear()
            text = prompt.encode("ascii")
            start = time.perf_counter()
            message = lib.RHVoice_new_message(engine, text, len(text), 0, ctypes.byref(synth), None)
            if not message:
                raise RuntimeError("RHVoice rejected the prompt")
            try:
                if not lib.RHVoice_speak(message):
                    raise RuntimeError("RHVoice failed to synthesize the prompt")
            finally:
                lib.RHVoice_delete_message(message)
            elapsed = time.perf_counter() - start
            if set(rates) != {24000} or not any(pcm):
                raise ValueError("Expected a non-silent 24 kHz utterance")
            path = output / f"{name}.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, rates[0], 0, "NONE", "not compressed"))
                wav.writeframes(pcm)
            track = captions(prompt, starts, ends, rates[0], len(pcm)//2)
            vtt = output / f"{name}.vtt"
            vtt.write_bytes(track.encode("utf-8"))
            srt = output / f"{name}.srt"
            srt.write_bytes(captions(prompt, starts, ends, rates[0], len(pcm)//2, format="srt").encode("utf-8"))
            report["samples"][name] = {"prompt": prompt, "sample_rate": rates[0], "frames": len(pcm)//2, "synthesis_s": round(elapsed, 4),
                                       "wav_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                       "vtt_sha256": hashlib.sha256(vtt.read_bytes()).hexdigest(),
                                       "srt_sha256": hashlib.sha256(srt.read_bytes()).hexdigest(),
                                       "word_starts": starts.copy(), "word_ends": ends.copy()}
    finally:
        lib.RHVoice_delete_tts_engine(engine)
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binding_directory", "data_directory", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--linux-library", type=Path, help="the isolated Ubuntu 1.14.0-3 libRHVoice.so.5")
    parser.add_argument("--text", help="synthesize one English trial line with ASCII punctuation as line.wav and line.vtt")
    args = parser.parse_args()
    if ctypes.sizeof(ctypes.c_void_p) != 8 or sys.platform != ("linux" if args.linux_library else "win32"):
        parser.error("Use the matching x64 interpreter and library")
    if args.output.exists():
        parser.error("Choose a new output directory")
    prompts = {f"en-{i}": text for i, text in enumerate(PROMPTS["en"], 1)}
    if args.text is not None:
        line = " ".join(args.text.split())
        if not line or not line.isascii() or not line.isprintable():
            parser.error("For this SLT caption trial supply printable English text with ASCII punctuation")
        prompts = {"line": line}
    check_resources(args.data_directory)
    binding = load_binding(args.binding_directory, args.linux_library)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        output = Path(tmp) / "samples"
        output.mkdir()
        config = Path(tmp) / "config"
        config.mkdir()
        run(binding, args.data_directory, config, output, prompts)
        output.rename(args.output)


if __name__ == "__main__":
    main()
