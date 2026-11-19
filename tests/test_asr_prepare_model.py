"""S1.2c: the explicit prepare-model workflow (DECISIONS S1.2c-MODELS). Tiny fake models; no real download."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from asr_helpers import config
from factory import cli
from factory.backend.asr import models as models_mod
from factory.backend.asr import prepare_model as pm
from factory.backend.asr.backend import ModelInvalid, ModelNotPinned, ModelNotPrepared
from factory.backend.asr.config import ModelPin
from factory.backend.asr.models import MANIFEST_NAME, model_dir, validate_local_model

FILES = {"model.bin": b"weights" * 1000, "config.json": b'{"x": 1}', "tokenizer.json": b'{"model": {}}',
         "vocabulary.txt": b"a\nb\nc\n"}
TURBO_REPO = "dropbox-dash/faster-whisper-large-v3-turbo"


def make_pin(files: dict[str, bytes] = FILES, *, repo: str = "Org/fake-whisper", revision: str = "c" * 40) -> ModelPin:
    return ModelPin.model_validate({
        "repo": repo, "revision": revision, "license": "MIT",
        "files": {n: {"size_bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in files.items()}})


def source_dir(tmp_path: Path, files: dict[str, bytes] = FILES, name: str = "download") -> Path:
    src = tmp_path / name
    src.mkdir(parents=True)
    for file, data in files.items():
        (src / file).write_bytes(data)
    (src / "manifest.json").write_text('{"repo": "Evil/other"}', encoding="utf-8")   # a source manifest is ignored
    (src / "README.md").write_text("not pinned, never copied", encoding="utf-8")
    return src


def leftovers(models: Path) -> list[Path]:
    return [p for p in models.rglob("*") if pm.PARTIAL_MARK in p.name]


@pytest.fixture
def models(tmp_path) -> Path:
    return tmp_path / "models"


# -- --from-dir --------------------------------------------------------------------------------------------------


def test_a_verified_import_is_staged_validated_and_published_with_a_manifest(tmp_path, models):
    pin, src = make_pin(), source_dir(tmp_path)
    result = pm.prepare_from_dir("small", pin, models, src)
    target = model_dir(models, "small", pin)
    assert result.status == pm.PREPARED and result.model.directory == target and result.model.hashes_verified
    assert sorted(p.name for p in target.iterdir()) == sorted([*FILES, MANIFEST_NAME])      # pinned files only
    manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert (manifest["repo"], manifest["revision"], manifest["source"]) == (pin.repo, pin.revision, "directory")
    assert manifest["files"] == {n: {"size_bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
                                 for n, b in FILES.items()}
    assert validate_local_model("small", pin, models).identity() == result.model.identity()
    assert leftovers(models) == [] and sorted(p.name for p in src.iterdir()) == sorted([*FILES, "manifest.json",
                                                                                       "README.md"])


@pytest.mark.parametrize("damage,match", [
    ("hash", "sha256"),                        # same size, other bytes
    ("size", "size"),
    ("missing", "no file"),
    ("tokenizer", "tokenizer.json"),
])
def test_a_source_file_that_does_not_match_its_pin_publishes_nothing(tmp_path, models, damage, match):
    pin = make_pin()
    files = dict(FILES)
    if damage == "hash":
        files["model.bin"] = b"X" + FILES["model.bin"][1:]
    elif damage == "size":
        files["config.json"] = FILES["config.json"] + b" "
    elif damage == "missing":
        del files["vocabulary.txt"]
    elif damage == "tokenizer":
        del files["tokenizer.json"]
    with pytest.raises(ModelInvalid, match=match):
        pm.prepare_from_dir("small", pin, models, source_dir(tmp_path, files))
    assert not model_dir(models, "small", pin).exists() and leftovers(models) == []
    with pytest.raises(ModelNotPrepared):
        validate_local_model("small", pin, models)


def test_a_pin_without_a_tokenizer_is_refused_before_the_source_is_read(tmp_path, models):
    files = {n: b for n, b in FILES.items() if n != "tokenizer.json"}
    with pytest.raises(ModelNotPinned, match="tokenizer.json"):
        pm.prepare_from_dir("small", make_pin(files), models, tmp_path / "does-not-exist")
    assert not models.exists()


def test_turbo_without_its_preprocessor_config_is_refused(tmp_path, models):
    turbo = {**FILES, "vocabulary.json": b"{}"}
    del turbo["vocabulary.txt"]
    with pytest.raises(ModelNotPinned, match="preprocessor_config.json"):          # a pin that forgot it
        pm.prepare_from_dir("turbo", make_pin(turbo, repo=TURBO_REPO), models, source_dir(tmp_path, turbo))
    pinned = make_pin({**turbo, "preprocessor_config.json": b'{"feature_size": 128}'}, repo=TURBO_REPO)
    with pytest.raises(ModelInvalid, match="no file preprocessor_config.json"):    # a source that lacks it
        pm.prepare_from_dir("turbo", pinned, models, source_dir(tmp_path, turbo, "turbo-src"))
    assert not model_dir(models, "turbo", pinned).exists() and leftovers(models) == []


def test_the_shipped_turbo_pin_carries_its_preprocessor_config_and_both_pins_their_tokenizer():
    for role, pin in config().models.items():
        assert "tokenizer.json" in pin.files, role
    assert "preprocessor_config.json" in config().models["turbo"].files


def test_a_failure_after_the_files_were_staged_never_publishes_a_partial_model(tmp_path, models, monkeypatch):
    pin, src = make_pin(), source_dir(tmp_path)

    def broken(*a, **k):
        raise ModelInvalid("simulated failure after staging")

    monkeypatch.setattr(pm, "validate_model_directory", broken)
    with pytest.raises(ModelInvalid, match="simulated"):
        pm.prepare_from_dir("small", pin, models, src)
    assert not model_dir(models, "small", pin).exists() and leftovers(models) == []


def test_a_crash_leftover_staging_directory_is_never_visible_and_does_not_block_a_new_preparation(tmp_path, models):
    pin, src = make_pin(), source_dir(tmp_path)
    target = model_dir(models, "small", pin)
    leftover = target.parent / f".{target.name}{pm.PARTIAL_MARK}deadbeef"         # a killed earlier preparation
    shutil.copytree(src, leftover)
    with pytest.raises(ModelNotPrepared):
        validate_local_model("small", pin, models)
    assert pm.prepare_from_dir("small", pin, models, src).status == pm.PREPARED
    assert leftover.is_dir()                                                     # not ours to delete


def test_repeating_the_command_on_a_valid_target_is_a_no_op_that_reads_no_source(tmp_path, models):
    pin, src = make_pin(), source_dir(tmp_path)
    first = pm.prepare_from_dir("small", pin, models, src)
    stamp = (first.model.directory / MANIFEST_NAME).stat().st_mtime_ns
    shutil.rmtree(src)
    again = pm.prepare_from_dir("small", pin, models, src)                     # the source is gone: never opened
    assert again.status == pm.ALREADY_PREPARED and again.model.directory == first.model.directory
    assert (first.model.directory / MANIFEST_NAME).stat().st_mtime_ns == stamp
    hub = pm.prepare_from_hub("small", pin, models, transport=httpx.MockTransport(_no_network))
    assert hub.status == pm.ALREADY_PREPARED


def test_an_existing_invalid_target_is_refused_and_never_overwritten(tmp_path, models):
    pin, src = make_pin(), source_dir(tmp_path)
    pm.prepare_from_dir("small", pin, models, src)
    target = model_dir(models, "small", pin)
    (target / "model.bin").write_bytes(b"corrupt" * 1000)
    with pytest.raises(ModelInvalid, match="never overwritten"):
        pm.prepare_from_dir("small", pin, models, src)
    assert (target / "model.bin").read_bytes() == b"corrupt" * 1000 and leftovers(models) == []


def test_from_dir_never_touches_the_network(tmp_path, models, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("--from-dir must never use the network")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(pm.httpx, "Client", no_network)
    assert pm.prepare_from_dir("small", make_pin(), models, source_dir(tmp_path)).status == pm.PREPARED


def test_losing_a_publication_race_to_an_identical_model_counts_as_prepared(tmp_path, models, monkeypatch):
    pin, src = make_pin(), source_dir(tmp_path)
    winner = pm.prepare_from_dir("small", pin, tmp_path / "other-root", src).model.directory
    real = pm._publish

    def racing(staging, target):
        shutil.copytree(winner, target)                    # another preparation published first
        return real(staging, target)

    monkeypatch.setattr(pm, "_publish", racing)
    result = pm.prepare_from_dir("small", pin, models, src)
    assert result.status == pm.ALREADY_PREPARED and leftovers(models) == []
    assert validate_local_model("small", pin, models).hashes_verified


def test_two_concurrent_preparations_end_with_one_valid_model_and_no_leftovers(tmp_path, models):
    pin, src = make_pin(), source_dir(tmp_path)
    barrier, results, errors = threading.Barrier(2), [], []

    def run():
        barrier.wait()
        try:
            results.append(pm.prepare_from_dir("small", pin, models, src).status)
        except Exception as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == [] and pm.PREPARED in results and set(results) <= {pm.PREPARED, pm.ALREADY_PREPARED}
    assert validate_local_model("small", pin, models).hashes_verified and leftovers(models) == []


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows final-path lookup for a missing revision")
def test_prepare_small_while_another_import_creates_the_role_directory(tmp_path, models, monkeypatch):
    import ntpath

    pin, src = make_pin(), source_dir(tmp_path)
    target = models / "small" / pin.revision[:12]
    lookup_started, peer_staged, release_peer = threading.Event(), threading.Event(), threading.Event()
    caller = threading.current_thread()
    lookup, publish = ntpath._getfinalpathname, pm._publish

    def lookup_with_peer(name):
        try:
            return lookup(name)
        except FileNotFoundError:
            # Let the peer prepare its staging directory between the first Win32
            # miss and realpath's next lookup. Propagate the actual OS error.
            if threading.current_thread() is caller and Path(name) == target and not lookup_started.is_set():
                lookup_started.set()
                assert peer_staged.wait(15), "peer did not reach publication"
            raise

    def pause_peer_before_publish(staging, destination):
        if threading.current_thread() is not caller:
            peer_staged.set()
            assert release_peer.wait(15), "first importer did not finish"
        return publish(staging, destination)

    def prepare_peer():
        assert lookup_started.wait(15), "first importer did not look up the missing revision"
        return pm.prepare_from_dir("small", pin, models, src)

    monkeypatch.setattr(ntpath, "_getfinalpathname", lookup_with_peer)
    monkeypatch.setattr(pm, "_publish", pause_peer_before_publish)
    with ThreadPoolExecutor(max_workers=1) as pool:
        peer = pool.submit(prepare_peer)
        try:
            first = pm.prepare_from_dir("small", pin, models, src)
        finally:
            release_peer.set()
        assert first.status == pm.PREPARED
        assert peer.result(timeout=15).status == pm.ALREADY_PREPARED

    assert list(target.parent.iterdir()) == [target]
    assert validate_local_model("small", pin, models).hashes_verified
    assert leftovers(models) == []


# -- confinement: roles, links and junctions ------------------------------------------------------------------------


def _link(link: Path, target: Path, *, directory: bool = True) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link, target_is_directory=directory)
        return
    except (OSError, NotImplementedError):
        pass
    if directory and sys.platform == "win32":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False)
        if done.returncode == 0 and link.exists():
            return
    pytest.skip("this environment cannot create the link")


@pytest.mark.parametrize("role", ["../escape", "..\\escape", "C:\\Windows", "a/b", ".", ""])
def test_a_path_like_role_is_refused_before_anything_is_written(tmp_path, models, role):
    with pytest.raises(ModelInvalid, match="model role"):
        pm.prepare_from_dir(role, make_pin(), models, source_dir(tmp_path))
    assert not models.exists()


def test_a_role_directory_junction_out_of_the_models_root_is_refused_and_nothing_is_written_there(tmp_path, models):
    outside = tmp_path / "outside"
    outside.mkdir()
    _link(models / "small", outside)
    with pytest.raises(ModelInvalid, match="outside the models root"):
        pm.prepare_from_dir("small", make_pin(), models, source_dir(tmp_path))
    assert list(outside.iterdir()) == []


def test_a_target_directory_link_out_of_the_models_root_is_refused(tmp_path, models):
    pin = make_pin()
    outside = tmp_path / "outside"
    outside.mkdir()
    _link(models / "small" / pin.revision[:12], outside)
    with pytest.raises(ModelInvalid, match="outside the models root"):
        pm.prepare_from_dir("small", pin, models, source_dir(tmp_path))
    assert list(outside.iterdir()) == []


def test_a_source_file_link_out_of_the_source_directory_is_refused(tmp_path, models):
    src = source_dir(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "model.bin").write_bytes(FILES["model.bin"])                 # the right bytes, the wrong place
    (src / "model.bin").unlink()
    _link(src / "model.bin", elsewhere / "model.bin", directory=False)
    with pytest.raises(ModelInvalid, match="outside the source directory"):
        pm.prepare_from_dir("small", make_pin(), models, src)
    assert leftovers(models) == []


def test_a_source_directory_reached_through_a_junction_is_fine(tmp_path, models):
    real = source_dir(tmp_path)
    _link(tmp_path / "via-link", real)
    assert pm.prepare_from_dir("small", make_pin(), models, tmp_path / "via-link").status == pm.PREPARED


# -- the source file is judged by its open handle, never by a name that is reopened (Astra B, adjudicated) ---------


def test_a_source_file_is_judged_by_where_its_open_handle_is_not_by_its_name(tmp_path, models, monkeypatch):
    """Handle level, needs no link privilege: the NAME is inside the source, the opened object is reported outside."""
    real = models_mod._location_of

    def location(fd):
        found = real(fd)
        return tmp_path / "elsewhere" / found.name if found.name == "tokenizer.json" else found

    monkeypatch.setattr(models_mod, "_location_of", location)
    pin = make_pin()
    with pytest.raises(ModelInvalid, match="tokenizer.json resolves outside the source directory"):
        pm.prepare_from_dir("small", pin, models, source_dir(tmp_path))
    assert not model_dir(models, "small", pin).exists() and leftovers(models) == []


def test_a_source_directory_swapped_for_a_link_after_admission_cannot_lead_outside(tmp_path, models, monkeypatch):
    """The real race made deterministic: right after the root was admitted, the source directory is replaced by a
    junction (Windows; no privilege needed) or a symlink to a directory with the SAME bytes, so the pinned size and
    sha256 would accept them: only the handle-level confinement can refuse."""
    pin, src = make_pin(), source_dir(tmp_path)
    outside = source_dir(tmp_path, name="outside")
    real, swapped = pm.open_for_reading, []

    def swap_then_open(path):
        if not swapped:
            src.rename(tmp_path / "admitted-original")
            _link(src, outside)
            swapped.append(path)
        return real(path)

    monkeypatch.setattr(pm, "open_for_reading", swap_then_open)
    with pytest.raises(ModelInvalid, match="resolves outside the source directory"):
        pm.prepare_from_dir("small", pin, models, src)
    assert swapped and not model_dir(models, "small", pin).exists() and leftovers(models) == []
    assert sorted(p.name for p in outside.iterdir()) == sorted([*FILES, "manifest.json", "README.md"])   # untouched


def test_size_hash_and_copy_come_from_the_one_opened_object_even_if_its_name_changes(tmp_path, models, monkeypatch):
    """Once a file is opened, that object is what is checked and copied. Replacing its NAME afterwards (Windows
    refuses while the handle is open; POSIX allows it) never changes the size seen or the bytes copied."""
    pin, src = make_pin(), source_dir(tmp_path)
    impostor = tmp_path / "impostor.bin"
    impostor.write_bytes(b"impostor" * 10)                   # another size and other bytes
    real, outcome = pm.open_for_reading, {}

    def open_then_swap(path):
        opened = real(path)
        if path.name == "model.bin":
            try:
                os.replace(impostor, path)
                outcome["name_swapped"] = True
            except PermissionError:                           # Windows: the open handle pins the name
                outcome["name_swapped"] = False
        return opened

    monkeypatch.setattr(pm, "open_for_reading", open_then_swap)
    result = pm.prepare_from_dir("small", pin, models, src)
    assert result.status == pm.PREPARED and "name_swapped" in outcome
    assert (result.model.directory / "model.bin").read_bytes() == FILES["model.bin"]   # the opened object's bytes
    if outcome["name_swapped"]:
        assert (src / "model.bin").read_bytes() == b"impostor" * 10   # the name moved on; the copy did not follow it
    assert validate_local_model("small", pin, models).hashes_verified and leftovers(models) == []


# -- --download (a mocked Hub; never the real network) -------------------------------------------------------------


def _no_network(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"no request expected, got {request.url}")


class Hub:
    """A fake Hub: /<repo>/resolve/<revision>/<file> redirects to an HTTPS CDN URL that serves the bytes."""

    def __init__(self, files: dict[str, bytes], pin: ModelPin, *, body=None, status=200, cdn="https://cdn.example",
                 chunked=False) -> None:
        self.files, self.pin, self.body, self.status, self.cdn = files, pin, body or {}, status, cdn
        self.chunked = chunked                    # stream the body without a Content-Length
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        prefix = f"/{self.pin.repo}/resolve/{self.pin.revision}/"
        if request.url.host == "huggingface.co" and request.url.path.startswith(prefix):
            name = request.url.path[len(prefix):]
            return httpx.Response(302, headers={"Location": f"{self.cdn}/blobs/{name}"})
        if request.url.path.startswith("/blobs/"):
            name = request.url.path[len("/blobs/"):]
            if self.status != 200:
                return httpx.Response(self.status)
            data = self.body.get(name, self.files[name])
            if self.chunked:
                return httpx.Response(200, content=iter([data[i:i + 1000] for i in range(0, len(data), 1000)]))
            return httpx.Response(200, content=data)
        return httpx.Response(404)


def test_the_network_mode_fetches_exactly_the_pinned_files_of_the_pinned_revision_over_https(tmp_path, models):
    pin = make_pin()
    hub = Hub(FILES, pin)
    result = pm.prepare_from_hub("small", pin, models, transport=httpx.MockTransport(hub))
    assert result.status == pm.PREPARED and validate_local_model("small", pin, models).hashes_verified
    first_hops = [str(r.url) for r in hub.requests if r.url.host == "huggingface.co"]
    assert sorted(first_hops) == sorted(f"https://huggingface.co/{pin.repo}/resolve/{pin.revision}/{n}" for n in FILES)
    assert all(r.url.scheme == "https" for r in hub.requests)
    assert all("authorization" not in r.headers for r in hub.requests)          # no credentials, ever
    assert all(r.headers.get("accept-encoding") == "identity" for r in hub.requests)
    manifest = json.loads((result.model.directory / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["source"] == "hub"


@pytest.mark.parametrize("case,error,match", [
    ("http_redirect", pm.ModelDownloadFailed, "non-HTTPS"),
    ("not_found", pm.ModelDownloadFailed, "HTTP 404"),
    ("too_large_declared", ModelInvalid, "another size"),                 # Content-Length says so up front
    ("too_large_streamed", ModelInvalid, "larger than its pinned size"),   # no length: cut off while streaming
    ("short_streamed", ModelInvalid, "wrong size"),
    ("wrong_bytes", ModelInvalid, "sha256"),
])
def test_a_download_that_is_not_exactly_the_pin_publishes_nothing(tmp_path, models, case, error, match):
    pin = make_pin()
    kwargs = {"http_redirect": {"cdn": "http://cdn.example"}, "not_found": {"status": 404},
              "too_large_declared": {"body": {"model.bin": FILES["model.bin"] + b"more"}},
              "too_large_streamed": {"body": {"model.bin": FILES["model.bin"] + b"more"}, "chunked": True},
              "short_streamed": {"body": {"model.bin": FILES["model.bin"][:-1]}, "chunked": True},
              "wrong_bytes": {"body": {"model.bin": b"Y" + FILES["model.bin"][1:]}}}[case]
    with pytest.raises(error, match=match):
        pm.prepare_from_hub("small", pin, models, transport=httpx.MockTransport(Hub(FILES, pin, **kwargs)))
    assert not model_dir(models, "small", pin).exists() and leftovers(models) == []


def test_a_transport_error_is_a_download_failure_not_a_crash(tmp_path, models):
    def down(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(pm.ModelDownloadFailed, match="ConnectError"):
        pm.prepare_from_hub("small", make_pin(), models, transport=httpx.MockTransport(down))
    assert leftovers(models) == []


# -- the CLI ---------------------------------------------------------------------------------------------------------


def test_the_cli_requires_an_explicit_source_and_a_pinned_role(settings, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    with pytest.raises(SystemExit):
        cli.main(["asr", "prepare-model", "small"])                          # neither --from-dir nor --download
    with pytest.raises(SystemExit):
        cli.main(["asr", "prepare-model", "small", "--from-dir", "x", "--download"])
    assert cli.main(["asr", "prepare-model", "nope", "--from-dir", "x"]) == 2


def test_the_cli_reports_a_refused_import_and_publishes_nothing(settings, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli.main(["asr", "prepare-model", "small", "--from-dir", str(empty)]) == 1
    assert "MODEL_INVALID" in capsys.readouterr().err
    assert not model_dir(settings.asr_models_dir, "small", config().models["small"]).exists()
    assert leftovers(settings.asr_models_dir) == []
