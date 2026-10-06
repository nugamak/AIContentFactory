"""Discovery ranking: four explainable components, never a "virality probability" (spec §13, §14, §14A).

CHANNEL_OUTLIER (deterministic, from metrics)
    views / median views of the same channel's other recent uploads.
    Needs: the video's views and publish time, the video at least
    ``source_min_age_hours`` old, and at least ``min_baseline_videos`` other
    uploads that are ``baseline_min_age_hours`` old and report views. A
    baseline median of 0 is "not enough evidence", never a division by zero.

VELOCITY (deterministic, from metrics)
    average views per hour since upload, compared with the same channel's
    uploads measured the same way (like with like). Needs the video to be at
    least ``min_age_hours`` old (younger is noise) and the same baseline as
    above. With a second retained observation of the same video (at least
    ``min_snapshot_gap_hours`` earlier) the recent rate is recorded too and
    reported as rising or slowing; a single observation never pretends to be
    a trend.

NICHE_RELEVANCE, SHORT_POTENTIAL (AI, metadata only)
    0-100 judged by the routed BULK_FILTER model from title, description
    excerpt, tags, channel name and duration. ``inputs_ref = METADATA_ONLY``.
    When no model may run (paid AI off, no budget, no provider) they are
    NOT_COMPUTED with the reason; nothing is made up in their place.

Every component is OK (value + level + reasons), INSUFFICIENT_DATA (reasons
say what is missing) or NOT_COMPUTED. Values order results internally; the UI
shows levels and reasons, not the numbers (Route A, FA-YOUTUBE).

The ordering score is computed at read time from the scores still retained:
sum(weight * normalised value) over OK components / sum(all weights). A
missing component counts as 0, so thin evidence never outranks full
evidence. Ratios are normalised as r / (r + high), which stays below 1 for
any r: a brand-new video with a huge ratio cannot explode the order.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from factory.backend.ai.calls import AIOutcomeUnknown, AIUnavailable, CallOwner, ChatRunner
from factory.backend.ai.budget import BudgetError
from factory.backend.ai.prompts import load_prompt
from factory.backend.ai.roles import AIRole
from factory.backend.ai.schemas import RANK_METADATA_SCHEMA, parse_rank_metadata
from factory.backend.core.logging import get_logger
from factory.backend.discovery.config import RankingConfig
from factory.backend.discovery.provider import VideoMetadata, VideoStats

log = get_logger(__name__)

KINDS = ("CHANNEL_OUTLIER", "VELOCITY", "NICHE_RELEVANCE", "SHORT_POTENTIAL")
DESCRIPTION_EXCERPT = 500
MAX_TAGS_SENT = 10


@dataclass(frozen=True)
class Component:
    kind: str
    status: str                         # OK | INSUFFICIENT_DATA | NOT_COMPUTED
    unit: str
    inputs_ref: str                     # METRICS | METADATA_ONLY
    value: float | None = None
    level: str | None = None
    reasons: tuple[dict[str, Any], ...] = ()
    inputs: dict[str, Any] = field(default_factory=dict)
    ai_call_id: str | None = None


@dataclass(frozen=True)
class Previous:
    observed_at: datetime
    views: int | None


def hours_between(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600.0


def level_for(value: float, high: float, medium: float) -> str:
    return "HIGH" if value >= high else "MEDIUM" if value >= medium else "LOW"


def _reason(code: str, **params: Any) -> dict[str, Any]:
    return {"code": code, "params": params}


def _insufficient(kind: str, unit: str, *reasons: dict[str, Any], **inputs: Any) -> Component:
    return Component(kind, "INSUFFICIENT_DATA", unit, "METRICS", reasons=tuple(reasons), inputs=inputs)


def _baseline(video: VideoMetadata, baseline: Sequence[VideoStats] | None, now: datetime,
              min_age_hours: float) -> list[tuple[int, float]] | None:
    """(views, age in hours) of the channel's other uploads old enough to compare. None = not fetched."""
    if baseline is None:
        return None
    out = []
    for b in baseline:
        if b.external_id == video.external_id or b.views is None or b.published_at is None:
            continue
        age = hours_between(b.published_at, now)
        if age >= max(min_age_hours, 1.0):
            out.append((b.views, age))
    return out


