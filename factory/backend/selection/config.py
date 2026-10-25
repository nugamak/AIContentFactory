"""``configs/selection.toml``: the deterministic selection / ranking configuration (S1.3; DECISIONS S1.3-CONFIG).

Every value is deterministic primitive data (integers, strings, lists of strings). ``SelectionConfig.payload()`` is the
canonical serialisable form, ``identity()`` its sha256. A PipelineRun must eventually carry the payload FROZEN BY VALUE in
its configuration snapshot (finalize / activation is not part of S1.3-A): ``from_payload`` rebuilds the configuration from
such a payload and, when given the recorded hash, refuses a payload that does not match it, so the mutable file is never
read to reproduce an older committed pool.

This module also holds the two text helpers every other selection module shares (one normal form of text, canonical JSON).
"""

from __future__ import annotations

import hashlib
import json
import tomllib
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

CONFIG_NAME = "selection.toml"
ALGO_VERSION = "s1.select/1"
RANK_VERSION = "s1.rank/1"
MAX_REQUESTED_CANDIDATES = 5          # pipeline_runs.requested_candidates is CHECKed 3..5; K is valid in 1..5
LANGUAGE_PATTERN = r"^[a-z]{2,8}$"
RESERVED_LEXICON_CODES = frozenset({"none", "und"})     # "none" is what a pool reports for no lexicon; "und" is no language


class SelectionConfigError(ValueError):
    """The selection configuration is malformed or does not match the identity it was frozen under."""


def canonical_json(value: Any) -> bytes:
    """The one canonical serialisation: sorted keys, fixed separators, UTF-8, no NaN."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_text(text: str) -> str:
    """The text normal form of the selection package: NFC, casefold, NFC again."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())


def _int(**limits: int) -> Any:
    return Annotated[int, Field(strict=True, **limits)]


Ms = _int(ge=0, le=86_400_000)
PosMs = _int(ge=1, le=86_400_000)
Count = _int(ge=0, le=1_000_000)
PosCount = _int(ge=1, le=1_000_000)
Permille = _int(ge=0, le=1000)
PosPermille = _int(ge=1, le=1000)
Weight = _int(ge=-1000, le=1000)
Bits = _int(ge=0, le=32)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Meta(Strict):
    status: Literal["PROVISIONAL", "FINAL"]
    version: _int(ge=1, le=1)


class Duration(Strict):
    min_ms: PosMs
    max_ms: PosMs
    ideal_min_ms: PosMs
    ideal_max_ms: PosMs

    @model_validator(mode="after")
    def _ordered(self) -> Duration:
        if not self.min_ms <= self.ideal_min_ms <= self.ideal_max_ms <= self.max_ms or self.min_ms >= self.max_ms:
            raise ValueError("duration needs min_ms < max_ms and min_ms <= ideal_min_ms <= ideal_max_ms <= max_ms")
        return self


class Lattice(Strict):
    min_pause_ms: PosMs
    soft_pause_ms: PosMs
    strong_pause_ms: PosMs
    max_lead_ms: Ms
    max_tail_ms: Ms
    fallback_min_windows: PosCount
    max_boundaries_per_min: PosCount

    @model_validator(mode="after")
    def _ordered(self) -> Lattice:
        if not self.soft_pause_ms <= self.min_pause_ms <= self.strong_pause_ms:
            raise ValueError("lattice needs soft_pause_ms <= min_pause_ms <= strong_pause_ms")
        return self


class Cohesion(Strict):
    block_words: _int(ge=5, le=200)
    compare_blocks: _int(ge=1, le=100)
    smooth_width: _int(ge=1, le=15)
    df_stop_permille: PosPermille
    topic_snap_ms: PosMs
    suppress_blocks: _int(ge=1, le=100)
    cohesion_full_permille: PosPermille

    @field_validator("smooth_width")
    @classmethod
    def _odd(cls, value: int) -> int:
        if value % 2 == 0:
            raise ValueError("smooth_width must be odd")
        return value


class Exclusion(Strict):
    min_words: PosCount
    uncovered_tolerance_ms: Ms
    asr_floor_permille: Permille


