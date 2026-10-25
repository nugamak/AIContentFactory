"""``configs/selection.toml``: the deterministic selection / ranking configuration (S1.3; DECISIONS S1.3-CONFIG,
S1.3-A-REVIEW-STDLIB, S1.3-A-REVIEW-FLOOR).

Frozen stdlib dataclasses, validated whenever they are built (``from_data``, a direct call or ``dataclasses.replace``):
every section has exactly its keys, every number is a real ``int`` (``type(x) is int``, so a bool is never an integer)
inside its range, and the cross-field rules hold. Lexicon entries get one normal form and are stored as sorted tuples,
the lexicon table is read-only. ``SelectionConfig.payload()`` is the canonical serialisable form, ``identity()`` its
sha256. A PipelineRun carries the payload FROZEN BY VALUE in its configuration snapshot (S1.3-B-CONFIG-FREEZE):
``from_payload`` rebuilds the configuration from such a payload and, when given the recorded hash, refuses a payload
that does not match it, so the mutable file is never read to reproduce an older committed pool.

This module also holds the text helpers every other selection module shares (one normal form of text, canonical JSON).
"""

from __future__ import annotations

import hashlib
import json
import tomllib
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar

CONFIG_NAME = "selection.toml"
ALGO_VERSION = "s1.select/1"
RANK_VERSION = "s1.rank/1"
MAX_REQUESTED_CANDIDATES = 5          # pipeline_runs.requested_candidates is CHECKed 3..5; K is valid in 1..5
LANGUAGE_PATTERN = r"^[a-z]{2,8}$"
RESERVED_LEXICON_CODES = frozenset({"none", "und"})     # "none" is what a pool reports for no lexicon; "und" is no language
STATUSES = ("PROVISIONAL", "FINAL")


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


def _int(low: int, high: int) -> Any:
    """A required dataclass field holding an integer in ``low..high``."""
    return field(metadata={"range": (low, high)})


MS, POS_MS = (0, 86_400_000), (1, 86_400_000)
COUNT, POS_COUNT = (0, 1_000_000), (1, 1_000_000)
PERMILLE, POS_PERMILLE = (0, 1000), (1, 1000)
WEIGHT = (-1000, 1000)
BITS = (0, 32)


@dataclass(frozen=True)
class _Section:
    """A table of integers: every field is checked against its range, then the section's own cross-field rules."""

    NAME: ClassVar[str] = ""

    def __post_init__(self) -> None:
        for f in fields(self):
            low, high = f.metadata["range"]
            value = getattr(self, f.name)
            if type(value) is not int or not low <= value <= high:
                raise SelectionConfigError(f"{self.NAME}.{f.name} must be an integer in {low}..{high}, not {value!r}")
        self._check()

    def _check(self) -> None:
        """The cross-field rules of the section (none by default)."""


@dataclass(frozen=True)
class Meta:
    status: str
    version: int

    def __post_init__(self) -> None:
        if not isinstance(self.status, str) or self.status not in STATUSES:
            raise SelectionConfigError(f"meta.status must be one of {', '.join(STATUSES)}, not {self.status!r}")
        if type(self.version) is not int or self.version != 1:
            raise SelectionConfigError(f"meta.version must be the integer 1, not {self.version!r}")


@dataclass(frozen=True)
class Duration(_Section):
    NAME: ClassVar[str] = "duration"
    min_ms: int = _int(*POS_MS)
    max_ms: int = _int(*POS_MS)
    ideal_min_ms: int = _int(*POS_MS)
    ideal_max_ms: int = _int(*POS_MS)

    def _check(self) -> None:
        if not self.min_ms <= self.ideal_min_ms <= self.ideal_max_ms <= self.max_ms or self.min_ms >= self.max_ms:
            raise SelectionConfigError("duration needs min_ms < max_ms and min_ms <= ideal_min_ms <= ideal_max_ms <= max_ms")


@dataclass(frozen=True)
class Lattice(_Section):
    NAME: ClassVar[str] = "lattice"
    min_pause_ms: int = _int(*POS_MS)
    soft_pause_ms: int = _int(*POS_MS)
    strong_pause_ms: int = _int(*POS_MS)
    max_lead_ms: int = _int(*MS)
    max_tail_ms: int = _int(*MS)
    fallback_min_windows: int = _int(*POS_COUNT)
    max_boundaries_per_min: int = _int(*POS_COUNT)

    def _check(self) -> None:
        if not self.soft_pause_ms <= self.min_pause_ms <= self.strong_pause_ms:
            raise SelectionConfigError("lattice needs soft_pause_ms <= min_pause_ms <= strong_pause_ms")


