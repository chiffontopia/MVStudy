"""G4 through Flask, a migrated PostgreSQL database, and the real A2/A3 use cases."""

import subprocess
import sys
import json
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from itsdangerous import TimestampSigner
from sqlalchemy import text

from mvstudy.app import create_app
from mvstudy.domains.experiments.worker import run_forever
from mvstudy.domains.platform.seed import seed

from test_assistant_chat import CHAT, HISTORY, FixedModel, app
from test_assistant_citations import CANNY, course_chat, send
from test_assistant_experiment_draft import INPUTS, actions, image
from test_experiment_runs import login, png, private_database, upload


ACTIONS = "/api/assistant/actions"


def grant(client, admin, *permissions):
    assert client.patch("/api/admin/roles/student", headers=admin,
                        json={"permissions": list(permissions)}).status_code == 200


def choose(client, student, *, conversation=None, sample=False):
    action, = actions(send(client, student, [CANNY], "准备实验", draft=CANNY,
                           **({"conversation_id": conversation} if conversation else {})))
    if sample:
        case = client.get(f'/api/cases/{CANNY["case_id"]}/versions/1', headers=student).json
        item = next(item for item in case["materials"] if item["kind"] == "dataset")
        upload = client.post(INPUTS, headers=student, json={**CANNY, "material_id": item["material_id"]})
    else:
        upload = client.post(INPUTS, headers=student, data={"file": (BytesIO(image()), "black.png")})
    assert upload.status_code == 201, upload.json
    return {key: action[key] for key in ("conversation_id", "message_id")} | {
        **CANNY, "algorithm_id": "canny", "algorithm_version": "1", "input_file_id": upload.json["file_id"],
        "params": {"low": 50, "high": 150},
    }


def prepare(client, student, body):
    result = client.post(ACTIONS, headers=student, json=body)
    assert result.status_code == 201, result.json
    assert result.headers["Cache-Control"] == "no-store"
    return result.json


def confirmation(action):
    return {"revision": action["revision"], "confirmation": action["confirmation"]}


def confirm(client, student, action, **fields):
    return client.post(f'{ACTIONS}/{action["action_id"]}/confirm', headers=student,
                       json=confirmation(action) | fields)


def test_only_explicit_current_selection_can_create_a_linked_run(course_chat):
    client, student, _, model = course_chat
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0  # Real worker registers the deployed algorithms in this isolated database.
    choice = choose(client, student, sample=True)
    incomplete = client.post(ACTIONS, headers=student, json=choice | {"params": {"high": 80}})
    bad_order = client.post(ACTIONS, headers=student, json=choice | {"params": {"low": 50, "high": 50}})
    old = prepare(client, student, choice)
    assert incomplete.status_code == 400
    assert (bad_order.status_code, bad_order.json["error"]["message"]) == (400, "低阈值必须小于高阈值。")
    assert client.get("/api/runs", headers=student).json["items"] == []
    assert client.post(ACTIONS, headers=student, json=choice).status_code == 409
    revised = prepare(client, student, choice | {"action_id": old["action_id"], "expected_revision": old["revision"],
                                                "params": {"low": 50, "high": 80}})
    assert revised["action_id"] == old["action_id"] and revised["revision"] == old["revision"] + 1
    assert confirm(client, student, old).status_code == 409
    assert confirm(client, student, revised, confirmation=revised["confirmation"] + "A").status_code == 400
    accepted = confirm(client, student, revised)
    assert accepted.status_code == 202, accepted.json
    run = accepted.json["run_id"]
    assert accepted.json["receipt"] != revised["confirmation"]
    same = confirm(client, student, revised)
    assert (same.status_code, same.json["run_id"]) == (200, run)
    history = client.get(f'{HISTORY}/{choice["conversation_id"]}', headers=student).json
    message = next(item for item in history["messages"] if item["message_id"] == choice["message_id"])
    assert (message["action_id"], message["run_id"], message["content"]) == (old["action_id"], run, "")
    assert not {"receipt", "confirmation", "params", "input_file_id"} & message.keys()
    assert len(client.get("/api/runs", headers=student).json["items"]) == 1
    assert not model.inputs


