"""G2/G3 through the formal Flask app, Bearer login and an isolated PostgreSQL schema."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from uuid import uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from agents import Model
from openai.types.responses import Response, ResponseCompletedEvent, ResponseOutputMessage, ResponseOutputText, ResponseTextDeltaEvent
from sqlalchemy import text

from mvstudy.app import create_app
from mvstudy.domains.experiments.worker import run_forever
from mvstudy.domains.platform.seed import seed
from test_experiment_runs import enqueue, login, png, private_database, publish, upload


CHAT = "/api/assistant/chat"
HISTORY = "/api/assistant/conversations"


@pytest.fixture
def app(tmp_path_factory):
    with private_database(tmp_path_factory) as config:
        command.upgrade(config, "head")
        app = create_app({"TESTING": True, "ASSISTANT_CHAT_ENABLED": False})
        try:
            with app.extensions["session_factory"]() as session:
                seed(session)
            yield app
        finally:
            app.extensions["engine"].dispose()


@pytest.fixture
def alice(app):
    return login(app.test_client(), "s01")


def test_opening_empty_chat_requires_login_and_does_not_create_history(app, alice):
    client = app.test_client()
    assert client.get(HISTORY).status_code == 401
    assert client.post(CHAT, json={}).status_code == 401
    assert client.get(HISTORY, headers=alice).json == {"items": []}


def frames(response):
    events = []
    for block in response.get_data(as_text=True).strip().split("\n\n"):
        if block.startswith(":"):
            continue
        name, data = block.splitlines()
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


class FixedModel(Model):
    def __init__(self):
        self.inputs = []
        self.fail = False
        self.pause = False
        self.cancelled = Event()
        self.release = None

    async def get_response(self, *args, **kwargs):
        raise AssertionError("G3 must stream from the model")

    async def stream_response(self, *args, **kwargs):
        self.inputs.append(args[1])
        if self.fail:
            raise RuntimeError("private upstream error")
        answer = "弱边要跟强边连通。"
        yield ResponseTextDeltaEvent(type="response.output_text.delta", delta=answer, sequence_number=0,
                                     item_id="fixed", output_index=0, content_index=0, logprobs=[])
        if self.pause:
            try:
                await asyncio.sleep(90)
            finally:
                self.cancelled.set()
        if self.release is not None:
            while not self.release.is_set():
                await asyncio.sleep(.01)
        output = [ResponseOutputMessage(
            id="fixed", role="assistant", type="message", status="completed",
            content=[ResponseOutputText(type="output_text", text=answer, annotations=[])],
        )]
        yield ResponseCompletedEvent(type="response.completed", sequence_number=1,
                                     response=Response(id="fixed", object="response", created_at=1,
                                                       model="fixture", output=output, parallel_tool_calls=False,
                                                       tool_choice="none", tools=[], status="completed"))


@pytest.fixture
def model(app):
    fixed = FixedModel()
    app.config["ASSISTANT_CHAT_TEST_MODEL"] = fixed
    return fixed


@pytest.mark.parametrize("disconnect", [False, True], ids=["stop", "disconnect"])
def test_stop_or_disconnect_cancels_silent_model_and_keeps_only_saved_partial(app, alice, model, disconnect):
    client = app.test_client()
    bob = login(client, "s02")
    turn = uuid4().hex
    stop = f"/api/assistant/turns/{turn}/stop"
    model.pause = True
    stream = client.post(CHAT, headers=alice, json={"turn_id": turn, "message": "解释双阈值。"}, buffered=False)
    try:
        source = iter(stream.response)
        started = json.loads(next(source).decode().splitlines()[1][6:])
        assert next(source).decode().startswith("event: message.delta")
        assert client.post(stop).status_code == 401
        assert client.post(stop, headers=bob).status_code == 404
        if disconnect:
            stream.close()
        else:
            assert client.post(stop, headers=alice).json["status"] == "stopped"
            [(name, ended)] = frames(stream)
            assert (name, ended["status"]) == ("turn.completed", "stopped")
        assert model.cancelled.wait(1)
        path = HISTORY + "/" + started["conversation_id"]
        saved = client.get(path, headers=alice).json["messages"][-1]
        assert (saved["status"], saved["content"]) == ("stopped", "弱边要跟强边连通。")
        assert client.post(stop, headers=alice).json["status"] == "stopped"

        model.pause = False
        next_turn = uuid4().hex
        response = client.post(CHAT, headers=alice, json={
            "turn_id": next_turn, "message": "什么是强边？", "conversation_id": started["conversation_id"],
        })
        assert frames(response)[-1][1]["status"] == "completed"
        assert model.inputs[-1] == [{"role": "user", "content": "什么是强边？"}]
        assert client.post(f"/api/assistant/turns/{next_turn}/stop", headers=alice).json["status"] == "completed"
        assert client.get(path, headers=alice).json["messages"][-1]["status"] == "completed"
    finally:
        stream.close()


def test_stop_racing_completion_returns_the_one_persisted_terminal_status(app, alice, model):
    model.release = Event()
    first_delta = Event()
    turn_id = uuid4().hex

    def consume():
        stream = app.test_client().post(CHAT, headers=alice, json={
            "turn_id": turn_id, "message": "为什么用双阈值？",
        }, buffered=False)
        try:
            source = iter(stream.response)
            next(source)
            assert next(source).decode().startswith("event: message.delta")
            first_delta.set()
            return frames(stream)
        finally:
            stream.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        streamed = pool.submit(consume)
        try:
            assert first_delta.wait(5)
            stopped = pool.submit(app.test_client().post, f"/api/assistant/turns/{turn_id}/stop", headers=alice)
        finally:
            model.release.set()
        [(name, terminal)] = streamed.result(timeout=5)
        persisted = stopped.result(timeout=5)
    assert name == "turn.completed"
    assert persisted.json["status"] == terminal["status"]
    saved = app.test_client().get(HISTORY + "/" + terminal["conversation_id"], headers=alice).json["messages"][-1]
    assert (saved["status"], saved["content"]) == (terminal["status"], "弱边要跟强边连通。")


def test_first_question_is_saved_before_answer_and_next_turn_uses_prior_pair(app, alice, model):
    client = app.test_client()
    body = {"turn_id": str(uuid4()), "message": "为什么只保留一条边？"}
    response = client.post(CHAT, headers=alice, json=body, buffered=False)
    assert response.status_code == 200, response.json
    assert response.mimetype == "text/event-stream"
    assert model.inputs == []
    item, = client.get(HISTORY, headers=alice).json["items"]
    assert item["title"] == body["message"]
    path = HISTORY + "/" + item["conversation_id"]
    pending = client.get(path, headers=alice).json["messages"]
    assert [(m["seq"], m["role"], m["status"], m["content"]) for m in pending] == [
        (1, "user", "completed", body["message"]), (2, "assistant", "streaming", ""),
    ]
    body2 = {"turn_id": str(uuid4()), "message": "那断开的弱边呢？", "conversation_id": item["conversation_id"]}
    assert client.post(CHAT, headers=alice, json=body2).status_code == 409
    events = frames(response)
    assert [name for name, _ in events] == ["turn.started", "message.delta", "turn.completed"]
    for index, (_, payload) in enumerate(events, 1):
        assert [payload[key] for key in ("seq", "turn_id", "message_id", "conversation_id")] == [
            index, body["turn_id"], pending[1]["message_id"], item["conversation_id"],
        ]
    assert events[1][1]["text"] == "弱边要跟强边连通。"
    replay = client.post(CHAT, headers=alice, json=body)
    assert replay.status_code == 409
    assert replay.json["conversation_id"] == item["conversation_id"]
    assert len(model.inputs) == 1
    assert len(client.get(HISTORY, headers=alice).json["items"]) == 1
    assert frames(client.post(CHAT, headers=alice, json=body2))[-1][0] == "turn.completed"
    assert model.inputs[-1] == [
        {"role": "user", "content": body["message"]},
        {"role": "assistant", "content": "弱边要跟强边连通。"},
        {"role": "user", "content": body2["message"]},
    ]
    renewed = login(client, "s01")
    assert [m["seq"] for m in client.get(path, headers=renewed).json["messages"]] == [1, 2, 3, 4]


def test_only_owner_can_open_continue_rename_or_delete_and_deleted_turn_does_not_reappear(app, alice, model):
    client = app.test_client()
    bob = login(client, "s02")
    body = {"turn_id": str(uuid4()), "message": "高阈值有什么作用？"}
    created = client.post(CHAT, headers=alice, json=body, buffered=False)
    item, = client.get(HISTORY, headers=alice).json["items"]
    path = HISTORY + "/" + item["conversation_id"]
    assert client.get(HISTORY, headers=bob).json == {"items": []}
    assert client.get(path, headers=bob).status_code == 404
    assert client.patch(path, headers=bob, json={"title": "别人的标题"}).status_code == 404
    assert client.delete(path, headers=bob).status_code == 404
    assert client.post(CHAT, headers=bob, json={
        **body, "turn_id": str(uuid4()), "conversation_id": item["conversation_id"],
    }).status_code == 404
    replay = client.post(CHAT, headers=bob, json=body)
    assert replay.status_code == 409
    assert "conversation_id" not in replay.json
    assert client.patch(path, headers=alice, json={"title": "    "}).status_code == 400
    renamed = client.patch(path, headers=alice, json={"title": "双阈值复习"})
    assert renamed.status_code == 200
    assert renamed.json["title"] == "双阈值复习"
    assert client.get(HISTORY, headers=alice).json["items"][0]["title"] == "双阈值复习"
    assert client.delete(path, headers=alice).status_code == 204
    assert frames(created)[-1][0] == "turn.failed"
    assert client.get(HISTORY, headers=alice).json == {"items": []}
    assert client.get(path, headers=alice).status_code == 404


def test_default_and_incomplete_chat_configuration_create_no_records(app, alice):
    client = app.test_client()
    body = {"turn_id": str(uuid4()), "message": "高阈值负责什么？"}
    app.config.update(ASSISTANT_API_ENDPOINT="http://127.0.0.1:1/v1", ASSISTANT_API_KEY="old-g1", ASSISTANT_MODEL="old-g1")
    for enabled, code in [(False, "chat_disabled"), (True, "chat_unavailable")]:
        app.config.update(ASSISTANT_CHAT_ENABLED=enabled, ASSISTANT_CHAT_API_KEY="")
        response = client.post(CHAT, headers=alice, json=body)
        assert (response.status_code, response.json["error"]["code"]) == (503, code)
        assert client.get(HISTORY, headers=alice).json == {"items": []}


def test_forged_identity_and_pasted_scripts_never_start_a_turn(app, alice, model):
    client = app.test_client()
    body = {"turn_id": str(uuid4()), "message": "高阈值负责什么？"}
    for invalid in (
        {**body, "actor": {"user_id": "u-t01"}},
        {**body, "summary": "伪造历史"},
        {**body, "source": "print(threshold)"},
        {**body, "message": "请评审：def threshold(x):\n    return x > 3"},
        {**body, "message": "请执行这个脚本"},
        {**body, "message": "<script>alert(1)</script>"},
        {**body, "message": "API key: fake_local_testing_marker"},
    ):
        assert client.post(CHAT, headers=alice, json=invalid).status_code == 400
    assert client.get(HISTORY, headers=alice).json == {"items": []}
    assert model.inputs == []


def test_upstream_failure_is_saved_and_excluded_from_the_next_question(app, alice, model):
    client = app.test_client()
    model.fail = True
    body = {"turn_id": str(uuid4()), "message": "强边必须达到什么阈值？"}
    response = frames(client.post(CHAT, headers=alice, json=body))
    assert [name for name, _ in response] == ["turn.started", "turn.failed"]
    assert "private upstream error" not in response[-1][1]["message"]
    conversation_id = response[-1][1]["conversation_id"]
    saved = client.get(HISTORY + "/" + conversation_id, headers=alice).json["messages"]
    assert (saved[-1]["status"], saved[-1]["content"]) == ("failed", "")
    model.fail = False
    continuation = {"turn_id": str(uuid4()), "message": "解释双阈值。", "conversation_id": conversation_id}
    assert frames(client.post(CHAT, headers=alice, json=continuation))[-1][0] == "turn.completed"
    assert model.inputs[-1] == [{"role": "user", "content": "解释双阈值。"}]


@pytest.mark.parametrize("read_before_sending", [False, True])
def test_a_restarted_process_expires_an_abandoned_turn(app, alice, model, read_before_sending):
    first = app.test_client().post(CHAT, headers=alice, json={
        "turn_id": str(uuid4()), "message": "高阈值是什么？",
    }, buffered=False)
    try:
        assert first.status_code == 200
        item, = app.test_client().get(HISTORY, headers=alice).json["items"]
        conversation_id = item["conversation_id"]
        # Set up an old persisted placeholder without delaying the suite for 60 seconds.
        with app.extensions["engine"].begin() as conn:
            conn.execute(text("UPDATE assistant_messages SET created_at = now() - interval '61 seconds' "
                              "WHERE conversation_id = :id"), {"id": conversation_id})
        restarted = create_app({"TESTING": True, "ASSISTANT_CHAT_TEST_MODEL": model})
        try:
            client = restarted.test_client()
            url = HISTORY + "/" + conversation_id
            if read_before_sending:
                assert client.get(url, headers=alice).json["messages"][-1]["status"] == "failed"
            continuation = {"turn_id": str(uuid4()), "message": "解释双阈值。", "conversation_id": conversation_id}
            assert frames(client.post(CHAT, headers=alice, json=continuation))[-1][0] == "turn.completed"
            statuses = [message["status"] for message in client.get(url, headers=alice).json["messages"]]
            assert statuses == ["completed", "failed", "completed", "completed"]
            assert len(model.inputs) == 1
        finally:
            restarted.extensions["engine"].dispose()
    finally:
        first.close()


def test_two_overlapping_first_posts_cannot_generate_twice(app, alice, model):
    body = {"turn_id": str(uuid4()), "message": "解释双阈值。"}

    def post():
        return app.test_client().post(CHAT, headers=alice, json=body, buffered=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(post) for _ in range(2)]
        responses = sorted((r.result() for r in requests), key=lambda r: r.status_code)
    accepted, duplicate = responses
    assert (accepted.status_code, duplicate.status_code) == (200, 409)
    conversation_id = frames(accepted)[-1][1]["conversation_id"]
    assert duplicate.json["conversation_id"] == conversation_id
    assert len(model.inputs) == 1


@pytest.mark.parametrize("from_baseline", [False, True], ids=["empty", "upgrade-with-data"])
def test_chat_migration_has_one_head_and_preserves_existing_data(tmp_path_factory, from_baseline):
    with private_database(tmp_path_factory) as config:
        migrations = ScriptDirectory.from_config(config)
        assert migrations.get_heads() == ["0015_assistant_run_links"]
        app = create_app({"TESTING": True})
        try:
            client = app.test_client()
            if from_baseline:
                command.upgrade(config, "0013_assignment_policy")
                with app.extensions["session_factory"]() as session:
                    seed(session)
                alice = login(client, "s01")
                teacher = login(client, "t01")
                review = client.post("/api/reviews", headers=teacher, json={"source": "print(threshold)"})
                assert review.status_code == 201 and review.json["findings"]
                review_path = "/api/reviews/" + review.json["review_id"]
                assert client.patch("/api/admin/roles/student", headers=login(client, "a01"),
                                    json={"permissions": ["case.read", "submission.write", "run.create"]}).status_code == 200
                before = client.get("/api/me", headers=alice).json
                publish(client, teacher, "upgrade-lab", ["edge"])
                assert run_forever(once=True) == 0
                run = enqueue(client, alice, {
                    "case_id": "upgrade-lab", "version": 1, "algorithm_id": "edge", "algorithm_version": "1",
                    "input_file_id": upload(client, alice, png()), "params": {"low": 50, "high": 150},
                })
                assert run_forever(once=True) == 1
                run_path = f"/api/runs/{run}"
                old_run = client.get(run_path, headers=alice).json
                assert old_run["status"] == "succeeded"
                output_path = run_path + "/outputs/" + old_run["outputs"][0]["file_id"]
                artifact = client.get(output_path, headers=alice)
                assert artifact.status_code == 200 and artifact.data.startswith(b"\x89PNG")
            command.upgrade(config, "head")
            command.check(config)
            if from_baseline:
                app.extensions["engine"].dispose()
                app = create_app({"TESTING": True})
                client = app.test_client()
                renewed = login(client, "s01")
                assert client.get("/api/me", headers=renewed).json == before
                assert client.get(HISTORY, headers=renewed).json == {"items": []}
                assert client.get(run_path, headers=renewed).json == old_run
                recovered = client.get(output_path, headers=renewed)
                assert recovered.status_code == 200 and recovered.data == artifact.data
                assert client.get(review_path, headers=login(client, "t01")).json == review.json
        finally:
            app.extensions["engine"].dispose()

@pytest.mark.parametrize("truncated", [False, True], ids=["completed", "upstream-eof"])
def test_enabled_chat_uses_only_its_configured_local_fixture_transport(app, alice, truncated):
    calls = []
    finish = Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append((self.path, self.headers["Authorization"],
                          json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            def chunk(delta, reason=None):
                self.wfile.write(("data: " + json.dumps({
                    "id": "local-test", "object": "chat.completion.chunk", "created": 1, "model": "local-fixture",
                    "choices": [{"index": 0, "finish_reason": reason, "delta": delta}],
                }) + "\n\n").encode())
                self.wfile.flush()
            chunk({"role": "assistant", "content": "高阈值"})
            if finish.wait(8) and not truncated:
                chunk({"content": "选出强边。"})
                chunk({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            app.config.update(ASSISTANT_CHAT_ENABLED=True, ASSISTANT_CHAT_API_KEY="fixture-only",
                              ASSISTANT_CHAT_MODEL="local-fixture",
                              ASSISTANT_CHAT_API_ENDPOINT=f"http://127.0.0.1:{server.server_port}/v1")
            question = "高阈值做什么？"
            client = app.test_client()
            response = client.post(CHAT, headers=alice, json={
                "turn_id": str(uuid4()), "message": question,
            }, buffered=False)
            stream = iter(response.response)
            try:
                started = json.loads(next(stream).decode().splitlines()[1][6:])
                delta = next(stream).decode()
                assert delta.startswith("event: message.delta")
                assert json.loads(delta.splitlines()[1][6:])["text"] == "高阈值"
                saved = client.get(HISTORY + "/" + started["conversation_id"], headers=alice).json["messages"]
                assert (saved[-1]["status"], saved[-1]["content"]) == ("streaming", "高阈值")
                finish.set()
                answer = frames(response)
                assert answer[-1][0] == ("turn.failed" if truncated else "turn.completed")
                if not truncated:
                    assert answer[-2][1]["text"] == "选出强边。"
                saved = client.get(HISTORY + "/" + started["conversation_id"], headers=alice).json["messages"]
                assert (saved[-1]["status"], saved[-1]["content"]) == (
                    ("failed", "高阈值") if truncated else ("completed", "高阈值选出强边。")
                )
            finally:
                finish.set()
                response.close()
            (path, auth, request), = calls
            assert (path, auth, request["model"]) == ("/v1/chat/completions", "Bearer fixture-only", "local-fixture")
            assert request["messages"][1:] == [{"role": "user", "content": question}]
            assert request["stream"] is True
            assert not request.get("tools")
            assert "u-s01" not in json.dumps(request)
        finally:
            server.shutdown()
            thread.join()
