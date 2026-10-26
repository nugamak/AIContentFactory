"""The deterministic S1 stage chain as data (S1 plan §5.1; DECISIONS S1-DEFERRED-ACTIVATION).

One canonical definition per stage: the job stage name, its idempotency-key format, the worker class
that runs it, the PipelineRun ``stage`` while it runs and what follows it. Handlers take their stage
definition from here, and tests check that a handler only ever enqueues a declared stage. This is a
table, not a workflow engine: the queue, the fence and the handlers stay where they are.

The paid path (``s1.rank_ai`` and AWAITING_PAID_AI_APPROVAL, PD-CLIPSELECTION) is deliberately not part
of this chain.
"""

from __future__ import annotations

from dataclasses import dataclass

from factory.backend.jobs.states import ResourceClass


@dataclass(frozen=True)
class StageDef:
    job_stage: str                        # jobs.stage and the handler registry key
    key_format: str                       # jobs.idempotency_key (plan §5.1), at most 64 characters
    run_stage: str                        # pipeline_runs.stage while this stage owns the run
    resource_class: ResourceClass | None  # None: pinned per run (plan §5.5), see ``run_resource_class``
    next_stage: str | None = None         # serial successor (moves current_job_id)
    fan_out: str | None = None            # per-item stage the commit enqueues instead (current_job_id NULL)

    def key(self, owner_id: str, generation: int) -> str:
        key = self.key_format.format(owner=owner_id, gen=generation)
        if len(key) > 64:
            raise ValueError(f"job key too long: {key!r}")
        return key


PREPARE = StageDef("s1.prepare", "s1:prepare:{owner}:g{gen}", "PREPARING", ResourceClass.CPU,
                   next_stage="s1.transcribe")
TRANSCRIBE = StageDef("s1.transcribe", "s1:transcribe:{owner}:g{gen}", "TRANSCRIBING", None,
                      next_stage="s1.select")
SELECT = StageDef("s1.select", "s1:select:{owner}:g{gen}", "FINDING_MOMENTS", ResourceClass.CPU,
                  next_stage="s1.rank")
RANK = StageDef("s1.rank", "s1:rank:{owner}:g{gen}", "FINDING_MOMENTS", ResourceClass.CPU,
                fan_out="s1.preview")
# A fan-out child's ``next_stage`` is the stage the fan-in hands the run to once every item is settled (S1.5-START).
PREVIEW = StageDef("s1.preview", "s1p:{owner}:g{gen}", "PREPARING_PREVIEWS", ResourceClass.CPU,
                   next_stage="s1.quality")
QUALITY = StageDef("s1.quality", "s1:quality:{owner}:g{gen}", "QUALITY_CHECKS", ResourceClass.CPU)

DETERMINISTIC_CHAIN: tuple[StageDef, ...] = (PREPARE, TRANSCRIBE, SELECT, RANK, PREVIEW, QUALITY)
BY_JOB_STAGE: dict[str, StageDef] = {s.job_stage: s for s in DETERMINISTIC_CHAIN}
# The stage finalize will enqueue once S1 is activated (not before: S1-DEFERRED-ACTIVATION).
ENTRY = PREPARE


def stage(job_stage: str) -> StageDef:
    try:
        return BY_JOB_STAGE[job_stage]
    except KeyError:
        raise ValueError(f"not a declared S1 stage: {job_stage!r}") from None


def run_resource_class(definition: StageDef, config_snapshot: dict) -> ResourceClass:
    """The worker class for a stage of one run. Transcription is pinned to GPU or CPU per run (plan §5.5)."""
    if definition.resource_class is not None:
        return definition.resource_class
    device = ((config_snapshot or {}).get("asr") or {}).get("device")
    if device not in ("GPU", "CPU"):
        raise ValueError("the run has no pinned ASR device")
    return ResourceClass(device)


def est_vram_mb(definition: StageDef, config_snapshot: dict) -> int | None:
    """The VRAM estimate a GPU-pinned stage carries on its job (the GPU lock waits for it). It comes from the
    run's pinned ASR profile; a run without one (or on the CPU) has none."""
    if definition.resource_class is not None:
        return None
    asr = (config_snapshot or {}).get("asr") or {}
    value = asr.get("est_vram_mb")
    return value if asr.get("device") == "GPU" and isinstance(value, int) and not isinstance(value, bool) else None
