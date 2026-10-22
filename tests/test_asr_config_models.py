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
from factory.backend.asr.models import (
    MANIFEST_NAME,
    missing_required,
    model_dir,
    open_for_reading,
    opened_within,
    validate_local_model,
    validate_model_directory,
)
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


# The pins measured from the pinned revisions in the S1.2c preflight (DECISIONS S1.2c-MODELS). Until S1.2c the
# shipped pins were incomplete on purpose; this replaces the S1.2a assertion that they were.
SHIPPED = {
    "small": {
        "config.json": (2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        "model.bin": (483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        "tokenizer.json": (2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        "vocabulary.txt": (459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    },
    "turbo": {
        "config.json": (2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
        "model.bin": (1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        "preprocessor_config.json": (340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        "tokenizer.json": (2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        "vocabulary.json": (1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    },
}


def test_the_shipped_pins_are_complete_with_exactly_the_preflight_files_sizes_and_hashes():
    cfg = config()
    assert set(cfg.models) == set(SHIPPED)
    for role, files in SHIPPED.items():
        pin = cfg.models[role]
        assert pin.complete and missing_required(pin) == []
        assert {n: (f.size_bytes, f.sha256) for n, f in pin.files.items()} == files
    assert "preprocessor_config.json" not in cfg.models["small"].files       # small uses faster-whisper's 80-mel default


def test_the_probe_profile_is_the_gpu_fallback_small_float16():
    cfg = config()
    assert cfg.defaults.probe == "GPU_SMALL_FP16"
    probe = cfg.profile(cfg.defaults.probe)
    assert (probe.model, probe.device, probe.compute_type) == ("small", "GPU", "float16")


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
    ('probe = "GPU_SMALL_FP16"', 'probe = "CPU_SMALL_INT8"'),                              # the probe runs on the GPU
    ('probe = "GPU_SMALL_FP16"', 'probe = "NOPE"'),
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


# The smallest file set the S1.2c contract accepts (models.missing_required): before S1.2c this was model.bin and
# config.json only; tokenizer.json and a vocabulary are now required of every pinned model.
FILES = {"model.bin": b"weights" * 100, "config.json": b"{}", "tokenizer.json": b'{"model": {}}',
         "vocabulary.txt": b"a\nb\n"}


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


def _without(pin: ModelPin, name: str, field: str) -> ModelPin:
    files = {n: f.model_dump() for n, f in pin.files.items()}
    files[name][field] = None
    return ModelPin.model_validate({**pin.model_dump(), "files": files})


def test_an_unpinned_model_is_refused_before_anything_is_read(tmp_path):
    # The shipped turbo pin served as the incomplete example until S1.2c completed it; the same pin with one
    # hash removed is the example now.
    with pytest.raises(ModelNotPinned):
        validate_local_model("turbo", _without(config().models["turbo"], "model.bin", "sha256"), tmp_path)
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


def test_a_shipped_pin_missing_any_size_or_hash_still_fails_with_model_not_pinned(tmp_path):
    # Replaces "shipped incomplete pins fail": the shipped pins are complete since S1.2c, so every way of making
    # one incomplete again is checked instead.
    for role, pin in config().models.items():
        for name in pin.files:
            for field in ("size_bytes", "sha256"):
                broken = _without(pin, name, field)
                assert not broken.complete
                with pytest.raises(ModelNotPinned):
                    validate_local_model(role, broken, tmp_path)


def test_a_complete_shipped_pin_without_a_prepared_model_is_not_prepared_and_not_downloaded(tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("model validation must never use the network")

    monkeypatch.setattr(socket, "socket", no_network)
    for role, pin in config().models.items():
        with pytest.raises(ModelNotPrepared, match="nothing is downloaded"):
            validate_local_model(role, pin, tmp_path)


# -- the files a pinned model must carry (S1.2c) -----------------------------------------------------------------


def _pin_of(names: list[str], repo: str = "Org/model") -> ModelPin:
    return _pin({name: FILES.get(name, b"x") for name in names}, repo=repo)


@pytest.mark.parametrize("names,missing", [
    (["model.bin", "config.json", "vocabulary.txt"], "tokenizer.json"),     # faster-whisper would fetch a tokenizer
    (["config.json", "tokenizer.json", "vocabulary.txt"], "model.bin"),
    (["model.bin", "tokenizer.json", "vocabulary.txt"], "config.json"),
    (["model.bin", "config.json", "tokenizer.json"], "vocabulary"),
])
def test_a_pin_without_a_file_the_runtime_needs_is_not_pinned(tmp_path, names, missing):
    pin = _pin_of(names)
    assert pin.complete and missing in " ".join(missing_required(pin))
    with pytest.raises(ModelNotPinned, match=missing):
        validate_local_model("small", pin, tmp_path)


def test_turbo_needs_its_preprocessor_config_and_small_does_not(tmp_path):
    turbo_repo = config().models["turbo"].repo
    base = ["model.bin", "config.json", "tokenizer.json", "vocabulary.json"]
    without = _pin_of(base, repo=turbo_repo)
    assert missing_required(without) == ["preprocessor_config.json"]
    with pytest.raises(ModelNotPinned, match="preprocessor_config.json"):
        validate_local_model("turbo", without, tmp_path)
    assert missing_required(_pin_of([*base, "preprocessor_config.json"], repo=turbo_repo)) == []
    assert missing_required(_pin_of(base, repo=config().models["small"].repo)) == []


def test_the_manifest_name_cannot_be_a_pinned_model_file(tmp_path):
    pin = _pin({**FILES, MANIFEST_NAME: b"{}"})
    with pytest.raises(ModelInvalid, match="preparation record"):
        validate_local_model("small", pin, tmp_path)


@pytest.mark.parametrize("planted", ["preprocessor_config.json", "extra.bin", "manifest.json.tmp"])
def test_an_unpinned_entry_in_the_model_directory_is_refused(tmp_path, planted):
    """Only pinned files: e.g. a planted preprocessor_config.json would change the features of the small model."""
    pin, directory = _prepare(tmp_path, FILES)
    (directory / planted).write_bytes(b"{}")
    with pytest.raises(ModelInvalid, match="unpinned"):
        validate_local_model("small", pin, tmp_path)
    (directory / planted).unlink()
    (directory / "sub").mkdir()
    with pytest.raises(ModelInvalid, match="unpinned"):
        validate_local_model("small", pin, tmp_path)


def test_validate_model_directory_applies_the_same_checks_to_any_directory(tmp_path):
    pin, directory = _prepare(tmp_path, FILES)
    staging = tmp_path / "elsewhere" / "staging"
    staging.parent.mkdir()
    directory.rename(staging)
    model = validate_model_directory("small", pin, staging)
    assert model.directory == staging and model.hashes_verified
    (staging / "model.bin").write_bytes(b"x" * len(FILES["model.bin"]))
    with pytest.raises(ModelInvalid, match="sha256"):
        validate_model_directory("small", pin, staging)
    with pytest.raises(ModelNotPrepared):
        validate_local_model("small", pin, tmp_path)                       # the published location is empty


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


# -- the handle-level form of the confinement rule (S1.2c; prepare-model reads its source through it) -------------


def test_open_for_reading_describes_the_object_it_opened(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "model.bin").write_bytes(b"weights")
    opened = open_for_reading(root / "model.bin")
    with opened.file as fh:
        assert opened.regular and opened.size == 7 and fh.read() == b"weights"
        assert opened.location == (root / "model.bin").resolve()
        assert opened_within(opened, root.resolve()) and not opened_within(opened, (tmp_path / "other").resolve())


def test_opened_within_judges_where_the_handle_is_not_the_name_it_was_opened_by(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "model.bin").write_bytes(b"x")
    root = tmp_path / "root"
    _link(root / "linked", outside)                          # a junction on Windows: no privilege needed
    opened = open_for_reading(root / "linked" / "model.bin")  # the name is under root ...
    with opened.file:
        assert opened.location == (outside / "model.bin").resolve()      # ... the opened object is not
        assert not opened_within(opened, root.resolve())


def test_a_directory_is_never_an_opened_regular_file(tmp_path):
    try:
        opened = open_for_reading(tmp_path)
    except OSError:                                           # Windows refuses to open a directory this way
        return
    with opened.file:                                         # POSIX opens it: it is not a regular file
        assert not opened.regular and not opened_within(opened, tmp_path.parent.resolve())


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
            "import factory.backend.asr.gpu_runtime, factory.backend.asr.prepare_model\n"
            "heavy = [m for m in ('faster_whisper','ctranslate2','onnxruntime','av','numpy','torch','nvidia','huggingface_hub') if m in sys.modules]\n"
            "assert not heavy, heavy\n")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr


def test_config_type_is_exported():
    assert isinstance(config(), AsrConfig)
