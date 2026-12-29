"""The ``CLIP_EDIT`` EditDocument payload, its canonical hash and its time derivations (DECISIONS S2-EDITDOC-02 .. 04).

A payload is a typed snapshot (schema 1)::

    {schema: 1, kind: "CLIP_EDIT",
     source: {artifact_id, sha256}, transcript: {artifact_id, sha256},
     range: {first_word, last_word, start_us, end_us, time_derivation_algo},
     framing: {policy}, captions: {enabled: false}}

Times are SOURCE-domain integer microseconds. Word indexes count the TRANSCRIPT's words in flattened document order
(``selection.transcript_view``, as the S1 selection counts them) and are valid only under the bound transcript sha256.

* ``s1.seed/1``: the seed copies the ContentItem's exact range and the original pool candidate's word indexes; it is
  never re-derived (so the seed is exactly the suggestion S1 previewed and checked).
* ``s2.editdoc/1``: a person's edit names words; the range is the first word's start minus half the silence before it
  (at most LEAD_US) to the last word's end plus half the silence after it (at most TAIL_US), clamped to the media, as
  the S1 selection pads a window, with the padding frozen here (no configuration is read). The length must lie in
  [MIN_US, MAX_US].

Disabled captions carry no style. S2.3-A stores the enabled style and font digest by value (S2-EDITDOC-16).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from typing import Any

from factory.backend.pipeline.framing import CLIP_EDIT_POLICIES
from factory.backend.review import captions as subtitles, openedit, pause_cuts
from factory.backend.selection.config import canonical_json
from factory.backend.selection.transcript_view import TranscriptView

SCHEMA = 1
KIND = "CLIP_EDIT"
WHOLE_KIND = "WHOLE_COMPOSITION"
WHOLE_SOURCE = "WHOLE"
WHOLE_DURATION_US = 15_000_000
WHOLE_ALGO = "daily.whole/1"
AUDIO_INTENTS = ("INTENTIONAL_SILENCE", "AUDIBLE")
SEED_ALGO = "s1.seed/1"
EDIT_ALGO = "s2.editdoc/1"    # names derive_range with LEAD_US / TAIL_US / MIN_US / MAX_US: any change is s2.editdoc/2
TIME_ALGOS = (SEED_ALGO, EDIT_ALGO)
FRAMING_POLICIES = CLIP_EDIT_POLICIES
# s2.editdoc/1: frozen padding (the S1 lattice defaults) and the length band of a person's edit.
LEAD_US = 350_000
TAIL_US = 450_000
MIN_US = 1_000_000
MAX_US = 180_000_000

_RANGE_KEYS = {"first_word", "last_word", "start_us", "end_us", "time_derivation_algo"}


class EditInvalid(ValueError):
    """A payload or an edit request that is not a valid ``CLIP_EDIT`` (a caller error, never stored)."""


def _int(value: Any) -> bool:
    return type(value) is int


def _ref(value: Any, where: str) -> dict[str, str]:
    if not (isinstance(value, Mapping) and set(value) == {"artifact_id", "sha256"}
            and isinstance(value["artifact_id"], str) and isinstance(value["sha256"], str)
            and len(value["sha256"]) == 64
            and all(c in "0123456789abcdefABCDEF" for c in value["sha256"])):
        raise EditInvalid(f"{where} must be {{artifact_id, sha256}}")
    return {"artifact_id": value["artifact_id"], "sha256": value["sha256"]}


def validate_payload(payload: Any) -> dict[str, Any]:
    """The exact schema-1 shape: no unknown key, integers only for times and indexes, a known algorithm and policy."""
    if not (isinstance(payload, Mapping)
            and set(payload) - {"openedit", "pause_cuts"} == {"schema", "kind", "source", "transcript", "range", "framing", "captions"}):
        raise EditInvalid("the payload keys are not the CLIP_EDIT schema 1 keys")
    if isinstance(payload["schema"], bool) or payload["schema"] != SCHEMA or payload["kind"] != KIND:
        raise EditInvalid("not a CLIP_EDIT schema 1 payload")
    rng = payload["range"]
    if not (isinstance(rng, Mapping) and set(rng) == _RANGE_KEYS):
        raise EditInvalid("range keys")
    if not all(_int(rng[k]) for k in ("first_word", "last_word", "start_us", "end_us")):
        raise EditInvalid("range values must be integers")
    if not (0 <= rng["first_word"] <= rng["last_word"] and 0 <= rng["start_us"] < rng["end_us"]):
        raise EditInvalid("range order")
    if rng["time_derivation_algo"] not in TIME_ALGOS:
        raise EditInvalid("unknown time derivation algorithm")
    framing = payload["framing"]
    if not (isinstance(framing, Mapping) and set(framing) == {"policy"} and framing["policy"] in FRAMING_POLICIES):
        raise EditInvalid("framing")
    captions = payload["captions"]
    off = isinstance(captions, Mapping) and set(captions) == {"enabled"} and captions["enabled"] is False
    if not off and not subtitles.valid(captions):
        raise EditInvalid("unknown or incomplete frozen caption style")
    normalized = {"schema": SCHEMA, "kind": KIND, "source": _ref(payload["source"], "source"),
                  "transcript": _ref(payload["transcript"], "transcript"),
                  "range": {k: rng[k] for k in sorted(_RANGE_KEYS)}, "framing": {"policy": framing["policy"]},
                  "captions": dict(captions)}
    if "pause_cuts" in payload:
        try:
            normalized["pause_cuts"] = timeline(payload).payload()
        except ValueError as exc:
            raise EditInvalid(str(exc)) from exc
    if "openedit" in payload:
        if off or rng["end_us"] - rng["start_us"] > openedit.MAX_LENGTH_US:
            raise EditInvalid("OpenEdit requires captions and a clip of at most 30 seconds")
        try:
            normalized["openedit"] = openedit.validate(payload["openedit"])
        except ValueError as exc:
            raise EditInvalid("invalid OpenEdit options") from exc
    return normalized


def payload_sha256(payload: Mapping[str, Any]) -> str:
    """S2-EDITDOC-02: sha256 of the canonical JSON of a valid payload (sorted keys, compact, UTF-8, no NaN)."""
    normalized = validate_whole(payload) if payload.get("kind") == WHOLE_KIND else validate_payload(payload)
    return hashlib.sha256(canonical_json(normalized)).hexdigest()


def timeline(payload: Mapping[str, Any]) -> pause_cuts.Timeline:
    if "pause_cuts" not in payload:
        return pause_cuts.Timeline(())
    rng = payload["range"]
    return pause_cuts.Timeline.from_payload(payload["pause_cuts"], rng["end_us"] - rng["start_us"])


def validate_whole(payload: Mapping[str, Any]) -> dict[str, Any]:
    required = {"schema", "kind", "source", "range", "framing", "captions", "audio_intent", "origin"}
    if (set(payload) - {"openedit"} != required or type(payload["schema"]) is not int
            or payload["schema"] != SCHEMA or payload["kind"] != WHOLE_KIND
            or payload["range"] != {"start_us": 0, "end_us": WHOLE_DURATION_US, "time_derivation_algo": WHOLE_ALGO}
            or payload["framing"] != {"policy": "FIT_BLUR"} or payload["captions"] != {"enabled": False}
            or payload["captions"]["enabled"] is not False or payload["audio_intent"] not in AUDIO_INTENTS):
        raise EditInvalid("invalid whole-composition edit")
    if not all(type(payload["range"][key]) is int for key in ("start_us", "end_us")):
        raise EditInvalid("the composition range uses integer microseconds")
    origin = payload["origin"]
    if not isinstance(origin, dict):
        raise EditInvalid("invalid whole-composition provenance")
    if origin.get("method") in ("MUSE_MOCK", "SERVER_VIDEO_MOCK", "META_VIDEO"):
        if (set(origin) != {"method", "job_id", "recipe_sha256"} or "openedit" in payload
                or payload["audio_intent"] != "AUDIBLE"):
            raise EditInvalid("invalid Studio video origin")
        ids, digest = ("job_id",), origin["recipe_sha256"]
    elif origin.get("method") == "AVATAR_MARK":
        if (set(origin) != {"method", "job_id", "recipe_sha256"} or "openedit" not in payload
                or payload["audio_intent"] != "AUDIBLE"):
            raise EditInvalid("invalid Avatar Review recipe")
        ids, digest = ("job_id",), origin["recipe_sha256"]
        from factory.backend.review import openedit
        try:
            openedit.validate(payload["openedit"])
        except ValueError as exc:
            raise EditInvalid("invalid Avatar OpenEdit finish") from exc
    else:
        if (set(origin) != {"method", "entry_id", "assembly_job_id", "packet_sha256"}
                or origin["method"] != "LOCAL_REFERENCE_EDIT" or "openedit" in payload):
            raise EditInvalid("invalid whole-composition provenance")
        ids, digest = ("entry_id", "assembly_job_id"), origin["packet_sha256"]
    if (not all(isinstance(origin[k], str) and re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", origin[k]) for k in ids)
            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
        raise EditInvalid("invalid whole-composition provenance")
    return {**payload, "source": _ref(payload["source"], "source")}


def build(*, source: Mapping[str, str], transcript: Mapping[str, str], first_word: int, last_word: int, start_us: int,
          end_us: int, algo: str, framing_policy: str, captions: dict | None = None,
          finish: dict | None = None, compact: pause_cuts.Timeline | None = None) -> dict[str, Any]:
    return validate_payload({
        "schema": SCHEMA, "kind": KIND, "source": dict(source), "transcript": dict(transcript),
        "range": {"first_word": first_word, "last_word": last_word, "start_us": start_us, "end_us": end_us,
                  "time_derivation_algo": algo},
        "framing": {"policy": framing_policy}, "captions": captions if captions is not None else {"enabled": False},
        **({"openedit": finish} if finish is not None else {}),
        **({"pause_cuts": compact.payload()} if compact is not None else {})})


def derive_range(view: TranscriptView, first_word: int, last_word: int) -> tuple[int, int]:
    """``s2.editdoc/1``: the padded SOURCE range of words ``first_word`` .. ``last_word`` (EditInvalid otherwise)."""
    n = len(view.words)
    if not (_int(first_word) and _int(last_word) and 0 <= first_word <= last_word < n):
        raise EditInvalid("the words are not inside the transcript")
    lead = min(LEAD_US, view.gaps[first_word] // 2)
    tail = min(TAIL_US, view.gaps[last_word + 1] // 2)
    start = max(0, view.words[first_word].start_us - lead)
    end = min(view.duration_us, view.words[last_word].end_us + tail)
    if not MIN_US <= end - start <= MAX_US:
        raise EditInvalid(f"the clip must last between {MIN_US // 1_000_000} and {MAX_US // 1_000_000} seconds")
    return start, end
