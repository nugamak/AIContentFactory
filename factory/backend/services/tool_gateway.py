"""Interactive in-process READ only (§147C). The host supplies authority, never the tool arguments."""
from dataclasses import asdict, dataclass
from datetime import date
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError

from factory.backend.ai.contract import ToolSpec
from factory.backend.core.ids import canonical_json, hash_payload
from factory.backend.creative.contracts import Digest, DirectorGroup, DirectorSettings
from factory.backend.creative.models import CreativeVersion
from factory.backend.review.service import ReviewError
from factory.backend.services import daily_comfy, plan_script, scene_skill, social_daily as daily
from factory.backend.services import story_workflow, studio_episode, studio_graph

INSPECT = "inspect_studio_episode"
INSPECT_SKILL = "inspect_scene_skill"
MAX_RESULT_BYTES = 2048
Version = Annotated[int, Field(ge=1, le=studio_episode.LIMIT)]


class ToolError(Exception):
    """Only a stable code may cross the tool boundary."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _Pin(studio_graph.Closed):
    id: studio_graph.KEY
    version: Version
    sha256: Digest


class _Director(studio_graph.Closed):
    enabled: bool
    groups: list[DirectorGroup] = Field(max_length=6)
    directed_shots: int = Field(ge=0, le=3)
    warning_count: int = Field(ge=0, le=64)


class _Episode(studio_graph.Closed):
    pin: _Pin
    plan: _Pin
    day: date
    graph_revision: Version
    steps: list[Literal["idea", "script", "frames", "video", "voice", "edit", "review"]] = Field(
        min_length=7, max_length=7)
    writer_sha256: Digest
    voice: Literal[studio_episode.VOICE]
    video: Literal[daily_comfy.DETAIL]
    director: _Director
    external_cost_micros: Literal[0]
    output: Literal["LOCAL_REVIEW"]


class _SkillQuery(studio_graph.Closed):
    episode: _Pin
    skill: _Pin
    scene_id: Annotated[str, Field(max_length=100,
        pattern=r"^(?:[a-f0-9-]{36}|legacy:[a-f0-9-]{36}:[1-9][0-9]*:[1-3])$")]


class _Skill(studio_graph.Closed):
    episode: _Pin
    plan: _Pin
    skill: _Pin
    shot: int = Field(ge=1, le=3)
    cue_groups: list[DirectorGroup] = Field(max_length=6)
    skill_type: Literal["scene-skill/1"]
    fields: list[Literal["scene", "action", "dialogue"]] = Field(min_length=3, max_length=3)
    model_sha256: Digest
    external_budget_micros: Literal[0]
    tool_count: Literal[0]


def _director(document):
    raw = document["plan"].get("director")
    settings = DirectorSettings.model_validate(raw, strict=True) if raw is not None else None
    groups = set()
    directed = warnings = 0
    for shot in document["shots"]:
        warnings += sum(w.startswith("DIRECTOR_") for w in shot["warnings"])
        if "director" in shot:
            cues = shot["director"]
            if (settings is None or not settings.enabled or cues["schema"] != 1 or cues["mode"] != "PLANNING_TEXT"
                    or not isinstance(cues["cues"], dict) or not cues["cues"]
                    or set(settings.disabled).intersection(cues["cues"])):
                raise ToolError("TOOL_REVISION_UNAVAILABLE")
            groups.update(cues["cues"])
            directed += 1
    return _Director(enabled=settings is not None and settings.enabled, groups=sorted(groups),
                     directed_shots=directed, warning_count=warnings)


def _episode(conn, account, slug, pin):
    spec = studio_episode._revision(conn, account, pin.model_dump())
    graph = studio_episode.Board.model_validate(spec["graph"])
    plan = _Pin(**{k: spec["plan"][k] for k in ("id", "version", "sha256")})
    frozen = daily._plan(conn, account, plan.id, plan.version)
    document = frozen["document"]
    actor, voice = story_workflow.template(frozen)
    if (spec["schema"] != "studio-episode/1" or document["account"] != slug or frozen["sha256"] != plan.sha256
            or spec["actor_sha256"] != hash_payload(actor["payload"]) or spec["voice"] != voice
            or spec["topic"] != next(node.note for node in graph.nodes if node.kind == "idea")
            or type(spec["external_cost_micros"]) is not int):
        raise ToolError("TOOL_REVISION_UNAVAILABLE")
    result = _Episode(pin=pin, plan=plan, day=date.fromisoformat(spec["day"]), graph_revision=graph.revision,
                      steps=story_workflow.LANE, writer_sha256=spec["writer_sha256"], video=spec["video"],
                      voice=voice, director=_director(document), external_cost_micros=spec["external_cost_micros"],
                      output=spec["output"])
    return result, document


def _skill(conn, account, slug, query):
    # An old episode remains readable, but suggestions must be for the current editing context.
    episode, doc = _episode(conn, account, slug, query.episode)
    plan = episode.plan
    newer = conn.scalar(select(CreativeVersion.version).where(
        CreativeVersion.account_id == account, CreativeVersion.kind == studio_episode.KIND,
        CreativeVersion.document_id == episode.pin.id, CreativeVersion.version > episode.pin.version).limit(1))
    current = scene_skill._read(conn, account)
    if newer or not current or query.skill != _Pin(**{k: current[k] for k in ("id", "version", "sha256")}):
        raise ToolError("TOOL_REVISION_UNAVAILABLE")
    spec = current["payload"]
    if type(spec["external_budget_micros"]) is not int or spec["model_sha256"] != episode.writer_sha256:
        raise ToolError("TOOL_REVISION_UNAVAILABLE")
    source = {"mode": "scene", "plan_id": plan.id, "plan_version": plan.version,
              "plan_sha256": plan.sha256, "scene_id": query.scene_id}
    request = {"source": source, "skill": query.skill.model_dump(), "instruction": spec["instruction"]}
    if not plan_script._source_current(conn, account, request):
        raise ToolError("TOOL_REVISION_UNAVAILABLE")
    # Run the editor's consent, fictional-character and context checks without sending its prompt.
    plan_script._context(conn, account, request)
    matches = [i for i, shot in enumerate(doc["plan"]["shots"], 1)
               if (shot.get("scene_id") or f"legacy:{plan.id}:{plan.version}:{i}") == query.scene_id]
    if len(matches) != 1:
        raise ToolError("TOOL_REVISION_UNAVAILABLE")
    number = matches[0]
    cues = doc["shots"][number - 1].get("director", {}).get("cues", {})
    return _Skill(episode=episode.pin, plan=plan, skill=query.skill, shot=number, cue_groups=sorted(cues),
                  skill_type=spec["schema"], fields=spec["output"], model_sha256=spec["model_sha256"],
                  external_budget_micros=spec["external_budget_micros"], tool_count=len(spec["tools"]))


@dataclass(frozen=True, kw_only=True)
class ToolGateway:
    """A trusted host binds one active account and its reviewed manifest for this interaction."""

    engine: Engine
    slug: str
    account_id: str
    permission: Literal["OFF", "READ"] = "OFF"
    approved_sha256: str | None = None

    def manifest(self, name: str = INSPECT) -> dict:
        # Build a fresh copy. A caller editing a discovery result cannot register a different tool.
        if name == INSPECT:
            tool = ToolSpec(INSPECT, "Inspect a saved Studio episode and its pinned plan without running it.",
                            _Pin.model_json_schema())
            output = _Episode
        elif name == INSPECT_SKILL:
            tool = ToolSpec(INSPECT_SKILL, "Check a current scene skill against one shot without proposing edits.",
                            _SkillQuery.model_json_schema())
            output = _Skill
        else:
            raise ToolError("TOOL_ACCESS_DENIED")
        contract = {"schema": "factory-tool/1", "kind": "READ", "side_effects": False,
                    "external_cost_micros": 0, "max_result_bytes": MAX_RESULT_BYTES,
                    "tool": asdict(tool), "output_schema": output.model_json_schema()}
        return {**contract, "sha256": hash_payload([self.account_id, self.slug, contract])}

    def call(self, name: str, arguments: dict) -> dict:
        if self.permission != "READ":
            raise ToolError("TOOL_ACCESS_DENIED")
        if self.approved_sha256 != self.manifest(name)["sha256"]:
            raise ToolError("TOOL_MANIFEST_CHANGED")
        if type(arguments) is not dict or len(arguments) != 3 or (name == INSPECT_SKILL and any(
                type(arguments.get(k)) is not dict for k in ("episode", "skill"))):
            raise ToolError("TOOL_ARGUMENTS_INVALID")
        try:
            query = (_Pin if name == INSPECT else _SkillQuery).model_validate(arguments)
        except ValueError:
            raise ToolError("TOOL_ARGUMENTS_INVALID") from None
        try:
            with self.engine.connect() as conn:
                account = daily._account(conn, self.slug)
                if account != self.account_id:
                    raise ToolError("TOOL_ACCESS_DENIED")
                if name == INSPECT:
                    summary, _ = _episode(conn, account, self.slug, query)
                else:
                    summary = _skill(conn, account, self.slug, query)
                result = summary.model_dump(mode="json")
        except ReviewError as exc:
            if exc.code in ("ACCOUNT_NOT_FOUND", "SOCIAL_ACCOUNT_INACTIVE"):
                raise ToolError("TOOL_ACCESS_DENIED") from None
            raise ToolError("TOOL_REVISION_UNAVAILABLE") from None
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise ToolError("TOOL_REVISION_UNAVAILABLE") from None
        except SQLAlchemyError:
            raise ToolError("TOOL_READ_UNAVAILABLE") from None
        if len(canonical_json(result).encode("utf-8")) > MAX_RESULT_BYTES:
            raise ToolError("TOOL_RESULT_LIMIT")
        return result
