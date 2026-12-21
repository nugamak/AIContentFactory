"""Import is evidence of bytes, never permission to execute or publish."""
import os
import time
from zipfile import ZipFile

import pytest
from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.creative import prompt_sets as sets
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.jobs.queue import JobQueue
from factory.backend.services.config_service import seed_from_files
from factory.backend.workers.context import JobContext

UI = {"X-Factory-Request": "1"}
ROOT = "/api/accounts/gaming/creative-library/prompt-sets"
OTHER = ROOT.replace("gaming", "food")


def stable(file):
    os.utime(file, (time.time()-10,)*2)
    return file


@pytest.fixture
def library(migrated, tmp_path):
    folder = tmp_path/"Private"
    folder.mkdir()
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    with TestClient(create_app(migrated)) as client:
        def update():
            key = sets.bind(engine, migrated, "gaming", folder)
            second = client.post(ROOT+"/refresh", headers=UI)
            assert second.json()["job_id"] == key
            queue = JobQueue(engine)
            lease = queue.lease("fixture", "CPU", job_id=key)
            queue.start(lease)
            ctx = JobContext(lease, migrated, engine, "fixture", None)
            stats = sets.scan(ctx)
            queue.complete(lease, stats)
            return stats, client.get(ROOT).json()["items"]
        yield client, folder, update
    engine.dispose()


def test_version_and_account(library, migrated):
    client, folder, update = library
    folder.joinpath("идея.txt").write_text("Sunrise", "utf-8")
    first = stable(folder/"идея.txt")
    stats, cards = update()
    assert stats["new"] == len(cards) == 1
    key = cards[0]["id"]
    url = f"{ROOT}/{key}"
    assert update()[0]["unchanged"] == 1
    assert client.get(url+"/2").status_code == 404
    assert client.get(OTHER).json()["items"] == []
    assert client.get(OTHER+"/"+key+"/1").status_code == 404
    assert client.post(ROOT+"/refresh").status_code == 403
    assert client.post(OTHER+"/refresh",headers=UI,json={"directory":str(folder)}).status_code == 409
    assert str(folder.parent) not in client.get(ROOT).text
    first.write_text("Sunset", "utf-8")
    stable(first)
    assert update()[0]["changed"] == 1
    second = first.rename(folder/"версия.txt")
    stats, cards = update()
    assert stats["renamed"] == 1 and cards[0]["id"] == key
    assert client.get(url+"/2").json()["files"][0]["text"] == "Sunset"
    third = folder/"copy.md"
    third.write_bytes(second.read_bytes())
    stable(third)
    stats, cards = update()
    assert stats["new"] == stats["duplicates"] == 1 and len(cards) == 2
    second.unlink()
    stats, cards = update()
    assert stats["missing"] == 1
    assert not next(c for c in cards if c["id"] == key)["available"]
    assert update()[0]["changed"] == 0
    data = {"expected":0, "text":"Adapted", "role":"startFrame", "label":"A", "category":"Scene"}
    assert client.post(url+"/1/adapt",headers=UI,json=data).json()["version"] == 1
    assert client.post(url+"/1/adapt",headers=UI,json={**data,"text":"Stale"}).status_code == 409
    assert client.get(url+"/2").json()["edit"] is None
    with TestClient(create_app(migrated)) as reopened:
        v = reopened.get(url+"/1").json()
        assert v["edit"]["text"] == "Adapted"
        assert v["files"][0]["text"] == "Sunrise"
        assert v["origin"] == "REFERENCE_ONLY"


def test_reject_untrusted_paths_and_inert_settings(library):
    client, folder, update = library
    for name in ["../escape.txt", "C:/bad.txt", "x:stream.txt", "x\\..\\escape.txt"]:
        bad = folder/f"unsafe-{len(list(folder.iterdir()))}.zip"
        with ZipFile(bad, "w") as archive:
            archive.writestr(name, "No")
        stable(bad)
    for name in ["broken.zip", "ignore.html", "bad.json"]:
        file = folder/name
        file.write_text("not a document")
        stable(file)
    good = folder/"набор.zip"
    with ZipFile(good, "w") as archive:
        archive.writestr("brief.txt", "Build a hero section with a sidebar")
        archive.writestr("a.json", '{"tool":"never execute"}')
        archive.writestr("source.url", "https://example.org")
    stable(good)
    pending = folder/"pending.txt"
    pending.write_text("in progress")
    os.utime(pending,(time.time()+60,)*2)
    stats, rows = update()
    assert stats["errors"] == 7 and stats["pending"] == 1
    assert len(rows) == 1 and set(rows[0]["roles"]) == {"design","source","settings"}
    assert not (folder.parent/"escape.txt").exists()
    assert client.get(ROOT+f"/{rows[0]['id']}/1/asset/"+("a"*64)+"/preview").status_code == 404
    stable(pending)
    assert update()[0]["new"] == 1


def test_byte_identity_is_not_set_identity(library,monkeypatch):
    client, root, update = library
    calls=[]
    def prepare(ctx,aid,digest,ext):
        calls.append(digest)
        poster = sets.location(ctx.settings, aid, digest, ".webp")
        poster.write_bytes(b"fixture")
        return {"poster":sets.sha256_file(poster)}
    monkeypatch.setattr(sets, "inspect_media", prepare)
    for name in ("one","two"):
        folder = root/name
        folder.mkdir()
        (folder/"pic.jpg").write_bytes(b"file")
        stable(folder/"pic.jpg")
    stats, rows=update()
    assert len(rows)==2 and len(calls)==1 and stats["duplicates"]==1
    assert update()[0]["prepared"]==0 and len(calls)==1
    extra=root/"one"/"license.txt"
    extra.write_text("unknown")
    stable(extra)
    stats, rows=update()
    assert stats["changed"]==stats["unchanged"]==1
    assert len(calls)==1 and client.get(ROOT).json()["job"]["counts"]["prepared"]==0


def test_name_driven_roles_and_private_source(library):
    client, root, update = library
    folder = root/"local"
    folder.mkdir()
    for name in ("brief.txt", "license.txt"):
        path = folder / name
        path.write_text("A red fox")
        stable(path)
    stats, cards = update()
    assert stats["duplicates"] == 1
    assert set(cards[0]["roles"]) == {"prompt", "source"}
    assert client.get(ROOT.rsplit("/", 1)[0]).json()["prompt_sets"] is True
    assert "prompt_sets" not in client.get(OTHER.rsplit("/", 1)[0]).json()
    assert str(root) not in client.get(ROOT.rsplit("/", 1)[0]).text
    assert update()[0]["unchanged"] == 1
