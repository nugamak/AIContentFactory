"""Local-only prompt sets. Registration requires local CLI access. No URL or workflow execution."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
import time
import zipfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import func, insert, select

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import finalize_atomic, sha256_file
from factory.backend.core.ids import hash_payload
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Job
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState, ResourceClass, TERMINAL
from factory.backend.pipeline.storage import MediaPaths, check_rel_path
from factory.backend.workers.handlers import register

FINISHED = TERMINAL | {JobState.DEAD_LETTER}
STAGE = "creative.prompt_import"
SOURCE, SET, EDIT = "prompt_source", "prompt_set", "prompt_edit"
versions = CreativeVersion.__table__
MIB = 1024 * 1024
LIMITS = {".txt": MIB, ".md": MIB, ".json": MIB, ".url": MIB,
          **dict.fromkeys((".jpg", ".jpeg", ".png", ".webp", ".gif"), 20*MIB),
          **dict.fromkeys((".mp4", ".mov", ".webm"), 512*MIB)}
VIDEO = {".mp4", ".mov", ".webm"}


def latest(conn, aid, kind=SET):
    v = versions.c
    q = select(v.document_id, func.max(v.version).label("n")).where(
        v.account_id == aid, v.kind == kind).group_by(v.document_id).subquery()
    return {r.document_id: (r.version, r.payload) for r in conn.execute(
        select(v.document_id, v.version, v.payload).join(q, (v.document_id == q.c.document_id)
            & (v.version == q.c.n)).where(v.account_id == aid, v.kind == kind))}


def append(conn, aid, kind, key, revision, payload):
    conn.execute(insert(versions).values(account_id=aid, kind=kind, document_id=key, version=revision,
                                         digest=hash_payload(payload), payload=payload))


def enqueue(conn, aid):
    if not latest(conn, aid, SOURCE):
        raise ValueError("NO_SOURCE")
    active = conn.scalar(select(Job.id).where(Job.account_id == aid, Job.stage == STAGE,
                                             Job.state.not_in(FINISHED)))
    if active:
        return active
    return enqueue_in(conn, JobSpec(stage=STAGE, resource_class=ResourceClass.CPU,
        account_id=aid, payload={"account": aid, "request": str(uuid4())}, max_attempts=1)).job_id


def bind(engine, settings, slug, directory):
    # The only operation accepting a path. Never expose it via the HTTP API or queue payload.
    if str(directory).startswith(("\\\\", "//")):
        raise ValueError("LOCAL_FOLDER_REQUIRED")
    root = Path(directory).resolve(strict=True)
    data = settings.data_dir.resolve()
    if (not root.is_dir() or root == root.parent or root.is_relative_to(data)
            or data.is_relative_to(root) or str(root).startswith("\\\\")):
        raise ValueError("SEPARATE_FOLDER_REQUIRED")
    with write_transaction(engine) as conn:
        aid = conn.scalar(select(Account.id).where(Account.slug == slug))
        if not aid:
            raise ValueError("ACCOUNT_NOT_FOUND")
        key = str(uuid5(NAMESPACE_URL, aid + "/" + os.path.normcase(str(root))))
        if key not in latest(conn, aid, SOURCE):
            append(conn, aid, SOURCE, key, 1, {"directory": str(root)})
        return enqueue(conn, aid)


def location(settings, aid, sha, suffix=""):
    if not re.fullmatch("[a-f0-9]{64}", sha) or suffix not in ("", ".webp", ".mp4"):
        raise ValueError("BAD_ASSET")
    return MediaPaths(settings.media_dir).resolve_rel(aid, f"sets/{sha}{suffix}")


def stamp(path):
    info = path.lstat()
    if info.st_mode and (not stat.S_ISREG(info.st_mode) or info.st_nlink > 1 or
                          getattr(info, "st_file_attributes", 0) & 1024):
        raise ValueError("LINK_OR_SPECIAL")
    return info.st_size, info.st_mtime_ns, info.st_ino


def store(ctx, aid, stream, size):
    digest = hashlib.sha256()
    folder = location(ctx.settings, aid, "0"*64).parent
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".tmp") as work:
        tmp = Path(work.name)
    try:
        with tmp.open("wb") as out:
            count = 0
            while chunk := stream.read(MIB):
                ctx.check_cancelled()
                count += len(chunk)
                if count > size:
                    raise ValueError("SIZE_CHANGED")
                digest.update(chunk)
                out.write(chunk)
        if count != size:
            raise ValueError("SIZE_CHANGED")
        key = digest.hexdigest()
        target = location(ctx.settings, aid, key)
        if not target.is_file() or sha256_file(target) != key:
            finalize_atomic(tmp, target)
        return key
    finally:
        tmp.unlink(missing_ok=True)


def inspect_media(ctx, aid, digest, ext):
    tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        raise ValueError("NO_FFMPEG")
    source = location(ctx.settings, aid, digest)
    video = ext in VIDEO
    # Explicit demuxers. Reject playlists, secondary protocols and external track references.
    fmt = {".webm":"matroska", ".mov":"mov", ".mp4":"mov", ".gif":"gif", ".png":"png_pipe",
           ".jpg":"jpeg_pipe", ".jpeg":"jpeg_pipe", ".webp":"webp_pipe"}[ext]
    inp = ["-protocol_whitelist", "file", "-f", fmt, "-i", str(source)]
    probe = ffmpeg.run(tools.ffprobe, ["-v","error","-show_entries",
        "stream=codec_type,codec_name,width,height,avg_frame_rate:stream_side_data=rotation:format=duration",
        "-of","json",*inp], timeout=20, cancel=ctx.cancel)
    ctx.check_cancelled()
    if not probe.ok:
        raise ValueError("INVALID_MEDIA")
    data = json.loads(probe.stdout)
    tracks = data["streams"]
    frames = [s for s in tracks if s["codec_type"] == "video"]
    if not frames:
        raise ValueError("NO_PICTURE")
    frame = frames[0]
    w, h = frame["width"], frame["height"]
    if not (0 < w <= 10000 and 0 < h <= 10000 and w*h <= 40000000):
        raise ValueError("INVALID_SIZE")
    if any(s.get("rotation", 0) % 180 for s in frame.get("side_data_list", [])):
        w, h = h, w
    meta = dict(width=w, height=h, streams=tracks)
    seconds = float(data.get("format", {}).get("duration", 0))
    if video and not 0 < seconds <= 86400:
        raise ValueError("INVALID_DURATION")
    poster = location(ctx.settings, aid, digest, ".webp")
    tmp = ctx.attempt_dir / (str(uuid4())[:8]+".tmp")
    def render(args, out):
        try:
            proc = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v","error", "-threads","2", *inp,
                "-map","0:v:0","-map_metadata","-1","-map_chapters","-1","-an","-sn","-dn",
                "-threads","2",*args, "-y", str(tmp)], timeout=100, cancel=ctx.cancel)
            ctx.check_cancelled()
            if not proc.ok or not tmp.is_file() or not tmp.stat().st_size:
                raise ValueError("TRANSCODE_FAILED")
            return finalize_atomic(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
    edge = 960 if video else 1600
    scale = f"scale=w='min({edge},iw)':h='min({edge},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
    meta["poster"] = render((["-ss", str(min(1.7, seconds*.24))] if video else []) +
        ["-frames:v","1","-vf",scale,"-c:v","libwebp","-quality","88","-f","webp"], poster)
    if video:
        meta["seconds"] = seconds
        meta["preview"] = render(["-vf",scale+",format=yuv420p","-t","12","-c:v","libx264",
            "-preset","veryfast","-crf","22","-movflags","+faststart","-f","mp4"],
            location(ctx.settings, aid, digest, ".mp4"))
    return meta


def read_text(file):
    b = file.read_bytes()
    try:
        s = b.decode("utf-8-sig")
    except UnicodeError:
        s = b.decode("cp1251")
    if "\x00" in s:
        raise ValueError("BINARY_TEXT")
    return s


def material(ctx, aid, stream, size, name, cache, stats):
    ext = Path(name).suffix.lower()
    if ext not in LIMITS or size > LIMITS[ext]:
        raise ValueError("UNSUPPORTED_OR_TOO_LARGE")
    digest = store(ctx, aid, stream, size)
    # A name may determine whether identical text is a brief, license or prompt.
    if ext not in (".txt", ".md", ".url", ".json") and (digest, ext) in cache:
        return {**cache[digest, ext], "name": name}
    item = dict(digest=digest, bytes=size, name=name)
    if ext in (".txt", ".md", ".url", ".json"):
        text = read_text(location(ctx.settings, aid, digest))
        role = "prompt"
        if not text.strip():
            role = "empty"
        elif ext == ".json":
            json.loads(text)
            role = "settings"
        elif ext == ".url" or re.search(r"licen[cs]e|rights|author|источник|лиценз|автор", name, re.I) or text.strip().startswith("https://"):
            role = "source"
        elif re.search(r"\b(?:landing page|sidebar|hero section|navbar|navigation bar|web design|UI design|website|Tailwind|React component)\b|лендинг|интерфейс|веб-сайт",text,re.I):
            role = "design"
        item.update(role=role)
    else:
        item.update(inspect_media(ctx, aid, digest, ext))
        item.update(role="video" if ext in VIDEO else "image")
        stats["prepared"] += 1
    cache[digest, ext] = item
    return item


def unpack(ctx, aid, path, cache, stats):
    if path.stat().st_size > 512*MIB:
        raise ValueError("ARCHIVE_LIMIT")
    with zipfile.ZipFile(path, metadata_encoding="cp866") as archive:
        members = archive.infolist()
        if len(members) > 160 or sum(m.file_size for m in members) > 600*MIB:
            raise ValueError("ARCHIVE_LIMIT")
        seen = set()
        for m in members:
            name = check_rel_path(m.filename.rstrip("/"))
            if (m.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2)
                or m.flag_bits & 1 or stat.S_ISLNK(m.external_attr >> 16) or
                m.file_size > max(2*MIB, m.compress_size*200) or name.casefold() in seen
                or m.orig_filename != m.filename or len(name)>400):
                raise ValueError("UNSAFE_ARCHIVE")
            seen.add(name.casefold())
        for m in members:
            if not m.is_dir():
                with archive.open(m) as stream:
                    yield material(ctx, aid, stream, m.file_size, m.filename, cache, stats)


def groups(root):
    # A ZIP is an explicit bundle. Loose files in a subfolder are candidates; loose
    # files at the root require a matching stem. Never infer authorship from proximity.
    found = defaultdict(list)
    def failed(exc):
        raise exc
    for directory, dirs, names in os.walk(root, onerror=failed, followlinks=False):
        for d in list(dirs):
            child = Path(directory)/d
            if child.is_symlink() or getattr(child.lstat(), "st_file_attributes", 0) & 1024:
                dirs.remove(d)
        for name in sorted(names):
            p = Path(directory)/name
            relative = p.relative_to(root)
            if p.suffix.lower() == ".zip":
                key = "zip/" + relative.as_posix()
            elif p.parent == root:
                key = "file/" + p.stem
            else:
                key = "folder/" + relative.parent.as_posix()
            found[key].append(p)
    return found


def snapshot(ctx, aid, root, paths, cache, stats, known):
    start = [stamp(p) for p in paths]
    if any(n > 512*MIB for n, _, _ in start):
        raise ValueError("FILE_LIMIT")
    if any(time.time_ns()-mtime < 2_000_000_000 for _, mtime, _ in start):
        raise BlockingIOError()
    pins = [(p.name, sha256_file(p)) for p in paths]
    signature = hash_payload(pins)
    if signature in known:
        items = known[signature]
    else:
        items = []
        for path, (size, _, _) in zip(paths, start):
            if path.suffix.lower() == ".zip":
                items.extend(unpack(ctx, aid, path, cache, stats))
            else:
                with path.open("rb") as stream:
                    items.append(material(ctx, aid, stream, size, path.name, cache, stats))
    if not items:
        raise ValueError("EMPTY_SET")
    if start != [stamp(p) for p in paths]:
        raise BlockingIOError()
    return dict(signature=signature, files=items, available=True)


def fingerprint(row):
    return tuple(sorted(x["digest"] for x in row["files"]))


def reconcile(old, found, keep, source, stats):
    """Match paths first, then one unambiguous move. Never collapse simultaneous copies."""
    by_path = {row["path"]: key for key, (_, row) in old.items()}
    missing = {key for path, key in by_path.items() if path not in found and path not in keep}
    unmatched = Counter(fingerprint(row) for p, row in found.items() if p not in by_path)
    for path, row in found.items():
        key = by_path.get(path)
        reason = "changed"
        if key is None:
            matches = [k for k in missing if fingerprint(old[k][1]) == fingerprint(row)]
            if len(matches)==1 and unmatched[fingerprint(row)]==1:
                key = matches[0]
                missing.remove(key)
                reason = "renamed"
            else:
                key = str(uuid4())
                reason = "new"
        row.update(source=source, path=path)
        version, before = old.get(key, (0, {}))
        if before == row:
            stats["unchanged"] += 1
        else:
            stats[reason] += 1
            yield key, version+1, row
    for key in missing:
        ver, row = old[key]
        stats["missing"] += 1
        if row["available"]:
            yield key, ver+1, {**row, "available":False}


def import_sets(ctx, aid, sources, old):
    updates, issues, cache, known = [], [], {}, {}
    stats = dict.fromkeys(("new","changed","renamed","missing","unchanged","duplicates","pending",
                           "errors","prepared","sets","files","empty"), 0)
    for _, row in old.values():
        valid = True
        for item in row["files"]:
            if all(location(ctx.settings, aid, item["digest"], suffix).is_file()
                   for field,suffix in (("digest",""),("poster",".webp"),("preview",".mp4")) if field in item):
                cache[item["digest"], Path(item["name"]).suffix.lower()] = item
            else:
                valid = False
        if valid:
            known[row["signature"]] = row["files"]
    digests = set()
    for source, (_, config) in sources.items():
        root = Path(config["directory"])
        found, keep = {}, set()
        previous = {k:v for k,v in old.items() if v[1]["source"]==source}
        try:
            if not root.is_dir() or root.resolve()!=root:
                raise OSError()
            entries = groups(root)
        except OSError:
            issues.append({"path":root.name, "reason":"FOLDER_OFFLINE"})
            stats["errors"] += 1
            # Keep the last known state if the entire source is temporarily offline.
            continue
        for path, paths in sorted(entries.items()):
            ctx.check_cancelled()
            try:
                row = snapshot(ctx, aid, root, paths, cache, stats, known)
            except (OSError, ValueError, KeyError, zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError,
                    RecursionError, OverflowError) as exc:
                pending = isinstance(exc, (BlockingIOError, PermissionError, FileNotFoundError))
                stats["pending" if pending else "errors"] += 1
                keep.add(path)
                reason = "COPY_IN_PROGRESS" if pending else (
                    str(exc) if re.fullmatch("[A-Z_]{1,48}", str(exc)) else "UNREADABLE")
                issues.append({"path": path, "reason":reason})
                continue
            found[path] = row
            stats["sets"] += 1
            for item in row["files"]:
                stats["files"] += 1
                stats["duplicates"] += int(item["digest"] in digests)
                stats["empty"] += int(item["role"]=="empty")
                digests.add(item["digest"])
        updates.extend(reconcile(previous, found, keep, source, stats))
    return updates, issues, stats


@register(STAGE)
def scan(ctx):
    from factory.backend.services.social_daily import _fenced
    aid = ctx.payload["account"]
    with ctx.engine.connect() as conn:
        _fenced(conn, ctx.lease)
        if conn.scalar(select(Job.account_id).where(Job.id==ctx.lease.job_id)) != aid:
            raise ValueError("IMPORT_SCOPE")
        sources, old = latest(conn, aid, SOURCE), latest(conn, aid)
    updates, issues, stats = import_sets(ctx, aid, sources, old)
    ctx.check_cancelled()
    with write_transaction(ctx.engine) as conn:
        _fenced(conn, ctx.lease)
        for key, revision, row in updates:
            append(conn, aid, SET, key, revision, row)
        issue_id = str(uuid5(NAMESPACE_URL, aid+"/import-report"))
        ver, prior = latest(conn, aid, "prompt_issues").get(issue_id, (0, {"issues":[]}))
        if issues != prior["issues"]:
            append(conn, aid, "prompt_issues", issue_id, ver+1, {"issues":issues})
    return stats


def main():
    import argparse
    from factory.backend.database.base import make_engine
    from factory.backend.settings import get_settings
    parser = argparse.ArgumentParser(description="Register a private prompt folder and queue a local refresh")
    parser.add_argument("slug")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        print(bind(engine, settings, args.slug, args.folder))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
