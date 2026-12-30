"""Account-scoped daily content preparation. Publication remains an explicit Social Hub action."""
import json
import re
import tempfile
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
from zipfile import ZipFile, ZipInfo

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import Field, StrictBool, StrictInt, StringConstraints, field_validator
from starlette.background import BackgroundTask

from factory.backend.api.routes.social import Body, Identifier, Master, Version, _call
from factory.backend.core import ffmpeg
from factory.backend.creative import edit_timeline
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.selection.config import SelectionConfigError, load_selection_config
from factory.backend.services import daily_assembly, daily_comfy, daily_dialogue, daily_episode, daily_script, daily_template, whole_review
from factory.backend.services import connection_tools, edit_workflow, studio_episode, studio_graph, studio_muse, video_workflow
from factory.backend.services import daily_prediction, media_generation, plan_script, scene_skill, social_daily as daily, story_workflow

router = APIRouter(tags=["daily content"])
ROOT = "/api/accounts/{slug}/social/daily"

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


@router.get("/api/autopilot/accounts")
def control_accounts(request: Request, response: Response, limit: int = Query(20, ge=1, le=50),
                     after: str | None = Query(None, min_length=1, max_length=40)):
    from factory.backend.services.control_page import page

    response.headers["Cache-Control"] = "private, no-store"
    return page(request.app.state.engine, after, limit)



MUSE = "/api/accounts/{slug}/studio/muse"
MuseId = Annotated[str, Field(pattern=r"^[a-f0-9]{36}$")]


VIDEO_WORKFLOWS = "/api/accounts/{slug}/studio/video-workflows"