def test_prepare_requires_original_proposal_and_matching_case(course_chat):
    client, student, teacher, _ = course_chat
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    choice = choose(client, student)
    conversation_id = choice["conversation_id"]
    answer = send(client, student, [], "什么是边缘？", conversation_id=conversation_id)[-1][1]
    ordinary = client.post(ACTIONS, headers=student, json=choice | {"message_id": answer["message_id"]})
    wrong_case = client.post(ACTIONS, headers=student, json=choice | {
        "case_id": "cv-04-binary-segment", "algorithm_id": "binary-segment", "params": {"threshold": 150, "invert": False},
    })
    assert ordinary.status_code == 404
    assert wrong_case.status_code == 400 and wrong_case.json["error"]["code"] == "action_case_mismatch"
    other_input = upload(client, teacher, image(), "other.png")
    assert client.post(ACTIONS, headers=student, json=choice | {"input_file_id": other_input}).status_code == 404
    assert all("action_id" not in item for item in client.get(f"{HISTORY}/{conversation_id}", headers=student).json["messages"])
    assert prepare(client, student, choice)["revision"] == 1
    assert client.get("/api/runs", headers=student).json["items"] == []


def test_uncertain_and_concurrent_confirmations_reuse_one_action_and_one_outbox_event(course_chat, app):
    client, student, _, _ = course_chat
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    choice = choose(client, student)
    action = prepare(client, student, choice)
    action_url = f'{ACTIONS}/{action["action_id"]}'
    history_url = f'{HISTORY}/{choice["conversation_id"]}'
    def link():
        message = client.get(history_url, headers=student).json["messages"][-1]
        return {key: message[key] for key in ("action_id", "run_id")}

    expected = {"action_id": action["action_id"], "run_id": None}
    assert link() == expected  # Reopen during an indeterminate confirmation without guessing a run.
    assert client.get(action_url, headers=student).json == expected | {"revision": action["revision"]}
    with app.extensions["engine"].begin() as conn:
        conn.execute(text("ALTER TABLE pending_tool_events ADD CONSTRAINT reject_stage CHECK (false)"))
    assert confirm(client, student, action).status_code == 503
    assert client.get("/api/runs", headers=student).json["items"] == []
    assert link() == expected
    with app.extensions["engine"].begin() as conn:
        conn.execute(text("ALTER TABLE pending_tool_events DROP CONSTRAINT reject_stage"))
        conn.execute(text("ALTER TABLE learning_events ADD CONSTRAINT reject_publish CHECK (type <> 'tool.finished')"))

    gate = Barrier(2, timeout=5)
    def submit():
        gate.wait()
        response = confirm(app.test_client(), student, action)
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: submit(), range(2))) == [200, 202]
    recovered = client.get(action_url, headers=student).json
    run = recovered["run_id"]
    assert link() == expected | {"run_id": run}
    assert [item["run_id"] for item in client.get("/api/runs", headers=student).json["items"]] == [run]
    with app.extensions["engine"].begin() as conn:
        pending, = conn.scalars(text("SELECT payload FROM pending_tool_events")).all()
        assert pending["run_id"] == run and pending["status"] == "succeeded"
        assert not {"receipt", "confirmation", "params", "input_file_id"} & pending.keys()
        assert conn.scalar(text("SELECT count(*) FROM learning_events")) == 0
        conn.execute(text("ALTER TABLE learning_events DROP CONSTRAINT reject_publish"))
    assert client.get(action_url, headers=student).json == recovered
    assert confirm(client, student, action).status_code == 200
    with app.extensions["engine"].connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM pending_tool_events")) == 0
        assert conn.execute(text("SELECT event_id,run_id,status FROM learning_events WHERE type='tool.finished'")).all() == [
            (pending["event_id"], run, "succeeded"),
        ]


