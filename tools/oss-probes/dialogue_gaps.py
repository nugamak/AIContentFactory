"""Read-only comparison of ASR evidence and dialogue cuts. Not a worker or approval path."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from factory.backend.asr import transcript
from factory.backend.asr.audio import read_asr_audio
from factory.backend.asr.config import asr_config
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_model_directory
from factory.backend.asr.types import Interval
from factory.backend.selection import pool
from factory.backend.selection.config import selection_config
from factory.backend.selection.rank import rank_pool
from factory.backend.selection.transcript_view import view_of

SECOND = 1_000_000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, expected):
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f"Unexpected digest for {path.name}")
    return data


def token(text):
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def cues(data):
    """Only plain UTF-8 SubRip with numbered, non-overlapping cues."""
    def timestamp(value):
        h, m, s, ms = map(int, re.split("[:,]", value))
        return ((h * 60 + m) * 60 + s) * SECOND + ms * 1000

    previous = 0
    for block in re.split(r"\n[ \t]*\n+", data.decode("utf-8-sig").replace("\r\n", "\n").strip()):
        number, timing, *lines = block.splitlines()
        if not number.isdigit() or not lines:
            raise ValueError("Expected numbered SubRip")
        a, b = map(timestamp, timing.split(" --> "))
        if not previous <= a < b:
            raise ValueError("Overlapping or reversed cue")
        yield int(number), a, b, " ".join(lines)
        previous = b


def read_spans(wav, model, pairs, lang, duration_us, expected):
    """Decode bounded intervals twice. The recognizer never receives caption text."""
    pcm = read_asr_audio(wav, expected_frames=None)
    if pcm.duration_us != duration_us or digest(wav.read_bytes()) != expected:
        raise ValueError("ASR audio mismatch")
    if not 1 <= len(pairs) <= 10:
        raise ValueError("Expected one to ten disjoint windows")
    config = asr_config(ROOT / "configs")
    pin = config.models["small"]
    local = validate_model_directory("small", pin, model, verify_hashes=True)
    engine = open_backend(EngineSpec(local, "CPU", "int8", 4, config.decode.seed))
    previous = 0
    try:
        samples = engine.samples(pcm)
        engine.load()
        for start, end in pairs:
            if not (type(start) is int and type(end) is int and previous <= start < end <= duration_us
                    and end - start <= 30 * SECOND):
                raise ValueError("Invalid source interval")
            previous = end
            contexts = [(start, end), (max(0, start - 1_300_000), min(duration_us, end + 600_000))]
            if contexts[0] == contexts[1]:
                raise ValueError("No second context")
            reads = []
            for a, b in contexts:
                result = engine.transcribe_span(samples, Interval(a, b), config.decode_options(), language=lang)
                reads.append([asdict(s) for s in result.segments])
            yield start, end, reads
    finally:
        engine.close()


def matches(segments, a, b, text):
    target = [token(t) for t in text.split() if token(t)]
    if len(target) < 2:
        return
    words = [(s, w) for s in segments for w in s["words"] if token(w["text"])]
    for i in range(len(words) - len(target) + 1):
        part = words[i:i + len(target)]
        ws = [w for s, w in part]
        if [token(w["text"]) for w in ws] != target:
            continue
        if any(s["flags"] or w["flags"] or s["no_speech_prob"] > .6 for s, w in part):
            continue
        if any(not 60_000 <= w["end_us"] - w["start_us"] <= 2 * SECOND for w in ws):
            continue
        if any(l["end_us"] > r["start_us"] for l, r in zip(ws, ws[1:])):
            continue
        if sum(w["probability"] or 0 for w in ws) / len(ws) < .55:
            continue
        lo, hi = ws[0]["start_us"], ws[-1]["end_us"]
        if abs(a - lo) <= 2 * SECOND and abs(b - hi) <= SECOND and min(hi, b) - max(lo, a) >= 200_000:
            yield dict(part[0][0], words=ws, start_us=lo, end_us=hi,
                       text=" ".join(w["text"].strip() for w in ws))


def recover(doc, labels, windows):
    """Reject ambiguous or shifted matches and preserve every existing word and VAD interval."""
    taken = list(doc["speech_intervals_us"]) + [
        (w["start_us"], w["end_us"]) for seg in doc["segments"] for w in seg["words"]
    ]
    additions, decisions = [], []
    for start, end, reads in windows:
        for index, a, b, text in labels:
            if not start <= a < b <= end:
                continue
            row = {"cue": index, "status": "no_unique_match"}
            decisions.append(row)
            if any(min(y, b) > max(x, a) for x, y in taken):
                row["status"] = "occupied"
                continue
            found = [list(matches(segs, a, b, text)) for segs in reads]
            if len(found) != 2 or any(len(f) != 1 for f in found):
                continue
            first, second = found[0][0], found[1][0]
            delta = max(abs(x[k] - y[k]) for x, y in zip(first["words"], second["words"])
                        for k in ("start_us", "end_us"))
            if delta > 600_000:
                row["status"] = "unstable"
                continue
            lo, hi = first["start_us"], first["end_us"]
            if lo < start or hi > end or any(min(y, hi) > max(x, lo) for x, y in taken):
                row["status"] = "occupied_or_outside"
                continue
            taken.append((lo, hi))
            additions.append(first)
            row.update(status="proposed", start_us=lo, end_us=hi, max_shift_us=delta)
    # A Whisper segment can straddle a long wordless interval. Split temporary groups only.
    shadow = copy.deepcopy(doc)
    pieces = []
    for s in shadow["segments"]:
        cuts = sorted(t["start_us"] for t in additions if s["start_us"] < t["start_us"] < s["end_us"])
        if not cuts:
            pieces.append(s)
            continue
        for lo, hi in zip([s["start_us"]] + cuts, cuts + [s["end_us"]]):
            ws = [w for w in s["words"] if lo <= w["start_us"] < hi]
            if ws:
                pieces.append(dict(s, start_us=ws[0]["start_us"], end_us=ws[-1]["end_us"],
                                   text=" ".join(w["text"].strip() for w in ws), words=ws))
    combined = sorted(pieces + additions, key=lambda s: s["start_us"])
    shadow["segments"] = [dict(s, id=i) for i, s in enumerate(combined)]
    # Native Segment/Word flags are tuples. Use the same JSON boundary as the S1 reader.
    shadow = json.loads(transcript.dumps(shadow))
    transcript.validate_document(shadow)
    return shadow, decisions


def topic_start(words, phrases):
    """Exact ordered phrases provided by an editor, without model inference."""
    tokens = [token(w.text) for w in words]
    pos, first = 0, None
    for phrase in phrases:
        want = [token(t) for t in phrase.split()]
        if not want or not all(want):
            return None
        for k in range(pos, len(tokens) - len(want) + 1):
            if tokens[k:k + len(want)] == want:
                pos = k + len(want)
                if first is None:
                    first = words[k].start_us
                break
        else:
            return None
    return first


def choose(view, eligible, phrases):
    choices = []
    for w, score in eligible:
        words = view.words[w.first:w.end]
        start = topic_start(words, phrases)
        if start is None or not words[-1].text.endswith((".", "!")):
            continue
        if w.first and view.words[w.first - 1].text.endswith("?"):
            continue
        if any(k.text.endswith("?") for k in words[-2:]):
            continue
        duration = w.end_us - w.start_us
        gap = sum(max(0, r.start_us - l.end_us) for l, r in zip(words, words[1:]))
        # Punctuation is only a cue. Prefer the least unrelated lead and total duration.
        key = (duration + start - w.start_us, -score, w.start_us, w.end_us)
        choices.append((key, dict(start_us=w.start_us, end_us=w.end_us, score=score,
                                  gap_fraction=round(gap / duration, 3),
                                  status="inspect" if gap / duration > .70 else "candidate")))
    return min(choices, key=lambda t: t[0])[1] if choices else None


def compare(doc, briefs):
    cfg = selection_config(ROOT / "configs")
    view = view_of(doc, transcript_sha256=digest(transcript.dumps(doc)))
    try:
        primary = pool.build_pool(view, cfg)
    except pool.NoEligibleCandidates:
        return {"default": [], "focus": [None for _ in briefs]}
    topic = pool.analyze(view, cfg)
    bounds = pool.lattice(view, cfg, topic, primary["stats"]["boundary_level"])
    windows, _ = pool.enumerate_windows(view, cfg, bounds)
    scorer = pool.Scorer(view, cfg, topic)
    eligible = [(w, scorer.score(w).score) for w in windows]
    return {"default": [asdict(x) for x in rank_pool(primary, 5)],
            "eligible": len(eligible), "config": cfg.identity(),
            "focus": [choose(view, eligible, terms) for terms in briefs]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("transcript", type=Path)
    for option in ("audio", "model", "srt"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    plan_data = args.plan.read_bytes()
    plan = json.loads(plan_data)
    if not isinstance(plan["topics"], list) or not all(
        isinstance(group, list) and group and all(isinstance(s, str) and s.strip() for s in group)
        for group in plan["topics"]
    ):
        parser.error("Expected a list of non-empty phrase lists")
    doc = json.loads(checked(args.transcript, plan["transcript_sha256"]))
    transcript.validate_document(doc)
    result = {"plan": digest(plan_data), "before": compare(doc, plan["topics"])}
    if "windows_us" in plan:
        if not all((args.audio, args.srt, args.model)):
            parser.error("Provide the original S1 WAV, UTF-8 SubRip and pinned small model directory")
        labels = list(cues(checked(args.srt, plan["srt_sha256"])))
        reads = read_spans(args.audio, args.model, plan["windows_us"], doc["language"],
                           doc["duration_us"], plan["audio_sha256"])
        shadow, result["decisions"] = recover(doc, labels, reads)
        result["after"] = compare(shadow, plan["topics"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