@router.get(VIDEO_WORKFLOWS)
def video_connections(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(video_workflow.catalog, request.app.state.engine, slug)


@router.post(VIDEO_WORKFLOWS)
def save_video_workflow(slug: str, body: video_workflow.Save, request: Request):
    try:
        return _call(video_workflow.save, request.app.state.engine, slug, body)
    except video_workflow.ExistingRehearsal as exc:
        raise HTTPException(409, detail=exc.detail) from exc


@router.get(VIDEO_WORKFLOWS + "/{key}")
def read_video_workflow(slug: str, key: video_workflow.Key, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(video_workflow.read, request.app.state.engine, slug, key)


@router.post(VIDEO_WORKFLOWS + "/{key}/run")
def run_video_workflow(slug: str, key: video_workflow.Key, body: video_workflow.Run, request: Request):
    return _call(video_workflow.run, request.app.state.engine, request.app.state.settings, slug, key, body)


class ServerProfile(Body):
    origin: str = Field(min_length=1, max_length=267)
    model: str = Field(min_length=1, max_length=128)


class MuseSave(Body):
    server_id: MuseId | None = None
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    scenario: Literal["normal", "lost", "restart"]


class MuseRun(Body):
    sha256: Digest
    confirmed: StrictBool


class MetaRun(MuseRun):
    request_sha256: Digest


class MuseRecheck(MuseRun):
    job_id: Identifier
    operation_id: Annotated[str, Field(pattern=r"^video_[A-Za-z0-9_-]{1,100}$")]


@router.post(MUSE + "/server")
def server_profile(slug: str, body: ServerProfile, request: Request):
    return _call(studio_muse.connect_server, request.app.state.engine, request.app.state.settings,
                 slug, body.origin, body.model)


@router.post(MUSE + "/connect")
def muse_connect(slug: str, request: Request):
    return _call(studio_muse.connect, request.app.state.engine, request.app.state.settings, slug)


@router.get(MUSE)
def muse_history(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(studio_muse.read, request.app.state.engine, slug)


@router.post(MUSE)
def muse_save(slug: str, body: MuseSave, request: Request):
    return _call(studio_muse.save, request.app.state.engine, slug, body.prompt, body.scenario, body.server_id)


@router.get(MUSE + "/{doc}")
def muse_read(slug: str, doc: MuseId, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(studio_muse.read, request.app.state.engine, slug, doc, request.app.state.settings)


@router.post(MUSE + "/{doc}/meta")
def muse_external(slug: str, doc: MuseId, body: MetaRun, request: Request):
    from factory.backend.services import studio_meta

    if not body.confirmed:
        raise HTTPException(422, "META_CONFIRMATION_REQUIRED")
    return _call(studio_meta.start, request.app.state.engine, request.app.state.settings,
                 slug, doc, body.sha256, body.request_sha256)


@router.post(MUSE + "/{doc}/run")
def muse_start(slug: str, doc: MuseId, body: MuseRun, request: Request):
    if not body.confirmed:
        raise HTTPException(422, "MUSE_CONFIRMATION_REQUIRED")
    return _call(studio_muse.start, request.app.state.engine, slug, doc, body.sha256)


@router.post(MUSE + "/{doc}/recheck")
def muse_recheck(slug: str, doc: MuseId, body: MuseRecheck, request: Request):
    if not body.confirmed:
        raise HTTPException(422, "MUSE_CONFIRMATION_REQUIRED")
    return _call(studio_muse.recheck, request.app.state.engine, slug, doc, body.sha256,
                 body.job_id, body.operation_id)


class NewPlan(Body):
    mode: Literal["initial"]
    character_id: UUID
    character_version: Version


class ShotEdit(Body):
    mode: Literal["scene"]
    plan_id: UUID
    plan_version: Version
    plan_sha256: Digest
    scene_id: Annotated[str, Field(min_length=1, max_length=100)]


class SkillPin(Body):
    id: UUID
    version: Version
    sha256: Digest


class SkillWrite(Body):
    expected: Annotated[StrictInt, Field(ge=0)]
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


@router.get(ROOT + "/scene-skill")
def read_skill(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(scene_skill.get, request.app.state.engine, slug)


@router.put(ROOT + "/scene-skill")
def save_skill(slug: str, body: SkillWrite, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(scene_skill.save, request.app.state.engine, slug, body.model_dump())


class PlanPrompt(Body):
    skill: SkillPin | None = None
    source: Annotated[NewPlan | ShotEdit, Field(discriminator="mode")]
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=406)]
    previous_job_id: Identifier | None = None


@router.get(ROOT + "/plan-proposal")
def plan_status(slug: str, request: Request, response: Response, job_id: Identifier | None = None):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(plan_script.status, request.app.state.engine, slug, job_id,
                 gpu_enabled=request.app.state.settings.gpu_enabled)


@router.post(ROOT + "/plan-proposal")
def plan_proposal(slug: str, body: PlanPrompt, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(plan_script.enqueue, request.app.state.engine, slug, body.model_dump(mode="json", exclude_none=True),
                 gpu_enabled=request.app.state.settings.gpu_enabled)


class BannerPolicy(Body):
    digest: Digest
    rights: Literal["OWN", "LICENSED"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    start_s: int = Field(strict=True, ge=0, le=14)
    end_s: int = Field(strict=True, ge=1, le=15)


class AssemblyBanner(BannerPolicy):
    width_percent: int = Field(default=60, strict=True, ge=25, le=90)
    motion: Literal["slide-fade-v1"] | None = None
    color_recipe: Literal["review-sdr-v1"] | None = None


WanProfile = Literal["wan-gguf-144x256/1", "wan-gguf-288x512/1"]


class LocalRehearsal(Body):
    kind: Literal["AFFILIATE"]
    program: Literal["VK_ADBLOGGER_OZON"]
    mode: Literal["LOCAL_REHEARSAL"]


class OwnedArtwork(Body):
    kind: Literal["OWN_PRODUCT"]
    program: Literal["OWN_ARTWORK"]
    mode: Literal["LOCAL_REHEARSAL"]
    product_sha256: Digest
    max_external_cost_usd_micros: Annotated[StrictInt, Field(ge=0, le=0)]


class EpisodePolicy(Body):
    monetization: LocalRehearsal | OwnedArtwork | None = None
    continuity: Literal["wan-linked/1", "wan-linked/2", "wan-linked/3", "wan-linked/4"] | None = None
    writer_seed: Annotated[StrictInt, Field(ge=0, le=2147483647)] | None = None
    wan_profile: WanProfile = daily_comfy.PROFILE
    rights: Literal["OWN", "LICENSED"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    captions: StrictBool
    partner_banner: AssemblyBanner | None = None


class Profile(Body):
    expected_version: Annotated[StrictInt, Field(ge=0)]
    plan_id: UUID
    plan_version: Version
    local_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    second_local_time: str | None = Field(default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    enabled: StrictBool
    automation: EpisodePolicy | None = None
    topics: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]] = Field(default_factory=list, max_length=31)

    @field_validator("topics")
    @classmethod
    def unique_topics(cls, values):
        if len(set(value.casefold() for value in values)) != len(values):
            raise ValueError("Duplicate editorial topic")
        return values


class Assignment(Body):
    day: date
    plan_id: UUID
    plan_version: Version
    plan_sha256: Digest
    timezone: str = Field(min_length=1, max_length=80)
    confirmed: StrictBool


@router.post(ROOT + "/assignment")
def prepare_assignment(slug: str, body: Assignment, request: Request):
    return _call(daily.assign_once, request.app.state.engine, slug, body.day, str(body.plan_id),
                 body.plan_version, body.plan_sha256, body.timezone, body.confirmed)


class Day(Body):
    day: date
    expected_version: Version


class StudioEpisodeSave(Assignment):
    graph: studio_episode.Board
    expected_version: Annotated[StrictInt, Field(ge=0)]
    profile_version: Annotated[StrictInt, Field(ge=0)]
    max_external_cost_usd_micros: Annotated[StrictInt, Field(ge=0, le=0)]


class EpisodePin(Body):
    id: studio_graph.KEY
    version: Version
    sha256: Digest


class StudioEpisodeStart(Body):
    pin: EpisodePin
    confirmed: StrictBool
    rights_confirmed: StrictBool
    max_external_cost_usd_micros: Annotated[StrictInt, Field(ge=0, le=0)]


class StudioEpisodeSchedule(StudioEpisodeStart):
    local_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


STORY_GRAPHS = ROOT + "/story-workflow/graphs"


@router.get(STORY_GRAPHS)
def episode_history(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(studio_episode.history, request.app.state.engine, slug)


@router.post(STORY_GRAPHS)
def save_episode(slug: str, body: StudioEpisodeSave, request: Request):
    return _call(studio_episode.save, request.app.state.engine, slug, body)


@router.get(STORY_GRAPHS + "/run")
def episode_trace(slug: str, request: Request, response: Response,
                  id: studio_graph.KEY, version: Annotated[int, Query(ge=1, le=2147483647)], sha256: Digest):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(studio_episode.trace, request.app.state.engine, request.app.state.settings, slug,
                 {"id": id, "version": version, "sha256": sha256})


@router.post(STORY_GRAPHS + "/schedule")
def schedule_episode(slug: str, body: StudioEpisodeSchedule, request: Request):
    return _call(studio_episode.launch, request.app.state.engine, request.app.state.settings, slug, body,
                 body.local_time)


@router.post(STORY_GRAPHS + "/run")
def run_episode(slug: str, body: StudioEpisodeStart, request: Request):
    return _call(studio_episode.launch, request.app.state.engine, request.app.state.settings, slug, body)


class StoryBinding(Body):
    steps: list[Annotated[str, Field(max_length=16)]] = Field(min_length=7, max_length=7)
    quote_sha256: Digest
    confirmed: StrictBool
    max_external_cost_usd_micros: Annotated[StrictInt, Field(ge=0, le=0)]


class EpisodeDay(Day):
    workflow_sha256: Digest | None = None


@router.get(ROOT + "/story-workflow")
def workflow_quote(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(story_workflow.proposal, request.app.state.engine, slug)


@router.post(ROOT + "/story-workflow")
def workflow_bind(slug: str, body: StoryBinding, request: Request):
    return _call(story_workflow.bind, request.app.state.engine, slug, body.model_dump())


class TemplateAssignment(Body):
    day: date
    plan_id: UUID
    plan_version: Version
    plan_sha256: Digest
    preflight_sha256: Digest


class Selection(Body):
    slug: str = Field(min_length=1, max_length=40)
    expected_version: Version


class Batch(Body):
    accounts: list[Selection] = Field(min_length=1, max_length=50)
    day: date


class Run(Body):
    run_id: Identifier
    confirmed_source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class Render(Body):
    previous_job_id: Identifier | None = None


class MasterHandoff(Master):
    expected_previous: Master | None = None


ASSEMBLY = ROOT + "/entries/{entry_id}/assembly"


class EditConfirmation(Body):
    confirmed: StrictBool
    max_external_cost_usd_micros: Annotated[StrictInt, Field(ge=0, le=0)]


class EditVersion(EditConfirmation):
    graph: studio_graph.Graph | None = None
    source_job_id: Identifier
    source_sha256: Digest
    connection_id: Annotated[str, Field(pattern=r"^[a-z0-9-]{1,48}$")]
    capability_sha256: Digest
    expected_version: Annotated[StrictInt, Field(ge=0, le=2147483646)]


class EditRun(EditConfirmation):
    review: studio_graph.ReviewGrant | None = None
    version: Annotated[StrictInt, Field(ge=1, le=2147483647)]
    sha256: Digest


@router.get("/api/accounts/{slug}/connections/tools")
def connection_catalog(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(connection_tools.catalog, request.app.state.engine, request.app.state.settings, slug)


@router.get(ASSEMBLY + "/workflow")
def edit_versions(slug: str, entry_id: Identifier, request: Request, response: Response, sources: bool = False):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(edit_workflow.history, request.app.state.engine, slug, entry_id, sources=sources)


@router.get(ASSEMBLY + "/workflow/run")
def export_run(slug: str, entry_id: Identifier, version: Annotated[int, Query(ge=1, le=2147483647)],
               sha256: Digest, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(edit_workflow.trace, request.app.state.engine, slug, entry_id, version, sha256)


@router.post(ASSEMBLY + "/workflow")
def save_edit_version(slug: str, entry_id: Identifier, body: EditVersion, request: Request):
    return _call(edit_workflow.save, request.app.state.engine, request.app.state.settings,
                 slug, entry_id, body.model_dump())


@router.post(ASSEMBLY + "/workflow/run")
def run_edit_version(slug: str, entry_id: Identifier, body: EditRun, request: Request):
    return _call(edit_workflow.run, request.app.state.engine, request.app.state.settings,
                 slug, entry_id, body.model_dump())


class Narration(Body):
    digest: Digest
    rights: Literal["OWN", "LICENSED"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class TakeLine(Narration):
    scene_id: Annotated[str, Field(min_length=1, max_length=100)]
    visual_sha256: Digest
    push_in: StrictBool = False
    caption: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class ReturnedTake(Narration):
    packet_sha256: Digest
    direction_sha256: Digest
    scene_id: Annotated[str, Field(min_length=1, max_length=100)]
    provider: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    fictional_visual_only: StrictBool


class WithdrawTake(Body):
    packet_sha256: Digest
    scene_id: Annotated[str, Field(min_length=1, max_length=100)]
    digest: Digest
    grant_sha256: Digest


class Assembly(Body):
    cadence: Literal["wan-5-to-24/1"] | None = None
    packet_sha256: Digest
    choices: list[Digest] = Field(min_length=1, max_length=15)
    push_in_shots: list[Annotated[int, Field(strict=True, ge=1, le=15)]] = Field(default_factory=list, max_length=15)
    confirmed: StrictBool
    preflight_sha256: Digest | None = None
    narration: Narration | None = None
    partner_banner: AssemblyBanner | None = None
    caption_position: Literal["top", "middle", "bottom"] = "bottom"
    previous_job_id: Identifier | None = None
    lines: list[TakeLine] = Field(default_factory=list, max_length=15)


class ApprovedAssembly(Assembly):
    rights_confirmed: StrictBool


class ScriptRequest(Body):
    packet_sha256: Digest
    previous_job_id: Identifier | None = None


@router.get(ROOT + "/episodes")
def episodes(slug: str, request: Request):
    return _call(daily_episode.status, request.app.state.engine, slug)


@router.post(ROOT + "/episodes")
def start_episode(slug: str, body: EpisodeDay, request: Request):
    return _call(daily_episode.start, request.app.state.engine, slug, body.day, body.expected_version,
                 body.workflow_sha256)


SceneId = Annotated[str, Field(min_length=1, max_length=100)]


class ShotRequest(Body):
    packet_sha256: Digest
    scene_id: SceneId


class GenerateRequest(ShotRequest):
    direction_sha256: Digest
    request_sha256: Digest
    rights: Literal["OWN", "LICENSED"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    confirmed: StrictBool


@router.get(ASSEMBLY + "/generation")
def generation_quote(slug: str, entry_id: Identifier, packet_sha256: Digest, scene_id: SceneId,
                     request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    state = request.app.state
    return _call(media_generation.quote, state.engine, state.settings, slug, entry_id, packet_sha256, scene_id)


@router.post(ASSEMBLY + "/generation")
def create_generation(slug: str, entry_id: Identifier, body: GenerateRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    state = request.app.state
    return _call(media_generation.enqueue, state.engine, state.settings, slug, entry_id, body.model_dump())


class PredictionRequest(ShotRequest):
    direction_sha256: Digest
    prediction: Annotated[str, Field(pattern=r"^[a-z0-9]{1,64}$")]
    model: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}/[A-Za-z0-9_.-]{1,80}$")]
    rights: Literal["OWN", "LICENSED"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    confirmed: StrictBool
    previous: Identifier | None = None


@router.get(ASSEMBLY + "/prediction")
def observation(slug: str, entry_id: Identifier, packet_sha256: Digest, scene_id: SceneId,
                request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    view = _call(daily_prediction.status, request.app.state.engine, slug, entry_id, packet_sha256, scene_id)
    return {**view, "discovery_only": request.app.state.settings.desktop_discovery_only}


@router.post(ASSEMBLY + "/prediction")
def observe_prediction(slug: str, entry_id: Identifier, body: PredictionRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    if request.app.state.settings.desktop_discovery_only:
        return _call(daily.fail, "PREDICTION_DISCOVERY_ONLY", 409)
    return _call(daily_prediction.enqueue, request.app.state.engine, slug, entry_id, body.model_dump())


class ComfyRequest(ShotRequest):
    prop_sha256: Digest | None = None
    profile: WanProfile = daily_comfy.PROFILE
    provider: Literal["COMFYUI_LOCAL"]
    rights: Literal["OWN", "LICENSED"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    confirmed: StrictBool


@router.get(ASSEMBLY + "/comfy")
def comfy_status(slug: str, entry_id: Identifier, packet_sha256: Digest, scene_id: SceneId,
                 request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(daily_comfy.status, request.app.state.engine, request.app.state.settings,
                 slug, entry_id, packet_sha256, scene_id)


@router.post(ASSEMBLY + "/comfy")
def comfy_enqueue(slug: str, entry_id: Identifier, body: ComfyRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(daily_comfy.enqueue, request.app.state.engine, request.app.state.settings,
                 slug, entry_id, body.model_dump())


class MiddleRetake(ShotRequest):
    offer: Digest
    confirmed: StrictBool


@router.post(ASSEMBLY + "/comfy/retake")
def retake_middle(slug: str, entry_id: Identifier, body: MiddleRetake, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    state = request.app.state
    return _call(daily_comfy.retake, state.engine, state.settings, slug, entry_id, body.model_dump())


@router.post(ASSEMBLY + "/dialogue", response_class=Response)
def shot_dialogue(slug: str, entry_id: Identifier, body: ShotRequest, request: Request):
    audio = _call(daily_dialogue.synthesize, request.app.state.engine, request.app.state.settings,
                  slug, entry_id, body.packet_sha256, body.scene_id)
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "private, no-store"})


@router.get(ROOT + "/entries/{entry_id}/script-proposal")
def script_proposal(slug: str, entry_id: Identifier, request: Request, response: Response,
                    job_id: Identifier | None = None):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(daily_script.status, request.app.state.engine, slug, entry_id, job_id,
                 gpu_enabled=request.app.state.settings.gpu_enabled)


@router.post(ROOT + "/entries/{entry_id}/script-proposal")
def propose_script(slug: str, entry_id: Identifier, body: ScriptRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(daily_script.enqueue, request.app.state.engine, slug, entry_id, body,
                 gpu_enabled=request.app.state.settings.gpu_enabled)


@router.post(ROOT + "/entries/{entry_id}/script-proposal/validate")
def validate_script_import(slug: str, entry_id: Identifier, body: dict, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return _call(daily_script.validate_import, request.app.state.engine, slug, entry_id, body)


@router.get(ASSEMBLY + "-options")
def assembly_options(slug: str, entry_id: Identifier, request: Request):
    options = _call(daily_assembly.options, request.app.state.engine, request.app.state.settings, slug, entry_id)
    if len(options["shots"]) == 3:
        motion = _call(daily_episode.motion_options, request.app.state.engine, request.app.state.settings,
                       slug, entry_id, options["packet_sha256"])
        if motion:
            options["motion"] = motion
    return {**options, "source_timeline_available": edit_timeline.available()}


@router.post(ASSEMBLY + "/returned-takes")
def attach_returned_take(slug: str, entry_id: Identifier, body: ReturnedTake, request: Request):
    return _call(daily_assembly.attach_take, request.app.state.engine, slug, entry_id, body.model_dump())


@router.post(ASSEMBLY + "/returned-takes/withdraw")
def withdraw_returned_take(slug: str, entry_id: Identifier, body: WithdrawTake, request: Request):
    return _call(daily_assembly.withdraw_take, request.app.state.engine, slug, entry_id, body.model_dump())


@router.post(ASSEMBLY)
def assemble(slug: str, entry_id: Identifier, body: Assembly, request: Request):
    return _call(daily_assembly.enqueue, request.app.state.engine, slug, entry_id, body.model_dump(),
                 settings=request.app.state.settings)


class MotionEpisode(Body):
    recipe: Literal["paper-current/2"]
    packet_sha256: Digest
    prop_sha256: Digest
    confirmed: StrictBool
    rights_confirmed: StrictBool
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


@router.post(ROOT + "/entries/{entry_id}/motion-episode")
def motion_episode(slug: str, entry_id: Identifier, body: MotionEpisode, request: Request):
    return _call(daily_episode.start_motion, request.app.state.engine, request.app.state.settings,
                 slug, entry_id, body.model_dump())


@router.post(ROOT + "/entries/{entry_id}/approved-episode")
def assemble_through_review(slug: str, entry_id: Identifier, body: ApprovedAssembly, request: Request):
    return _call(daily_episode.start_approved, request.app.state.engine, slug, entry_id, body.model_dump())


@router.get(ASSEMBLY)
def assembly_status(slug: str, entry_id: Identifier, request: Request, job_id: Identifier | None = None):
    return _call(daily_assembly.status, request.app.state.engine, slug, entry_id, job_id)


@router.get(ASSEMBLY + "/video")
def assembly_video(slug: str, entry_id: Identifier, job_id: Identifier, request: Request, inline: bool = False):
    receipt, data, _ = _call(daily_assembly.download_parts, request.app.state.engine, slug, entry_id, job_id)
    etag = f'"{receipt["sha256"]}"'
    headers = {"Cache-Control": "private, no-store", "ETag": etag,
               "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="reference-cut-{job_id}.mp4"'}
    if inline:
        # Daily masters live in the verified database blob, so the preview
        # serves single byte ranges directly to the browser's video player.
        headers["Accept-Ranges"] = "bytes"
        if request.headers.get("if-range", etag) == etag:
            match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", request.headers.get("range", ""), re.ASCII)
            if match and any(match.groups()):
                first, last = match.groups()
                size = len(data)
                start = int(first) if first else max(0, size - int(last))
                end = min(size - 1, int(last)) if first and last else size - 1
                if start > end:
                    return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
                headers["Content-Range"] = f"bytes {start}-{end}/{size}"
                return Response(data[start:end + 1], status_code=206, media_type="video/mp4", headers=headers)
    return Response(data, media_type="video/mp4", headers=headers)


@router.get(ASSEMBLY + "/banner.png")
def assembly_banner_preview(slug: str, entry_id: Identifier, job_id: Identifier, request: Request):
    data, facts = _call(daily_assembly.banner_preview, request.app.state.engine, slug, entry_id, job_id)
    return Response(data, media_type="image/png",
                    headers={"Cache-Control": "private, no-store", "ETag": f'"{facts["sha256"]}"'})


@router.get(ASSEMBLY + "/receipt")
def assembly_receipt(slug: str, entry_id: Identifier, job_id: Identifier, request: Request, response: Response):
    receipt, _, _ = _call(daily_assembly.download_parts, request.app.state.engine, slug, entry_id, job_id)
    response.headers["Content-Disposition"] = f'attachment; filename="reference-cut-{job_id}.json"'
    response.headers["Cache-Control"] = "private, no-store"
    return receipt


@router.get(ASSEMBLY + "/edit-source.zip")
def assembly_edit_source(slug: str, entry_id: Identifier, job_id: Identifier, request: Request,
                         include_audio_sources: bool = False):
    receipt, video, sources = _call(daily_assembly.download_parts, request.app.state.engine, slug, entry_id, job_id,
                                    include_audio_sources=include_audio_sources)
    filename = f"edit-source-{job_id}.zip"
    with BytesIO() as data:
        with ZipFile(data, "w") as archive:
            # ZipInfo uses a fixed timestamp and stored bytes for repeatable downloads.
            archive.writestr(ZipInfo("reference-cut.mp4"), video)
            archive.writestr(ZipInfo("receipt.json"), json.dumps(receipt, ensure_ascii=False, sort_keys=True).encode("utf-8"))
            if sources:
                filename = f"edit-source-audio-{job_id}.zip"
                manifest = {"schema": "factory.daily-audio-sources.v1", "time_domain": "FINAL",
                            "job_id": job_id, "master_sha256": receipt["sha256"],
                            "tracks": [track for track, _ in sources]}
                for track, wave_bytes in sources:
                    archive.writestr(ZipInfo(track["file"]), wave_bytes)
                archive.writestr(ZipInfo("audio-sources.json"), json.dumps(manifest, sort_keys=True).encode("utf-8"))
                # Audacity LOF imports relative filenames as tracks at their edition offsets.
                lof = "\n".join(f'file "{track["file"]}" offset {track["start_us"] // 1_000_000}' for track, _ in sources)
                archive.writestr(ZipInfo("audio-sources.lof"), (lof + "\n").encode("ascii"))
        return Response(data.getvalue(), media_type="application/zip", headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
        })


@router.get(ASSEMBLY + "/edit-source.otioz")
def assembly_source_timeline(slug: str, entry_id: Identifier, job_id: Identifier, request: Request,
                             picture: Literal["shared", "shots"] = "shared"):
    settings = request.app.state.settings
    receipt, video, sources = _call(daily_assembly.download_parts, request.app.state.engine, slug, entry_id, job_id,
                                    include_audio_sources=True)
    if not edit_timeline.available():
        return _call(daily.fail, "CUT_TIMELINE_EDITING_EXTRA_REQUIRED")
    tools = ffmpeg.locate(settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        return _call(daily.fail, "CUT_FFMPEG_REQUIRED")
    try:
        directory = tempfile.TemporaryDirectory(prefix="daily-otio-", dir=settings.temp_dir)
    except OSError:
        return _call(daily.fail, "CUT_TIMELINE_EXPORT_FAILED")
    work = Path(directory.name)
    per_shot = picture == "shots"
    name = "edit-shots" if per_shot else "edit-source"
    output = work / f"{name}-{job_id}.otioz"
    try:
        (work / "reference-cut.mp4").write_bytes(video)
        (work / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        edit_timeline.export_timeline(work, output, tools, audio_sources=sources, per_shot=per_shot)
        return FileResponse(output, media_type="application/zip", filename=output.name,
                            headers={"Cache-Control": "private, no-store"}, background=BackgroundTask(directory.cleanup))
    except edit_timeline.ShotMediaUnavailable:
        directory.cleanup()
        return _call(daily.fail, "CUT_TIMELINE_SHOT_BOUNDARY")
    except (OSError, ValueError, RuntimeError):
        directory.cleanup()
        return _call(daily.fail, "CUT_TIMELINE_EXPORT_FAILED")
    except BaseException:
        directory.cleanup()
        raise


class WholeReview(Body):
    job_id: Identifier
    sha256: Digest
    audio_intent: Literal["INTENTIONAL_SILENCE", "AUDIBLE"]
    rights_confirmed: StrictBool


@router.post(ASSEMBLY + "/review")
def review_whole(slug: str, entry_id: Identifier, body: WholeReview, request: Request):
    return _call(whole_review.handoff, request.app.state.engine, request.app.state.settings, slug, entry_id,
                 body.job_id, body.sha256, body.audio_intent, rights_confirmed=body.rights_confirmed)


@router.get(ROOT)
def workspace(slug: str, request: Request, before: date | None = None):
    view = _call(daily.get_daily, request.app.state.engine, slug, before)
    try:
        profile = load_selection_config(request.app.state.settings.configs_dir / "selection.toml")
        minimum = profile.duration.min_ms
    except (OSError, SelectionConfigError, UnicodeError):
        minimum = None
    return {**view, "current_clip_min_ms": minimum}


@router.put(ROOT + "/profile")
def configure(slug: str, body: Profile, request: Request):
    packet = body.model_dump(mode="json")
    if "second_local_time" not in body.model_fields_set:
        packet.pop("second_local_time")
    policy = packet["automation"]
    if policy and policy["monetization"] is None:
        del policy["monetization"]
    if policy and policy["partner_banner"]:
        # Preserve the exact old policy shape when no layer override was requested.
        policy["partner_banner"] = body.automation.partner_banner.model_dump(exclude_defaults=True)
    if policy and policy["writer_seed"] is None:
        del policy["writer_seed"]
    elif policy and policy["continuity"] not in daily_script.local_script.SEEDED_POLICIES:
        raise HTTPException(422, "EPISODE_SEQUENCE_SEED_UNSUPPORTED")
    if policy and policy["continuity"]:
        if policy["wan_profile"] != daily_comfy.DETAIL or not packet["topics"]:
            raise HTTPException(422, "EPISODE_SEQUENCE_REQUIRES_TOPIC_AND_DETAIL")
    elif policy:
        del policy["continuity"]
    # Keep the byte shape of legacy preview policies. A mere save must not trip the
    # immutable policy fence of an already scheduled episode.
    if packet["automation"] and packet["automation"]["wan_profile"] == daily_comfy.PROFILE:
        del packet["automation"]["wan_profile"]
    return _call(daily.configure, request.app.state.engine, slug, packet)


@router.post(ROOT + "/prepare")
def prepare(slug: str, body: Day, request: Request):
    selection = [{"slug": slug, "expected_version": body.expected_version}]
    return _call(daily.prepare, request.app.state.engine, body.day, selection)[0]


@router.get(ROOT + "/template-preflight")
def template_preflight(slug: str, request: Request, day: date, plan_id: UUID, plan_sha256: Digest,
                       plan_version: int = Query(ge=1)):
    return _call(daily_template.preflight, request.app.state.engine, request.app.state.settings,
                 slug, day, str(plan_id), plan_version, plan_sha256)


@router.post(ROOT + "/template-prepare")
def prepare_template(slug: str, body: TemplateAssignment, request: Request):
    return _call(daily_template.prepare, request.app.state.engine, request.app.state.settings,
                 slug, body.day, str(body.plan_id), body.plan_version, body.plan_sha256, body.preflight_sha256)


@router.post("/api/social/daily/prepare")
def prepare_batch(body: Batch, request: Request):
    return {"entries": _call(daily.prepare, request.app.state.engine, body.day,
                             [account.model_dump() for account in body.accounts])}


@router.post(ROOT + "/entries/{entry_id}/render")
def render(slug: str, entry_id: Identifier, request: Request, body: Render | None = None):
    return _call(daily.enqueue_preview, request.app.state.engine, slug, entry_id,
                 body.previous_job_id if body else None)


@router.get(ROOT + "/entries/{entry_id}/preview.mp4")
def video(slug: str, entry_id: Identifier, request: Request):
    data = _call(daily.preview_bytes, request.app.state.engine, slug, entry_id)
    return Response(data, media_type="video/mp4", headers={"Cache-Control": "private, no-store",
                    "Content-Disposition": f'inline; filename="daily-timing-{entry_id}.mp4"'})


@router.get(ROOT + "/entries/{entry_id}/project-context.json")
def project_context(slug: str, entry_id: Identifier, request: Request, response: Response):
    body = _call(daily_episode.project_context, request.app.state.engine, slug, entry_id)
    response.headers["Content-Disposition"] = f'attachment; filename="project-{entry_id}.json"'
    response.headers["Cache-Control"] = "private, no-store"
    return body


@router.get(ROOT + "/entries/{entry_id}/production.json")
def production(slug: str, entry_id: Identifier, request: Request, response: Response):
    packet = _call(daily.production_packet, request.app.state.engine, slug, entry_id)
    response.headers["Content-Disposition"] = f'attachment; filename="production-{entry_id}.json"'
    response.headers["Cache-Control"] = "private, no-store"
    return packet


@router.post(ROOT + "/entries/{entry_id}/bind-run")
def bind_run(slug: str, entry_id: Identifier, body: Run, request: Request):
    return _call(daily.bind_run, request.app.state.engine, MediaPaths(request.app.state.settings.media_dir),
                 slug, entry_id, body.run_id, body.confirmed_source_sha256)


@router.post(ROOT + "/entries/{entry_id}/bind-master")
def bind_master(slug: str, entry_id: Identifier, body: MasterHandoff, request: Request):
    return _call(daily.bind_master, request.app.state.engine, MediaPaths(request.app.state.settings.media_dir),
                 slug, entry_id, body.model_dump(exclude={"expected_previous"}),
                 body.expected_previous.model_dump() if body.expected_previous else None)