@dataclass(frozen=True)
class Cohesion(_Section):
    NAME: ClassVar[str] = "cohesion"
    block_words: int = _int(5, 200)
    compare_blocks: int = _int(1, 100)
    smooth_width: int = _int(1, 15)
    df_stop_permille: int = _int(*POS_PERMILLE)
    topic_snap_ms: int = _int(*POS_MS)
    suppress_blocks: int = _int(1, 100)
    cohesion_full_permille: int = _int(*POS_PERMILLE)

    def _check(self) -> None:
        if self.smooth_width % 2 == 0:
            raise SelectionConfigError("cohesion.smooth_width must be odd")


@dataclass(frozen=True)
class Exclusion(_Section):
    NAME: ClassVar[str] = "exclusion"
    min_words: int = _int(*POS_COUNT)
    uncovered_tolerance_ms: int = _int(*MS)
    asr_floor_permille: int = _int(*PERMILLE)

    def _check(self) -> None:
        if self.asr_floor_permille != 0:
            raise SelectionConfigError("exclusion.asr_floor_permille must be 0: a hard ASR floor stays locked until the "
                                       "Golden Set justifies one (S1.3-A-REVIEW-FLOOR)")


@dataclass(frozen=True)
class Pool(_Section):
    NAME: ClassVar[str] = "pool"
    size: int = _int(1, 200)
    max_shared_permille: int = _int(*POS_PERMILLE)


@dataclass(frozen=True)
class Pace(_Section):
    NAME: ClassVar[str] = "pace"
    min_mwps: int = _int(*POS_COUNT)
    max_mwps: int = _int(*POS_COUNT)
    dead_air_gap_ms: int = _int(*POS_MS)
    dead_air_free_permille: int = _int(*PERMILLE)
    dead_air_full_permille: int = _int(*POS_PERMILLE)

    def _check(self) -> None:
        if not self.min_mwps < self.max_mwps:
            raise SelectionConfigError("pace needs min_mwps < max_mwps")
        if not self.dead_air_free_permille < self.dead_air_full_permille:
            raise SelectionConfigError("pace needs dead_air_free_permille < dead_air_full_permille")


@dataclass(frozen=True)
class Hook(_Section):
    NAME: ClassVar[str] = "hook"
    opening_ms: int = _int(*POS_MS)
    min_density_mwps: int = _int(*POS_COUNT)
    cue_tokens: int = _int(1, 50)
    filler_tokens: int = _int(1, 10)
    end_tokens: int = _int(1, 100)
    cta_zone_ms: int = _int(*POS_MS)


@dataclass(frozen=True)
class Asr(_Section):
    NAME: ClassVar[str] = "asr"
    ok_permille: int = _int(*PERMILLE)
    span_permille: int = _int(*POS_PERMILLE)
    low_word_permille: int = _int(*PERMILLE)
    low_share_free_permille: int = _int(*PERMILLE)
    low_share_full_permille: int = _int(*POS_PERMILLE)
    hallucination_full_permille: int = _int(*POS_PERMILLE)

    def _check(self) -> None:
        if not self.low_share_free_permille < self.low_share_full_permille:
            raise SelectionConfigError("asr needs low_share_free_permille < low_share_full_permille")


@dataclass(frozen=True)
class Repetition(_Section):
    NAME: ClassVar[str] = "repetition"
    ngram: int = _int(2, 10)
    window_words: int = _int(2, 1000)
    free_permille: int = _int(*PERMILLE)
    full_permille: int = _int(*POS_PERMILLE)

    def _check(self) -> None:
        if not self.free_permille < self.full_permille or self.window_words < self.ngram:
            raise SelectionConfigError("repetition needs free_permille < full_permille and window_words >= ngram")


@dataclass(frozen=True)
class Rarity(_Section):
    NAME: ClassVar[str] = "rarity"
    ok_bits: int = _int(*BITS)
    full_bits: int = _int(*BITS)

    def _check(self) -> None:
        if not self.ok_bits < self.full_bits:
            raise SelectionConfigError("rarity needs ok_bits < full_bits")


@dataclass(frozen=True)
class Scenes(_Section):
    NAME: ClassVar[str] = "scenes"
    max_cuts_per_min: int = _int(*COUNT)
    tolerance_ms: int = _int(*MS)


