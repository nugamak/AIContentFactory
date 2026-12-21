"""Optional offline probes. Run each separately with -I -B in a clean disposable environment."""
from hashlib import sha256
import json
import os
import platform
from pathlib import Path
import re
import sqlite3
import sys


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen", "os.system"}:
        raise RuntimeError(f"Unexpected operation {event}")


def check(path, expected):
    if path.is_file():
        source = path.read_bytes()
    else:
        source = b"".join(
            p.relative_to(path).as_posix().encode() + b"\0" + sha256(p.read_bytes()).digest()
            for p in sorted(path.rglob("*.py"), key=lambda f: f.as_posix())
        )
    if sha256(source).hexdigest() != expected:
        raise ValueError(f"Source mismatch at {path}")


def vinci(root):
    protocol = root / "packages/protocol"
    skills = root / "packages/skills"
    reveal = root / "skills/product-reveal-5s"
    check(protocol / "vinci_protocol", "ed11add8db9494ce34be5de234e64776087249b440fc80abb0351184dff0ab74")
    check(skills / "vinci_skills", "d06e285c35c185a17ff0db5e1a31bd81545170d09c0bb9a6a6ccbab8db9bde3a")
    check(reveal / "workflow.yaml", "837db699ff7d0fe226126ae5b5592e2922804c6fb82a74bde4bf41063c9bd659")
    check(reveal / "vinci.yaml", "3ce0efb588e4ff42e698d71ab52bfbe639fccfacc164c97e1f102710374de617")
    sys.path[:0] = [str(protocol), str(skills)]
    from vinci_skills.loader import _load_one, interpolate, validate_skill_dir
    assert validate_skill_dir(reveal) == []
    recipe = _load_one(reveal)
    a, b = recipe.workflow.nodes
    edge, = recipe.workflow.edges
    assert (a.id, b.id, edge.input_key) == (edge.src, edge.dst, "image")
    ctx = {"inputs": {"aspect_ratio": "9:16", "duration": 5, "prompt": "Rotate the ceramic cup"},
           "nodes": {"still": {"output": "asset:fixture-17"}}}
    out = interpolate(b.params, ctx)
    assert (out["image"], out["duration"], out["aspect_ratio"]) == ("asset:fixture-17", 5, "9:16")
    assert interpolate(a.params, {"inputs": {}})["prompt"] == ""
    try:
        interpolate(b.params, {"inputs": ctx["inputs"]})
    except KeyError:
        pass
    else:
        raise AssertionError("Missing node was accepted")
    return {"recipe": recipe.ref, "image": out["image"], "duration": out["duration"],
            "missing_prompt": "empty string", "missing_node": "KeyError", "generations": 0}


async def try_upload(uploader):
    events = []

    class Stub:
        http_client = property(lambda self: self)

        async def request(self, method, params):
            assert method == "video.save" and params["group_id"] == 42 and params["wallpost"] is False
            events.append(method)
            return {"response": {"owner_id": -42, "video_id": 17, "upload_url": "https://upload.invalid/video"}}

        async def request_text(self, url, method, data):
            assert method == "POST" and url == "https://upload.invalid/video"
            assert data["video_file"].read() == b"fixture"
            events.append("mock upload")
            return '{"error":"synthetic rejection"}'

    client = uploader(Stub())
    args = {"group_id": 42, "wallpost": False}
    attachment = await client.upload(file_source=b"fixture", **args)
    assert attachment == "video-42_17" and events == ["video.save", "mock upload"]
    try:
        await client.upload(**args)
    except ValueError:
        assert events[-1] == "video.save" and len(events) == 3
    else:
        raise AssertionError("Missing source accepted")
    return {"requests": events, "attachment_despite_mock_error": attachment, "delivery_verified": False}


def vk(root):
    check(root / "vkbottle", "f57e42f1348afa07eaa0b480c8b9b5aadc5ac9c03799ca36cf3e0a9edb2dc08a")
    os.environ["VKBOTTLE_SKIP_LOGGING_PRESET"] = "1"
    if len(sys.argv) > 3:
        sys.path.insert(0, str(Path(sys.argv[3]).resolve()))
    sys.path.insert(0, str(root))
    from vkbottle.tools.uploader.video import VideoUploader
    assert Path(sys.modules[VideoUploader.__module__].__file__).resolve().is_relative_to(root)
    # Synchronous mock coroutines only. No Windows loopback sockets for a proactor.
    task = try_upload(VideoUploader)
    try:
        task.send(None)
    except StopIteration as result:
        return result.value
    finally:
        task.close()
    raise AssertionError("Unexpected asynchronous I/O")


def ogtr(root):
    source = root / "backend/stores/stats.go"
    check(source, "23c037498a1876a299dad2e9a23ad9bcecfd6a8e3f5fbdcd84400635d688b81c")
    code = source.read_text(encoding="utf-8")
    gate = re.search(r'visibleLinkJoinFilter = "([^"]+)"', code)[1]
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE links(id INTEGER, code TEXT, destination_url TEXT, type TEXT, user_id INTEGER);
        CREATE TABLE clicks(id INTEGER, link_id INTEGER, org_id INTEGER, ts TEXT, utm_source TEXT,
                            utm_medium TEXT, utm_campaign TEXT);
        INSERT INTO links VALUES (1,'demo','https://shop.invalid/one','PUBLIC',5),
                                 (2,'hidden','https://shop.invalid/two','PRIVATE',6);
        INSERT INTO clicks VALUES (1,1,7,'2026-03-01','channel','video','cup'),
         (2,1,7,'2026-03-01','channel','video','cup'), (3,1,8,'2026-03-01','channel','video','cup'),
         (4,2,7,'2026-03-01','channel','video','cup'), (5,1,7,'2025-01-01','channel','video','cup'),
         (6,1,7,'2026-03-01','','',NULL);
    """)
    result = {}
    for dimension, expected in (("Source", "channel"), ("Medium", "video"), ("Campaign", "cup")):
        expr = code.split("utm" + dimension + "Query = ", 1)[1].split("\n\n", 1)[0]
        sql = "".join(gate if value == "visibleLinkJoinFilter" else json.loads(value)
                      for value in re.findall(r'"[^"]*"|visibleLinkJoinFilter', expr))
        rows = db.execute(sql, (7, 5, "2026-01-01")).fetchall()
        assert rows == [(expected, 1, "demo", "https://shop.invalid/one", 2)], rows
        result[dimension] = rows[0][-1]
    db.close()
    return result


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    platform.system()  # Cache Windows version before disabling new processes.
    sys.addaudithook(offline)
    print(json.dumps({"vinci": vinci, "vk": vk, "ogtr": ogtr}[sys.argv[1]](Path(sys.argv[2]).resolve())))
