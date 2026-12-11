# SPDX-License-Identifier: MIT
"""Frame-aligned transcript pause cuts for Factory's existing Review renderer.

Adapted from keep_ranges, retime and audio_cut in Purffle clipper.py at
a9a82460ab2f2612f94b15cc9e3badc44b2233e8. See Purffle-MIT.txt.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from factory.backend.selection.transcript_view import TranscriptView

ALGO = "purffle.pause-cuts/1"
DIALOGUE_ALGO = "factory.dialogue-pause-cuts/1"
RENDER_ALGO = "purffle.pause-cfr/1"
DIALOGUE_RENDER_ALGO = "factory.dialogue-pause-cfr/1"
FPS = 30
AUDIO_RATE = 48_000
US = 1_000_000
LONG_PAUSE_US = 600_000
PAD_US = 150_000
MAX_CUTS = 32
MAX_CHANNEL_SPANS = 1024

Span = tuple[int, int]


@dataclass(frozen=True)
class DialogueProtection:
    """Local Silero evidence frozen against this edit's source and clip range."""

    channel_speech_us: tuple[tuple[Span, ...], ...] = ()
    model_sha256: str | None = None

    @classmethod
    def from_payload(cls, value: object, duration_us: int) -> "DialogueProtection":
        if not isinstance(value, dict) or set(value) != {"channel_speech_us", "model_sha256"}:
            raise ValueError("Invalid dialogue protection")
        channels, model = value["channel_speech_us"], value["model_sha256"]
        if channels == [] and model is None:
            return cls()
        if not (isinstance(channels, list) and len(channels) == 2
                and isinstance(model, str) and re.fullmatch(r"[a-f0-9]{64}", model)):
            raise ValueError("Invalid dialogue channel evidence")
        evidence = []
        for channel in channels:
            if not isinstance(channel, list) or len(channel) > MAX_CHANNEL_SPANS:
                raise ValueError("Invalid dialogue speech spans")
            previous = 0
            spans = []
            for pair in channel:
                if not (isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                        and previous <= pair[0] < pair[1] <= duration_us):
                    raise ValueError("Invalid dialogue speech span")
                spans.append((pair[0], pair[1]))
                previous = pair[1]
            evidence.append(tuple(spans))
        return cls(tuple(evidence), model)

    def payload(self) -> dict:
        return {"channel_speech_us": [[list(span) for span in side] for side in self.channel_speech_us],
                "model_sha256": self.model_sha256}


@dataclass(frozen=True)
class Timeline:
    """Removed half-open CFR frame intervals relative to the selected source range."""

    cuts: tuple[Span, ...]
    dialogue: DialogueProtection | None = None

    @classmethod
    def from_payload(cls, payload: dict, duration_us: int) -> "Timeline":
        if not isinstance(payload, dict):
            raise ValueError("Invalid pause-cut algorithm")
        algo = payload.get("algo")
        if algo == DIALOGUE_ALGO and set(payload) == {"algo", "cuts", "dialogue"}:
            dialogue = DialogueProtection.from_payload(payload["dialogue"], duration_us)
        elif algo == ALGO and set(payload) == {"algo", "cuts"}:
            dialogue = None
        else:
            raise ValueError("Invalid pause-cut algorithm")
        cuts = payload["cuts"]
        if not isinstance(cuts, list) or len(cuts) > MAX_CUTS:
            raise ValueError("Invalid pause-cut count")
        limit = (duration_us * FPS) // US
        previous = 0
        for pair in cuts:
            if (not isinstance(pair, list) or len(pair) != 2 or any(type(n) is not int for n in pair)
                    or not previous < pair[0] < pair[1] < limit):
                raise ValueError("Invalid pause-cut frame interval")
            previous = pair[1]
        result = cls(tuple(tuple(pair) for pair in cuts), dialogue)
        if cuts and result.relative_us(duration_us) < US:
            raise ValueError("A compacted clip must be at least one second")
        return result

    def payload(self) -> dict:
        cuts = [list(pair) for pair in self.cuts]
        if self.dialogue is not None:
            return {"algo": DIALOGUE_ALGO, "cuts": cuts, "dialogue": self.dialogue.payload()}
        return {"algo": ALGO, "cuts": cuts}

    def rederive(self, view: TranscriptView, start_us: int, end_us: int) -> "Timeline":
        if self.dialogue is not None:
            return plan_dialogue(view, start_us, end_us, self.dialogue)
        return plan(view, start_us, end_us)

    def relative_us(self, value: int) -> int:
        """Map one clip-relative timestamp to output time, clamping removed intervals."""
        clock = value * FPS
        removed = sum(max(0, min(clock, end * US) - start * US) for start, end in self.cuts)
        return (clock - removed) // FPS

    def video_filter(self) -> str:
        excluded = "+".join(f"between(n,{start},{end - 1})" for start, end in self.cuts)
        return f"select='not({excluded})',setpts=N/({FPS}*TB)"

    def audio_graph(self, stream: int, resample: str) -> str:
        """Use the exact sample at each kept frame; retain the input channel layout."""
        labels = [f"[p{i}]" for i in range(len(self.cuts) + 1)]
        pieces = []
        samples_per_frame = AUDIO_RATE // FPS
        for i, label in enumerate(labels):
            start = self.cuts[i - 1][1] if i else 0
            end = self.cuts[i][0] if i < len(self.cuts) else None
            stop = f":end_sample={end * samples_per_frame}" if end is not None else ""
            pieces.append(f"{label}atrim=start_sample={start * samples_per_frame}{stop},asetpts=PTS-STARTPTS[a{i}]")
        outputs = "".join(f"[a{i}]" for i in range(len(labels)))
        return (f"[0:{stream}]{resample},asplit={len(labels)}{''.join(labels)};"
                + ";".join(pieces) + f";{outputs}concat=n={len(labels)}:v=0:a=1[a]")