@dataclass(frozen=True)
class Zones(_Section):
    NAME: ClassVar[str] = "zones"
    intro_ms: int = _int(*MS)
    outro_ms: int = _int(*MS)


@dataclass(frozen=True)
class Rank(_Section):
    NAME: ClassVar[str] = "rank"
    proximity_ms: int = _int(*MS)
    proximity_penalty: int = _int(0, 1000)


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


@dataclass(frozen=True)
class Weights(_Section):
    NAME: ClassVar[str] = "weights"
    pause_start: int = _int(*WEIGHT)
    pause_end: int = _int(*WEIGHT)
    no_pause: int = _int(*WEIGHT)
    duration_fit: int = _int(*WEIGHT)
    pace: int = _int(*WEIGHT)
    dead_air: int = _int(*WEIGHT)
    opening_density: int = _int(*WEIGHT)
    hook_question: int = _int(*WEIGHT)
    hook_number: int = _int(*WEIGHT)
    hook_direct: int = _int(*WEIGHT)
    hook_contrast: int = _int(*WEIGHT)
    filler_opening: int = _int(*WEIGHT)
    anaphora_opening: int = _int(*WEIGHT)
    dangling_start: int = _int(*WEIGHT)
    dangling_end: int = _int(*WEIGHT)
    closure: int = _int(*WEIGHT)
    topic_boundary: int = _int(*WEIGHT)
    cohesion: int = _int(*WEIGHT)
    distinctive: int = _int(*WEIGHT)
    low_asr: int = _int(*WEIGHT)
    hallucination: int = _int(*WEIGHT)
    scene_alignment: int = _int(*WEIGHT)
    intro_zone: int = _int(*WEIGHT)
    outro_zone: int = _int(*WEIGHT)
    cta: int = _int(*WEIGHT)
    repetition: int = _int(*WEIGHT)

    def _check(self) -> None:
        for name in FEATURE_NAMES:
            value = getattr(self, name)
            if name in PENALTY_FEATURES and value > 0:
                raise SelectionConfigError(f"weights.{name} is a penalty and must not be positive")
            if name not in PENALTY_FEATURES and value < 0:
                raise SelectionConfigError(f"weights.{name} is a bonus and must not be negative")


def _normal_entries(entries: Any, where: str) -> tuple[str, ...]:
    """Lexicon entries in their normal form (NFC + casefold, single spaces), de-duplicated, sorted."""
    if not isinstance(entries, (list, tuple)):
        raise SelectionConfigError(f"{where} must be a list of strings")
    out: set[str] = set()
    for entry in entries:
        if not isinstance(entry, str):
            raise SelectionConfigError(f"{where} holds {entry!r}, which is not a string")
        text = " ".join(normalize_text(entry).split())
        if not text or any(unicodedata.category(ch).startswith("C") for ch in text):
            raise SelectionConfigError(f"lexicon entry {entry!r} is empty or holds a control character")
        out.add(text)
    return tuple(sorted(out))


@dataclass(frozen=True)
class Lexicon:
    """Optional per-language word and phrase lists; every list is stored normalised, de-duplicated and sorted."""

    interrogatives: tuple[str, ...] = ()
    direct_address: tuple[str, ...] = ()
    contrast: tuple[str, ...] = ()
    filler_openers: tuple[str, ...] = ()
    anaphora: tuple[str, ...] = ()
    connectives: tuple[str, ...] = ()
    dangling_end: tuple[str, ...] = ()
    closure_phrases: tuple[str, ...] = ()
    cta_phrases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for f in fields(self):
            object.__setattr__(self, f.name, _normal_entries(getattr(self, f.name), f"lexicon.{f.name}"))


LEXICON_LISTS = tuple(f.name for f in fields(Lexicon))
_SECTIONS: dict[str, type] = {
    "meta": Meta, "duration": Duration, "lattice": Lattice, "cohesion": Cohesion, "exclusion": Exclusion, "pool": Pool,
    "pace": Pace, "hook": Hook, "asr": Asr, "repetition": Repetition, "rarity": Rarity, "scenes": Scenes,
    "zones": Zones, "rank": Rank, "weights": Weights,
}


def _check_language_code(code: Any) -> None:
    if not isinstance(code, str) or len(code) < 2 or len(code) > 8 or not code.isascii() or not code.isalpha() \
            or code != code.lower():
        raise SelectionConfigError(f"lexicon language {code!r} is not a lower-case language code")
    if code in RESERVED_LEXICON_CODES:
        raise SelectionConfigError(f"lexicon language {code!r} is reserved")


