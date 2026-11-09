"""Synthetic local model bytes for activation integrity tests; never usable ASR weights."""
from pathlib import Path
import hashlib
import re
import shutil

from factory.backend.asr.config import load_asr_config
from factory.backend.asr.prepare_model import prepare_from_dir

ROOT = Path(__file__).resolve().parent.parent
TINY = {                                                  # tiny stand-ins, pinned by size and sha256 like the real ones
    "small": {"config.json": b'{"tiny": "small"}', "model.bin": b"small-weights", "tokenizer.json": b"{}",
              "vocabulary.txt": b"a\nb\n"},
    "turbo": {"config.json": b'{"tiny": "turbo"}', "model.bin": b"turbo-weights", "preprocessor_config.json": b"{}",
              "tokenizer.json": b"{}", "vocabulary.json": b"[]"},
}


def tiny_configs(dst: Path) -> Path:
    shutil.copytree(ROOT / "configs", dst)
    toml = (dst / "asr.toml").read_text(encoding="utf-8")
    for role, files in TINY.items():
        for name, data in files.items():
            block = re.compile(rf'(\[models\.{role}\.files\."{re.escape(name)}"\]\r?\nsize_bytes = )\d+'
                               rf'(\r?\nsha256 = ")[0-9a-f]{{64}}(")')
            toml, n = block.subn(rf"\g<1>{len(data)}\g<2>{hashlib.sha256(data).hexdigest()}\g<3>", toml)
            assert n == 1, (role, name)
    (dst / "asr.toml").write_text(toml, encoding="utf-8")
    return dst



def activation_settings(settings, directory):
    configured = settings.model_copy(update={"configs_dir": tiny_configs(directory / "configs")})
    config = load_asr_config(configured.configs_dir / "asr.toml")
    for role, files in TINY.items():
        source = directory / "model-src" / role
        source.mkdir(parents=True)
        for name, data in files.items():
            (source / name).write_bytes(data)
        prepare_from_dir(role, config.models[role], configured.asr_models_dir, source)
    return configured
