"""G3 experiment drafts over the public assistant/experiments APIs."""

import json
from io import BytesIO

from PIL import Image

from mvstudy.domains.experiments.worker import run_forever

from test_assistant_chat import app
from test_assistant_citations import CANNY, course_chat, send
from test_assistant_discovery import discovery, inputs
from test_assistant_guided_tools import enable, plan
from test_course_pack import CASES
from test_experiment_runs import login, upload


def actions(events):
    return [item for name, item in events if name == "action.required"]


def test_natural_plan_has_a_case_and_its_own_assistant_message(discovery, app):
    client, student, _, server = discovery
    enable(app)
    assert run_forever(once=True) == 0
    server.mapping = plan(mapping=None, needs=()) | {"experiment": {"mode": "prepare", "target": "case_1"}}
    first = send(client, student, [CANNY], "给我准备这个 Canny 实验。")
    second = send(client, student, [CANNY], "再准备一张实验方案。",
                  conversation_id=first[0][1]["conversation_id"])
    for events in (first, second):
        action, = actions(events)
        assert action["kind"] == "experiment_draft" and action["base_revision"] is None
        assert action["case"] == CANNY
        assert action["message_id"] == events[0][1]["message_id"]
    assert actions(first)[0]["message_id"] != actions(second)[0]["message_id"]
    assert CANNY["case_id"] not in json.dumps([inputs(call) for call in server.calls])
    assert client.get("/api/runs", headers=student).json["items"] == []


def test_explicit_preparations_use_all_real_course_bindings_without_calling_model(course_chat):
    client, student, _, model = course_chat
    assert run_forever(once=True) == 0
    conversation = {}
    ids = set()
    for case_id, algorithm_id in CASES.items():
        case = {"case_id": case_id, "version": 1}
        choices = client.get("/api/algorithms", headers=student, query_string=case).json["items"]
        choice, = choices
        assert (choice["algorithm_id"], choice["algorithm_version"]) == (algorithm_id, "1")
        rules = choice["input_schema"]["properties"]["params"]["properties"]
        if algorithm_id == "binary-segment":
            assert rules["threshold"]["default"] == 127 and rules["invert"]["default"] is False
        if algorithm_id == "morphology":
            assert rules["operation"]["enum"] == ["erode", "dilate", "open", "close"]
            assert rules["operation"]["default"] == "open"
        if algorithm_id == "canny":
            assert (rules["low"]["default"], rules["high"]["default"]) == (50, 150)
        events = send(client, student, [case], "准备实验", draft=case, **conversation)
        action, = actions(events)
        assert action["case"] == case and action["base_revision"] is None
        ids.add(action["message_id"])
        conversation = {"conversation_id": action["conversation_id"]}
    assert len(ids) == 15
    assert not model.inputs
    assert client.get("/api/runs", headers=student).json["items"] == []


def test_hypothetical_or_mismatched_value_cannot_apply_a_model_proposal(discovery, app):
    client, student, _, server = discovery
    enable(app)
    assert run_forever(once=True) == 0
    draft = {**CANNY, "revision": 6, "algorithm_id": "canny", "algorithm_version": "1",
             "params": {"low": 50, "high": 150}}
    server.mapping = plan(mapping=None, needs=()) | {"experiment": {"mode": "apply", "params": {"high": 80}}}
    for question, apply in [("调高一点会怎样", False), ("别把高阈值改为 80", False),
                            ("把高阈值改为 90", False), ("把高阈值改为 80", True)]:
        action, = actions(send(client, student, [], question, draft=draft))
        assert (action["base_revision"], action["params"], action["apply"]) == (6, {"high": 80}, apply)
    assert actions(send(client, student, [], "改为 80", draft={**draft, "focus": "high"}))[0]["apply"]
    assert not actions(send(client, student, [], "把低阈值改为 80", draft={**draft, "focus": "high"}))[0]["apply"]
    assert all('"case_id"' not in inputs(call) and '"algorithm_id"' not in inputs(call)
               for call in server.calls)
    server.mapping = plan(mapping=None, needs=()) | {"experiment": {"mode": "apply", "params": {"hidden": 90}}}
    events = send(client, student, [], "把高阈值改为 90", draft=draft)
    assert not actions(events) and events[-1][1]["evidence_limits"] == ["decision_rejected"]
    assert client.get("/api/runs", headers=student).json["items"] == []


INPUTS = "/api/assistant/experiment-inputs"


def image(kind="PNG", size=(4, 4), *, animated=False):
    stream = BytesIO()
    Image.new("RGB", size).save(stream, format=kind, **({"save_all": True,
        "append_images": [Image.new("RGB", size, "white")]} if animated else {}))
    return stream.getvalue()


def test_sample_and_replacement_are_private_f1_inputs_not_runs(course_chat):
    client, student, teacher, _ = course_chat
    admin = login(client, "a01")
    assert client.patch("/api/admin/roles/student", headers=admin,
                        json={"permissions": ["case.read", "run.create"]}).status_code == 200
    detail = client.get(f'/api/cases/{CANNY["case_id"]}/versions/1', headers=student).json
    sample = next(item for item in detail["materials"] if item["kind"] == "dataset")
    forbidden = next(item for item in client.get(f'/api/cases/{CANNY["case_id"]}/versions/1', headers=teacher).json["materials"]
                     if item["kind"] == "answer")
    assert client.post(INPUTS, headers=student, json={**CANNY, "material_id": forbidden["material_id"]}).status_code == 404
    assert client.post(INPUTS, headers=student, json={**CANNY, "version": 2, "material_id": sample["material_id"]}).status_code == 404
    response = client.post(INPUTS, headers=student, json={**CANNY, "material_id": sample["material_id"]})
    assert response.status_code == 201, response.json
    first = response.json["file_id"]
    assert first != sample["file_id"]
    assert client.get(f"/api/files/{first}", headers=student).data.startswith(b"\x89PNG")
    assert client.get(f"/api/files/{first}", headers=teacher).status_code == 404
    response = client.post(INPUTS, headers=student, data={"file": (BytesIO(image("JPEG")), "second.jpg")})
    assert response.status_code == 201, response.json
    second = response.json["file_id"]
    assert second != first and client.get(f"/api/files/{second}", headers=student).data.startswith(b"\xff\xd8")
    assert client.get("/api/runs", headers=student).json["items"] == []


def test_invalid_over_limit_and_unowned_inputs_get_specific_errors(course_chat, app):
    client, student, teacher, _ = course_chat
    assert client.post(INPUTS, headers=student, data={"file": (BytesIO(image()), "x.png")}).status_code == 403
    admin = login(client, "a01")
    assert client.patch("/api/admin/roles/student", headers=admin,
                        json={"permissions": ["case.read", "run.create"]}).status_code == 200
    owned = upload(client, teacher, image(), "teacher.png")
    denied = client.post(INPUTS, headers=student, json={"input_file_id": owned})
    assert (denied.status_code, denied.json["error"]["code"]) == (400, "invalid_files")
    assert client.get(f"/api/files/{owned}", headers=student).status_code == 404
    samples = [(b"not an image", 400), (image()[:-16], 400), (image(animated=True), 400),
               (image(size=(4097, 1)), 413)]
    for data, expected in samples:
        response = client.post(INPUTS, headers=student, data={"file": (BytesIO(data), "x.png")})
        assert response.status_code == expected, response.json
    app.config["MAX_FILE_BYTES"] = 8
    over = client.post(INPUTS, headers=student, data={"file": (BytesIO(image()), "x.png")})
    assert (over.status_code, over.json["error"]["code"]) == (413, "payload_too_large")
