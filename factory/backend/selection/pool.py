"""The candidate pool: one deterministic, immutable document per (transcript, optional scenes, configuration)
(S1.3; DECISIONS S1.3-POOL-ID, S1.3-POOL-ID-RANK, S1.3-POOL-IMMUTABLE, S1.3-POOL-K, S1.3-CANDIDATE-COUNT,
S1.3-DETERMINISM, S1.3-TEXT).

``build_pool`` turns a ``TranscriptView`` into a pool document: boundary lattice (widened level by level while there are
fewer than ``lattice.fallback_min_windows`` valid windows), windows, hard exclusions, features and score, then a greedy
non-maximum suppression (best score first; a window sharing more than ``pool.max_shared_permille`` of the shorter span
with a kept one is a duplicate) that keeps at most ``pool.size`` candidates. The requested number of clips K is NOT an
input: the pool, its identity and its bytes never depend on it (``rank.rank_pool`` applies K afterwards).

The document is canonical JSON (``dumps_pool``): integers, strings, lists and objects only, sorted keys, no whitespace.
It holds no database ids, no timings and no diagnostics, so the same inputs and configuration always produce the same bytes.

    pool_identity = sha256(canonical JSON {kind, v, algo, rank_algo, config_sha256, transcript_sha256,
                                           scenes_sha256 | null})
    candidate_id  = sha256(canonical JSON ["s1.select.candidate", 1, pool_identity, start_us, end_us]).hexdigest()[:32]

``algo`` is the select algorithm (the document's ``algo``) and ``rank_algo`` the rank algorithm whose semantics the
document embeds (its ``rank_params.algo``), so a change of either is a new pool identity.

``validate_pool`` is strict: exact key sets, integers that are really integers, identities recomputed, ids recomputed,
``score == sum(points)``, labels sanitised, candidates in their canonical order. ``loads_pool`` additionally requires the
bytes to be the canonical serialisation. ``NoEligibleCandidates`` (NO_ELIGIBLE_CANDIDATES) is raised before any pool exists.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from factory.backend.selection.boundaries import KINDS, LEVELS, lattice
from factory.backend.selection.cohesion import analyze
from factory.backend.selection.config import (
    ALGO_VERSION,
    FEATURE_NAMES,
    RANK_VERSION,
    SelectionConfig,
    canonical_json,
    sha256_hex,
)
from factory.backend.selection.features import (
    LEXICAL_FEATURES,
    REASON_CODES,
    SCENES_GATED,
    SCENES_NONE,
    SCENES_USED,
    Scored,
    Scorer,
)
from factory.backend.selection.transcript_view import LABEL_MAX_CHARS, TranscriptView, sanitize_label
from factory.backend.selection.windows import EXCLUSION_CODES, Window, enumerate_windows

__all__ = ["CANDIDATE_KIND", "LABEL_WORDS", "MAX_POOL_SIZE", "POOL_KIND", "POOL_SCHEMA", "TIME_DOMAIN",
           "NoEligibleCandidates", "PoolInvalid", "build_pool", "dumps_pool", "loads_pool", "pool_candidate_id",
           "pool_identity", "pool_sha256", "shared_permille", "validate_pool"]

POOL_SCHEMA = 1
TIME_DOMAIN = "SOURCE"
POOL_KIND = "s1.select.pool"
CANDIDATE_KIND = "s1.select.candidate"
ID_HEX_CHARS = 32
LABEL_WORDS = 40               # the label is the opening words of the clip, sanitised and cut at 200 characters
MAX_POOL_SIZE = 200            # the upper bound of ``pool.size`` in the configuration
SCORE_LIMIT = 10_000_000        # sanity bounds for validation only (a score sums at most 26 weighted values)
POINTS_LIMIT = 10_000

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX_ID = re.compile(r"^[0-9a-f]{32}$")
_LANGUAGE = re.compile(r"^[a-z]{2,8}$")
_REASON_FEATURE = {code: name for name, code in REASON_CODES.items()}
_DOC_KEYS = {"schema", "time_domain", "algo", "config_sha256", "pool_identity", "language", "duration_us", "inputs",
             "rank_params", "stats", "candidates"}
_INPUT_KEYS = {"transcript_sha256", "scenes_sha256"}
_RANK_KEYS = {"algo", "overlap_permille", "proximity_ms", "proximity_penalty"}
_STAT_KEYS = {"words", "boundaries", "boundary_level", "windows", "excluded", "pool_size", "lexicon", "scenes",
              "topic_boundaries", "sentence_end_permille", "speech_permille"}
_CANDIDATE_KEYS = {"id", "start_us", "end_us", "score", "features", "reasons", "first_word", "last_word", "boundary",
                   "label"}


class NoEligibleCandidates(Exception):
    """NO_ELIGIBLE_CANDIDATES: not one window survived the hard exclusions (a permanent condition of this transcript)."""

    code = "NO_ELIGIBLE_CANDIDATES"

    def __init__(self, excluded: Mapping[str, int]) -> None:
        self.excluded = dict(excluded)
        counts = ", ".join(f"{name}={count}" for name, count in self.excluded.items())
        super().__init__(f"{self.code}: every window was excluded ({counts})")


class PoolInvalid(ValueError):
    """The pool document is malformed (never repaired, never partially accepted)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        shown = "; ".join(problems[:6]) + (f" (+{len(problems) - 6} more)" if len(problems) > 6 else "")
        super().__init__(f"invalid candidate pool: {shown}")


