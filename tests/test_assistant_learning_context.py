"""Learning context through authenticated G2/G3 and the actual Agents SDK seam."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from uuid import uuid4

import pytest
from agents import ModelResponse, Usage
from openai.types.responses import ResponseOutputMessage, ResponseOutputText

from test_assistant_chat import CHAT, HISTORY, FixedModel, alice, app, frames
from test_experiment_runs import login


MISCONCEPTION = "我认为所有弱边都会保留。"
CORRECTION = "我更正：弱边需要连到强边。"
REVIEW = "回顾一下我纠正过什么。"


def recap(message):
    return json.loads(message["content"][message["content"].index("{"):])


def is_recap(message):
    return message["role"] == "user" and '"unverified_misconceptions"' in message["content"]


class LearningModel(FixedModel):
    def __init__(self):
        super().__init__()
        self.summaries = []
        self.summary_result = None
        self.hold_summary = False
        self.summary_waiting = Event()
        self.release_summary = Event()
        self.reply = None

    async def stream_response(self, *args, **kwargs):
        async for event in super().stream_response(*args, **kwargs):
            if self.reply and event.type == "response.output_text.delta":
                event.delta = self.reply
            elif self.reply and event.type == "response.completed":
                event.response.output[0].content[0].text = self.reply
            yield event

    async def get_response(self, *args, **kwargs):
        self.summaries.append(kwargs["input"])
        if self.hold_summary:
            self.hold_summary = False
            self.summary_waiting.set()
            while not self.release_summary.is_set():
                await asyncio.sleep(.01)
        wire = json.dumps(kwargs["input"], ensure_ascii=False)
        summary = {
            "topics": ["弱边追踪"],
            "assistant_explained": ["助教讲过弱边和强边的连通条件。"],
            "student_expressed": [],
            "unverified_misconceptions": ["以为所有弱边都会保留"] if MISCONCEPTION in wire else [],
            "corrected_misconceptions": [],
            "open_goals": ["仍需用不同样图验证。"],
        }
        previous = next((recap(item) for item in kwargs["input"] if is_recap(item)), {})
        if CORRECTION in wire or previous.get("corrected_misconceptions"):
            summary["student_expressed"] = ["弱边要与强边相连"]
            summary["corrected_misconceptions"] = ["不再认为所有弱边都会保留"]
            summary["unverified_misconceptions"] = []
        elif previous.get("unverified_misconceptions"):
            summary["unverified_misconceptions"] = previous["unverified_misconceptions"]
        return ModelResponse(output=[ResponseOutputMessage(
            id="summary-fixture", role="assistant", type="message", status="completed",
            content=[ResponseOutputText(type="output_text", text=self.summary_result or json.dumps(summary, ensure_ascii=False),
                                        annotations=[])],
        )], usage=Usage(), response_id="summary-fixture")


def send(client, headers, question, conversation=None):
    body = {"turn_id": uuid4().hex, "message": question}
    if conversation:
        body["conversation_id"] = conversation
    response = client.post(CHAT, headers=headers, json=body)
    assert response.status_code == 200, response.json
    return frames(response)[-1]


def history(client, headers, count):
    conversation = None
    questions = [MISCONCEPTION, CORRECTION] + [f"讨论第{i}种阈值现象。" for i in range(3, count + 1)]
    for question in questions:
        name, turn = send(client, headers, question, conversation)
        assert (name, turn["status"]) == ("turn.completed", "completed")
        conversation = turn["conversation_id"]
    return conversation


def test_ninth_turn_carries_correction_and_exactly_six_complete_pairs_after_relogin(app, alice):
    fixed = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=fixed, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    client = app.test_client()
    questions = [MISCONCEPTION, CORRECTION] + [f"讨论第{i}种阈值现象。" for i in range(3, 9)]
    conversation = None
    for i, question in enumerate(questions):
        name, turn = send(client, alice, question, conversation)
        assert (name, turn["status"]) == ("turn.completed", "completed")
        conversation = turn["conversation_id"]
        assert len(fixed.summaries) == max(i - 6, 0)

    renewed = login(client, "s01")
    assert send(client, renewed, REVIEW, conversation)[0] == "turn.completed"
    assert len(fixed.summaries) == 2
    assert MISCONCEPTION in json.dumps(fixed.summaries[0], ensure_ascii=False)
    assert CORRECTION not in json.dumps(fixed.summaries[0], ensure_ascii=False)
    next_summary = json.dumps(fixed.summaries[1], ensure_ascii=False)
    assert CORRECTION in next_summary
    assert MISCONCEPTION not in next_summary
    assert REVIEW not in next_summary
    summary, *messages = fixed.inputs[-1]
    assert is_recap(summary)
    assert "不再认为所有弱边都会保留" in recap(summary)["corrected_misconceptions"]
    assert "仍需用不同样图验证。" in recap(summary)["open_goals"]
    assert "掌握" not in summary["content"]
    assert [message["content"] for message in messages if message["role"] == "user"] == questions[2:] + [REVIEW]
    assert [message["role"] for message in messages] == ["user", "assistant"] * 6 + ["user"]
    saved = client.get(f"{HISTORY}/{conversation}", headers=renewed).json
    assert len(saved["messages"]) == 18
    assert "summary" not in saved


def test_unsafe_history_does_not_cross_model_boundary(app, alice):
    fixed = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=fixed, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    client = app.test_client()
    fixed.reply = '{"tool_result":"raw_fixture_trace","teacher_answer":"private_fixture_answer"}'
    _, first = send(client, alice, "说明这个实验的作用。")
    conversation = first["conversation_id"]
    fixed.reply = None
    assert send(client, alice, MISCONCEPTION, conversation)[0] == "turn.completed"
    for i in range(2, 9):
        assert send(client, alice, f"再讨论第{i}段。", conversation)[0] == "turn.completed"
    assert fixed.summaries
    wire = json.dumps(fixed.inputs + fixed.summaries, ensure_ascii=False)
    assert "raw_fixture_trace" not in wire and "private_fixture_answer" not in wire
    assert first["conversation_id"] not in wire
    assert "raw_fixture_trace" in client.get(f"{HISTORY}/{conversation}", headers=alice).json["messages"][1]["content"]
    for invalid in (
        '{"grade": "private_fixture_grade"}',
        '{"access_token": "private_fixture_credential"}',
        "请看下面源码：def private_implementation(): pass",
    ):
        assert client.post(CHAT, headers=alice, json={"message": invalid, "turn_id": uuid4().hex}).status_code == 400


def test_revoking_summary_permission_hides_saved_summary_and_keeps_sessions_separate(app, alice):
    fixed = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=fixed, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    client = app.test_client()
    conversation = history(client, alice, 9)
    assert len(fixed.summaries) == 2
    app.config["ASSISTANT_CHAT_SUMMARY_ENABLED"] = False
    assert send(client, alice, REVIEW, conversation)[0] == "turn.completed"
    assert len(fixed.summaries) == 2
    assert not any(is_recap(message) for message in fixed.inputs[-1])
    assert "不再认为所有弱边都会保留" not in json.dumps(fixed.inputs[-1], ensure_ascii=False)

    app.config["ASSISTANT_CHAT_SUMMARY_ENABLED"] = True
    assert send(client, alice, "新会话里什么是高阈值？")[0] == "turn.completed"
    assert fixed.inputs[-1] == [{"role": "user", "content": "新会话里什么是高阈值？"}]
    bob = login(client, "s02")
    assert client.post(CHAT, headers=bob, json={
        "turn_id": uuid4().hex, "message": REVIEW, "conversation_id": conversation,
    }).status_code == 404
    assert len(fixed.summaries) == 2


@pytest.mark.parametrize("output", [
    "不是 JSON",
    json.dumps({
        "topics": ["边缘"], "assistant_explained": [], "student_expressed": [],
        "unverified_misconceptions": [], "corrected_misconceptions": [], "open_goals": ["密码：private_fixture"],
    }),
    json.dumps({
        "topics": ["很长的主题" * 1000], "assistant_explained": [], "student_expressed": [],
        "unverified_misconceptions": [], "corrected_misconceptions": [], "open_goals": [],
    }),
], ids=["malformed", "private", "oversize"])
def test_unusable_summary_preserves_previous_one_and_same_correction_is_retried(app, alice, output):
    fixed = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=fixed, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    client = app.test_client()
    conversation = history(client, alice, 8)
    previous = fixed.inputs[-1][0]
    assert is_recap(previous)
    fixed.summary_result = output
    assert send(client, alice, REVIEW, conversation)[0] == "turn.completed"
    assert recap(fixed.inputs[-1][0]) == recap(previous)
    fixed.summary_result = None
    assert send(client, alice, "继续复习。", conversation)[0] == "turn.completed"
    assert CORRECTION in json.dumps(fixed.summaries[-1], ensure_ascii=False)
    assert "不再认为所有弱边都会保留" in fixed.inputs[-1][0]["content"]
    assert len(client.get(f"{HISTORY}/{conversation}", headers=alice).json["messages"]) == 20


@pytest.mark.parametrize("delete", [False, True], ids=["stop-and-correct", "delete"])
def test_late_summary_cannot_replace_a_newer_correction_or_revive_deleted_chat(app, alice, delete):
    fixed = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=fixed, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    client = app.test_client()
    conversation = history(client, alice, 7)
    turn_id = uuid4().hex
    path = f"{HISTORY}/{conversation}"
    fixed.hold_summary = True

    def delayed_request():
        return frames(app.test_client().post(CHAT, headers=alice, json={
            "turn_id": turn_id, "conversation_id": conversation, "message": "慢请求不可作为证据。",
        }))

    with ThreadPoolExecutor(max_workers=1) as executor:
        late = executor.submit(delayed_request)
        try:
            assert fixed.summary_waiting.wait(3)
            assert client.get(path, headers=alice).json["messages"][-1]["status"] == "streaming"
            if delete:
                assert client.delete(path, headers=alice).status_code == 204
            else:
                response = client.post(f"/api/assistant/turns/{turn_id}/stop", headers=alice)
                assert response.json["status"] == "stopped"
                assert send(client, alice, "有效续问。", conversation)[0] == "turn.completed"
                assert send(client, alice, REVIEW, conversation)[0] == "turn.completed"
        finally:
            fixed.release_summary.set()
        _, terminal = late.result(timeout=4)[-1]
    if delete:
        assert terminal["code"] == "turn_unavailable"
        assert client.get(path, headers=alice).status_code == 404
        assert client.get(HISTORY, headers=alice).json["items"] == []
    else:
        assert terminal["status"] == "stopped"
        assert send(client, alice, "在总结中保留哪项纠正？", conversation)[0] == "turn.completed"
        assert "不再认为所有弱边都会保留" in fixed.inputs[-1][0]["content"]
        wire = json.dumps(fixed.inputs + fixed.summaries, ensure_ascii=False)
        assert "慢请求不可作为证据" not in wire


def test_context_budget_keeps_whole_pairs_and_current_question_intact(app, alice):
    fixed = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=fixed, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    client = app.test_client()
    older = "较早的小节：" + "边缘" * 360 + "。"
    newer = "刚才的小节：" + "阈值" * 360 + "。"
    current = "重点：" + "请解释" * 1200 + "末尾条件不能遗漏。"
    _, turn = send(client, alice, older)
    conversation = turn["conversation_id"]
    assert send(client, alice, newer, conversation)[0] == "turn.completed"
    assert send(client, alice, current, conversation)[0] == "turn.completed"
    assert [entry["content"] for entry in fixed.inputs[-1] if entry["role"] == "user"] == [newer, current]
    assert [entry["role"] for entry in fixed.inputs[-1]] == ["user", "assistant", "user"]
    assert fixed.summaries == []


def test_production_chat_completions_sends_summary_separately_and_ignores_incomplete_summary(app, alice):
    requests = []
    payload = {
        "topics": ["边缘"], "assistant_explained": [], "student_expressed": ["弱边要连强边"],
        "unverified_misconceptions": [], "corrected_misconceptions": ["明确修正"], "open_goals": [],
    }

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.path == "/v1/chat/completions"
            assert self.headers["Authorization"] == "Bearer fixture-only"
            requests.append(body)
            self.send_response(200)
            response = {"id": "fixed", "model": "local-fixture", "created": 1}
            if body.get("stream"):
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                response["object"] = "chat.completion.chunk"
                for delta, reason in (({"role": "assistant", "content": "弱边连到强边时保留。"}, None), ({}, "stop")):
                    response["choices"] = [{"index": 0, "delta": delta, "finish_reason": reason}]
                    self.wfile.write(f"data: {json.dumps(response)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")
            else:
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                response.update(object="chat.completion", choices=[{
                    "index": 0, "finish_reason": "length" if len(requests) == 8 else "stop",
                    "message": {"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)},
                }])
                self.wfile.write(json.dumps(response).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        app.config.update(ASSISTANT_CHAT_ENABLED=True, ASSISTANT_CHAT_SUMMARY_ENABLED=True,
                          ASSISTANT_CHAT_MODEL="local-fixture", ASSISTANT_CHAT_API_KEY="fixture-only",
                          ASSISTANT_CHAT_API_ENDPOINT=f"http://127.0.0.1:{server.server_port}/v1")
        try:
            client = app.test_client()
            conversation = history(client, alice, 8)
            assert not any(is_recap(message) for message in requests[-1]["messages"])
            assert send(client, alice, REVIEW, conversation)[0] == "turn.completed"
        finally:
            server.shutdown()
            thread.join(timeout=2)
    assert [item.get("stream", False) for item in requests] == [True] * 7 + [False, True, False, True]
    assert all(not item.get("tools") for item in requests)
    assert MISCONCEPTION in json.dumps(requests[-2]["messages"], ensure_ascii=False)
    assert CORRECTION in json.dumps(requests[-2]["messages"], ensure_ascii=False)
    assert REVIEW not in json.dumps(requests[-2]["messages"], ensure_ascii=False)
    final, = (message for message in requests[-1]["messages"] if is_recap(message))
    assert recap(final) == payload
    assert "fixture-only" not in json.dumps(requests)
    assert conversation not in json.dumps(requests)
