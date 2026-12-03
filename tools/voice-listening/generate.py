"""Rebuild the approved Linux comparison WAVs using locally provisioned speech runtimes."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import wave
from pathlib import Path


VOICES = {
    "ru": ("ru_RU-denis-medium", "879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841",
           "59da8d82e1416c9b53095278419c410ad2ed324b", "ru"),
    "en": ("en_US-joe-medium", "abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2",
           "90f6ac5044e52f9353bb80d0dd61839b89d89d26", "en-us"),
}

PROMPTS = {
    "ru": [
        "Привет! Это Тави. Сегодня мы покажем, как текст становится голосом.",
        "Слева за окном шумит дождь, а в комнате тихо.",
        "Почему Ольга решила вернуться домой до заката?",
        "Сначала запиши реплику, затем проверь звук в наушниках.",
        "У реки растут берёзы. По узкой тропе идёт рыбак.",
    ],
    "en": [
        "Hello from Factory. Tavi is ready to turn this line into a talking avatar.",
        "Rain taps on the window while the room stays quiet.",
        "Why did Nora decide to return home before sunset?",
        "Record the line first, then check the sound through your headphones.",
        "Birch trees grow by the river. A fisherman follows the narrow path.",
    ],
}


def write_alignment(wav_path, voice, alignments):
    with wave.open(str(wav_path), "rb") as track:
        rate, samples = track.getframerate(), track.getnframes()
    phones = [[item.phoneme, int(item.num_samples)] for item in (alignments or [])]
    if not phones or any(n < 0 for _, n in phones) or sum(n for _, n in phones) != samples:
        raise ValueError(f"Incomplete Piper alignment for {wav_path.name}")
    packet = {"version": 1, "voice": voice, "wav_sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest(),
              "sample_rate": rate, "sample_count": samples, "phonemes": phones}
    wav_path.with_suffix(".alignment.json").write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("espeak", type=Path)
    parser.add_argument("espeak_data_parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--alignments", action="store_true", help="Save Piper's phoneme durations alongside each WAV")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    def offline(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            raise RuntimeError("The listening trial uses local files only")
    sys.addaudithook(offline)
    import onnxruntime as ort
    from piper import PiperVoice

    ort.disable_telemetry_events()
    ort.set_seed(42)
    pairs = []
    for lang, (name, model_digest, config_oid, profile) in VOICES.items():
        model = args.models / (name + ".onnx")
        config = args.models / (name + ".onnx.json")
        with model.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != model_digest:
                raise ValueError(f"{name} model digest mismatch")
        raw = config.read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != config_oid:
            raise ValueError(f"{name} config digest mismatch")
        voice = PiperVoice.load(model, config_path=config, use_cuda=False, include_alignments=args.alignments)
        if voice.session.get_providers() != ["CPUExecutionProvider"]:
            raise ValueError("Expected ONNX CPU provider")
        if args.alignments and len(voice.session.get_outputs()) < 2:
            raise ValueError("Piper alignment output is unavailable; check the isolated ONNX installation")
        for idx, prompt in enumerate(PROMPTS[lang], 1):
            ident = f"{lang}-{idx}"
            neural = args.output / f"{ident}-piper.wav"
            baseline = args.output / f"{ident}-espeak.wav"
            with wave.open(str(neural), "wb") as track:
                alignments = voice.synthesize_wav(prompt, track, include_alignments=args.alignments)
            if args.alignments:
                write_alignment(neural, name, alignments)
            subprocess.run([str(args.espeak), f"--path={args.espeak_data_parent}", "--stdin", "-b", "1",
                            "-v", profile, "-s", "165", "-p", "50", "-w", str(baseline)],
                           input=prompt.encode(), check=True, timeout=30)
            pairs.append({"id": ident, "prompt": prompt})
    (args.output / "prompts.json").write_text(json.dumps(pairs, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