def pool_identity(*, algo: str, rank_algo: str, config_sha256: str, transcript_sha256: str,
                  scenes_sha256: str | None) -> str:
    return sha256_hex(canonical_json({"kind": POOL_KIND, "v": POOL_SCHEMA, "algo": algo, "rank_algo": rank_algo,
                                      "config_sha256": config_sha256, "transcript_sha256": transcript_sha256,
                                      "scenes_sha256": scenes_sha256}))


def pool_candidate_id(identity: str, start_us: int, end_us: int) -> str:
    return sha256_hex(canonical_json([CANDIDATE_KIND, POOL_SCHEMA, identity, start_us, end_us]))[:ID_HEX_CHARS]


def shared_permille(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    """How much of the SHORTER of two spans the other one covers, in per mille."""
    overlap = min(a_end, b_end) - max(a_start, b_start)
    if overlap <= 0:
        return 0
    return 1000 * overlap // min(a_end - a_start, b_end - b_start)


def _label(view: TranscriptView, w: Window) -> str:
    return sanitize_label(" ".join(word.text for word in view.words[w.first:min(w.end, w.first + LABEL_WORDS)]))


def _keep_distinct(ranked: list[Scored], cfg: SelectionConfig) -> list[Scored]:
    kept: list[Scored] = []
    for cand in ranked:
        if len(kept) == cfg.pool.size:
            break
        a = cand.window
        if all(shared_permille(a.start_us, a.end_us, k.window.start_us, k.window.end_us) <= cfg.pool.max_shared_permille
               for k in kept):
            kept.append(cand)
    return kept


def build_pool(view: TranscriptView, cfg: SelectionConfig) -> dict[str, Any]:
    """The pool document for ``view`` under ``cfg``; raises NoEligibleCandidates when no window is valid."""
    topic = analyze(view, cfg)
    scorer = Scorer(view, cfg, topic)
    bounds: tuple[int, ...] = ()
    windows: list[Window] = []
    excluded: dict[str, int] = {}
    level = LEVELS[0]
    for level in LEVELS:
        bounds = lattice(view, cfg, topic, level)
        windows, excluded = enumerate_windows(view, cfg, bounds)
        if len(windows) >= cfg.lattice.fallback_min_windows:
            break
    if not windows:
        raise NoEligibleCandidates(excluded)
    ranked = sorted((scorer.score(w) for w in windows), key=lambda s: (-s.score, s.window.start_us, s.window.end_us))
    kept = _keep_distinct(ranked, cfg)
    identity = pool_identity(algo=ALGO_VERSION, rank_algo=RANK_VERSION, config_sha256=cfg.identity(),
                             transcript_sha256=view.transcript_sha256, scenes_sha256=view.scenes_sha256)
    return {
        "schema": POOL_SCHEMA,
        "time_domain": TIME_DOMAIN,
        "algo": ALGO_VERSION,
        "config_sha256": cfg.identity(),
        "pool_identity": identity,
        "language": view.language,
        "duration_us": view.duration_us,
        "inputs": {"transcript_sha256": view.transcript_sha256, "scenes_sha256": view.scenes_sha256},
        "rank_params": {"algo": RANK_VERSION, "overlap_permille": cfg.pool.max_shared_permille,
                        "proximity_ms": cfg.rank.proximity_ms, "proximity_penalty": cfg.rank.proximity_penalty},
        "stats": {
            "words": len(view.words), "boundaries": len(bounds), "boundary_level": level, "windows": len(windows),
            "excluded": excluded, "pool_size": len(kept), "lexicon": scorer.lexicon, "scenes": scorer.scenes,
            "topic_boundaries": len(topic.peaks), "sentence_end_permille": view.sentence_end_permille,
            "speech_permille": view.speech_permille,
        },
        "candidates": [{
            "id": pool_candidate_id(identity, s.window.start_us, s.window.end_us),
            "start_us": s.window.start_us, "end_us": s.window.end_us, "score": s.score,
            "features": dict(s.features),
            "reasons": [{"code": code, "points": points} for code, points in s.reasons],
            "first_word": s.window.first, "last_word": s.window.end - 1,
            "boundary": {"start": s.window.kind_start, "end": s.window.kind_end},
            "label": _label(view, s.window),
        } for s in kept],
    }


def dumps_pool(doc: Mapping[str, Any]) -> bytes:
    """The canonical bytes of a VALID pool (anything else raises PoolInvalid)."""
    validate_pool(doc)
    return canonical_json(doc)


def pool_sha256(doc: Mapping[str, Any]) -> str:
    return sha256_hex(dumps_pool(doc))


def loads_pool(data: bytes) -> dict[str, Any]:
    """Parse stored pool bytes: valid JSON without duplicate keys or non-finite numbers, a valid pool, canonical bytes."""
    def refuse_constant(name: str) -> Any:
        raise PoolInvalid([f"the JSON constant {name} is not allowed"])

    def refuse_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in pairs:
            if key in out:
                raise PoolInvalid([f"the key {key!r} occurs twice"])
            out[key] = value
        return out

    try:
        doc: Any = json.loads(data.decode("utf-8"), parse_constant=refuse_constant, object_pairs_hook=refuse_duplicates)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PoolInvalid([f"not valid UTF-8 JSON: {exc}"]) from None
    validate_pool(doc)
    if canonical_json(doc) != data:
        raise PoolInvalid(["the bytes are not the canonical serialisation of the pool"])
    result: dict[str, Any] = doc
    return result


def _is_int(value: Any, low: int = 0, high: int | None = None) -> bool:
    return type(value) is int and value >= low and (high is None or value <= high)


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and _HEX64.fullmatch(value) is not None


def _keys(value: Any, expected: set[str], where: str, problems: list[str]) -> bool:
    if not isinstance(value, dict):
        problems.append(f"{where} is not an object")
        return False
    if set(value) != expected:
        missing = sorted(repr(k) for k in expected - set(value))
        extra = sorted(repr(k) for k in set(value) - expected)
        problems.append(f"{where} has the wrong keys (missing {missing}, unknown {extra})")
        return False
    return True


def validate_pool(doc: Any) -> None:
    """Strict schema-1 validation; raises PoolInvalid listing the problems."""
    problems: list[str] = []
    if not _keys(doc, _DOC_KEYS, "the pool", problems):
        raise PoolInvalid(problems)
    if type(doc["schema"]) is not int or doc["schema"] != POOL_SCHEMA:
        problems.append(f"schema is not {POOL_SCHEMA}")
    if doc["time_domain"] != TIME_DOMAIN:
        problems.append(f"time_domain is not {TIME_DOMAIN}")
    if doc["algo"] != ALGO_VERSION:
        problems.append(f"algo is not {ALGO_VERSION}")
    for name in ("config_sha256", "pool_identity"):
        if not _is_hex64(doc[name]):
            problems.append(f"{name} is not a sha256 hex digest")
    if not (isinstance(doc["language"], str) and _LANGUAGE.fullmatch(doc["language"])):
        problems.append("language is not a language code")
    if not _is_int(doc["duration_us"], 1):
        problems.append("duration_us is not a positive integer")
    _validate_inputs_and_identity(doc, problems)
    if _keys(doc["rank_params"], _RANK_KEYS, "rank_params", problems):
        rank = doc["rank_params"]
        if rank["algo"] != RANK_VERSION:
            problems.append(f"rank_params.algo is not {RANK_VERSION}")
        if not _is_int(rank["overlap_permille"], 1, 1000):
            problems.append("rank_params.overlap_permille is not an integer in 1..1000")
        if not _is_int(rank["proximity_ms"], 0, 86_400_000):
            problems.append("rank_params.proximity_ms is not a non-negative integer")
        if not _is_int(rank["proximity_penalty"], 0, 1000):
            problems.append("rank_params.proximity_penalty is not an integer in 0..1000")
    trusted = _validate_stats(doc["stats"], problems)
    _validate_candidates(doc, trusted, problems)
    if problems:
        raise PoolInvalid(problems)


def _validate_inputs_and_identity(doc: Mapping[str, Any], problems: list[str]) -> None:
    if not _keys(doc["inputs"], _INPUT_KEYS, "inputs", problems):
        return
    transcript_sha, scenes_sha = doc["inputs"]["transcript_sha256"], doc["inputs"]["scenes_sha256"]
    if not _is_hex64(transcript_sha):
        problems.append("inputs.transcript_sha256 is not a sha256 hex digest")
    if scenes_sha is not None and not _is_hex64(scenes_sha):
        problems.append("inputs.scenes_sha256 is neither null nor a sha256 hex digest")
    rank = doc["rank_params"]
    rank_algo = rank.get("algo") if isinstance(rank, dict) else None
    well_formed = (isinstance(doc["algo"], str) and isinstance(rank_algo, str) and _is_hex64(doc["config_sha256"])
                   and _is_hex64(transcript_sha) and (scenes_sha is None or _is_hex64(scenes_sha)))
    if well_formed and _is_hex64(doc["pool_identity"]):
        expected = pool_identity(algo=doc["algo"], rank_algo=rank_algo, config_sha256=doc["config_sha256"],
                                 transcript_sha256=transcript_sha, scenes_sha256=scenes_sha)
        if doc["pool_identity"] != expected:
            problems.append("pool_identity does not match the pool's algorithms, configuration and inputs")


def _validate_stats(stats: Any, problems: list[str]) -> dict[str, Any]:
    """Validate ``stats``; returns the entries other checks may rely on (only those that are valid)."""
    if not _keys(stats, _STAT_KEYS, "stats", problems):
        return {}
    trusted: dict[str, Any] = {}
    for name in ("words", "boundaries", "windows", "pool_size", "topic_boundaries"):
        if _is_int(stats[name]):
            trusted[name] = stats[name]
        else:
            problems.append(f"stats.{name} is not a non-negative integer")
    if not _is_int(stats["boundary_level"], 1, max(LEVELS)):
        problems.append("stats.boundary_level is not a lattice level")
    for name in ("sentence_end_permille", "speech_permille"):
        if not _is_int(stats[name], 0, 1000):
            problems.append(f"stats.{name} is not an integer in 0..1000")
    if _keys(stats["excluded"], set(EXCLUSION_CODES), "stats.excluded", problems):
        if not all(_is_int(v) for v in stats["excluded"].values()):
            problems.append("stats.excluded holds a value that is not a non-negative integer")
    lexicon = stats["lexicon"]
    if lexicon == "none" or (isinstance(lexicon, str) and _LANGUAGE.fullmatch(lexicon)):
        trusted["lexicon"] = lexicon
    else:
        problems.append("stats.lexicon is neither 'none' nor a language code")
    if stats["scenes"] in (SCENES_NONE, SCENES_USED, SCENES_GATED):
        trusted["scenes"] = stats["scenes"]
    else:
        problems.append("stats.scenes is not none, used or gated")
    return trusted


def _validate_candidates(doc: Mapping[str, Any], trusted: Mapping[str, Any], problems: list[str]) -> None:
    candidates = doc["candidates"]
    if not (isinstance(candidates, list) and 1 <= len(candidates) <= MAX_POOL_SIZE):
        problems.append(f"candidates is not a list of 1..{MAX_POOL_SIZE} entries")
        return
    if "pool_size" in trusted and trusted["pool_size"] != len(candidates):
        problems.append("stats.pool_size differs from the number of candidates")
    duration = doc["duration_us"] if _is_int(doc["duration_us"], 1) else None
    identity = doc["pool_identity"] if _is_hex64(doc["pool_identity"]) else None
    previous: tuple[int, int, int, str] | None = None
    seen: set[str] = set()
    for index, cand in enumerate(candidates):
        where = f"candidates[{index}]"
        if not _keys(cand, _CANDIDATE_KEYS, where, problems):
            continue
        order = _validate_candidate(cand, where, identity, duration, trusted, problems)
        if isinstance(cand["id"], str):
            if cand["id"] in seen:
                problems.append(f"{where}: the id occurs twice")
            seen.add(cand["id"])
        if order is not None:
            if previous is not None and order <= previous:
                problems.append(f"{where}: candidates are not in the canonical order (score desc, start, end, id)")
            previous = order


def _validate_candidate(cand: Mapping[str, Any], where: str, identity: str | None, duration: int | None,
                        trusted: Mapping[str, Any], problems: list[str]) -> tuple[int, int, int, str] | None:
    start, end, score, cid = cand["start_us"], cand["end_us"], cand["score"], cand["id"]
    timing_ok = _is_int(start) and _is_int(end) and start < end and (duration is None or end <= duration)
    if not timing_ok:
        problems.append(f"{where}: start_us / end_us are not integers with 0 <= start < end <= duration_us")
    score_ok = _is_int(score, -SCORE_LIMIT, SCORE_LIMIT)
    if not score_ok:
        problems.append(f"{where}: score is not an integer")
    id_ok = isinstance(cid, str) and _HEX_ID.fullmatch(cid) is not None
    if not id_ok:
        problems.append(f"{where}: id is not 32 lower-case hex characters")
    elif timing_ok and identity is not None and cid != pool_candidate_id(identity, start, end):
        problems.append(f"{where}: id does not match the candidate's pool identity and span")
    first, last = cand["first_word"], cand["last_word"]
    words = trusted.get("words")
    if not (_is_int(first) and _is_int(last) and first <= last and (words is None or last < words)):
        problems.append(f"{where}: first_word / last_word are not word indexes with first <= last < words")
    _validate_features(cand, where, trusted, problems)
    total = _validate_reasons(cand, where, problems)
    if total is not None and score_ok and total != score:
        problems.append(f"{where}: score is not the sum of the reason points")
    if _keys(cand["boundary"], {"start", "end"}, f"{where}.boundary", problems):
        if cand["boundary"]["start"] not in KINDS or cand["boundary"]["end"] not in KINDS:
            problems.append(f"{where}.boundary holds an unknown kind")
    label = cand["label"]
    if not (isinstance(label, str) and len(label) <= LABEL_MAX_CHARS and sanitize_label(label) == label):
        problems.append(f"{where}: label is not a sanitised string of at most {LABEL_MAX_CHARS} characters")
    if timing_ok and score_ok and id_ok:
        return (-score, start, end, cid)
    return None


def _validate_features(cand: Mapping[str, Any], where: str, trusted: Mapping[str, Any], problems: list[str]) -> None:
    features = cand["features"]
    if not isinstance(features, dict):
        problems.append(f"{where}: features is not an object")
        return
    unknown = sorted(repr(k) for k in features if k not in FEATURE_NAMES)
    if unknown or not all(_is_int(v, 0, 1000) for v in features.values()):
        problems.append(f"{where}: features hold unknown names {unknown} or values outside 0..1000")
    if trusted.get("lexicon") == "none" and any(name in features for name in LEXICAL_FEATURES):
        problems.append(f"{where}: lexical features without a lexicon")
    if trusted.get("scenes") in (SCENES_NONE, SCENES_GATED) and "scene_alignment" in features:
        problems.append(f"{where}: a scene feature without a scene input in use")
    if trusted.get("topic_boundaries") == 0 and "topic_boundary" in features:
        problems.append(f"{where}: a topic feature without topic boundaries")


def _validate_reasons(cand: Mapping[str, Any], where: str, problems: list[str]) -> int | None:
    """The sum of the reason points when every reason is well formed, else None."""
    reasons = cand["reasons"]
    if not isinstance(reasons, list):
        problems.append(f"{where}: reasons is not a list")
        return None
    total, parsed, ok = 0, [], True
    for position, reason in enumerate(reasons):
        label = f"{where}.reasons[{position}]"
        if not _keys(reason, {"code", "points"}, label, problems):
            ok = False
            continue
        code, points = reason["code"], reason["points"]
        if not isinstance(code, str) or code not in _REASON_FEATURE or points == 0 \
                or not _is_int(points, -POINTS_LIMIT, POINTS_LIMIT):
            problems.append(f"{label}: unknown code or points that are not a non-zero integer")
            ok = False
            continue
        if isinstance(cand["features"], dict) and _REASON_FEATURE[code] not in cand["features"]:
            problems.append(f"{label}: the reason has no feature")
        total += points
        parsed.append((code, points))
    if not ok:
        return None
    if len({code for code, _ in parsed}) != len(parsed):
        problems.append(f"{where}: a reason code occurs twice")
    if parsed != sorted(parsed, key=lambda r: (-abs(r[1]), r[0])):
        problems.append(f"{where}: reasons are not ordered by effect and code")
    return total
