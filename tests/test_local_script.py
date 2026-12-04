from copy import deepcopy
from datetime import date
from threading import Event
from types import SimpleNamespace
from uuid import uuid4
import json

import pytest

from factory.backend.creative import local_script as scripts
from factory.backend.services import social_daily
from test_creative_library import ROOT, UI, character, plan, studio
from test_social_daily import configure, prepare


@pytest.fixture
def script(studio):
    api,engine=studio
    actor,_=character(api, name="Вера", traits={"iris_hues":"синие"})
    key=str(uuid4())
    document=plan(actor)
    document.update(name="Дождь без облаков", goal="Показать шорох риса",language="ru")
    saved=api.put(f"{ROOT}/plans/{key}?expected=0",headers=UI,json=document)
    assert saved.status_code==200
    configure(api,"gaming",key,topics=["Дождь без облаков"])
    entry=prepare(api,"gaming",day=date(2026,11,27))
    return engine,social_daily.production_packet(engine,"gaming",entry["id"])


def test_proposal_records_only_verified_snapshot_and_model_response(script,monkeypatch):
    engine,packet=script
    scenes=[{"scene":"Студия","action":action,"dialogue":line} for action,line in [
        ("Вера ставит коробку.","Где дождь?"),("Вера наклоняет рис.","Слышишь капли?"),
        ("Вера останавливает коробку.","Снова тихо.")]]
    def answer(path,body,timeout):
        assert path=="/v1/chat/completions" and timeout==120 and body["seed"]==27
        assert body["model"]==scripts.ALIAS and packet["scenario"] in json.loads(body["messages"][1]["content"]).values()
        assert json.loads(body["messages"][1]["content"])["цель раскадровки"] == "Показать шорох риса"
        assert "dialogue" not in json.loads(body["messages"][1]["content"])["площадки и секунды"][0]
        return 200, {"model":scripts.ALIAS,"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"shots":scenes})}}]}
    server=scripts.LocalServer(SimpleNamespace(poll=lambda:None),1,"local")
    monkeypatch.setattr(server,"request",answer)
    result=server.generate(engine,"gaming",packet,27)
    assert result["shots"]==scenes and result["packet_sha256"]==packet["packet_sha256"]
    assert result["proposal_sha256"]==scripts.hash_payload({k:v for k,v in result.items() if k!="proposal_sha256"})
    assert result["character_id"]==packet["cast"][0]["id"] and result["provenance"]["model_sha256"]==scripts.MODEL_SHA


def test_packet_and_language_refuse_before_any_model(script,monkeypatch):
    engine,packet=script
    changed=deepcopy(packet);changed["scenario"]="Чужая тема"
    with pytest.raises(ValueError,match="SCRIPT_PACKET_CHANGED"):
        scripts.generate_draft(engine,"gaming",changed,seed=12)
    with pytest.raises(ValueError,match="SCRIPT_PACKET_INVALID"):
        scripts.generate_draft(engine,"food",packet,seed=12)
    monkeypatch.setattr(scripts.social_daily,"production_packet",lambda *args:{**packet,"language":"en"})
    with pytest.raises(ValueError,match="SCRIPT_SINGLE_CAST"):
        scripts.generate_draft(engine,"gaming",{**packet,"language":"en"},seed=12)


def test_english_extra_keys_and_long_lines_refused():
    ru={"scene":"Стол","action":"Повернула ручку","dialogue":"Что там?"}
    for bad in [dict(ru,scene="Bad"),dict(ru,action="Тас rumours кладёт вишню"),dict(ru,dialogue="看, конверт закрыт."),
                dict(ru,action="а"*101),dict(ru,extra="неизвестно"),
                dict(ru,dialogue="слово "*13)]:
        with pytest.raises(ValueError,match="SCRIPT_"):
            scripts.validate_shots({"shots":[ru,bad,ru]})
    with pytest.raises(ValueError,match="SCRIPT_RESPONSE_FORMAT"):
        scripts.validate_shots({"shots":[ru,ru]})


def test_lost_reply_stops_and_reaps_own_server_before_another_request(script,monkeypatch):
    engine,packet=script
    events=[]
    proc=SimpleNamespace(poll=lambda:None,kill=lambda:events.append("kill"),wait=lambda timeout:events.append("reap"))
    server=scripts.LocalServer(proc,1,"test")
    def lost(*args):
        events.append("request")
        raise TimeoutError
    monkeypatch.setattr(server,"request",lost)
    with pytest.raises(ValueError,match="SCRIPT_TRANSPORT_FAILED"):
        server.generate(engine,"gaming",packet,12)
    with pytest.raises(ValueError,match="SCRIPT_SERVER_EXITED"):
        server.generate(engine,"gaming",packet,13)
    assert events==["request","kill","reap"]


def test_nearly_verbatim_reordered_dialogue_fails_and_two_new_lines_pass():
    shots=[{"scene":"Стол","action":x,"dialogue":x} for x in ("Первый ход.","Подвинь фишку.","Нам пора.")]
    packet={"shots":shots}
    repeated=[{**row,"dialogue":row["dialogue"].upper().replace(".", "! ")} for row in reversed(shots)]
    with pytest.raises(ValueError,match="SCRIPT_REPEATS_STORYBOARD"):
        scripts.validate_variation(packet,repeated)
    for i,line in enumerate(("Педаль скрипит.","Слева промелькнул свет.")):
        repeated[i].update(action="Мира придерживает колесо.",dialogue=line)
    scripts.validate_variation(packet,repeated)


def test_nonlocal_files_cancellation_and_absent_weight_refuse_before_spawn(tmp_path,monkeypatch):
    with pytest.raises(ValueError,match="SCRIPT_LOCAL_PATH_REQUIRED"):
        scripts.local("//example.invalid/model")
    monkeypatch.setenv("FACTORY_LOCAL_SCRIPT_MODEL",str(tmp_path/"missing.gguf"))
    assert scripts.runtime_status()["reason"]=="SCRIPT_MODEL_MISSING_OR_SIZE"
    with pytest.raises(ValueError,match="SCRIPT_MODEL_MISSING_OR_SIZE"):
        with scripts.open_server():pytest.fail("no model may start")
    cancel=Event();cancel.set()
    with pytest.raises(ValueError,match="SCRIPT_CANCELLED"):
        with scripts.open_server(cancel=cancel):pytest.fail("request cancelled")
