"""Build the dated reuse view over the canonical CSV. Local only, no scans of upstreams."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from check_portfolio_snapshot import check, keyed_rows

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "oss"
SNAPSHOT = DOC / "OSS_REUSE_SNAPSHOT_20261221.json"
INVENTORY = DOC / "OSS_COMPLETE_INVENTORY.csv"
UNKNOWN = "UNKNOWN"
ACTIONS = {"ADOPT", "ADAPT", "CONNECT", "REFERENCE", "SKIP"}

# These are existing boundaries at the dated Factory tree. A path is not a test result.
BOUNDARIES = {
    "edit": ("creative/reference_cut.py", "test_daily_assembly.py"),
    "generation": ("services/daily_comfy.py", "test_daily_comfy.py"),
    "asr": ("asr/faster_whisper_backend.py", "test_asr_faster_whisper_backend.py"),
    "speech": ("avatar/piper_speech.py", "test_avatar_speech.py"),
    "avatar": ("avatar/execute.py", "test_avatar_studio.py"),
    "director": ("creative/director.py", "test_creative_library.py"),
    "text": ("creative/local_script.py", "test_daily_script_job.py"),
    "post": ("services/social_hub.py", "test_social_hub.py"),
    "discovery": ("discovery/production.py", "test_discovery_production.py"),
    "timeline": ("creative/edit_timeline.py", "test_timeline_profile.py"),
    "review": ("review/render.py", "test_openedit_review.py"),
    "srt": ("review/sidecar.py", "test_review_pause_cuts.py"),
    "cuts": ("review/pause_cuts.py", "test_review_pause_cuts.py"),
    "runtime": ("services/daily_episode.py", "test_daily_episode.py"),
    "library": ("creative/contracts.py", "test_creative_library.py"),
}
# New policy on reuse scope only. Never change the inherited decision or infer a license.
OVERRIDES = {
    "ffmpeg/ffmpeg": ("CONNECT", "CLI", "edit", "Keep provisioned FFmpeg. Probe the actual binary before encoding."),
    "comfy-org/comfyui": ("CONNECT", "API", "generation", "Managed shot recovery exists. Check saved prompt ID before dispatch."),
    "ggml-org/llama.cpp": ("CONNECT", "CLI", "text", "Keep the validated local server and its pinned GGUF."),
    "ohf-voice/piper1-gpl": ("CONNECT", "CLI", "speech", "Check executable, voice grant and digest separately."),
    "espeak-ng/espeak-ng": ("CONNECT", "CLI", "speech", "Keep the existing optional local speech route."),
    "systran/faster-whisper": ("ADOPT", "LIBRARY", "asr", "Keep existing isolated ASR. No change to word clocks."),
    "openai/whisper": ("SKIP", "REFERENCE", "asr", "Same need as faster-whisper. No additional inference runtime."),
    "academysoftwarefoundation/opentimelineio": ("ADOPT", "LIBRARY", "timeline", "Keep licensed optional OTIOZ adapter and explicit media roles."),
    "blender/blender": ("CONNECT", "PROGRAM", "timeline", "Verified editor use only. Check a restricted CLI independently for previz."),
    "kde/kdenlive": ("CONNECT", "PROGRAM", "timeline", "Use per-shot media. Check both profiles and ranges."),
    "ahujasid/mcp-for-blender": ("REFERENCE", "REFERENCE", "director", "No generic Python calls. Compare bounded commands with CLI first."),
    "veedstudio/open-edit": ("CONNECT", "CLI", "review", "Keep the validated edit subset and exact Review version."),
    "sirlifehacker/open-story": ("ADAPT", "SOURCE", "director", "Keep staged layout math. Exclude demo media."),
    "fueledximagination/fxi-camera-moves": ("ADAPT", "DATA", "director", "Planning hints only. No physical control promise."),
    "theorvane/openscene": ("ADAPT", "SOURCE", "srt", "Keep MIT serializer and notice."),
    "chamanrajragu/purffle-shorts": ("ADAPT", "SOURCE", "cuts", "Keep versioned edits, stereo and protected timing. No default speech veto."),
    "mutonby/openshorts": ("ADAPT", "SOURCE", "edit", "Only scoped MIT functions. No general speaker inference."),
    "gitroomhq/postiz-app": ("CONNECT", "API", "post", "Evaluate service boundary only. An internal job ID is not a platform receipt."),
    "service:postiz": ("CONNECT", "API", "post", "Hosted 401 only. Confirm grant, destination and final receipt before adoption."),
    "langchain-ai/langgraph": ("SKIP", "REFERENCE", "runtime", "Crash before durable result duplicated a dispatch. Retain the current queue."),
    "n8n-io/n8n": ("SKIP", "REFERENCE", "runtime", "No second scheduler or source-available embedding."),
    "activepieces/activepieces": ("SKIP", "REFERENCE", "runtime", "No second workflow runtime."),
    "heygen-com/hyperframes": ("REFERENCE", "REFERENCE", "edit", "Compare only against a named missing template feature."),
    "manimcommunity/manim": ("REFERENCE", "REFERENCE", "edit", "Offline alpha trial only. Keep FFmpeg."),
    "snakers4/silero-vad": ("ADAPT", "LIBRARY", "cuts", "Speech veto stays opt-in pending blinded listening."),
    "magnitudedev/magnitude": ("SKIP", "REFERENCE", "text", "Installed qwen3 unsupported on the tested pin. No engine result."),
    "ultralytics/ultralytics": ("SKIP", "NONE", "discovery", "No embedding pending separate code and model clearance."),
    "microsoft/playwright": ("ADOPT", "DEV_TOOL", "runtime", "Browser regression tool only."),
    "mrdoob/three.js": ("ADOPT", "LIBRARY", "avatar", "Existing offline preview only."),
    "huggingface/diffusers": ("ADAPT", "LIBRARY", "generation", "Keep supervised opt-in pilot only."),
    "ollama/ollama": ("CONNECT", "API", "text", "Require verified schema conformance. No server assumed."),
}


OVERRIDES.update({
    "modelcontextprotocol/python-sdk": ("ADAPT", "MCP", "runtime", "Use pinned SDK only for an allowlisted read. In-memory test is not a transport grant."),
    "breakthrough/pyscenedetect": ("REFERENCE", "REFERENCE", "discovery", "Keep current scene boundaries. Require a measured miss before adding a detector."),
    "vercel-labs/skills": ("REFERENCE", "DEV_TOOL", "library", "Read lock receipts. No installation or inherited grants."),
    "arcreel/arcreel": ("REFERENCE", "REFERENCE", "generation", "Use the lost-response scenario. Do not copy AGPL code."),
    "kanvis-chen/kanvis-studio-3.0": ("ADAPT", "REFERENCE", "edit", "Keep the existing Daily operation subset. Do not import templates."),
    "juneyaooo/rea-video": ("ADAPT", "LIBRARY", "library", "Compare original timebases before opening drafts. See #187 and #188."),
    "librosa/librosa": ("REFERENCE", "REFERENCE", "cuts", "Silence control failed. No BPM or licensing inference."),
    "google-ai-edge/mediapipe": ("REFERENCE", "REFERENCE", "discovery", "Keep uncertain pairs wide. #152 uses a different pin from the image bridge."),
})


def disposition(row):
    key = row["key"].removeprefix("gh:")
    if key in OVERRIDES:
        return OVERRIDES[key]
    old = row["decision"]
    if row["category"] in {"DESIGN_REFERENCE", "SERVICE"} and row["identity"] == "RESOLVED":
        return ("REFERENCE", "REFERENCE", None, "Reopen only for a named user gap. Confirm terms and API before access.")
    if row["identity"] == "UNRESOLVED" or old in {"REJECT", "LICENSE_BLOCKED", "DEFER"}:
        verdict = "SKIP"
    elif old in {"ADAPT", "INTEGRATED"}:
        verdict = "ADAPT"
    else:
        verdict = "REFERENCE"
    area = "avatar" if old == "INTEGRATED" else None
    if key in {"restatedev/restate", "hatchet-dev/hatchet", "taskforcesh/bullmq", "inngest/inngest",
               "triggerdotdev/trigger.dev", "windmill-labs/windmill"}:
        return ("REFERENCE", "REFERENCE", "runtime", "Reproduce useful failure cases on the current queue only.")
    return (verdict, "REFERENCE" if verdict == "REFERENCE" else UNKNOWN, area,
            row["remaining"] or row["reuse_path"] or "Resolve identity, evidence and rights before reuse.")


def report_date(ref):
    # A date embedded in a report filename is not a certification of the run date.
    match = re.search(r"_(20\d{6})\.(?:md|json)", ref)
    return datetime.strptime(match[1], "%Y%m%d").date().isoformat() if match else UNKNOWN


def normalize(url):
    u = urlsplit(url)
    return u.hostname.removeprefix("www.").lower() + u.path.rstrip("/").lower()


def project(row):
    verdict, method, area, step = disposition(row)
    result = {k: v or UNKNOWN for k, v in row.items()}
    result.update(action=verdict, connection=method, boundary=area or UNKNOWN, next_check=step,
                  report_date=report_date(row["evidence"]), origin="inventory")
    return result


ADDENDUM = DOC / "MOTION_MEDIA_SCOPE.json"


def attach_media(by_key, requested):
    """Update the live projection, leaving historical pins, depths and trial results intact."""
    packet = json.loads(ADDENDUM.read_text(encoding="utf-8-sig"))
    report = packet["report"]
    if not (DOC / report).is_file():
        raise ValueError("Missing media report")
    by_id = {int(row["github_id"]): key for key, row in by_key.items() if row["github_id"] != UNKNOWN}
    names = {normalize(row["canonical_url"]): key for key, row in by_key.items() if row["canonical_url"] != UNKNOWN}
    seen = set()
    for entry in packet["repositories"]:
        name = entry["repository"]
        url = "https://github.com/" + name
        original = "https://github.com/" + entry.get("alias", name)
        number = entry["github_id"]
        key = by_id.get(number, "gh:" + name.lower())
        if (type(number) is not int or number <= 0 or number in seen
                or any(names.get(normalize(u), key) != key for u in (original, url))
                or (key in by_key and (str(by_key[key]["github_id"]) != str(number)
                                       or normalize(by_key[key]["canonical_url"]) not in {normalize(url), normalize(original)}))):
            raise ValueError("Conflicting media identity: " + name)
        if (not re.fullmatch(r"[a-f0-9]{40}", entry["revision"]) or entry["boundary"] not in BOUNDARIES
                or entry["action"] not in ACTIONS or entry["stage"] not in (1, 2, 5, 6, 7, 8)
                or not all(entry[k] for k in ("paths", "scope", "assets", "code", "dependencies"))):
            raise ValueError("Incomplete media qualification: " + name)
        for card in entry.get("cards", []):
            if (not re.fullmatch(r"https://huggingface\.co/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", card["url"])
                    or not re.fullmatch(r"[a-f0-9]{40}", card["revision"]) or not card["license_tag"]):
                raise ValueError("Unpinned model card: " + name)
        seen.add(number)
        by_id[number] = key
        for address in (url, original):
            names[normalize(address)] = key
        method = "COMPONENT_TESTED" if entry.get("component_test") else "SOURCE_REVIEWED"
        matched = key in by_key
        if not matched:
            by_key[key] = dict.fromkeys(next(iter(by_key.values())), UNKNOWN) | dict(
                key=key, name=name, canonical_url=url, observed_locator=original, github_id=str(number),
                origin="motion_media", identity="RESOLVED", revision=entry["revision"], current_method=method,
                evidence=report, code_license=entry["code"], weights_assets=entry["weights"] or entry["assets"],
                action=entry["action"], connection=entry["port"], boundary=entry["boundary"],
                report_date=packet["as_of"], next_check=entry["scope"])
        requested.append(dict(stage=entry["stage"], url=original, inventory_key=key,
                              status="CHECK_SCOPE" if matched else "ADDED",
                              qualification=dict(entry, evidence=method, report=report)))
    viewer = packet["viewer"]
    if (viewer["github_id"] not in seen or by_id[viewer["github_id"]] != "gh:petergpt/cpp-3d-styles"
            or not re.fullmatch(r"[0-9a-f]{64}", viewer["sha256"])):
        raise ValueError("Unbound viewer")
    requested.append(dict(stage=viewer["stage"], url=viewer["url"], inventory_key=by_id[viewer["github_id"]],
                          status="RELATED_PAGE", qualification=dict(viewer, evidence="METADATA", report=report)))
    if len({normalize(row["url"]) for row in requested}) != len(requested):
        raise ValueError("Duplicate requested URL")


def build():
    meta = json.loads(SNAPSHOT.read_text(encoding="utf-8-sig"))
    old = keyed_rows(INVENTORY, "key")
    snapshots = {}
    for path in sorted(DOC.glob("OSS_UPSTREAM_SNAPSHOT_*.csv")):
        part = keyed_rows(path, "inventory_key")
        if part.keys() & snapshots.keys():
            raise ValueError("Repeated snapshot identity")
        snapshots.update(part)
    totals = check(old, snapshots)
    by_key = {key: project(row) for key, row in old.items()}
    for record in by_key.values():
        archived = snapshots.get(record["key"])
        if archived:
            record["snapshot_sha"] = archived["head_sha"]
            record["license_paths"] = archived["root_license_paths"] or UNKNOWN
            record["license_blob_ids"] = archived["root_license_blob_ids"] or UNKNOWN
    for key, s in meta["supplement"].items():
        if key in by_key:
            raise ValueError("Promoted supplement needs reconciliation: " + key)
        pr = str(s["pr"])
        head = meta["open_pr"][pr][0]
        link = "https://github.com/nugamak/AIContentFactory/blob/" + head + "/docs/oss/" + meta["report_paths"][pr][0]
        by_key[key] = dict.fromkeys(next(iter(old.values())), UNKNOWN) | dict(
            key=key, name=key.split(":", 1)[1], canonical_url=s["url"], github_id=s["github_id"] or UNKNOWN,
            revision=s["revision"], current_method=s["evidence_level"], evidence=link,
            quality_evidence=s["scope"], code_license=s["terms"] if not key.startswith("model:") else UNKNOWN,
            weights_assets=s["terms"] if key.startswith("model:") else UNKNOWN, origin="outside_csv",
            action=s["decision"], report_date=s["recorded"], next_check=s["next_check"],
            connection=s["method"], boundary=UNKNOWN)
    ids = [row["github_id"] for row in by_key.values() if row["github_id"] != UNKNOWN]
    if len(set(ids)) != len(ids):
        raise ValueError("Repeated numeric repository ID")
    urls = {}
    for key, row in by_key.items():
        if row["action"] not in ACTIONS:
            raise ValueError("Invalid reuse action: " + key)
        if row["canonical_url"] != UNKNOWN:
            urls.setdefault(normalize(row["canonical_url"]), []).append(key)
    # Keep the original URL match state distinct from later work on that exact scope.
    scopes = json.loads((DOC / "REUSE_SCOPE_EVIDENCE.json").read_text(encoding="utf-8-sig"))
    requested = []
    for stage, group in meta["requested_urls"].items():
        for url in group:
            matches = urls.get(normalize(url), [])
            if len(matches) > 1:
                raise ValueError("Resolve ambiguous source explicitly: " + url)
            key = matches[0] if matches else None
            if url == "https://www.krea.ai/":
                key = "service:krea"
            scope = scopes.pop(url)
            if scope["action"] not in ACTIONS or not (DOC / scope["report"]).is_file():
                raise ValueError("Invalid scope evidence: " + url)
            if key and "github_id" in scope and str(scope["github_id"]) != str(by_key[key]["github_id"]):
                raise ValueError("Repository ID drift: " + url)
            requested.append(dict(stage=int(stage), url=url, inventory_key=key, qualification=scope,
                                  status="CHECK_SCOPE" if key else "NEEDS_VERIFY"))
    if scopes:
        raise ValueError("Evidence without a requested URL")
    prior_requested = len(requested)
    attach_media(by_key, requested)
    boundaries = {}
    for key, (src, test) in BOUNDARIES.items():
        paths = ["factory/backend/" + src, "tests/" + test]
        if not all((ROOT / path).is_file() for path in paths):
            raise ValueError("Boundary drift: " + key)
        boundaries[key] = paths
    rows = list(by_key.values())
    counts = dict(totals, indexed=len(rows), outside_csv=len(rows) - len(old),
                  original_requested=prior_requested, media_urls=len(requested) - prior_requested,
                  actions=dict(Counter(r["action"] for r in rows)),
                  pull_requests=dict(Counter(v[3] for v in meta["open_pr"].values())),
                  requested=len(requested), matched=sum(r["status"] == "CHECK_SCOPE" for r in requested))
    return dict(as_of=meta["as_of"], pr_fields=meta["pr_fields"], base=meta["baseline"], csv_commit=meta["csv_commit"],
                csv_sha256_lf=hashlib.sha256(INVENTORY.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                counts=counts, boundaries=boundaries, candidates=rows, requested=requested,
                open_pr=meta["open_pr"], report_paths=meta["report_paths"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="New UTF-8 JSON file, outside the source inventory")
    args = parser.parse_args()
    view = build()
    if args.export:
        with args.export.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(view, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    print(json.dumps(view["counts"], sort_keys=True))