class Pool(Strict):
    size: _int(ge=1, le=200)
    max_shared_permille: PosPermille


class Pace(Strict):
    min_mwps: PosCount
    max_mwps: PosCount
    dead_air_gap_ms: PosMs
    dead_air_free_permille: Permille
    dead_air_full_permille: PosPermille

    @model_validator(mode="after")
    def _ordered(self) -> Pace:
        if not self.min_mwps < self.max_mwps:
            raise ValueError("pace needs min_mwps < max_mwps")
        if not self.dead_air_free_permille < self.dead_air_full_permille:
            raise ValueError("pace needs dead_air_free_permille < dead_air_full_permille")
        return self


class Hook(Strict):
    opening_ms: PosMs
    min_density_mwps: PosCount
    cue_tokens: _int(ge=1, le=50)
    filler_tokens: _int(ge=1, le=10)
    end_tokens: _int(ge=1, le=100)
    cta_zone_ms: PosMs


class Asr(Strict):
    ok_permille: Permille
    span_permille: PosPermille
    low_word_permille: Permille
    low_share_free_permille: Permille
    low_share_full_permille: PosPermille
    hallucination_full_permille: PosPermille

    @model_validator(mode="after")
    def _ordered(self) -> Asr:
        if not self.low_share_free_permille < self.low_share_full_permille:
            raise ValueError("asr needs low_share_free_permille < low_share_full_permille")
        return self


class Repetition(Strict):
    ngram: _int(ge=2, le=10)
    window_words: _int(ge=2, le=1000)
    free_permille: Permille
    full_permille: PosPermille

    @model_validator(mode="after")
    def _ordered(self) -> Repetition:
        if not self.free_permille < self.full_permille or self.window_words < self.ngram:
            raise ValueError("repetition needs free_permille < full_permille and window_words >= ngram")
        return self


class Rarity(Strict):
    ok_bits: Bits
    full_bits: Bits

    @model_validator(mode="after")
    def _ordered(self) -> Rarity:
        if not self.ok_bits < self.full_bits:
            raise ValueError("rarity needs ok_bits < full_bits")
        return self


class Scenes(Strict):
    max_cuts_per_min: Count
    tolerance_ms: Ms


class Zones(Strict):
    intro_ms: Ms
    outro_ms: Ms


class Rank(Strict):
    proximity_ms: Ms
    proximity_penalty: _int(ge=0, le=1000)


FEATURE_NAMES: tuple[str, ...] = (
    "pause_start", "pause_end", "no_pause", "duration_fit", "pace", "dead_air", "opening_density", "hook_question",
    "hook_number", "hook_direct", "hook_contrast", "filler_opening", "anaphora_opening", "dangling_start",
    "dangling_end", "closure", "topic_boundary", "cohesion", "distinctive", "low_asr", "hallucination",
    "scene_alignment", "intro_zone", "outro_zone", "cta", "repetition",
)
PENALTY_FEATURES = frozenset({
    "no_pause", "dead_air", "filler_opening", "anaphora_opening", "dangling_start", "dangling_end", "low_asr",
    "hallucination", "intro_zone", "outro_zone", "cta", "repetition",
})


class Weights(Strict):
    pause_start: Weight
    pause_end: Weight
    no_pause: Weight
    duration_fit: Weight
    pace: Weight
    dead_air: Weight
    opening_density: Weight
    hook_question: Weight
    hook_number: Weight
    hook_direct: Weight
    hook_contrast: Weight
    filler_opening: Weight
    anaphora_opening: Weight
    dangling_start: Weight
    dangling_end: Weight
    closure: Weight
    topic_boundary: Weight
    cohesion: Weight
    distinctive: Weight
    low_asr: Weight
    hallucination: Weight
    scene_alignment: Weight
    intro_zone: Weight
    outro_zone: Weight
    cta: Weight
    repetition: Weight

    @model_validator(mode="after")
    def _signs(self) -> Weights:
        for name in FEATURE_NAMES:
            value = getattr(self, name)
            if name in PENALTY_FEATURES and value > 0:
                raise ValueError(f"weights.{name} is a penalty and must not be positive")
            if name not in PENALTY_FEATURES and value < 0:
                raise ValueError(f"weights.{name} is a bonus and must not be negative")
        return self


