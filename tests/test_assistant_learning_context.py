"""Teaching context across new logins, authorization and independent conversations."""

import json
from uuid import uuid4

from mvstudy.domains.assistant.test_learning_context import (
    CORRECTION, MISCONCEPTION, REVIEW, LearningModel, history, is_recap, recap, send,
)
from test_assistant_chat import CHAT, HISTORY, alice, app
from test_experiment_runs import login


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
