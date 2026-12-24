"""Synthetic public fixtures. No registry, server, lease or application settings are changed."""
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from factory.backend.ai.contract import ModelRef
from factory.backend.ai.registry import ProviderRegistry
from factory.backend.ai.roles import CatalogEntry
from factory.backend.core.gpu import DeviceQuery, GpuInfo
from factory.backend.workers.gpu_lock import ACQUIRED, BUSY, RECOVERING, VRAM_LOW
from model_advisor import MIB, LocalProfile, Snapshot, advise

# The only instances registered for this probe are names with no executable methods.
REGISTRY = ProviderRegistry([SimpleNamespace(instance_id=k) for k in ("llamacpp", "ollama", "remote")])
ENTRY = CatalogEntry(ModelRef("llamacpp", "demo-only"), "Demo", ("text",), True, 8192)
MODEL = LocalProfile(ENTRY, 4096*MIB, 128*1024, 0, 2048, 512*MIB, 1024*MIB, True, True)
GPU = GpuInfo("Fixture", "test", 8192, 1024, 7168)
HOST = Snapshot((DeviceQuery(True, GPU),), 8192*MIB, 6656*MIB, 7168*MIB, 512, ACQUIRED)
LOADED = replace(HOST, devices=(DeviceQuery(True, replace(GPU, used_mb=6144, free_mb=2048)),),
                 ollama_resident_bytes=5120*MIB)


def run(p=MODEL, s=HOST, task="script", tokens=2048):
    result = advise(REGISTRY, p, s, task=task, tokens=tokens)
    assert result["can_start"] is False
    return result


def examples():
    return {"demo_only": True, "cases": {
        "one_card": run(),
        "resident": run(s=LOADED),
        "two_cards": run(replace(MODEL, weights_bytes=9216*MIB), replace(HOST, devices=HOST.devices*2)),
        "missing_usage": run(s=replace(HOST, devices=(DeviceQuery(None),))),
        "runtime_limit": run(tokens=4096),
    }}


def test_golden_cases():
    data = examples()["cases"]
    assert {k: v["status"] for k, v in data.items()} == {
        "one_card": "FIT", "resident": "LIMITED", "two_cards": "NO_FIT",
        "missing_usage": "UNKNOWN", "runtime_limit": "NO_FIT",
    }
    assert data["resident"]["budget"]["gpu_bytes"] == 1536*MIB
    assert data["resident"]["notes"] == ["SUBTOTAL_ABOVE_BUDGET", "RESIDENT_NOT_RECLAIMED"]
    assert data["two_cards"]["notes"] == ["SUBTOTAL_ABOVE_BUDGET", "GPU0_ONLY"]
    assert data["one_card"]["estimated"]["gpu_bytes"] == 4864*MIB
    assert data["runtime_limit"]["context_limit"] == 2048


@pytest.mark.parametrize("lease", [BUSY, RECOVERING, VRAM_LOW])
def test_lease_is_authoritative(lease):
    d = run(s=replace(HOST, lease_code=lease))
    assert d["status"] == "LIMITED" and d["reasons"] == [lease]


@pytest.mark.parametrize("patch", [
    {"available_ram_bytes": None}, {"ram_cap_bytes": None}, {"gpu_cap_bytes": None},
    {"devices": ()}, {"margin_mb": -1}, {"job_est_vram_mb": False}, {"lease_code": "future"},
    {"devices": (DeviceQuery(True, replace(GPU, driver="")),)},
    {"devices": (DeviceQuery(True, replace(GPU, free_mb=9000)),)},
])
def test_incomplete_observation(patch):
    assert run(s=replace(HOST, **patch))["status"] == "UNKNOWN"


@pytest.mark.parametrize("patch", [
    {"weights_bytes": None}, {"weights_bytes": True}, {"backend_compatible": None},
    {"gpu_overhead_bytes": None}, {"runtime_tokens": None}, {"kv_fixed_bytes": None},
    {"kv_bytes_per_token": None}, {"host_required_bytes": None}, {"verified_artifact": None},
    {"entry": replace(ENTRY, context_tokens=None)}, {"entry": replace(ENTRY, structured_output=False)},
])
def test_no_implicit_defaults(patch):
    assert run(replace(MODEL, **patch))["status"] == "UNKNOWN"


