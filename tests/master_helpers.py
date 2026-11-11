"""Shared S2.2A test harness: a COMPLETED S1 run (the S2.1 harness, the real S1.3 transitions) over a real owned talk
that covers the two-minute transcript ``FEW``, its source's media_info exactly as s1.prepare writes it, short edit
versions (1-6 s masters keep the 1080x1920 renders fast) and a spy around the tools."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from review_helpers import completed_run, run_snapshot
from sqlalchemy import select
from test_pipeline_prepare import leased_ctx, no_ffmpeg, tools_or_skip
from test_pipeline_preview import _probe_source
from test_pipeline_rank import FEW, the_pool

from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import new_ulid
from factory.backend.database.models import Artifact, ContentItem, EditDocumentVersion, Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import master, render, service

SECOND = 1_000_000
UI = {"X-Factory-Request": "1"}
_art, _jobs, _versions, _items = Artifact.__table__, Job.__table__, EditDocumentVersion.__table__, ContentItem.__table__


def _encode(tools: ff.FFmpegTools, path: Path, args: list[str]) -> None:
    result = ff.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-y", *args, str(path)], timeout=300)
    assert result.ok, result.stderr


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    """Owned test talks (320x180, 30 fps) covering FEW: a plain one, a PQ-tagged (HDR) one, a black and silent one."""
    from factory.backend.settings import Settings

    tools = ff.locate(Settings().ffmpeg_candidates())
    if tools is None or tools.ffprobe is None:
        no_ffmpeg()
    seconds = FEW["duration_us"] // SECOND + 3
    d = tmp_path_factory.mktemp("s2 media")
    video = f"testsrc2=size=320x180:rate=30:duration={seconds}"
    tone = f"sine=frequency=440:sample_rate=48000:duration={seconds}"
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    _encode(tools, d / "talk.mp4", ["-f", "lavfi", "-i", video, "-f", "lavfi", "-i", tone, *enc])
    pq = ["-vf", "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc",
          "-color_trc", "smpte2084", "-color_primaries", "bt2020", "-colorspace", "bt2020nc"]
    _encode(tools, d / "hdr.mp4", ["-f", "lavfi", "-i", video, "-f", "lavfi", "-i", tone, *pq, *enc])
    _encode(tools, d / "dark.mp4", ["-f", "lavfi", "-i", f"color=c=black:size=320x180:rate=30:duration={seconds}",
                                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", *enc])
    probed = json.loads(ff.run(tools.ffprobe, master.color_probe_args(d / "hdr.mp4", 0), timeout=60).stdout)
    assert probed["streams"][0]["color_transfer"] == "smpte2084"                 # the fixture really is PQ-tagged
    return {"plain": d / "talk.mp4", "hdr": d / "hdr.mp4", "dark": d / "dark.mp4"}


def harness(env, media_file: Path | None) -> SimpleNamespace:
    """A COMPLETED run whose source is ``media_file`` (prepared: media_info as s1.prepare writes it)."""
    settings, engine, account_id = env
    tools = tools_or_skip(settings)
    run_id, items = completed_run(env, doc=FEW, media_file=media_file)
    source_id = run_snapshot(engine, run_id)["source_artifact_id"]
    if media_file is not None:
        _probe_source(settings, engine, account_id, source_id, tools)
    return SimpleNamespace(settings=settings, engine=engine, account=account_id, run=run_id, items=items,
                           paths=MediaPaths(settings.media_dir), tools=tools, source_id=source_id)


@pytest.fixture
def s2(prepare_env, media):
    return harness(prepare_env, media["plain"])


# -- rows ------------------------------------------------------------------------------------------------------------

def item_row(s2, item_id: str) -> dict:
    with s2.engine.connect() as c:
        return dict(c.execute(select(_items).where(_items.c.id == item_id)).mappings().one())


def version_row(s2, version_id: str) -> dict:
    with s2.engine.connect() as c:
        return dict(c.execute(select(_versions).where(_versions.c.id == version_id)).mappings().one())


def artifact_row(s2, artifact_id: str) -> dict:
    with s2.engine.connect() as c:
        return dict(c.execute(select(_art).where(_art.c.id == artifact_id)).mappings().one())


def masters_of(s2, item_id: str, state: str | None = "COMPLETE") -> list[dict]:
    with s2.engine.connect() as c:
        q = select(_art).where(_art.c.content_item_id == item_id, _art.c.artifact_class == master.ARTIFACT_CLASS)
        if state is not None:
            q = q.where(_art.c.state == state)
        return [dict(r) for r in c.execute(q.order_by(_art.c.created_at, _art.c.id)).mappings()]


def render_jobs(s2) -> list[dict]:
    with s2.engine.connect() as c:
        return [dict(r) for r in c.execute(select(_jobs).where(_jobs.c.stage == master.STAGE)
                                           .order_by(_jobs.c.created_at, _jobs.c.id)).mappings()]


def source_row(s2) -> dict:
    return artifact_row(s2, s2.source_id)


def file_of(s2, row: dict) -> Path:
    return s2.paths.resolve_rel(s2.account, row["rel_path"])


def run_files(s2) -> set[str]:
    run_dir = s2.paths.resolve_rel(s2.account, f"runs/{s2.run}/x.mp4").parent
    return {p.name for p in run_dir.iterdir()} if run_dir.is_dir() else set()


def probe(s2, path: Path) -> dict:
    result = ff.run(s2.tools.ffprobe, master.probe_args(path), timeout=60)
    assert result.ok, result.stderr
    return json.loads(result.stdout)


# -- versions, requests, renders ---------------------------------------------------------------------------------------

def candidate(s2, row: dict) -> dict:
    _pool_row, pool = the_pool((s2.settings, s2.engine, s2.account), s2.run)
    return next(c for c in pool["candidates"] if c["id"] == row["pool_candidate_id"])


def short_version(s2, row: dict, *, words: int = 5, framing: str = "FIT_BLUR", offset: int = 0) -> dict:
    """A new current version of ``words`` words from the candidate's first word (+ ``offset``): a short master."""
    current = item_row(s2, row["id"])
    first = candidate(s2, row)["first_word"] + offset
    made = service.create_version(s2.engine, s2.paths, s2.account, row["id"], client_request_id=new_ulid(),
                                  expected_item_version=current["version"],
                                  based_on_version_id=current["current_edit_version_id"], first_word=first,
                                  last_word=first + words - 1, framing_policy=framing)
    version = version_row(s2, made["version"]["id"])
    rng = version["payload"]["range"]
    assert SECOND <= rng["end_us"] - rng["start_us"] <= 6 * SECOND
    return version


