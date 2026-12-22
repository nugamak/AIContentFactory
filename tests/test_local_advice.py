"""On-demand recommendations never reserve a device or infer permission."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import insert, select, update

from factory.backend.api.app import create_app
from factory.backend.core import comfy_wire, gpu
from factory.backend.core.ids import utcnow
from factory.backend.creative import local_script
from factory.backend.database.base import write_transaction
from factory.backend.database.models import GpuLockRecord, Job
from factory.backend.jobs.queue import JobQueue, JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_comfy, local_advice
from tests.loopback_client import TestClient

URL = "/api/providers/daily-check/script"


def device(free=5404, total=6144, used=591):
    return gpu.DeviceQuery(True, gpu.GpuInfo("Test GPU", "test", total, used, free))


def test_script_checks_measure_on_click_without_writing_or_loading(migrated, monkeypatch):
    cfg = migrated.model_copy(update={"gpu_enabled": True, "gpu_vram_margin_mb": 512})
    seen = []

    def read(index, *, timeout_s):
        seen.append(index)
        return device(5404 if len(seen) == 1 else 1200)

    monkeypatch.setattr(gpu, "query_device", read)
    monkeypatch.setattr(local_script, "runtime_status", lambda: {"available": True})
    monkeypatch.setattr(local_script, "open_server", lambda **_: pytest.fail("inference"))
    with TestClient(create_app(cfg)) as api:
        assert api.post(URL).status_code == 403
        assert api.get(URL).status_code == 404  # The SPA fallback rejects unknown API GETs.
        assert not seen
        headers = {"X-Factory-Request": "1"}
        response = api.post(URL, headers=headers)
        assert response.status_code == 200 and str(cfg.data_dir) not in response.text
        check = response.json()
        assert check["state"] == "FILES_FOUND"
        sample = check["advice"]["sample"]
        assert sample["checked_at"] and sample["free_mib"] == 5404 and sample["room_mib"] == 4892
        qwen, = check["advice"]["profiles"]
        assert qwen["id"] == local_script.ALIAS and qwen["verdict"] == "UNKNOWN"
        assert qwen["reason"] == "WORKSPACE" and qwen["runtime_buffers_bytes"] is None
        # Requalify the cache calculation if the pinned GGUF changes.
        assert local_script.MODEL_SHA == "25c95fbfe74e0fca6527076546033f68c79b879c5a2c0c9252e937c59f251c26"
        assert (local_script.BUILD, local_script.RUNNER_SHA) == (
            "llama.cpp CUDA12 AVX2 2.42.0", "c36ac3a4574533836dd2e44a9077b22258217a2a134f349661f0948ff9973e04")
        assert qwen["context_tokens"] == 2048 and qwen["kv_estimate_bytes"] == 576 * 1024**2
        assert qwen["weights_bytes"] == local_script.MODEL_BYTES and qwen["quantization"] == "Q4_K_M"
        refresh = api.post(URL, headers=headers).json()["advice"]
        assert refresh["sample"]["room_mib"] == 688
        assert seen == [0, 0]
        with api.app.state.engine.connect() as conn:
            assert not conn.scalar(select(Job.id))
            assert not conn.scalar(select(GpuLockRecord.lock_name))


@pytest.mark.parametrize(("reading", "expected"), [
    (device(3840), ["FIT", "FIT"]),
    (device(3584), ["FIT", "LIMITED"]),
    (device(0), ["LIMITED", "LIMITED"]),
    (device(4000, 6144, 4000), ["LIMITED", "LIMITED"]),
    (device(2500, 3072, 0), ["NO_FIT", "NO_FIT"]),
    (device(6200), ["UNKNOWN", "UNKNOWN"]),
    (gpu.DeviceQuery(None), ["UNKNOWN", "UNKNOWN"]),
])
def test_video_advice_uses_only_gpu_zero_and_net_memory(fast, fast_engine, monkeypatch, reading, expected):
    monkeypatch.setattr(gpu, "query_device", lambda index, **_: reading if index == 0 else pytest.fail("other GPU"))
    cfg = fast.model_copy(update={"gpu_vram_margin_mb": 512})
    result = local_advice.advise(fast_engine, cfg, "video", "LOCAL_ON_DEMAND")
    assert [p["threshold_mib"] for p in result["profiles"]] == [
        daily_comfy.PRESETS[k].gpu_mb for k in (daily_comfy.PROFILE, daily_comfy.DETAIL)]
    assert [p["verdict"] for p in result["profiles"]] == expected


def test_active_gpu_lease_and_unresolved_video_disclose_no_identifiers(fast, fast_engine, monkeypatch):
    monkeypatch.setattr(gpu, "query_device", lambda *a, **k: device())
    queue = JobQueue(fast_engine)
    job = queue.enqueue(JobSpec("s1.transcribe", ResourceClass.GPU, {"private": "voice"}))
    assert queue.lease("private-worker", ResourceClass.GPU)

    def verify():
        result = local_advice.advise(fast_engine, fast, "script", "FILES_FOUND")
        assert result["sample"]["occupancy"] == "BUSY"
        assert result["profiles"][0]["verdict"] == "LIMITED"
        assert all(x not in str(result) for x in (job.job_id, "private", "voice", "transcribe", "prompt_id"))

    verify()
    with write_transaction(fast_engine) as conn:
        conn.execute(update(Job).where(Job.id == job.job_id).values(stage=comfy_wire.STAGE, state="WAITING_RESOURCE",
                     result={"phase": "OUTCOME_UNKNOWN", "prompt_id": "private"}))
    verify()


def test_recovery_does_not_permanently_hide_the_card(fast, fast_engine, monkeypatch):
    monkeypatch.setattr(gpu, "query_device", lambda *a, **k: device())
    cfg = fast.model_copy(update={"gpu_cooldown_s": 30})
    with write_transaction(fast_engine) as conn:
        conn.execute(insert(GpuLockRecord).values(lock_name=cfg.gpu_lock_name, state="RECOVERING",
                                                  released_at=utcnow(), updated_at=utcnow()))
    assert local_advice.advise(fast_engine, cfg, "script", "FILES_FOUND")["sample"]["occupancy"] == "RECOVERING"
    with write_transaction(fast_engine) as conn:
        conn.execute(update(GpuLockRecord).values(released_at=utcnow() - timedelta(minutes=3)))
    assert local_advice.advise(fast_engine, cfg, "script", "FILES_FOUND")["sample"]["occupancy"] == "NO_ACTIVE_JOB"


def test_missing_queue_evidence_or_unmanaged_video_cannot_confirm_fit(fast, fast_engine, monkeypatch):
    monkeypatch.setattr(gpu, "query_device", lambda *a, **k: device())
    projection = local_advice.advise(fast_engine, fast, "video", "QUEUE_REACHABLE")
    assert [p["verdict"] for p in projection["profiles"]] == ["UNKNOWN", "UNKNOWN"]
    monkeypatch.setattr(local_advice, "_occupancy", lambda *_: "UNKNOWN")
    result = local_advice.advise(fast_engine, fast, "video", "LOCAL_ON_DEMAND")
    assert [p["reason"] for p in result["profiles"]] == ["TELEMETRY", "TELEMETRY"]
    disabled = local_advice.advise(fast_engine, fast, "script", "GPU_DISABLED")
    assert disabled["profiles"][0]["verdict"] == "NO_FIT"

@pytest.mark.parametrize(("total", "limit", "page", "expected"), [
    (100, 100 + 5432 * 256 + 255, 4096, 5432),
    (40, 40, 16384, 0),
    (50, 49, 4096, None),
    (10, 11, 0, None),
])
def test_windows_commit_is_separate_from_physical_ram(monkeypatch, total, limit, page, expected):
    info = local_advice._PerformanceInfo(CommitTotal=total, CommitLimit=limit, PageSize=page)
    monkeypatch.setattr(local_advice, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(local_advice, "_performance_info", lambda: info)
    assert local_advice._commit_sample() == {"windows_commit_available_mib": expected}


def test_missing_commit_cannot_authorize_or_block_a_job(fast, fast_engine, monkeypatch):
    def missing():
        raise OSError("no counters")
    monkeypatch.setattr(local_advice, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(local_advice, "_performance_info", missing)
    monkeypatch.setattr(gpu, "query_device", lambda *a, **k: device())
    result = local_advice.advise(fast_engine, fast, "script", "FILES_FOUND")
    assert result["sample"]["windows_commit_available_mib"] is None
    assert result["profiles"][0]["reference_commit_mib"] == 5910
    assert result["profiles"][0]["verdict"] == "UNKNOWN"
    monkeypatch.setattr(local_advice, "sys", SimpleNamespace(platform="linux"))
    assert local_advice._commit_sample() == {}
