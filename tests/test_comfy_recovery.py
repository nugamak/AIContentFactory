import json
from copy import deepcopy
from uuid import uuid4

import pytest

from factory.backend.creative import comfy_recovery as comfy
from factory.backend.core.comfy_wire import Comfy, Unavailable
from factory.cli import main


@pytest.fixture
def attempt():
    job = str(uuid4())
    shot = {"plan_id": str(uuid4()), "plan_version": 1, "plan_sha256": "a" * 64, "scene_id": str(uuid4())}
    prefix = f"factory/aaaaaaaaaaaa-shot-1-{job}"
    return job, shot, prefix


def test_cli_checks_history_again_after_the_job_leaves_the_queue(attempt, monkeypatch, tmp_path, capsys):
    job, shot, prefix = attempt
    metadata = {"factory_shot": shot}
    request = tmp_path / "shot.json"
    request.write_text(json.dumps({"prompt_id": job, "extra_data": metadata, "prompt": {
        "11": {"inputs": {"filename_prefix": prefix}}}}), encoding="utf-8")
    output = {"filename": prefix.split("/")[-1] + "_00001_.mp4", "type": "output", "subfolder": "factory"}
    entry = {"prompt": [0, job, {}, metadata], "status": {"status_str": "success", "completed": True},
             "outputs": {"11": {"video": [output]}, "12": {"video": [deepcopy(output)]}}}
    responses = iter([(f"/history/{job}", {}), ("/queue", {"queue_running": [], "queue_pending": []}),
                      (f"/history/{job}", {job: entry})])

    def read(self, method, path, **kwargs):
        expected, response = next(responses)
        assert self.client.base_url.port == 8189 and method == "GET" and path == expected
        return response

    monkeypatch.setattr(Comfy, "json", read)
    assert main(["comfy-status", str(request), "--port", "8189"]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["state"] == "COMPLETE" and parsed["shot"] == shot and parsed["output"] == output
    assert parsed["view_url"].startswith("http://127.0.0.1:8189/view?")


def test_a_known_attempt_for_another_scene_is_never_collectable(attempt):
    job, shot, prefix = attempt

    class Client:
        def history(self, prompt):
            assert prompt == job
            return {"prompt": [0, job, {}, {"factory_shot": {**shot, "scene_id": str(uuid4())}}],
                    "status": {"status_str": "success", "completed": True}}

    assert comfy.reconcile(Client(), job, shot, prefix) == {"state": "IDENTITY_MISMATCH"}


def test_a_missing_queue_is_unknown_even_with_empty_history(attempt):
    class Client:
        def history(self, prompt):
            return None

        def queue_records(self):
            raise Unavailable()

    assert comfy.reconcile(Client(), *attempt) == {"state": "UNKNOWN"}


def test_two_matching_saved_files_are_ambiguous(attempt):
    job, shot, prefix = attempt

    class Client:
        def history(self, prompt):
            output = [{"filename": f"{prefix.split('/')[-1]}_{number:05}_.mp4", "type": "output", "subfolder": "factory"}
                      for number in (1, 2)]
            return {"prompt": [0, job, {}, {"factory_shot": shot}],
                    "status": {"status_str": "success", "completed": True}, "outputs": {"11": {"images": output}}}

    assert comfy.reconcile(Client(), *attempt) == {"state": "AMBIGUOUS_OUTPUT"}