def plan(view: TranscriptView, start_us: int, end_us: int) -> Timeline:
    """Shorten internal pauses while leaving every recognized word and uncovered speech span intact."""
    intervals = [(word.start_us, word.end_us) for word in view.words
                 if word.start_us < end_us and word.end_us > start_us]
    if not intervals:
        return Timeline(())
    intervals.extend((begin, end) for begin, end in view.uncovered_us if begin < end_us and end > start_us)
    intervals.sort()
    cuts = []
    previous_end = intervals[0][1]
    final_frame = ((end_us - start_us) * FPS) // US
    for begin, end in intervals[1:]:
        if begin - previous_end > LONG_PAUSE_US:
            # Round inward so a cut cannot remove any of either protected interval.
            left = ((previous_end + PAD_US - start_us) * FPS + US - 1) // US
            right = ((begin - PAD_US - start_us) * FPS) // US
            if 0 < left < right < final_frame:
                cuts.append((left, right))
        previous_end = max(previous_end, end)
    strongest = sorted(cuts, key=lambda span: span[0] - span[1])[:MAX_CUTS]
    result = Timeline(tuple(sorted(strongest)))
    return result if result.relative_us(end_us - start_us) >= US else Timeline(())


def merge_spans(spans: Iterable[Span]) -> list[Span]:
    merged: list[Span] = []
    for start, end in sorted(spans):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        else:
            merged.append((start, end))
    return merged


def veto_frames(timeline: Timeline, intervals: Iterable[Span]) -> Timeline:
    """Narrow the baseline using clip-relative speech intervals and frame-aligned padding."""
    protected = merge_spans(((begin - PAD_US) * FPS // US, ((end + PAD_US) * FPS + US - 1) // US)
                            for begin, end in intervals)
    remaining = []
    minimum = (LONG_PAUSE_US - 2 * PAD_US) * FPS // US
    for start, end in timeline.cuts:
        cursor = start
        for left, right in protected:
            if right <= cursor:
                continue
            if left >= end:
                break
            if left - cursor >= minimum:
                remaining.append((cursor, left))
            cursor = max(cursor, right)
            if cursor >= end:
                break
        if end - cursor >= minimum:
            remaining.append((cursor, end))
    strongest = sorted(remaining, key=lambda span: span[0] - span[1])[:MAX_CUTS]
    return Timeline(tuple(sorted(strongest)))


def plan_dialogue(view: TranscriptView, start_us: int, end_us: int, protection: DialogueProtection) -> Timeline:
    """Narrow the ordinary cut proposal with bound mono and any frozen source-channel evidence."""
    spans = [(max(0, begin - start_us), min(end_us, end) - start_us)
             for begin, end in view.speech_us if begin < end_us and start_us < end]
    for side in protection.channel_speech_us:
        spans.extend(side)
    guarded = veto_frames(plan(view, start_us, end_us), spans)
    return Timeline(guarded.cuts, protection)
