"""G3 experiment drafts over the public assistant/experiments APIs."""

import json
from io import BytesIO

from PIL import Image

from mvstudy.domains.assistant.learning_context import SUMMARY_KEYS
from mvstudy.domains.assistant.models import Conversation, Message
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


def test_parameters_only_without_draft_uses_general_teaching(discovery, app):
    client, student, _, server = discovery
    app.config.update(ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED=True,
                      ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED=False,
                      ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED=False)
    question = "Canny 为什么需要两个阈值？"
    events = send(client, student, [CANNY], question)
    assert events[-1][0] == "turn.completed"
    assert any(name == "message.delta" for name, _ in events)
    assert not any(name.startswith(("tool.", "citation")) for name, _ in events)
    answer, = server.calls
    assert question in inputs(answer) and "course_excerpts" not in inputs(answer)

    assert run_forever(once=True) == 0
    server.mapping = plan(mapping=None, needs=()) | {"experiment": {"mode": "suggest", "params": {"high": 80}}}
    draft = {**CANNY, "revision": 6, "algorithm_id": "canny", "algorithm_version": "1",
             "params": {"low": 50, "high": 150}}
    action, = actions(send(client, student, [CANNY], "降低高阈值呢", draft=draft))
    decision, answer = server.calls[1:]
    assert action["params"] == {"high": 80} and action["apply"] is False
    decision_data = next(json.loads(item["content"]) for item in decision["messages"]
                         if item["content"].startswith('{"available_tools"'))
    assert decision_data["available_tools"] == []
    assert all(key not in inputs(answer) for key in ("course_excerpts", "algorithm_facts"))
    assert "experiment_parameters" in inputs(answer)


def test_parameter_permission_does_not_enable_deployment_facts(discovery, app):
    client, student, _, server = discovery
    app.config["ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED"] = True
    assert run_forever(once=True) == 0
    draft = {**CANNY, "revision": 6, "algorithm_id": "canny", "algorithm_version": "1",
             "params": {"low": 50, "high": 150}}
    server.mapping = plan(mapping=None, needs=()) | {"experiment": {"mode": "suggest", "params": {"high": 80}}}
    question = "降低高阈值呢"
    events = send(client, student, [], question, draft=draft)
    action, = actions(events)
    assert action["params"] == {"high": 80} and action["apply"] is False
    decision, answer = server.calls
    metadata = next(json.loads(item["content"]) for item in decision["messages"]
                    if item["content"].startswith('{"available_tools"'))
    assert metadata["available_tools"] == ["read_course"]
    assert metadata["experiment_draft"]["params"] == draft["params"]
    assert "experiment_parameters" in inputs(answer) and "algorithm_facts" not in inputs(answer)
    assert client.get("/api/runs", headers=student).json["items"] == []

    enable(app)
    deployment = "这个案例的算法部署了吗？"
    server.mapping = plan({"tool": "list_algorithms", "target": "case_1"},
                          mapping=None, needs=("list_algorithms",))
    deployment_events = send(client, student, [CANNY], deployment)
    deployment_id = deployment_events[0][1]["conversation_id"]
    assert "algorithm_facts" in inputs(server.calls[-1])
    # Prepare persisted summaries with the same provenance as their source turn.
    parameter_summary, deployment_summary = ("参数来源摘要", "部署来源摘要")
    with app.extensions["session_factory"].begin() as session:
        for source, topic in ((events, parameter_summary), (deployment_events, deployment_summary)):
            row = session.get(Conversation, source[0][1]["conversation_id"])
            message = session.get(Message, source[0][1]["message_id"])
            row.summary = dict.fromkeys(SUMMARY_KEYS, []) | {"topics": [topic]}
            row.summary_through = message.seq
            row.summary_sources = message.outbound_sources
    app.config["ASSISTANT_CHAT_SUMMARY_ENABLED"] = True

    server.mapping = plan(mapping=None, needs=())
    app.config["ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED"] = False
    eligible = len(server.calls)
    send(client, student, [], "只说机制。", conversation_id=action["conversation_id"])
    assert server.calls[eligible:] and all(
        question not in inputs(call) and parameter_summary not in inputs(call) for call in server.calls[eligible:])
    eligible = len(server.calls)
    send(client, student, [], "只说范围。", conversation_id=deployment_id)
    assert server.calls[eligible:] and all(
        deployment in inputs(call) and deployment_summary in inputs(call) for call in server.calls[eligible:])

    app.config.update(ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED=True, ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED=False)
    eligible = len(server.calls)
    send(client, student, [], "只说机制。", conversation_id=action["conversation_id"])
    assert server.calls[eligible:] and all(
        question in inputs(call) and parameter_summary in inputs(call) for call in server.calls[eligible:])
    eligible = len(server.calls)
    send(client, student, [], "只说范围。", conversation_id=deployment_id)
    assert server.calls[eligible:] and all(
        deployment not in inputs(call) and deployment_summary not in inputs(call) for call in server.calls[eligible:])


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
