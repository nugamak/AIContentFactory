"""S1.2a: device/profile selection, the failure policy and the snapshot history (S1 plan §5.5, §7.4, G1, G11)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta, timezone

import pytest

from asr_helpers import config
from factory.backend.asr import backend as be
from factory.backend.asr import device as dev
from factory.backend.asr import snapshot as snap
from factory.backend.asr.types import as_utc

CFG = config()
NOW = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)


def probe_json(**over):
    return {"ok": True, "error_code": None, "checked_at": (NOW - timedelta(seconds=60)).isoformat(),
            "ctranslate2_version": "4.8.3", "driver_version": "616.92", **over}


# -- device ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, [], {}, {"ok": "yes", "checked_at": NOW.isoformat()},
                                   {"ok": True}, {"ok": True, "checked_at": "not a date"}])
def test_a_missing_or_malformed_probe_is_no_probe(value):
    assert dev.parse_probe(value) is None


def test_probe_freshness():
    ttl = CFG.limits.gpu_probe_ttl_s
    assert dev.probe_usable(dev.parse_probe(probe_json()), NOW, ttl)
    assert not dev.probe_usable(dev.parse_probe(probe_json(ok=False, error_code="CUDA_INIT")), NOW, ttl)
    assert not dev.probe_usable(dev.parse_probe(probe_json(checked_at=(NOW - timedelta(seconds=ttl + 1)).isoformat())), NOW, ttl)
    assert not dev.probe_usable(dev.parse_probe(probe_json(checked_at=(NOW + timedelta(minutes=5)).isoformat())), NOW, ttl)
    assert not dev.probe_usable(None, NOW, ttl)


# -- the UTC contract: aware only, naive rejected, everything persisted as UTC -----------------------------

PLUS5 = timezone(timedelta(hours=5))                      # the laptop's own zone
MINUS3 = timezone(timedelta(hours=-3))


def test_as_utc_accepts_aware_values_and_normalizes_the_offset():
    assert as_utc(NOW) == NOW and as_utc(NOW).utcoffset() == timedelta(0)
    local = datetime(2026, 10, 20, 17, 0, tzinfo=PLUS5)                      # 12:00 UTC
    converted = as_utc(local)
    assert converted == NOW and converted == local and converted.utcoffset() == timedelta(0)
    assert as_utc(local.astimezone(MINUS3)) == NOW


def test_as_utc_rejects_a_naive_datetime_and_never_reads_it_as_host_local():
    with pytest.raises(ValueError, match="timezone-aware"):
        as_utc(datetime(2026, 10, 20, 12, 0))
    with pytest.raises(TypeError):
        as_utc("2026-10-20T12:00:00+00:00")                                   # type: ignore[arg-type]


def test_history_stores_utc_for_aware_utc_and_normalizes_other_offsets():
    utc_entry = restart(snapshot_gpu(), at=NOW)["asr"]["history"][0]["at"]
    plus5_entry = restart(snapshot_gpu(), at=NOW.astimezone(PLUS5))["asr"]["history"][0]["at"]
    assert utc_entry == plus5_entry == "2026-10-20T12:00:00+00:00"
    parsed = datetime.fromisoformat(plus5_entry)
    assert parsed == NOW and parsed.utcoffset() == timedelta(0)


def test_a_naive_restart_time_is_rejected_and_nothing_is_written():
    original = snapshot_gpu()
    frozen = copy.deepcopy(original)
    with pytest.raises(ValueError, match="timezone-aware"):
        restart(original, at=datetime(2026, 10, 20, 12, 0))
    assert original == frozen


def test_append_only_history_stays_utc_across_restarts_with_mixed_input_offsets():
    first = restart(snapshot_gpu(), at=NOW.astimezone(PLUS5))
    second = restart(first, at=(NOW + timedelta(minutes=5)).astimezone(MINUS3), from_generation=1, to_generation=2)
    ats = [h["at"] for h in second["asr"]["history"]]
    assert ats == ["2026-10-20T12:00:00+00:00", "2026-10-20T12:05:00+00:00"]
    snap.verify_append_only(first, second)


def test_probe_freshness_is_identical_for_equivalent_instants_in_any_offset():
    ttl = CFG.limits.gpu_probe_ttl_s
    probe = dev.parse_probe(probe_json())
    for age_s, expected in ((60, True), (ttl, True), (ttl + 1, False), (-1, False)):
        instant = probe.checked_at + timedelta(seconds=age_s)
        answers = {dev.probe_usable(probe, instant.astimezone(tz), ttl) for tz in (UTC, PLUS5, MINUS3)}
        assert answers == {expected}, (age_s, answers)


def test_probe_usable_and_pin_at_finalize_reject_a_naive_now():
    ok = dev.parse_probe(probe_json())
    with pytest.raises(ValueError, match="timezone-aware"):
        dev.probe_usable(ok, datetime(2026, 10, 20, 12, 0), 900.0)
    with pytest.raises(ValueError, match="timezone-aware"):
        dev.pin_at_finalize(CFG, gpu_enabled=True, probe=ok, now=datetime(2026, 10, 20, 12, 0))
    with pytest.raises(ValueError, match="timezone-aware"):
        dev.probe_usable(None, datetime(2026, 10, 20, 12, 0), 900.0)           # even when there is no probe


def test_a_probe_built_with_a_naive_checked_at_is_not_trusted():
    naive = dev.GpuProbe(True, None, datetime(2026, 10, 20, 11, 59))
    with pytest.raises(ValueError, match="timezone-aware"):
        dev.probe_usable(naive, NOW, 900.0)


def test_the_probe_record_must_carry_an_offset_and_is_normalized_to_utc():
    stamp = (NOW - timedelta(seconds=60))
    assert dev.parse_probe(probe_json(checked_at=stamp.replace(tzinfo=None).isoformat())) is None   # naive: no probe
    parsed = dev.parse_probe(probe_json(checked_at=stamp.astimezone(PLUS5).isoformat()))
    assert parsed is not None and parsed.checked_at == stamp and parsed.checked_at.utcoffset() == timedelta(0)
    assert dev.pin_at_finalize(CFG, gpu_enabled=True, probe=parsed, now=NOW.astimezone(PLUS5))[0] == "GPU_TURBO_FP16"
    assert dev.pin_at_finalize(CFG, gpu_enabled=True,
                               probe=dev.parse_probe(probe_json(checked_at=stamp.replace(tzinfo=None).isoformat())),
                               now=NOW)[0] == "CPU_SMALL_INT8"                 # a naive record falls back to the CPU


def test_the_device_is_pinned_from_the_enabled_flag_and_a_fresh_ok_probe():
    ok = dev.parse_probe(probe_json())
    assert dev.pin_at_finalize(CFG, gpu_enabled=True, probe=ok, now=NOW)[0] == "GPU_TURBO_FP16"
    assert dev.pin_at_finalize(CFG, gpu_enabled=False, probe=ok, now=NOW)[0] == "CPU_SMALL_INT8"
    assert dev.pin_at_finalize(CFG, gpu_enabled=True, probe=None, now=NOW)[0] == "CPU_SMALL_INT8"
    assert dev.pin_at_finalize(CFG, gpu_enabled=True, probe=dev.parse_probe(probe_json(ok=False)), now=NOW)[0] == \
        "CPU_SMALL_INT8"


def test_gpu_profile_fits_the_free_vram_along_the_fallback_chain():
    fit = lambda free: dev.fit_gpu_profile(CFG, "GPU_TURBO_FP16", free_vram_mb=free, margin_mb=512)   # noqa: E731
    assert fit(5000) == "GPU_TURBO_FP16"
    assert fit(2560 + 512) == "GPU_TURBO_FP16" and fit(2560 + 511) == "GPU_SMALL_FP16"
    assert fit(1024 + 512) == "GPU_SMALL_FP16" and fit(1024 + 511) is None
    assert fit(None) == "GPU_TURBO_FP16"                                                # unknown does not veto
    assert dev.fit_gpu_profile(CFG, "CPU_SMALL_INT8", free_vram_mb=9999, margin_mb=0) is None


# -- failure policy ----------------------------------------------------------------------------------


def act(error, profile, attempt=1):
    return be.next_action(error, config=CFG, profile=profile, attempt=attempt)


@pytest.mark.parametrize("error,code", [
    (be.ModelNotPinned("x"), "MODEL_NOT_PINNED"), (be.ModelNotPrepared("x"), "MODEL_NOT_PREPARED"),
    (be.ModelInvalid("x"), "MODEL_INVALID"), (be.RuntimeMissing("x"), "ASR_RUNTIME_MISSING"),
    (be.MediaUnreadable("x"), "MEDIA_CORRUPTED"),
])
@pytest.mark.parametrize("profile", ["GPU_TURBO_FP16", "CPU_SMALL_INT8"])
def test_missing_model_and_unusable_media_are_permanent_domain_outcomes(error, code, profile):
    d = act(error, profile)
    assert (d.action, d.outcome_code) == (be.Action.FAIL, code)


def test_a_stall_is_transient():
    d = act(be.Stalled("no segment for 300 s"), "GPU_TURBO_FP16")
    assert (d.action, d.outcome_code) == (be.Action.RETRY, "ASR_STALLED")


def test_an_unusable_gpu_repins_to_the_cpu_profile_never_loops_on_the_cpu():
    d = act(be.GpuUnusable("no cuda"), "GPU_TURBO_FP16")
    assert (d.action, d.target_profile) == (be.Action.REPIN, "CPU_SMALL_INT8")
    assert act(be.GpuUnusable("no cuda"), "GPU_SMALL_FP16").target_profile == "CPU_SMALL_INT8"
    assert act(be.GpuUnusable("odd"), "CPU_SMALL_INT8").action is be.Action.FAIL


def test_gpu_oom_steps_down_the_fallback_chain_and_cpu_oom_retries_once():
    assert act(be.OutOfMemory("oom"), "GPU_TURBO_FP16").target_profile == "GPU_SMALL_FP16"
    assert act(MemoryError(), "GPU_SMALL_FP16").target_profile == "CPU_SMALL_INT8"
    assert act(be.OutOfMemory("oom"), "CPU_SMALL_INT8", attempt=1).action is be.Action.RETRY
    d = act(be.OutOfMemory("oom"), "CPU_SMALL_INT8", attempt=2)
    assert (d.action, d.outcome_code) == (be.Action.FAIL, "ASR_OOM")


def test_any_other_exception_is_a_permanent_asr_failure_with_the_type_in_the_reason():
    d = act(IndexError("list index out of range"), "CPU_SMALL_INT8")       # observed in S1.0: garbled input
    assert (d.action, d.outcome_code) == (be.Action.FAIL, "ASR_FAILED") and "IndexError" in d.reason
    assert act(be.BackendFailure("x"), "GPU_TURBO_FP16").outcome_code == "ASR_FAILED"


def test_outcome_codes_fit_the_column_and_are_unique():
    assert len(set(be.ALL_CODES)) == len(be.ALL_CODES) and all(len(c) <= 32 for c in be.ALL_CODES)


# -- snapshot history ---------------------------------------------------------------------------------


def snapshot_gpu():
    return {"schema": 2, "language": None, "asr": snap.pin_of("GPU_TURBO_FP16", CFG.profile("GPU_TURBO_FP16"))}


def restart(snapshot, **over):
    args = dict(at=NOW, from_generation=0, to_generation=1, from_stage="s1.transcribe", to_stage="s1.transcribe",
                reason="GPU_UNUSABLE", job_id="J" * 26)
    return snap.apply_restart(snapshot, **{**args, **over})


def test_a_repin_keeps_the_original_request_and_appends_history():
    original = snapshot_gpu()
    frozen = copy.deepcopy(original)
    cpu = snap.pin_of("CPU_SMALL_INT8", CFG.profile("CPU_SMALL_INT8"))
    new = restart(original, repin=cpu)
    assert original == frozen                                                           # the input is untouched
    assert new["asr"]["device"] == "CPU" and new["asr"]["profile"] == "CPU_SMALL_INT8"
    assert new["asr"]["requested"] == frozen["asr"] and new["asr"]["requested"]["device"] == "GPU"
    (entry,) = new["asr"]["history"]
    assert entry["kind"] == "ASR_REPIN" and entry["seq"] == 1 and (entry["from_generation"], entry["to_generation"]) == (0, 1)
    assert entry["from_pin"]["profile"] == "GPU_TURBO_FP16" and entry["to_pin"]["profile"] == "CPU_SMALL_INT8"
    snap.verify_append_only(original, new)


def test_a_second_restart_appends_and_never_overwrites_the_requested_pin():
    first = restart(snapshot_gpu(), repin=snap.pin_of("GPU_SMALL_FP16", CFG.profile("GPU_SMALL_FP16")))
    second = restart(first, from_generation=1, to_generation=2,
                     repin=snap.pin_of("CPU_SMALL_INT8", CFG.profile("CPU_SMALL_INT8")), reason="GPU_OOM")
    assert second["asr"]["requested"]["profile"] == "GPU_TURBO_FP16" and len(second["asr"]["history"]) == 2
    assert [h["seq"] for h in second["asr"]["history"]] == [1, 2] and second["asr"]["history"][0] == first["asr"]["history"][0]
    snap.verify_append_only(first, second)
    assert snap.restart_count(second) == 2


def test_a_plain_stage_redirect_changes_no_pin():
    new = restart(snapshot_gpu(), from_stage="s1.transcribe", to_stage="s1.prepare", reason="ASR_AUDIO_MISSING")
    assert new["asr"]["device"] == "GPU" and new["asr"]["history"][0]["kind"] == "STAGE_REDIRECT"
    assert new["asr"]["requested"]["profile"] == "GPU_TURBO_FP16"


def test_a_language_override_records_the_before_and_after():
    new = restart(snapshot_gpu(), language="ru", reason="LANGUAGE_OVERRIDE")
    assert new["language"] == "ru" and new["asr"]["history"][0]["language_from"] is None
    assert new["asr"]["history"][0]["language_to"] == "ru"
    again = restart(new, language=None, reason="LANGUAGE_OVERRIDE")                    # an explicit None is a value too
    assert again["language"] is None and again["asr"]["history"][1]["language_from"] == "ru"


def test_a_legacy_asr_block_becomes_the_requested_pin():
    legacy = {"schema": 2, "asr": {"device": "CPU", "model": "small", "compute_type": "int8"}}
    new = restart(legacy, reason="ASR_AUDIO_MISSING", to_stage="s1.prepare")
    assert new["asr"]["requested"] == {"device": "CPU", "model": "small", "compute_type": "int8"}


@pytest.mark.parametrize("bad", ["", "lower case", "X" * 49, "A-B"])
def test_a_restart_reason_must_be_a_code(bad):
    with pytest.raises(ValueError):
        restart(snapshot_gpu(), reason=bad)


def test_a_run_without_an_asr_block_cannot_be_restarted_and_a_repin_needs_a_full_pin():
    with pytest.raises(ValueError, match="no pinned ASR"):
        restart({"schema": 1})
    with pytest.raises(ValueError, match="lacks"):
        restart(snapshot_gpu(), repin={"device": "CPU"})


def test_tampering_with_requested_or_history_is_detected():
    old = restart(snapshot_gpu(), repin=snap.pin_of("CPU_SMALL_INT8", CFG.profile("CPU_SMALL_INT8")))
    rewritten = copy.deepcopy(old)
    rewritten["asr"]["requested"]["device"] = "CPU"
    with pytest.raises(ValueError, match="requested"):
        snap.verify_append_only(old, rewritten)
    trimmed = copy.deepcopy(old)
    trimmed["asr"]["history"] = []
    with pytest.raises(ValueError, match="history"):
        snap.verify_append_only(old, trimmed)