@dataclass(frozen=True)
class SelectionConfig:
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
    lexicon: Mapping[str, Lexicon] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name, kind in _SECTIONS.items():
            if type(getattr(self, name)) is not kind:
                raise SelectionConfigError(f"{name} must be a {kind.__name__} section")
        if not isinstance(self.lexicon, Mapping):
            raise SelectionConfigError("lexicon must be a table of languages")
        for code, lex in self.lexicon.items():
            _check_language_code(code)
            if type(lex) is not Lexicon:
                raise SelectionConfigError(f"lexicon.{code} must be a Lexicon")
        object.__setattr__(self, "lexicon", MappingProxyType({code: self.lexicon[code] for code in sorted(self.lexicon)}))

    def payload(self) -> dict[str, Any]:
        """The canonical serialisable configuration: plain dicts, lists, strings and integers."""
        out: dict[str, Any] = {name: {f.name: getattr(getattr(self, name), f.name) for f in fields(getattr(self, name))}
                               for name in _SECTIONS}
        out["lexicon"] = {code: {name: list(getattr(lex, name)) for name in LEXICON_LISTS}
                          for code, lex in self.lexicon.items()}
        return out

    def canonical_bytes(self) -> bytes:
        return canonical_json(self.payload())

    def identity(self) -> str:
        """sha256 of the canonical payload: the identity that joins the pool identity."""
        return sha256_hex(self.canonical_bytes())

    @classmethod
    def from_data(cls, data: Any, *, where: str = "the selection configuration") -> SelectionConfig:
        """Build and validate a configuration from plain data (a parsed TOML file or a payload)."""
        try:
            return cls._build(data)
        except SelectionConfigError as exc:
            raise SelectionConfigError(f"{where} is invalid: {exc}") from None

    @classmethod
    def _build(cls, data: Any) -> SelectionConfig:
        top = _table(data, "the configuration")
        unknown = sorted(repr(k) for k in top if k not in _SECTIONS and k != "lexicon")
        missing = [k for k in _SECTIONS if k not in top]
        if unknown or missing:
            raise SelectionConfigError(f"the configuration has the wrong tables (missing {missing}, unknown {unknown})")
        sections = {name: _section(kind, top[name], name) for name, kind in _SECTIONS.items()}
        languages = _table(top.get("lexicon", {}), "lexicon")
        lexicon = {code: _lexicon(languages[code], f"lexicon.{code}") for code in languages}
        return cls(**sections, lexicon=lexicon)

    @classmethod
    def from_payload(cls, payload: Any, *, expected_sha256: str | None = None) -> SelectionConfig:
        """Rebuild the configuration from a payload frozen in a run snapshot. The payload must be canonical (exactly what
        ``payload()`` writes) and, if ``expected_sha256`` is given, hash to it."""
        config = cls.from_data(payload, where="the frozen selection payload")
        if config.payload() != payload:
            raise SelectionConfigError("the frozen selection payload is not in canonical form")
        if expected_sha256 is not None and config.identity() != expected_sha256:
            raise SelectionConfigError("the frozen selection payload does not match its recorded sha256")
        return config


def _table(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SelectionConfigError(f"{where} must be a table")
    return value


def _section(kind: type, value: Any, name: str) -> Any:
    table = _table(value, name)
    expected = [f.name for f in fields(kind)]
    unknown = sorted(repr(k) for k in table if k not in expected)
    missing = [k for k in expected if k not in table]
    if unknown or missing:
        raise SelectionConfigError(f"{name} has the wrong keys (missing {missing}, unknown {unknown})")
    return kind(**{k: table[k] for k in expected})


def _lexicon(value: Any, where: str) -> Lexicon:
    table = _table(value, where)
    unknown = sorted(repr(k) for k in table if k not in LEXICON_LISTS)
    if unknown:
        raise SelectionConfigError(f"{where} has unknown lists {unknown}")
    return Lexicon(**{name: table[name] for name in LEXICON_LISTS if name in table})


def load_selection_config(path: Path) -> SelectionConfig:
    path = Path(path)
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise SelectionConfigError(f"{path.name} is not valid TOML: {exc}") from None
    return SelectionConfig.from_data(data, where=path.name)


@lru_cache(maxsize=4)
def selection_config(configs_dir: Path) -> SelectionConfig:
    return load_selection_config(Path(configs_dir).joinpath(CONFIG_NAME))