def test_real_worker_and_a3_recover_both_images_under_current_permissions(course_chat, app):
    client, student, _, model = course_chat
    admin = login(client, "a01")
    other = login(client, "s02")
    grant(client, admin, "case.read", "run.create")
    assert run_forever(once=True) == 0
    first = choose(client, student, sample=True)
    conversation = first["conversation_id"]
    action1 = prepare(client, student, first)
    action2 = prepare(client, student, choose(client, student, conversation=conversation))
    action3 = prepare(client, student, choose(client, student, conversation=conversation))
    queued = [confirm(client, student, action) for action in (action1, action2, action3)]
    assert [r.status_code for r in queued] == [202, 202, 202]
    runs = [item.json["run_id"] for item in queued]
    assert len(set(runs)) == 3
    model.pause = True
    turn = uuid4().hex
    answering = client.post(CHAT, headers=student, json={"turn_id": turn, "conversation_id": conversation,
                                                        "message": "强边是什么？"}, buffered=False)
    assert answering.status_code == 200
    assert app.test_client().post(f"/api/assistant/turns/{turn}/stop", headers=student).json["status"] == "stopped"
    answering.close()
    for run in runs:
        assert client.get(f"/api/runs/{run}", headers=student).json["status"] == "queued"
    assert run_forever(once=True) == run_forever(once=True) == 1
    outputs = []
    for run in runs[:2]:
        done = client.get(f"/api/runs/{run}", headers=student).json
        assert done["status"] == "succeeded" and len(done["outputs"]) == 1
        path = f'/api/runs/{run}/outputs/{done["outputs"][0]["file_id"]}'
        output = client.get(path, headers=student)
        assert output.data.startswith(b"\x89PNG") and output.mimetype == "image/png"
        assert client.get(path, headers=other).status_code == 404
        outputs.append(path)
    crash = subprocess.run([sys.executable, "-c", "import os; from mvstudy.domains.experiments import worker; "
                            "worker.compute = lambda *_: os._exit(73); worker.run_forever(once=True)"], timeout=15)
    assert crash.returncode == 73
    last = f"/api/runs/{runs[-1]}"
    assert client.get(last, headers=student).json["status"] == "running"
    assert run_forever(once=True) == 0
    failed = client.get(last, headers=student).json
    assert failed["status"] == "failed" and failed["outputs"] == []
    assert failed["error"] == {"code": "worker_lost", "message": "运行进程中断，请重新提交。"}

    history_url = f"{HISTORY}/{conversation}"
    action_url = f'{ACTIONS}/{action1["action_id"]}'
    assert client.get(history_url, headers=other).status_code == 404
    assert client.get(action_url, headers=other).status_code == 404
    assert confirm(client, other, action1).status_code == 404
    pending = choose(client, student, conversation=conversation)
    pending_action = prepare(client, student, pending)
    grant(client, admin, "case.read")
    assert confirm(client, student, pending_action).status_code == 403
    assert client.get(action_url, headers=student).json["run_id"] == runs[0]
    assert client.get(outputs[0], headers=student).status_code == 200
    grant(client, admin, "run.create")
    assert all("run_id" not in item for item in client.get(history_url, headers=student).json["messages"])
    assert client.get(action_url, headers=student).status_code == 403
    assert client.get(outputs[0], headers=student).status_code == 403
    grant(client, admin, "case.read", "run.create")
    assert client.delete(history_url, headers=student).status_code == 204
    assert confirm(client, student, pending_action).status_code == 404
    assert client.get(action_url, headers=student).status_code == 404
    assert {item["run_id"] for item in client.get("/api/runs", headers=student).json["items"]} == set(runs)
    assert client.get(outputs[1], headers=student).status_code == 200


def test_expired_wrong_owner_or_unavailable_a2_cannot_enqueue(course_chat, app, monkeypatch):
    client, student, teacher, _ = course_chat
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    choice = choose(client, student)
    for change, code in [({"version": 2}, 404), ({"case_id": "bad\ud800"}, 400), ({"params": {"low": 90, "high": 80}}, 400),
                         ({"input_file_id": upload(client, teacher, png())}, 404),
                         ({"input_file_id": upload(client, student, png(4097))}, 413)]:
        assert client.post(ACTIONS, headers=student, json=choice | change).status_code == code
    action = prepare(client, student, choice)
    then = int(datetime.now(timezone.utc).timestamp())
    with monkeypatch.context() as time:
        time.setattr(TimestampSigner, "get_timestamp", lambda _: then + 301)
        expired = confirm(client, student, action)
    assert (expired.status_code, expired.json["error"]["code"]) == (409, "confirmation_expired")
    with app.extensions["engine"].begin() as conn:
        conn.execute(text("UPDATE algorithms SET deployed=false WHERE algorithm_id='canny'"))
    denied = confirm(client, student, action)
    assert (denied.status_code, denied.json["error"]["code"]) == (503, "service_unavailable")
    assert client.get("/api/runs", headers=student).json["items"] == []
    assert client.get(f'{ACTIONS}/{action["action_id"]}', headers=student).json["run_id"] is None


