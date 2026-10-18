"""S1.2a: configs/asr.toml, model pins and local-model validation (S1 plan AR-2, DECISIONS ASR-PKG-01)."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from asr_helpers import ROOT, config
from factory.backend.asr.backend import ModelInvalid, ModelNotPinned, ModelNotPrepared
from factory.backend.asr.config import MODEL_ROLE_PATTERN, AsrConfig, ModelPin, is_model_role, load_asr_config
from factory.backend.asr.models import MANIFEST_NAME, model_dir, validate_local_model
from factory.backend.settings import Settings

TOML = ROOT / "configs" / "asr.toml"


def test_the_shipped_config_loads_and_pins_the_approved_models():
    cfg = config()
    assert cfg.models["turbo"].repo == "dropbox-dash/faster-whisper-large-v3-turbo"
    assert cfg.models["turbo"].revision == "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
    assert cfg.models["turbo"].files["model.bin"].size_bytes == 1_617_884_929
    assert cfg.models["small"].repo == "Systran/faster-whisper-small"
    assert cfg.models["small"].revision == "536b0662742c02347bc0e980a01041f333bce120"
    assert (cfg.decode.beam_size, cfg.decode.word_timestamps, cfg.decode.vad_filter) == (5, True, True)
    p = cfg.profiles
    assert (p["GPU_TURBO_FP16"].model, p["GPU_TURBO_FP16"].device, p["GPU_TURBO_FP16"].compute_type) == \
        ("turbo", "GPU", "float16")
    assert (p["GPU_SMALL_FP16"].model, p["GPU_SMALL_FP16"].device, p["GPU_SMALL_FP16"].compute_type) == \
        ("small", "GPU", "float16")
    assert (p["CPU_SMALL_INT8"].model, p["CPU_SMALL_INT8"].device, p["CPU_SMALL_INT8"].compute_type) == \
        ("small", "CPU", "int8")
    assert [cfg.defaults.gpu, cfg.defaults.cpu] == ["GPU_TURBO_FP16", "CPU_SMALL_INT8"]
    assert p["GPU_TURBO_FP16"].fallback == "GPU_SMALL_FP16" and p["GPU_SMALL_FP16"].fallback == "CPU_SMALL_INT8"
    assert p["CPU_SMALL_INT8"].fallback is None


def test_the_shipped_pins_are_incomplete_until_prepare_model_records_every_hash():
    cfg = config()
    assert not cfg.models["turbo"].complete and not cfg.models["small"].complete


def _toml_with(tmp_path: Path, old: str, new: str) -> Path:
    text = TOML.read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "asr.toml"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return path


@pytest.mark.parametrize("old,new", [
    ('beam_size = 5', 'beam_size = 5\nsurprise = 1'),                                    # unknown key
    ('fallback = "CPU_SMALL_INT8"', 'fallback = "GPU_TURBO_FP16"'),                       # the chain loops
    ('fallback = "GPU_SMALL_FP16"', 'fallback = "NOPE"'),                                 # unknown fallback
    ('est_vram_mb = 2560\n', ''),                                                          # a GPU profile needs it
    ('gpu = "GPU_TURBO_FP16"', 'gpu = "CPU_SMALL_INT8"'),                                  # wrong device default
    ('revision = "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"', 'revision = "main"'),       # a branch is not a pin
    ('coverage_threshold = 0.20', 'coverage_threshold = 0.0'),
])
def test_an_invalid_config_is_refused(tmp_path, old, new):
    with pytest.raises((ValidationError, ValueError)):
        load_asr_config(_toml_with(tmp_path, old, new))


def test_identity_covers_output_affecting_fields_only():
    cfg = config()
    base = cfg.identity()
    assert "limits" not in base and "profiles" not in base and "models" not in base and "defaults" not in base
    cheap = cfg.model_copy(update={"limits": cfg.limits.model_copy(update={"gpu_probe_ttl_s": 1.0}),
                                   "profiles": {**cfg.profiles, "GPU_TURBO_FP16": cfg.profiles["GPU_TURBO_FP16"]
                                                .model_copy(update={"est_vram_mb": 1})}})
    assert cheap.identity() == base
    changed = cfg.model_copy(update={"g12": cfg.g12.model_copy(update={"padding_ms": 300})})
    assert changed.identity() != base
    json.dumps(base)                                                                    # plain JSON


def test_models_dir_is_under_the_data_dir():
    assert Settings().asr_models_dir == Settings().data_dir / "models" / "asr"


# -- local model validation (no network, no download) ---------------------------------------------------


def _pin(files: dict[str, bytes], repo="Org/model") -> ModelPin:
    return ModelPin.model_validate({
        "repo": repo, "revision": "a" * 40, "license": "MIT",
        "files": {n: {"size_bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in files.items()}})


def _prepare(tmp_path: Path, files: dict[str, bytes], pin: ModelPin | None = None) -> tuple[ModelPin, Path]:
    pin = pin or _pin(files)
    directory = model_dir(tmp_path, "small", pin)
    directory.mkdir(parents=True)
    for name, data in files.items():
        (directory / name).write_bytes(data)
    manifest = {"repo": pin.repo, "revision": pin.revision,
                "files": {n: {"size_bytes": f.size_bytes, "sha256": f.sha256} for n, f in pin.files.items()}}
    (directory / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return pin, directory


FILES = {"model.bin": b"weights" * 100, "config.json": b"{}"}


def test_a_prepared_model_validates_and_reports_its_identity(tmp_path, monkeypatch):
    pin, directory = _prepare(tmp_path, FILES)

    def no_network(*a, **k):
        raise AssertionError("model validation must never use the network")

    monkeypatch.setattr(socket, "socket", no_network)
    model = validate_local_model("small", pin, tmp_path)                                 # the default verifies hashes
    assert model.directory == directory and model.hashes_verified is True
    ident = model.identity()
    assert ident["repo"] == "Org/model" and ident["revision"] == "a" * 40 and ident["hashes_verified"] is True
    assert ident["model_bin_sha256"] == hashlib.sha256(FILES["model.bin"]).hexdigest()
    assert len(ident["files_sha256"]) == 64


def test_the_directory_is_named_by_role_and_revision_prefix(tmp_path):
    pin = _pin(FILES)
    assert model_dir(tmp_path, "turbo", pin) == tmp_path / "turbo" / ("a" * 12)


def test_an_unpinned_model_is_refused_before_anything_is_read(tmp_path):
    with pytest.raises(ModelNotPinned):
        validate_local_model("turbo", config().models["turbo"], tmp_path)
    with pytest.raises(ModelNotPinned):
        validate_local_model("x", ModelPin.model_validate({"repo": "O/m", "revision": "b" * 40, "license": "MIT"}),
                             tmp_path)


def test_a_model_that_was_not_prepared_is_not_downloaded(tmp_path):
    with pytest.raises(ModelNotPrepared, match="nothing is downloaded"):
        validate_local_model("small", _pin(FILES), tmp_path)
    pin, directory = _prepare(tmp_path, FILES)
    (directory / MANIFEST_NAME).unlink()
    with pytest.raises(ModelNotPrepared):
        validate_local_model("small", pin, tmp_path)


@pytest.mark.parametrize("damage", ["missing_file", "wrong_size", "wrong_revision", "wrong_repo", "bad_manifest",
                                    "manifest_table", "not_json"])
def test_a_damaged_local_model_is_invalid(tmp_path, damage):
    pin, directory = _prepare(tmp_path, FILES)
    manifest_path = directory / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if damage == "missing_file":
        (directory / "config.json").unlink()
    elif damage == "wrong_size":
        (directory / "model.bin").write_bytes(b"short")
    elif damage == "wrong_revision":
        manifest["revision"] = "c" * 40
    elif damage == "wrong_repo":
        manifest["repo"] = "Other/model"
    elif damage == "manifest_table":
        manifest["files"]["model.bin"]["sha256"] = "0" * 64
    elif damage == "bad_manifest":
        manifest = ["not", "an", "object"]
    if damage == "not_json":
        manifest_path.write_text("{", encoding="utf-8")
    else:
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ModelInvalid):
        validate_local_model("small", pin, tmp_path)


def test_same_size_corruption_is_rejected_by_the_default_call(tmp_path):
    """Secure by default (explicit contract change after the S1.2a review): size alone never makes a pinned
    model valid. This replaces the earlier assertion that the default call passed on size alone."""
    pin, directory = _prepare(tmp_path, FILES)
    data = bytearray(FILES["model.bin"])
    data[0] ^= 0xFF
    (directory / "model.bin").write_bytes(bytes(data))
    with pytest.raises(ModelInvalid, match="sha256"):
        validate_local_model("small", pin, tmp_path)
    with pytest.raises(ModelInvalid, match="sha256"):
        validate_local_model("small", pin, tmp_path, verify_hashes=True)


def test_an_explicit_size_only_inspection_is_flagged_and_claims_no_integrity_hash(tmp_path):
    pin, directory = _prepare(tmp_path, FILES)
    data = bytearray(FILES["model.bin"])
    data[0] ^= 0xFF
    (directory / "model.bin").write_bytes(bytes(data))
    inspected = validate_local_model("small", pin, tmp_path, verify_hashes=False)        # tooling only, never runtime
    assert inspected.hashes_verified is False
    ident = inspected.identity()
    assert ident["hashes_verified"] is False and ident["model_bin_sha256"] is None and ident["files_sha256"] is None
    assert ident["repo"] == "Org/model" and ident["revision"] == "a" * 40


def test_a_verified_model_identity_carries_the_hashes_checked_against_the_disk(tmp_path):
    pin, _ = _prepare(tmp_path, FILES)
    ident = validate_local_model("small", pin, tmp_path).identity()
    assert ident["hashes_verified"] is True
    assert ident["model_bin_sha256"] == hashlib.sha256(FILES["model.bin"]).hexdigest()
    assert len(ident["files_sha256"]) == 64


def test_shipped_incomplete_pins_still_fail_with_model_not_pinned_by_default(tmp_path):
    for role, pin in config().models.items():
        assert not pin.complete
        with pytest.raises(ModelNotPinned):
            validate_local_model(role, pin, tmp_path)


# -- model role syntax and path confinement ------------------------------------------------------------

BAD_ROLES = ["../../outside", "..\\..\\outside", "C:\\Windows", "C:/Windows", "\\\\server\\share\\x", "a/b", "a\\b",
             "..", ".", "", " ", "Upper", "a b", "a.b", "-lead", "_lead", "x" * 33, "role\n", "role\x00", "\u0430\u0431"]


@pytest.mark.parametrize("role", BAD_ROLES)
def test_a_path_like_or_malformed_role_is_rejected_everywhere(tmp_path, role):
    pin, _ = _prepare(tmp_path, FILES)
    assert not is_model_role(role)
    with pytest.raises(ModelInvalid, match="model role"):
        model_dir(tmp_path, role, pin)
    with pytest.raises(ModelInvalid, match="model role"):
        validate_local_model(role, pin, tmp_path)


@pytest.mark.parametrize("role", ["whisper_turbo", "small", "turbo", "a", "0", "x" * 32, "a-b_c9"])
def test_a_plain_role_is_accepted_and_stays_under_the_root(tmp_path, role):
    pin = _pin(FILES)
    assert is_model_role(role)
    directory = model_dir(tmp_path, role, pin)
    assert directory == tmp_path / role / ("a" * 12)
    assert directory.resolve().is_relative_to(tmp_path.resolve())


def test_a_valid_role_validates_a_prepared_model(tmp_path):
    pin = _pin(FILES)
    directory = model_dir(tmp_path, "whisper_turbo", pin)
    directory.mkdir(parents=True)
    for name, data in FILES.items():
        (directory / name).write_bytes(data)
    (directory / MANIFEST_NAME).write_text(json.dumps({"repo": pin.repo, "revision": pin.revision, "files": {
        n: {"size_bytes": f.size_bytes, "sha256": f.sha256} for n, f in pin.files.items()}}), encoding="utf-8")
    assert validate_local_model("whisper_turbo", pin, tmp_path).hashes_verified is True


def test_non_string_roles_are_not_roles():
    for value in (None, 1, b"small", ["small"], Path("small")):
        assert not is_model_role(value)
    assert MODEL_ROLE_PATTERN == r"^[a-z0-9][a-z0-9_-]{0,31}$"


def _text_with(old: str, new: str) -> str:
    text = TOML.read_text(encoding="utf-8")
    assert old in text
    return text.replace(old, new)


@pytest.mark.parametrize("bad", ["../../x", "..\\\\..\\\\x", "C:\\\\Windows", "a/b", "Upper", "", "x" * 33])
def test_the_config_refuses_a_bad_model_key_and_a_bad_profile_model(tmp_path, bad):
    key_text = (_text_with("[models.turbo]", f'[models."{bad}"]')
                .replace("[models.turbo.files", f'[models."{bad}".files').replace('model = "turbo"', f'model = "{bad}"'))
    path = tmp_path / "key.toml"
    path.write_text(key_text, encoding="utf-8")
    with pytest.raises((ValidationError, ValueError), match="model role"):
        load_asr_config(path)
    profile_only = tmp_path / "profile.toml"
    profile_only.write_text(_text_with('model = "turbo"', f'model = "{bad}"'), encoding="utf-8")
    with pytest.raises((ValidationError, ValueError), match="model role"):
        load_asr_config(profile_only)


def test_the_shipped_config_uses_only_valid_roles():
    cfg = config()
    assert all(is_model_role(r) for r in cfg.models) and all(is_model_role(p.model) for p in cfg.profiles.values())


def _link(link: Path, target: Path) -> None:
    """A directory symlink, or a Windows junction (no privilege needed); skip only when neither can be made."""
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False)
        if done.returncode == 0 and link.exists():
            return
    pytest.skip("this environment cannot create a symlink or junction")


def test_a_model_directory_link_that_resolves_outside_the_root_is_rejected(tmp_path):
    pin = _pin(FILES)
    root = tmp_path / "root"
    outside = tmp_path / "outside" / ("a" * 12)
    outside.mkdir(parents=True)
    for name, data in FILES.items():
        (outside / name).write_bytes(data)
    (outside / MANIFEST_NAME).write_text(json.dumps({"repo": pin.repo, "revision": pin.revision, "files": {
        n: {"size_bytes": f.size_bytes, "sha256": f.sha256} for n, f in pin.files.items()}}), encoding="utf-8")
    _link(root / "small" / ("a" * 12), outside)
    with pytest.raises(ModelInvalid, match="outside"):
        model_dir(root, "small", pin)
    with pytest.raises(ModelInvalid, match="outside"):
        validate_local_model("small", pin, root)


def test_a_file_link_that_resolves_outside_the_model_directory_is_rejected(tmp_path):
    pin, directory = _prepare(tmp_path / "root", FILES)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "model.bin").write_bytes(FILES["model.bin"])                           # same bytes, same hash
    (directory / "model.bin").unlink()
    try:
        os.symlink(outside / "model.bin", directory / "model.bin")
    except (OSError, NotImplementedError):
        pytest.skip("this environment cannot create a file symlink")
    with pytest.raises(ModelInvalid, match="outside"):
        validate_local_model("small", pin, tmp_path / "root")


def test_a_pinned_file_name_cannot_escape_the_model_directory(tmp_path):
    pin = ModelPin.model_validate({"repo": "O/m", "revision": "d" * 40, "license": "MIT",
                                   "files": {"../evil.bin": {"size_bytes": 1, "sha256": "e" * 64}}})
    with pytest.raises(ModelInvalid, match="plain file name"):
        validate_local_model("small", pin, tmp_path)


def test_cancellation_is_checked_while_hashing(tmp_path):
    pin, _ = _prepare(tmp_path, FILES)
    calls = []

    def check():
        calls.append(1)
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        validate_local_model("small", pin, tmp_path, verify_hashes=True, check=check)
    assert calls


def test_the_asr_foundation_imports_without_any_heavy_runtime():
    code = ("import sys\n"
            "import factory.backend.asr.config, factory.backend.asr.models, factory.backend.asr.backend\n"
            "import factory.backend.asr.words, factory.backend.asr.coverage, factory.backend.asr.transcript\n"
            "import factory.backend.asr.device, factory.backend.asr.snapshot, factory.backend.pipeline.transition\n"
            "heavy = [m for m in ('faster_whisper','ctranslate2','onnxruntime','av','numpy','torch','nvidia','huggingface_hub') if m in sys.modules]\n"
            "assert not heavy, heavy\n")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr


def test_config_type_is_exported():
    assert isinstance(config(), AsrConfig)