class Lexicon(Strict):
    """Optional per-language word and phrase lists. Entries are normalised, de-duplicated and sorted on load."""

    interrogatives: list[str] = Field(default_factory=list)
    direct_address: list[str] = Field(default_factory=list)
    contrast: list[str] = Field(default_factory=list)
    filler_openers: list[str] = Field(default_factory=list)
    anaphora: list[str] = Field(default_factory=list)
    connectives: list[str] = Field(default_factory=list)
    dangling_end: list[str] = Field(default_factory=list)
    closure_phrases: list[str] = Field(default_factory=list)
    cta_phrases: list[str] = Field(default_factory=list)

    @field_validator("*")
    @classmethod
    def _normal_form(cls, entries: list[str]) -> list[str]:
        out: set[str] = set()
        for entry in entries:
            text = " ".join(normalize_text(entry).split())
            if not text or any(unicodedata.category(ch).startswith("C") for ch in text):
                raise ValueError(f"lexicon entry {entry!r} is empty or holds a control character")
            out.add(text)
        return sorted(out)


class SelectionConfig(Strict):
    meta: Meta
    duration: Duration
    lattice: Lattice
    cohesion: Cohesion
    exclusion: Exclusion
    pool: Pool
    pace: Pace
    hook: Hook
    asr: Asr
    repetition: Repetition
    rarity: Rarity
    scenes: Scenes
    zones: Zones
    rank: Rank
    weights: Weights
    lexicon: dict[str, Lexicon] = Field(default_factory=dict)

    @field_validator("lexicon")
    @classmethod
    def _language_codes(cls, value: dict[str, Lexicon]) -> dict[str, Lexicon]:
        for code in value:
            if len(code) < 2 or len(code) > 8 or not code.isascii() or not code.isalpha() or code != code.lower():
                raise ValueError(f"lexicon language {code!r} is not a lower-case language code")
            if code in RESERVED_LEXICON_CODES:
                raise ValueError(f"lexicon language {code!r} is reserved")
        return value

    def payload(self) -> dict[str, Any]:
        """The canonical serialisable configuration: plain dicts, lists, strings and integers."""
        return self.model_dump(mode="json")

    def canonical_bytes(self) -> bytes:
        return canonical_json(self.payload())

    def identity(self) -> str:
        """sha256 of the canonical payload: the identity that joins the pool identity."""
        return sha256_hex(self.canonical_bytes())

    @classmethod
    def from_payload(cls, payload: Any, *, expected_sha256: str | None = None) -> SelectionConfig:
        """Rebuild the configuration from a payload frozen in a run snapshot. The payload must be canonical (exactly what
        ``payload()`` writes) and, if ``expected_sha256`` is given, hash to it."""
        config = _validate(payload, "the frozen selection payload")
        if config.payload() != payload:
            raise SelectionConfigError("the frozen selection payload is not in canonical form")
        if expected_sha256 is not None and config.identity() != expected_sha256:
            raise SelectionConfigError("the frozen selection payload does not match its recorded sha256")
        return config


def _validate(data: Any, where: str) -> SelectionConfig:
    try:
        return SelectionConfig.model_validate(data)
    except ValidationError as exc:
        problems = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()]
        raise SelectionConfigError(f"{where} is invalid: " + "; ".join(problems[:5])
                                   + (f" (+{len(problems) - 5} more)" if len(problems) > 5 else "")) from None


def load_selection_config(path: Path) -> SelectionConfig:
    path = Path(path)
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise SelectionConfigError(f"{path.name} is not valid TOML: {exc}") from None
    return _validate(data, path.name)


@lru_cache(maxsize=4)
def selection_config(configs_dir: Path) -> SelectionConfig:
    return load_selection_config(Path(configs_dir).joinpath(CONFIG_NAME))
