"""Completed, failed and interrupted G3 turns over the formal streaming API."""

import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from uuid import uuid4

import pytest
from sqlalchemy import text

from mvstudy.app import create_app

from test_assistant_chat import CHAT, HISTORY, alice, app, frames, model


@pytest.mark.parametrize("title_edit", [False, True], ids=["first-question", "rename"])
def test_chat_write_failure_rolls_back_without_logging_bound_text(app, alice, model, caplog, title_edit):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    secret = "不可写入的学生私有正文"
    client = app.test_client()
    original = "原标题应保留。"
    turn_body = {"turn_id": uuid4().hex, "message": original}
    if title_edit:
        opened, *_ = frames(client.post(CHAT, headers=alice, json=turn_body))
        path = f'{HISTORY}/{opened[1]["conversation_id"]}'
        constraint = "ALTER TABLE assistant_conversations ADD CHECK (length(title) <= 10)"
    else:
        constraint = "ALTER TABLE assistant_messages ADD CHECK (char_length(content) <= 10)"
    with app.extensions["engine"].begin() as conn:
        conn.execute(text(constraint))
    if title_edit:
        failed = client.patch(path, headers=alice, json={"title": secret})
        assert client.get(path, headers=alice).json["title"] == original
    else:
        failed = client.post(CHAT, headers=alice, json=turn_body | {"message": secret})
        assert client.get(HISTORY, headers=alice).json["items"] == []
    assert secret not in failed.get_data(as_text=True) + caplog.text
    assert failed.status_code == 503 and failed.json["error"]["code"] == "service_unavailable"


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


def test_default_and_incomplete_chat_configuration_create_no_records(app, alice):
    client = app.test_client()
    body = {"turn_id": str(uuid4()), "message": "高阈值负责什么？"}
    app.config.update(ASSISTANT_API_ENDPOINT="http://127.0.0.1:1/v1", ASSISTANT_API_KEY="old-g1", ASSISTANT_MODEL="old-g1")
    for enabled, code in [(False, "chat_disabled"), (True, "chat_unavailable")]:
        app.config.update(ASSISTANT_CHAT_ENABLED=enabled, ASSISTANT_CHAT_API_KEY="")
        response = client.post(CHAT, headers=alice, json=body)
        assert (response.status_code, response.json["error"]["code"]) == (503, code)
        assert client.get(HISTORY, headers=alice).json == {"items": []}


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