def request(s2, row: dict, version_id: str | None, **kw) -> dict:
    kw.setdefault("tools", s2.tools)
    return service.request_render(s2.engine, s2.paths, s2.account, row["id"], edit_version_id=version_id, **kw)


def status(s2, row: dict) -> dict:
    return service.render_status(s2.engine, s2.account, row["id"], tools=s2.tools)["approval_render"]


def render_ctx(s2):
    ctx = leased_ctx(s2.settings, s2.engine)
    assert ctx.lease.stage == master.STAGE
    return ctx


def is_render(args: list[str]) -> bool:
    return "-filter_complex" in args and "-c:v" in args


class Spy:
    """Deps.run: records every tool call and runs the real tool; ``edit`` rewrites the render argv, ``result`` replaces
    the render, ``before`` / ``after`` run around it."""

    def __init__(self, *, edit=None, result=None, before=None, after=None):
        self.calls: list[tuple[str, list[str]]] = []
        self.edit, self.result, self.before, self.after = edit, result, before, after

    def __call__(self, exe, args, **kw):
        name = Path(exe).stem
        self.calls.append((name, list(args)))
        if name == "ffmpeg" and is_render(list(args)):
            if self.before:
                self.before()
            if self.result is not None:
                return self.result
            args = self.edit(list(args)) if self.edit else args
            result = ff.run(exe, args, **kw)
            if self.after:
                self.after(Path(args[-1]))
            return result
        return ff.run(exe, args, **kw)

    def renders(self) -> int:
        return sum(1 for name, args in self.calls if name == "ffmpeg" and is_render(args))


def run(ctx, spy: Spy | None = None) -> dict:
    return render.run_stage(ctx, render.Deps(run=spy or Spy()))


def rendered(s2, row: dict, *, framing: str = "FIT_BLUR", words: int = 5) -> tuple[dict, dict]:
    """A committed master of a new short version; its job completed as the runner completes it."""
    version = short_version(s2, row, words=words, framing=framing)
    request(s2, row, version["id"])
    ctx = render_ctx(s2)
    out = run(ctx)
    JobQueue(s2.engine).complete(ctx.lease, out)
    return version, artifact_row(s2, out["artifact_id"])


def truncate(path: Path) -> None:
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])


def flip(path: Path) -> None:
    """The same size, other bytes."""
    data = bytearray(path.read_bytes())
    for i in range(len(data) // 2, min(len(data), len(data) // 2 + 4000)):
        data[i] ^= 0x5A
    path.write_bytes(bytes(data))