@pytest.mark.parametrize("baseline", ["0014_assistant_chat", "0015_assistant_run_links"])
def test_upgrade_keeps_earlier_chat_and_a2_run(tmp_path_factory, baseline):
    with private_database(tmp_path_factory) as config:
        command.upgrade(config, baseline)
        app = create_app({"TESTING": True, "ASSISTANT_CHAT_ENABLED": False})
        try:
            with app.extensions["session_factory"]() as session:
                seed(session)
            from test_course_pack import install
            installed = install()
            assert installed.returncode == 0, installed.stderr
            client = app.test_client()
            student = login(client, "s01")
            grant(client, login(client, "a01"), "case.read", "run.create")
            assert run_forever(once=True) == 0
            source_case = client.get(f'/api/cases/{CANNY["case_id"]}/versions/1', headers=student).json
            sample = next(item for item in source_case["materials"] if item["kind"] == "dataset")
            uploaded = client.post(INPUTS, headers=student, json={**CANNY, "material_id": sample["material_id"]})
            assert uploaded.status_code == 201
            choice = {**CANNY, "algorithm_id": "canny", "algorithm_version": "1",
                      "input_file_id": uploaded.json["file_id"], "params": {"low": 50, "high": 150}}
            original = client.post("/api/runs", headers=student,
                                   json=choice)
            assert original.status_code == 202, original.json
            assert run_forever(once=True) == 1
            run = original.json["run_id"]
            before = client.get(f"/api/runs/{run}", headers=student).json
            source_unknown = "旧讲义来源无法核实"
            with app.extensions["engine"].begin() as conn:
                conn.execute(text("""
                    INSERT INTO assistant_conversations (conversation_id, owner_id, title, summary, summary_through)
                    VALUES ('old-chat', 'u-s01', '旧会话', CAST(:summary AS jsonb), 2)
                """), {"summary": json.dumps({
                    "topics": [source_unknown], "assistant_explained": [], "student_expressed": [],
                    "unverified_misconceptions": [], "corrected_misconceptions": [], "open_goals": [],
                })})
                conn.execute(text("""
                    INSERT INTO assistant_messages (message_id, conversation_id, turn_id, seq, role, content, status)
                    VALUES ('old-question', 'old-chat', 'old-turn', 1, 'user', '准备实验', 'completed'),
                           ('old-answer', 'old-chat', 'old-turn', 2, 'assistant', :answer, 'completed')
                """), {"answer": source_unknown})
                if baseline == "0015_assistant_run_links":
                    conn.execute(text("""
                        INSERT INTO assistant_run_links (action_id, message_id, revision, run_id)
                        VALUES ('old-action', 'old-answer', 1, :run)
                    """), {"run": run})
            command.upgrade(config, "head")
            assert ScriptDirectory.from_config(config).get_heads() == ["0016_assistant_sources"]
            command.check(config)
            assert client.get(f"/api/runs/{run}", headers=student).json == before
            old_chat = client.get(f"{HISTORY}/old-chat", headers=student).json
            assert old_chat["messages"][0]["content"] == "准备实验"
            assert old_chat["messages"][1]["content"] == source_unknown
            if baseline == "0015_assistant_run_links":
                assert old_chat["messages"][1]["run_id"] == run
                assert client.get(f"{ACTIONS}/old-action", headers=student).json["run_id"] == run
            else:
                assert all("action_id" not in item for item in old_chat["messages"])
            model = FixedModel()
            app.config.update(ASSISTANT_CHAT_TEST_MODEL=model, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
            send(client, student, [], "解释强边。", conversation_id="old-chat")
            assert model.inputs == [[{"role": "user", "content": "解释强边。"}]]
        finally:
            app.extensions["engine"].dispose()