def test_caps_margin_and_lease_floor():
    assert run(s=replace(HOST, available_ram_bytes=1024*MIB-1))["reasons"] == ["RAM_BUDGET"]
    assert run(s=replace(HOST, ram_cap_bytes=0))["reasons"] == ["RAM_BUDGET"]
    assert run(s=replace(HOST, gpu_cap_bytes=4864*MIB))["status"] == "FIT"
    assert run(s=replace(HOST, gpu_cap_bytes=4864*MIB-1))["reasons"] == ["GPU_BUDGET"]
    assert run(s=replace(HOST, job_est_vram_mb=6657))["reasons"] == ["GPU_BUDGET"]
    assert run(s=replace(HOST, devices=(DeviceQuery(False),)))["reasons"] == ["GPU_ABSENT"]
    assert run(s=replace(HOST, lease_code=None))["reasons"] == ["LEASE_UNKNOWN"]


def test_pinned_context_and_identity():
    assert run(tokens=128)["estimated"] == run()["estimated"]
    assert run(replace(MODEL, kv_fixed_bytes=MIB))["estimated"]["kv_bytes"] == 257*MIB
    assert run(replace(MODEL, verified_artifact=False))["reasons"] == ["ARTIFACT_MISMATCH"]
    assert run(replace(MODEL, backend_compatible=False))["reasons"] == ["BACKEND_INCOMPATIBLE"]
    assert run(task="vision")["reasons"] == ["CAPABILITY_UNCONFIRMED"]
    assert run(task="analysis")["status"] == "FIT"
    for provider, status in (("remote", "UNKNOWN"), ("absent", "UNKNOWN"), ("ollama", "FIT")):
        entry = replace(ENTRY, ref=ModelRef(provider, "demo-only"))
        assert run(replace(MODEL, entry=entry))["status"] == status
    assert advise(ProviderRegistry([]), MODEL, HOST, task="script", tokens=1)["status"] == "UNKNOWN"
    with pytest.raises(ValueError):
        run(tokens=True)
    with pytest.raises(ValueError):
        run(task="video")

def test_budget_does_not_depend_on_ollama_reclamation_or_unmanaged_gpus():
    for resident in [None, 0, 4096*MIB, 6144*MIB]:
        obs = replace(LOADED, ollama_resident_bytes=resident, devices=LOADED.devices + HOST.devices)
        result = run(s=obs)
        assert result["status"] == "LIMITED"
        assert result["budget"]["gpu_bytes"] == 1536*MIB
    assert run(s=replace(HOST, devices=(DeviceQuery(None), *HOST.devices)))["status"] == "UNKNOWN"
    # Used + free can be less than total due to reserved memory.
    gpu = replace(GPU, free_mb=5000)
    assert run(s=replace(HOST, devices=(DeviceQuery(True, gpu),)))["budget"]["gpu_bytes"] == 4488*MIB


def test_replay_measured_local_header_and_unknown_workspace():
    p = replace(MODEL, weights_bytes=4669552000, kv_bytes_per_token=294912, gpu_overhead_bytes=None,
                host_required_bytes=None, backend_compatible=None, entry=replace(ENTRY, context_tokens=262144))
    s = replace(HOST, devices=(DeviceQuery(True, GpuInfo("Fixture", "621.47", 6144, 591, 5404)),),
                gpu_cap_bytes=5404*MIB, lease_code=None)
    d = run(p, s)
    assert d["context_limit"] == 2048
    assert d["estimated"]["kv_bytes"] == 576*MIB
    assert d["estimated"]["weights_plus_kv_bytes"] == 4669552000 + 576*MIB
    assert d["estimated"]["gpu_bytes"] is None
    assert d["status"] == "UNKNOWN" and "SUBTOTAL_ABOVE_BUDGET" in d["notes"]
    assert run(p, s, tokens=4096)["reasons"] == ["CONTEXT_LIMIT"]

def test_design_examples_match_the_probe_and_recorded_header():
    path = Path(__file__).resolve().parents[2] / "docs/oss/LOCAL_MODEL_ADVISOR.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["design"] == examples()
    data = record["windows_read_only"]
    header = data["header"]
    bpt = (header["qwen3.block_count"] * header["qwen3.attention.head_count_kv"] * 2
           * (header["qwen3.attention.key_length"] + header["qwen3.attention.value_length"]))
    assert data["kv_f16"] == [bpt, 0] == [294912, 0]
    assert data["device"]["info"]["free_mb"] == 5404
    assert data["weights_bytes"] + bpt*2048 == 5273531776