def channel_outlier(cfg: RankingConfig, video: VideoMetadata, baseline: Sequence[VideoStats] | None,
                    now: datetime) -> Component:
    c, kind, unit = cfg.channel_outlier, "CHANNEL_OUTLIER", "x_channel_median_views"
    if video.views is None:
        return _insufficient(kind, unit, _reason("VIEWS_NOT_REPORTED"))
    if video.published_at is None:
        return _insufficient(kind, unit, _reason("NO_PUBLISH_TIME"))
    age = hours_between(video.published_at, now)
    if age < c.source_min_age_hours:
        return _insufficient(kind, unit, _reason("TOO_NEW", min_age_hours=c.source_min_age_hours),
                             age_hours=round(age, 2))
    others = _baseline(video, baseline, now, c.baseline_min_age_hours)
    if others is None:
        return _insufficient(kind, unit, _reason("NO_CHANNEL_BASELINE"))
    if len(others) < c.min_baseline_videos:
        return _insufficient(kind, unit, _reason("CHANNEL_BASELINE_TOO_SMALL", have=len(others),
                                                 need=c.min_baseline_videos))
    median = statistics.median(v for v, _age in others)
    if median <= 0:
        return _insufficient(kind, unit, _reason("CHANNEL_BASELINE_ZERO"), baseline_videos=len(others))
    ratio = video.views / median
    level = level_for(ratio, c.high, c.medium)
    return Component(kind, "OK", unit, "METRICS", value=round(ratio, 4), level=level,
                     reasons=(_reason(f"OUTLIER_{level}", baseline_videos=len(others)),),
                     inputs={"views": video.views, "baseline_median_views": median, "baseline_videos": len(others),
                             "age_hours": round(age, 2)})


def velocity(cfg: RankingConfig, video: VideoMetadata, baseline: Sequence[VideoStats] | None,
             previous: Previous | None, now: datetime) -> Component:
    v, kind, unit = cfg.velocity, "VELOCITY", "x_channel_median_rate"
    if video.views is None:
        return _insufficient(kind, unit, _reason("VIEWS_NOT_REPORTED"))
    if video.published_at is None:
        return _insufficient(kind, unit, _reason("NO_PUBLISH_TIME"))
    age = hours_between(video.published_at, now)
    if age < v.min_age_hours:
        return _insufficient(kind, unit, _reason("TOO_NEW", min_age_hours=v.min_age_hours), age_hours=round(age, 2))
    rate = video.views / age
    inputs: dict[str, Any] = {"views": video.views, "age_hours": round(age, 2),
                              "views_per_hour_since_upload": round(rate, 3), "observations": 1}
    trend: dict[str, Any] | None = None
    if previous is not None and previous.views is not None and previous.views <= video.views:
        gap = hours_between(previous.observed_at, now)
        if gap >= v.min_snapshot_gap_hours:
            recent = (video.views - previous.views) / gap
            inputs.update(observations=2, recent_views_per_hour=round(recent, 3), gap_hours=round(gap, 2))
            trend = _reason("RISING_SINCE_LAST_SEEN" if recent > rate else "SLOWING_SINCE_LAST_SEEN",
                            gap_hours=round(gap, 1))
    others = _baseline(video, baseline, now, cfg.channel_outlier.baseline_min_age_hours)
    if others is None:
        return _insufficient(kind, unit, _reason("NO_CHANNEL_BASELINE"), *(t for t in [trend] if t), **inputs)
    if len(others) < cfg.channel_outlier.min_baseline_videos:
        return _insufficient(kind, unit, _reason("CHANNEL_BASELINE_TOO_SMALL", have=len(others),
                                                 need=cfg.channel_outlier.min_baseline_videos),
                             *(t for t in [trend] if t), **inputs)
    median_rate = statistics.median(views / age_h for views, age_h in others)
    if median_rate <= 0:
        return _insufficient(kind, unit, _reason("CHANNEL_BASELINE_ZERO"), **inputs)
    ratio = rate / median_rate
    level = level_for(ratio, v.high, v.medium)
    reasons = [_reason(f"VELOCITY_{level}", method="SINCE_UPLOAD", baseline_videos=len(others))]
    if trend:
        reasons.append(trend)
    inputs.update(baseline_median_views_per_hour=round(median_rate, 3), baseline_videos=len(others))
    return Component(kind, "OK", unit, "METRICS", value=round(ratio, 4), level=level, reasons=tuple(reasons),
                     inputs=inputs)


# -- AI components ----------------------------------------------------------------------------


@dataclass(frozen=True)
class AIItem:
    key: str                            # the caller's key (source id); never sent to the model
    video: VideoMetadata


@dataclass
class AIRankOutcome:
    components: dict[str, tuple[Component, Component]]
    state: str                          # COMPLETED | PARTIAL | NOT_RUN
    reason: str | None                  # why some or all were not computed
    calls: int = 0


def _candidate(ref: str, video: VideoMetadata) -> dict[str, Any]:
    seconds = None if video.duration_us is None else video.duration_us // 1_000_000
    return {"ref": ref, "title": video.title or "", "channel": video.channel_title or "",
            "description": (video.description or "")[:DESCRIPTION_EXCERPT], "tags": list(video.tags[:MAX_TAGS_SENT]),
            "duration_seconds": seconds, "category_id": video.category_id,
            "language": video.default_audio_language or video.default_language}


