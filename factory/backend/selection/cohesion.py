"""The weak topic signal: TextTiling (Hearst 1997) on blocks of words, in integer arithmetic and without word lists
(S1.3; DECISIONS S1.3-PUNCT, S1.3-LANG, S1.3-DETERMINISM).

The transcript is cut into blocks of ``block_words`` words (the pseudo-sentences of classic TextTiling: it needs no
punctuation). Terms that occur in ``df_stop_permille`` of the blocks are pseudo-stopwords of THIS document, so no
per-language list is needed. The similarity of the ``compare_blocks`` blocks before and after every gap is a fixed-point
cosine (``math.isqrt``), smoothed, turned into depth scores and thresholded at mean - std / 2 like NLTK's default; the
deepest valleys (a valley of depth 0 is none), at least ``suppress_blocks`` apart, are the topic peaks. A topic peak is coarse (about one block, several
seconds): it is only ever a bonus near a real pause, never a cut point.

``rarity_bits`` (integer log2 of blocks / blocks containing the term) feeds the distinctiveness feature.
"""

from __future__ import annotations

import bisect
from collections import Counter
from dataclasses import dataclass
from math import isqrt

from factory.backend.selection.config import SelectionConfig
from factory.backend.selection.transcript_view import TranscriptView

MIN_TOKEN_CHARS = 3        # a token of one or two characters is never content


@dataclass(frozen=True)
class TopicMap:
    block_words: int
    blocks: int
    stop: frozenset[str]                       # this document's pseudo-stopwords
    df: dict[str, int]                         # blocks containing each candidate term
    sim: tuple[int, ...]                       # smoothed similarity of gap g (block g | block g + 1), 0..1000
    peaks: tuple[tuple[int, int], ...]         # (time_us, depth), ascending by time
    pref_sim: tuple[int, ...]                  # prefix sums of ``sim``

    def rarity_bits(self, token: str) -> int:
        """0 for stopwords, short tokens and unknown terms; else the integer log2 of (blocks / blocks holding it)."""
        count = self.df.get(token, 0)
        if len(token) < MIN_TOKEN_CHARS or token in self.stop or count == 0:
            return 0
        return (self.blocks // count).bit_length()

    def peak_distance_us(self, time_us: int) -> int | None:
        """Distance from ``time_us`` to the nearest topic peak, or None when the transcript has none."""
        if not self.peaks:
            return None
        times = [t for t, _depth in self.peaks]
        k = bisect.bisect_left(times, time_us)
        near = [abs(times[j] - time_us) for j in (k - 1, k) if 0 <= j < len(times)]
        return min(near)

    def inner_cohesion(self, first_word: int, end_word: int) -> int | None:
        """Mean smoothed similarity of the gaps between the blocks that lie wholly inside words ``[first, end)``; None when
        fewer than two blocks do."""
        w = self.block_words
        first_block = (first_word + w - 1) // w
        last_block = end_word // w                      # exclusive
        count = last_block - 1 - first_block
        if count < 1:
            return None
        return (self.pref_sim[last_block - 1] - self.pref_sim[first_block]) // count


def _cosine_permille(left: Counter[str], right: Counter[str]) -> int:
    dot = sum(v * right[t] for t, v in left.items() if t in right)
    na = sum(v * v for v in left.values())
    nb = sum(v * v for v in right.values())
    if not dot or not na or not nb:
        return 0
    return isqrt(dot * dot * 1_000_000 // (na * nb))


def analyze(view: TranscriptView, cfg: SelectionConfig) -> TopicMap:
    c = cfg.cohesion
    w = c.block_words
    n_blocks = len(view.words) // w
    candidates = [[t for t in (view.words[i].token for i in range(b * w, (b + 1) * w)) if len(t) >= MIN_TOKEN_CHARS]
                  for b in range(n_blocks)]
    df: Counter[str] = Counter()
    for block in candidates:
        for term in sorted(set(block)):                 # sorted: the dict's own order never depends on string hashing
            df[term] += 1
    limit = max(2, n_blocks * c.df_stop_permille // 1000)
    stop = frozenset(t for t, count in df.items() if count >= limit)
    content = [Counter(t for t in block if t not in stop) for block in candidates]

    gaps: list[int] = []
    for g in range(n_blocks - 1):
        left: Counter[str] = Counter()
        right: Counter[str] = Counter()
        for b in range(max(0, g - c.compare_blocks + 1), g + 1):
            left.update(content[b])
        for b in range(g + 1, min(n_blocks, g + 1 + c.compare_blocks)):
            right.update(content[b])
        gaps.append(_cosine_permille(left, right))
    half = c.smooth_width // 2
    sim = [sum(gaps[max(0, i - half):i + half + 1]) // len(gaps[max(0, i - half):i + half + 1]) for i in range(len(gaps))]

    depth = [0] * len(sim)
    clip = min(max(len(sim) // 10, 2), 5)
    for i in range(clip, len(sim) - clip):
        left_peak, j = sim[i], i
        while j > 0 and sim[j - 1] >= left_peak:
            left_peak, j = sim[j - 1], j - 1
        right_peak, j = sim[i], i
        while j < len(sim) - 1 and sim[j + 1] >= right_peak:
            right_peak, j = sim[j + 1], j + 1
        depth[i] = left_peak + right_peak - 2 * sim[i]
    chosen: list[int] = []
    if depth:
        mean = sum(depth) // len(depth)
        deviation = isqrt(sum((d - mean) * (d - mean) for d in depth) // len(depth))
        cutoff = mean - deviation // 2
        for i in sorted((i for i, d in enumerate(depth) if d > cutoff and d > 0), key=lambda i: (-depth[i], i)):
            if all(abs(i - p) >= c.suppress_blocks for p in chosen):
                chosen.append(i)
    peaks = tuple(sorted((view.words[(i + 1) * w].start_us, depth[i]) for i in chosen))

    prefix = [0]
    for value in sim:
        prefix.append(prefix[-1] + value)
    return TopicMap(block_words=w, blocks=n_blocks, stop=stop, df=dict(df), sim=tuple(sim), peaks=peaks,
                    pref_sim=tuple(prefix))
