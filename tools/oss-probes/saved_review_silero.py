"""Replay a Silero pause veto through saved Review versions in a disposable Factory."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from ami_overlap import ROOT, digest, union, veto_frames

from factory.backend.api.app import create_app
from factory.backend.asr.audio import read_asr_audio
from factory.backend.asr.config import asr_config
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_local_model
from factory.backend.database.models import Artifact, EditDocumentVersion, Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.prepare import ASR_ALIGN_FILTER
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc, master, pause_cuts
from factory.backend.selection.transcript_view import view_of
from factory.backend.settings import Settings
from factory.backend.workers.runner import Worker

PLAN = pause_cuts.plan
US = 1_000_000
ACCOUNT = "/api/accounts/gaming"


def response_json(response):
    if not response.is_success:
        raise RuntimeError(f"Review returned {response.status_code}: {response.text}")
    return response.json()


def row_for(engine, model, key):
    table = model.__table__
    with engine.connect() as conn:
        return dict(conn.execute(select(table).where(table.c.id == key)).mappings().one())


def save(client, url, current, tag, shorten, word_range=None):
    rng = current["range"]
    first, last = word_range if word_range is not None else (rng["first_word"], rng["last_word"])
    response = client.post(url + "/edit/versions", headers={"Idempotency-Key": tag}, json={
        "expected_item_version": current["item_version"], "based_on_version_id": current["based_on_version_id"],
        "first_word": first, "last_word": last, "framing_policy": current["framing"],
        "captions_enabled": True, "shorten_pauses": shorten})
    version = response_json(response)["version"]
    if word_range is None:
        assert version["range"] == rng
    return version


def text_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def side_speech(ffmpeg, source, settings, scratch):
    config = asr_config(settings.configs_dir)
    model = validate_local_model("small", config.models["small"], settings.asr_models_dir)
    engine = open_backend(EngineSpec(model=model, device="CPU", compute_type="int8", cpu_threads=4, seed=0))
    engine.load()
    try:
        speech = []
        with TemporaryDirectory(dir=scratch) as staged:
            for channel in (0, 1):
                wav = Path(staged) / f"channel-{channel}.wav"
                subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", source, "-map", "0:a:0",
                                "-af", f"pan=mono|c0=c{channel},{ASR_ALIGN_FILTER}",
                                "-ar", "16000", "-c:a", "pcm_s16le", wav],
                               check=True, capture_output=True, timeout=60)
                samples = engine.samples(read_asr_audio(wav, expected_frames=None))
                speech.extend((span.start_us, span.end_us) for span in engine.detect_speech(samples, config.decode_options()))
        return union(speech)
    finally:
        engine.close()


def cut_plan(view, start, end, extra=()):
    protected = union((max(0, a-start), min(end-start, b-start))
                      for a, b in [*view.speech_us, *extra] if a < end and start < b)
    return veto_frames(PLAN(view, start, end), protected)


def scoped_policy(transcript_sha, rng, extra):
    def policy(view, start, end):
        if (view.transcript_sha256, start, end) == (transcript_sha, rng["start_us"], rng["end_us"]):
            return cut_plan(view, start, end, extra)
        return PLAN(view, start, end)
    return policy


def caption_metrics(text, planned_us):
    pattern = re.compile(r"(\d\d):(\d\d):(\d\d),(\d{3})")

    def ms(timestamp):
        hours, minutes, seconds, millis = map(int, pattern.fullmatch(timestamp).groups())
        return (hours * 3600 + minutes * 60 + seconds) * 1000 + millis

    previous_end = 0
    labels = []
    for raw in text.strip().replace("\r", "").split("\n\n"):
        _, times, *lines = raw.splitlines()
        start, end = map(ms, times.split(" --> "))
        assert previous_end <= start < end <= planned_us // 1000
        labels.extend(lines)
        previous_end = end
    return {"text_sha256": text_hash("\n".join(labels)), "srt_sha256": text_hash(text),
            "last_cue_end_ms": previous_end}


def master_report(client, url, settings, engine, paths, ffprobe, version):
    now = time.perf_counter()
    status = response_json(client.post(url + "/approval-render", json={"edit_version_id": version["id"]}))
    if status["approval_render"]["state"] != "READY":
        with engine.connect() as conn:
            job_id = conn.execute(select(Job.id).where(
                Job.stage == master.STAGE,
                Job.payload["edit_version_id"].as_string() == version["id"]).order_by(Job.created_at.desc())).scalar()
        assert job_id is not None, status
        Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=2).run(job_id=job_id)
        job = JobQueue(engine).get(job_id)
        assert job["state"] == "COMPLETED", job.get("last_error")
    else:
        job_id = None
    ready = response_json(client.get(url + "/approval-render"))["approval_render"]
    assert (ready["state"], ready["edit_version_id"]) == ("READY", version["id"])
    artifact = row_for(engine, Artifact, ready["artifact_id"])
    media = paths.resolve_rel(artifact["account_id"], artifact["rel_path"])
    assert artifact["media_info"]["qa"]["result"] == "PASS"
    assert digest(media) == artifact["sha256"]
    stream = f"{url}/approval-renders/{artifact['id']}"
    chunk = client.get(stream, headers={"Range": "bytes=0-63"})
    assert chunk.status_code == 206 and chunk.headers["etag"] == f'"{artifact["sha256"]}"'
    assert len(chunk.content) == 64
    raw = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,channels,duration", "-of", "json", media],
                         capture_output=True, check=True, timeout=30)
    streams = {stream["codec_type"]: stream for stream in json.loads(raw.stdout)["streams"]}
    video, audio = streams["video"], streams["audio"]
    assert (video["width"], video["height"], audio["channels"]) == (1080, 1920, 2)
    video_us = round(float(video["duration"]) * US)
    audio_us = round(float(audio["duration"]) * US)
    planned_us = version["pause_cuts"]["output_duration_us"]
    assert abs(video_us - planned_us) < 160_000 and abs(video_us - audio_us) < 100_000
    doc = row_for(engine, EditDocumentVersion, version["id"])["payload"]
    captions = client.get(url + f"/edit/versions/{version['id']}/captions.srt")
    captions.raise_for_status()
    return {"version": version["id"], "payload_sha256": version["payload_sha256"], "job": job_id,
            "artifact": artifact["id"], "master_sha256": artifact["sha256"], "stream": stream,
            "cut_frames": editdoc.timeline(doc).cuts, "planned_us": planned_us,
            "video_us": video_us, "audio_us": audio_us, "channels": audio["channels"],
            "qa": artifact["media_info"]["qa"]["result"], "elapsed_s": round(time.perf_counter()-now, 3),
            "caption": caption_metrics(captions.text, planned_us)}


def trial(client, settings, engine, paths, args, case):
    label, item = case["label"], case["item"]
    url = f"{ACCOUNT}/content-items/{item}"
    current = response_json(client.get(url + "/edit"))
    baseline = current["version"]
    if baseline and baseline.get("openedit"):
        return {"label": label, "item": item, "skipped": "Saved version uses an external OpenEdit runtime"}
    key = f"silero-probe-{item.lower()}-{current['item_version']}"
    if case.get("word_range") is not None or not baseline or not baseline.get("pause_cuts"):
        baseline = save(client, url, current, f"{key}-base", shorten=True, word_range=case.get("word_range"))
    baseline_receipt = master_report(client, url, settings, engine, paths, args.ffprobe, baseline)
    payload = row_for(engine, EditDocumentVersion, baseline["id"])["payload"]
    source = row_for(engine, Artifact, payload["source"]["artifact_id"])
    source_path = paths.resolve_rel(source["account_id"], source["rel_path"])
    assert digest(source_path) == source["sha256"]
    transcript = row_for(engine, Artifact, payload["transcript"]["artifact_id"])
    path = paths.resolve_rel(transcript["account_id"], transcript["rel_path"])
    assert digest(path) == payload["transcript"]["sha256"]
    view = view_of(json.loads(path.read_text(encoding="utf-8")), transcript_sha256=transcript["sha256"])
    start, end = baseline["range"]["start_us"], baseline["range"]["end_us"]
    mono_timeline = cut_plan(view, start, end)
    dialogue = case["kind"] == "dialogue"
    now = time.perf_counter()
    per_channel = side_speech(args.ffmpeg, source_path, settings, args.output) if dialogue else ()
    extra_elapsed = round(time.perf_counter() - now, 3) if dialogue else None

    if dialogue:
        current = response_json(client.get(url + "/edit"))
        approved = response_json(client.post(url + "/review", json={"decision": "APPROVED",
                                     "expected_item_version": current["item_version"], "edit_version_id": baseline["id"],
                                     "subject_artifact_id": baseline_receipt["artifact"]}))
        assert approved["item"]["review_state"] == "APPROVED"
    current = response_json(client.get(url + "/edit"))
    continuous = save(client, url, current, f"{key}-continuous", shorten=False)
    assert not continuous.get("pause_cuts")
    stable = response_json(client.get(url + "/edit"))
    patcher = scoped_policy(payload["transcript"]["sha256"], baseline["range"], per_channel)
    with patch.object(pause_cuts, "plan", patcher):
        guarded = save(client, url, stable, f"{key}-guarded", shorten=True)
        guarded_receipt = master_report(client, url, settings, engine, paths, args.ffprobe, guarded)

    versions = response_json(client.get(url + "/edit/versions"))["versions"]
    old = next(version for version in versions if version["id"] == baseline["id"])
    new = next(version for version in versions if version["id"] == guarded["id"])
    assert (old["payload_sha256"], old["is_current"], new["is_current"]) == (baseline["payload_sha256"], False, True)
    assert not new["reviews"]
    if dialogue:
        assert any(review["decision"] == "APPROVED" for review in old["reviews"])
    old_captions = client.get(url + f"/edit/versions/{baseline['id']}/captions.srt")
    assert old_captions.is_success and text_hash(old_captions.text) == baseline_receipt["caption"]["srt_sha256"]
    assert guarded_receipt["caption"]["text_sha256"] == baseline_receipt["caption"]["text_sha256"]
    assert guarded_receipt["planned_us"] == cut_plan(view, start, end, per_channel).relative_us(end-start)
    replay = client.get(baseline_receipt["stream"], headers={"Range": "bytes=0-63"})
    assert replay.status_code == 206 and replay.headers["etag"] == f'"{baseline_receipt["master_sha256"]}"'
    return {"label": label, "kind": case["kind"], "item": item, "source_sha256": source["sha256"],
            "transcript_sha256": payload["transcript"]["sha256"], "range": baseline["range"],
            "baseline": baseline_receipt, "guarded": guarded_receipt,
            "mono_planned_us": mono_timeline.relative_us(end-start), "mono_cuts_frames": mono_timeline.cuts,
            "per_channel_vad_elapsed_s": extra_elapsed,
            "guard": "mono plus source channels" if dialogue else "forced mono for narration control",
            "previous_approval_preserved": dialogue, "guarded_approval_count": len(new["reviews"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "cases", "ffmpeg", "ffprobe", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    args.output.mkdir()
    data = args.data.resolve()
    if not data.is_relative_to(ROOT / "data") or data == ROOT / "data":
        parser.error("Provide an isolated copy of the benchmark database under the checkout's data directory")
    settings = Settings(_env_file=None, data_dir=data, ffmpeg_dir=args.ffmpeg.resolve().parent,
                        gpu_enabled=False, disk_critical_gb=1)
    app = create_app(settings)
    paths = MediaPaths(settings.media_dir)
    receipt = {"cases": [], "skipped": [], "ffmpeg_sha256": digest(args.ffmpeg), "trial_only": True}
    with TestClient(app, headers={"X-Factory-Request": "1"}) as client:
        for case in cases:
            row = trial(client, settings, app.state.engine, paths, args, case)
            if "skipped" in row:
                receipt["skipped"].append(row)
                print(row["label"], row["skipped"], flush=True)
            else:
                receipt["cases"].append(row)
                print(row["label"], row["baseline"]["planned_us"], row["guarded"]["planned_us"], flush=True)
            (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
