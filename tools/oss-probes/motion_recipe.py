"""Offline data projection for one OpenMotion Product Story recipe. No package execution."""
from hashlib import sha256
import json
import re

from factory.backend.core.ids import hash_payload

REVISION = "056d8855a794922838407415eeeec470f2392a02"
# Package 0.1.0, spec 0.2. Pins are checked separately at the read-only trial.
SEQUENCE = (
    ("promise", "headline", "typography.h1", 0, 3, 48),
    ("proof", "evidence", "typography.body", 3, 8, 100),
    ("close", "action", "typography.body", 8, 12, 32),
)
DAILY = (0, 5, 10, 15)
STYLE = "d633dd9da0742697e73fc800fc08acf5fe47d78a45c95d16348df46ed0a7d299"
NOTICE = "a83f1e703e5aeb569f5007e82a9e0d1cbe546911ae983b3b42a5bf20ce06b351"


def style_630(movie: bytes, notice: bytes) -> dict:
    if sha256(movie).hexdigest() != STYLE or sha256(notice).hexdigest() != NOTICE:
        raise ValueError("unverified original or MIT notice")
    return dict(number=630, take="158b", video_sha256=STYLE, notice_sha256=NOTICE,
                source="21d98c164488e72c8a36d21b4824247d39ea9118", frames=144, fps=24)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _copy(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or not re.fullmatch(r"[a-zA-Zа-яА-ЯёЁ0-9 ,.…!?()«»—–-]+", value)):
        raise ValueError("expected plain RU/EN copy")
    return value


def preview(data: bytes, approved_copy: dict, language: str, *, insert=None) -> dict:
    """Compare with independent author input. Preserve both timelines, grant no permissions."""
    if len(data) > 8192 or language not in ("ru", "en"):
        raise ValueError("unsupported size or language")
    if set(approved_copy) != {"subject", "headline", "evidence", "action"}:
        raise ValueError("invalid input fields")
    subject = _copy(approved_copy["subject"], 48)
    rows = []
    for key, field, role, start, end, limit in SEQUENCE:
        rows.append(dict(id=key, input=field, typeRole=role, start=start, end=end,
                         text=_copy(approved_copy[field], limit)))
    expected = dict(status="plan-only", subject=subject, design="DESIGN.md",
                    unit="seconds", audio="silent", scenes=rows)
    body = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    if body != expected or any(type(r[k]) is not int for r in body["scenes"] for k in ("start", "end")):
        raise ValueError("unapproved sequence, text or capability")
    visual = style_630(*insert) if insert is not None else None
    clock = (0, 4, 10, 15) if visual else DAILY
    shots = [dict(id=r["id"], text=r["text"], original_s=[r["start"], r["end"]],
                  proposed_s=list(clock[i:i + 2])) for i, r in enumerate(rows)]
    return dict(schema="probe.product-story/1", recipe_revision=REVISION, language=language,
                source_sha256=sha256(data).hexdigest(), subject=subject, shots=shots,
                workflow="workflow.wf_tech_explainer_15s", audio="silent", external_calls=False,
                **({"second_shot": visual} if visual else {}))


def draft(data, approved_copy, language, *, confirmed_preview_sha256, insert=None):
    """Emit only narrative fields. Factory still owns the cast, media, rights and launch."""
    proposal = preview(data, approved_copy, language, insert=insert)
    if hash_payload(proposal) != confirmed_preview_sha256:
        raise ValueError("confirm the exact proposed retiming")
    return [dict(scene=proposal["subject"], action=s["text"], duration=s["proposed_s"][1] - s["proposed_s"][0])
            for s in proposal["shots"]]
