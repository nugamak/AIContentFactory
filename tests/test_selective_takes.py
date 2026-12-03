"""Replay a saved take and a new take through real queue, assembly and Review."""
import json
import os
import shutil
from collections import Counter
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from sqlalchemy import select

from factory.backend.avatar import speech
from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.database.models import Artifact, ContentItem, Job, ReviewDecision
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.services.take_cache import TakeCache
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_creative_reference_cut import owned_wave, png
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, configure, ok, prepare


def test_optics_against_pinned_open_story(studio):
    api, _ = studio
    actor, _ = character(api)
    story = plan(actor)
    story.update(profile="structured_previs")
    cases = json.loads((Path(__file__).parents[1]/"docs/oss/OPEN_STORY_OPTICS.json").read_bytes())
    for case in cases:
        story["ratio"] = case["ratio"]
        story["shots"][0].update(sensor="full_frame_spherical", lens_mm=case["focal"])
        shot = ok(api.post(ROOT+"/preview",headers=UI,json=story))["document"]["shots"][0]
        optics = shot["camera_plan"]["optics"]
        assert optics["active_gate_mm"] == case["gate"]
        assert [optics["horizontal_fov_deg"],optics["vertical_fov_deg"]] == case["angles"]


def test_selective_editions(studio, migrated, tmp_path, monkeypatch):
    api, engine = studio
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    calls = Counter()
    report = {}
    real_run = ffmpeg.run
    def observe(binary, args, **kwargs):
        if "-preset" in args and "-frames:v" in args:
            calls["segment_encoder"] += 1
        if "scenes.txt" in args:
            calls["final_mux_and_audio"] += 1
        return real_run(binary, args, **kwargs)
    monkeypatch.setattr(ffmpeg, "run", observe)
    def upload(data, kind):
        return ok(api.post(f"{ROOT}/references?media={kind}&rights=OWN", headers=UI, content=data))["digest"]
    def image(n):
        calls["artwork_generation"] += 1
        if os.getenv("FACTORY_TAKE_PROBE_ESPEAK"):
            monkeypatch.syspath_prepend(str(Path("tools/pose-motion/fixtures").resolve()))
            import render_beacon as beacon
            chains = [[(110,165),(88,170),(59,155+n*7)],[(202,165),(228,150),(249,119+n*19)]]
            canvas = beacon.compose(beacon.body(), chains, beacon.FIXED_ORDER, mouth_height=n+2)
            buf = BytesIO()
            canvas.save(buf, format="PNG")
            return upload(buf.getvalue(), "image")
        return upload(png((210-n*34, 36+n*42, 49+n*27)), "image")
    def voice(text, index):
        executable = os.getenv("FACTORY_TAKE_PROBE_ESPEAK")
        if executable:
            path = Path(executable)
            runtime = settings.model_copy(update={"avatar_espeak_bin":path,"avatar_espeak_sha256":sha256_file(path)})
            calls["speech_synthesis"] += 1
            data = speech.synthesize(runtime, "espeak-en-us/1", text, 5)
        else:
            data = owned_wave(0.5+index/8)
        return {"digest":upload(data, "audio"), "rights":"OWN", "evidence":"Factory offline acceptance recording"}
    def work():
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    def edit(label, root, body, expect):
        started = perf_counter()
        job = ok(api.post(root, headers=UI, json=body))["job_id"]
        work()
        wall = perf_counter()-started
        dto = ok(api.get(root, params={"job_id":job}))
        assert dto["state"] == "COMPLETED", dto
        receipt = dto["receipt"]
        assert [s["action"] for s in receipt["segments"]] == expect
        assert calls["segment_encoder"] == expect.count("encode") and calls["final_mux_and_audio"] == 1
        path = tmp_path / (label+".mp4")
        path.write_bytes(api.get(root+"/video", params={"job_id":job}).content)
        assert sha256_file(path) == receipt["sha256"]
        report[label] = {"job_id":job, "assembly_wall_ms":round(wall*1000), "calls":dict(calls),
                         "segments":receipt["segments"], "source_master_sha256":receipt["sha256"],
                         "frames":receipt["frames"], "global_voice":receipt["narration"], "dialogue":receipt.get("lines")}
        calls.clear()
        return job, receipt, path
    def review(label, root, cut, approve=False):
        job, receipt, _ = cut
        body = {"job_id":job, "sha256":receipt["sha256"], "audio_intent":"AUDIBLE", "rights_confirmed":True}
        link = ok(api.post(root+"/review", headers=UI, json=body))
        item = "/api/accounts/gaming/content-items/"+link["item_id"]
        with engine.connect() as conn:
            assert conn.scalar(select(ContentItem.review_state).where(ContentItem.id==link["item_id"])) == "NEW"
        request = {"edit_version_id":link["edit_version_id"]}
        ok(api.post(item+"/approval-render", headers=UI, json=request))
        work()
        status = ok(api.get(item+"/approval-render"))
        ready = status["approval_render"]
        assert ready["state"] == "READY", ready
        with engine.connect() as conn:
            row = conn.execute(select(Artifact.__table__).where(Artifact.id==ready["artifact_id"])).mappings().one()
        master_path = MediaPaths(settings.media_dir).resolve_rel(row["account_id"], row["rel_path"])
        shutil.copyfile(master_path, tmp_path/(label+"-review.mp4"))
        assert sha256_file(master_path) == row["sha256"]
        report[label]["review"] = {**link,"master_id":row["id"],"sha256":row["sha256"],"qa":row["media_info"]["qa"]["result"]}
        if approve:
            decision = {**request,"decision":"APPROVED","expected_item_version":status["item_version"],"subject_artifact_id":row["id"]}
            assert ok(api.post(item+"/review", headers=UI, json=decision))["item"]["review_state"] == "APPROVED"
        calls.clear()
        return body, link
    def new_entry(entry):
        root = api_daily("gaming")+"/entries/"+entry["id"]+"/assembly"
        return root, ok(api.get(root+"-options"))

    ids = [str(uuid4()) for _ in range(4)]
    pictures = [image(i) for i in range(4)]
    refs = [{"digest":d,"role":role,"media":"image","rights":"OWN","evidence":"Factory artwork"}
            for d,role in zip(pictures, ["front","profile","expression","three_quarter"], strict=True)]
    actor, _ = character(api, references=refs)
    storyboard, sheet = plan(actor), str(uuid4())
    storyboard.update(profile="structured_previs",resolution="480p",ratio="1:1")
    for i, shot in enumerate(storyboard["shots"]):
        shot.update(scene_id=ids[i],sensor="full_frame_spherical",lens_mm=50)
        shot["bindings"] = [f"{actor}:{r['role']}:{r['digest']}" for r in ([refs[i],refs[3]] if i==1 else [refs[i]])]
    saved = ok(api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=storyboard))
    optics = saved["payload"]["document"]["shots"][0]["camera_plan"]["optics"]
    assert optics["horizontal_fov_deg"] == optics["vertical_fov_deg"] == 26.99
    configure(api,"gaming",sheet)
    root, options = new_entry(prepare(api,"gaming"))
    narration = voice("Beacon enters the studio.",0)
    line = {**voice("Look over here.",1),"scene_id":ids[1],"visual_sha256":pictures[1],"push_in":False,"caption":"Look over here."}
    body = {"packet_sha256":options["packet_sha256"],"choices":pictures[:3],"confirmed":True,"narration":narration,"lines":[line]}
    cold = edit("original",root,body,["encode"]*3)
    original_body, original_link = review("original",root,cold,approve=True)
    alternative = {**body,"choices":[pictures[0],pictures[3],pictures[2]],"lines":[{**line,"visual_sha256":pictures[3]}]}
    # Save the alternate as an audition without the program bed. Then select its existing take.
    edit("audition",root,{**alternative,"narration":None},["reuse","encode","reuse"])
    restored = ok(api.get(root+"-options"))["history"][0]["takes"][ids[1]]
    assert restored["digest"] == pictures[3] and restored["line"] == alternative["lines"][0]
    alternate_cut = edit("saved-alternative",root,alternative,["reuse"]*3)
    review("saved-alternative",root,alternate_cut)
    # A new performance at this camera position: new spoken line, timed caption and visual camera move.
    new_line = {**line,**voice("The light is on.",2),"visual_sha256":pictures[3],"caption":"The light is on.","push_in":True}
    new_body = {**alternative,"push_in_shots":[2],"lines":[new_line]}
    fresh = edit("new-take",root,new_body,["reuse","encode","reuse"])
    review("new-take",root,fresh)
    assert ok(api.post(root+"/review", headers=UI, json=original_body)) == original_link
    with engine.connect() as conn:
        decisions = conn.execute(select(ReviewDecision.content_item_id, ReviewDecision.subject_artifact_sha256)).all()
        assert decisions == [(original_link["item_id"],report["original"]["review"]["sha256"])]
    assert sha256_file(tmp_path/"original-review.mp4") == report["original"]["review"]["sha256"]
    # Measure a cold assembly for both exact inputs on a different immutable Daily entry.
    for offset, label, request, warm in [(1,"cold-alternative",alternative,alternate_cut),(2,"cold-new",new_body,fresh)]:
        another, opt = new_entry(prepare(api,"gaming",DAY+timedelta(days=offset)))
        with monkeypatch.context() as isolate:
            isolate.setattr(TakeCache,"restore",lambda *_: None)
            actual = edit(label,another,{**request,"packet_sha256":opt["packet_sha256"]},["encode"]*3)
        assert actual[1]["sha256"] == warm[1]["sha256"]
    # Remove A, move C in front of B, shorten C, lengthen B and add D.
    first, middle, last = storyboard["shots"]
    storyboard["shots"] = [{**last,"duration":2},{**middle,"duration":8},{**first,"scene_id":ids[3]}]
    ok(api.put(f"{ROOT}/plans/{sheet}?expected=1", headers=UI,json=storyboard))
    configure(api,"gaming",sheet,expected_version=1,plan_version=2)
    entry = ok(api.post(api_daily("gaming")+"/prepare",headers=UI,json={"day":str(DAY+timedelta(days=3)),"expected_version":2}))
    revised, opt = new_entry(entry)
    assert [s["scene_id"] for s in opt["shots"]] == [ids[2],ids[1],ids[3]]
    assert all(ids[0] not in h["takes"] and ids[3] not in h["takes"] for h in opt["history"])
    changed = {**new_body,"packet_sha256":opt["packet_sha256"],"choices":[pictures[2],pictures[3],pictures[0]]}
    moved = edit("reordered",revised,changed,["encode","encode","reuse"])
    assert [f["start_s"] for f in moved[1]["frames"]] == [0,2,10]
    assert api.post(revised,headers=UI,json={**changed,"lines":[{**new_line,"scene_id":ids[3]}]}).status_code==409
    with engine.connect() as conn:
        report["jobs"] = [list(row) for row in conn.execute(select(Job.id,Job.stage,Job.state).order_by(Job.created_at))]
    (tmp_path/"take-results.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
