"""'Why this clip': the persisted S1 reason codes as user-safe phrases (DECISIONS S2-EDITDOC-20).

Every code is one of ``selection.features.REASON_CODES``. A reason with positive points is a STRENGTH, with negative
points a CAUTION; the points themselves, the score and ``order_value`` never leave the backend, and no confidence band
is derived while the weights are PROVISIONAL (S1.3-B-WEIGHTS).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

STRENGTH, CAUTION = "STRENGTH", "CAUTION"

# code -> (phrase when it helped, phrase when it counted against the clip)
PHRASES: dict[str, tuple[str, str]] = {
    "PAUSE_START": ("Starts at a natural pause", "Does not start at a pause"),
    "PAUSE_END": ("Ends at a natural pause", "Does not end at a pause"),
    "BOUNDARY_NO_PAUSE": ("Clean cut points", "May cut mid-speech"),
    "DURATION_FIT": ("Good short-form length", "Length is far from the ideal"),
    "PACE_FIT": ("Comfortable speaking pace", "Pace may feel too fast or too slow"),
    "DEAD_AIR": ("Little dead air", "Contains long silences"),
    "OPENING_DENSITY": ("Strong, dense opening", "Slow opening"),
    "HOOK_QUESTION": ("Opens with a question", "Question opening"),
    "HOOK_NUMBER": ("Opens with a number", "Number opening"),
    "HOOK_DIRECT_ADDRESS": ("Speaks directly to the viewer", "Direct-address opening"),
    "HOOK_CONTRAST": ("Opens with a contrast", "Contrast opening"),
    "FILLER_OPENING": ("Opening without filler words", "Starts with filler words"),
    "ANAPHORA_OPENING": ("Self-contained opening", "May begin mid-thought"),
    "DANGLING_START": ("Self-contained start", "May begin mid-thought"),
    "DANGLING_END": ("Self-contained ending", "May end mid-thought"),
    "CLOSURE_CUE": ("Ends with a closing line", "Ending may feel unfinished"),
    "TOPIC_BOUNDARY": ("Follows a topic change", "Crosses a topic change"),
    "COHESIVE": ("Stays on one topic", "Jumps between topics"),
    "DISTINCTIVE_TERMS": ("Specific, distinctive content", "Generic content"),
    "LOW_ASR_CONFIDENCE": ("Clear speech", "Speech may be unclear"),
    "HALLUCINATION_IN_WINDOW": ("Reliable transcript", "Transcript may be unreliable here"),
    "SCENE_ALIGNED": ("Cuts line up with scene changes", "Cuts do not line up with scenes"),
    "INTRO_ZONE": ("Away from the intro", "Close to the video's intro"),
    "OUTRO_ZONE": ("Away from the outro", "Close to the video's outro"),
    "CTA_OR_SPONSOR": ("No call to action or sponsor", "Contains a call to action or sponsor"),
    "REPETITION": ("No repetition", "Repeats itself"),
}


def why(reasons: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """The item's persisted ``[{code, points}]`` as ``[{code, kind, text}]`` in the persisted order; unknown codes and
    zero points are skipped (never invented)."""
    out: list[dict[str, str]] = []
    for reason in reasons:
        code, points = reason.get("code"), reason.get("points")
        if code not in PHRASES or type(points) is not int or points == 0:
            continue
        good, bad = PHRASES[code]
        out.append({"code": code, "kind": STRENGTH if points > 0 else CAUTION, "text": good if points > 0 else bad})
    return out