def _not_computed(reason: str) -> tuple[Component, Component]:
    r = (_reason(reason),)
    return (Component("NICHE_RELEVANCE", "NOT_COMPUTED", "score_0_100", "METADATA_ONLY", reasons=r),
            Component("SHORT_POTENTIAL", "NOT_COMPUTED", "score_0_100", "METADATA_ONLY", reasons=r))


def _band(kind: str, value: int, high: int, medium: int, notes: list[str], call_id: str) -> Component:
    level = "HIGH" if value >= high else "MEDIUM" if value >= medium else "LOW"
    reasons = (_reason(f"{kind}_{level}", basis="METADATA_ONLY"),
               *(_reason("AI_NOTE", text=n) for n in notes[:3]))
    return Component(kind, "OK", "score_0_100", "METADATA_ONLY", value=float(value), level=level, reasons=reasons,
                     ai_call_id=call_id)


def ai_components(runner: ChatRunner | None, cfg: RankingConfig, profile: dict[str, Any], items: Sequence[AIItem],
                  owner: CallOwner, *, check_cancelled: Any = None) -> AIRankOutcome:
    """Judge items in batches through the routed role. Stops at the first refusal or unknown outcome."""
    out: dict[str, tuple[Component, Component]] = {}
    if not items:
        return AIRankOutcome(out, "COMPLETED", None)
    if runner is None:
        for it in items:
            out[it.key] = _not_computed("NO_AI_PROVIDER")
        return AIRankOutcome(out, "NOT_RUN", "NO_AI_PROVIDER")
    template = load_prompt(runner.settings.configs_dir, cfg.ai.prompt)
    role = AIRole(cfg.ai.role)
    stop: str | None = None
    calls = 0
    for start in range(0, len(items), cfg.ai.batch_size):
        batch = items[start:start + cfg.ai.batch_size]
        if stop is None and check_cancelled is not None:
            check_cancelled()
        if stop is not None:
            for it in batch:
                out[it.key] = _not_computed(stop)
            continue
        refs = [f"c{i}" for i in range(len(batch))]
        prompt = template.render({"profile_json": profile,
                                  "candidates_json": [_candidate(r, it.video) for r, it in zip(refs, batch)]})
        try:
            done = runner.run(role, prompt, lambda raw, refs=refs: parse_rank_metadata(raw, refs), owner=owner,
                              schema=RANK_METADATA_SCHEMA, max_output_tokens=cfg.ai.max_output_tokens)
        except BudgetError as exc:
            stop = exc.code
        except AIOutcomeUnknown:
            stop = "AI_OUTCOME_UNKNOWN"           # never retried, never falls back (spec §91A)
            calls += 1
        except AIUnavailable as exc:
            tried = [a for a in exc.attempts if a.outcome != "SKIPPED"]
            calls += len(tried)
            stop = "AI_FAILED" if tried else "NO_AI_PROVIDER"
        if stop is not None:
            for it in batch:
                out[it.key] = _not_computed(stop)
            continue
        calls += len([a for a in done.attempts if a.outcome != "SKIPPED"])
        by_ref = {item.ref: item for item in done.value.items}
        for ref, it in zip(refs, batch):
            judged = by_ref[ref]
            out[it.key] = (
                _band("NICHE_RELEVANCE", judged.niche_relevance, cfg.niche_relevance.high, cfg.niche_relevance.medium,
                      judged.reasons, done.call_id),
                _band("SHORT_POTENTIAL", judged.short_potential, cfg.short_potential.high, cfg.short_potential.medium,
                      [], done.call_id),
            )
    computed = sum(1 for a, _b in out.values() if a.status == "OK")
    state = "COMPLETED" if computed == len(items) else "PARTIAL" if computed else "NOT_RUN"
    if stop:
        log.info("discovery.ai_ranking.stopped", reason=stop, computed=computed, total=len(items))
    return AIRankOutcome(out, state, stop, calls)


# -- ordering ------------------------------------------------------------------------------


def normalised(kind: str, value: float, cfg: RankingConfig) -> float:
    if kind == "CHANNEL_OUTLIER":
        return value / (value + cfg.channel_outlier.high)
    if kind == "VELOCITY":
        return value / (value + cfg.velocity.high)
    return max(0.0, min(value, 100.0)) / 100.0


def order_score(cfg: RankingConfig, scores: Iterable[tuple[str, str, float | None]]) -> float:
    """``scores`` = (kind, status, value). Internal ordering only; never shown (Route A)."""
    total = sum(cfg.weights.values())
    got = sum(cfg.weights[kind] * normalised(kind, value, cfg)
              for kind, status, value in scores if status == "OK" and value is not None and kind in cfg.weights)
    return got / total
