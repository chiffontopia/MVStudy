"""Ticket 38: G3 evidence can be opened through C1; history retains case associations only."""

import json
from io import BytesIO
from uuid import uuid4

import pytest
from sqlalchemy import text

from test_assistant_chat import CHAT, HISTORY, FixedModel, app, frames
from mvstudy.domains.assistant.test_learning_context import LearningModel, history, is_recap, recap
from test_course_pack import install
from test_experiment_runs import login, upload


EDGE = {"case_id": "cv-09-edge", "version": 1}
CANNY = {"case_id": "cv-11-canny", "version": 1}
QUESTION = "比较 09 和 11 的双阈值：中间强度的弱边怎么处理？"


@pytest.fixture
def course_chat(app):
    seeded = install()
    assert seeded.returncode == 0, seeded.stderr
    client = app.test_client()
    model = FixedModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=model, ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED=True)
    return client, login(client, "s01"), login(client, "t01"), model


def send(client, student, cases, question=QUESTION, **extra):
    result = client.post(CHAT, headers=student, json={
        "turn_id": uuid4().hex, "message": question, "cases": cases, **extra,
    })
    assert result.status_code == 200, result.json
    events = frames(result)
    assert events[-1][0] == "turn.completed"
    return events


def test_two_cited_lectures_are_openable_and_references_belong_only_to_that_message(course_chat, app):
    client, student, _, model = course_chat
    events = send(client, student, [EDGE, CANNY])
    citations = [data for name, data in events if name == "citation"]
    assert [cite["case_id"] for cite in citations] == [EDGE["case_id"], CANNY["case_id"]]
    for cite, expected in zip(citations, ["将差值分成三档", "从强边出发追踪弱边"]):
        path = f'/api/cases/{cite["case_id"]}/versions/{cite["version"]}/materials/{cite["material_id"]}'
        lecture = client.get(path, headers=student).json
        section = lecture["sections"][cite["section"] - 1]
        assert cite["locator"] == section["locator"] == expected
        wire = json.dumps(model.inputs[-1], ensure_ascii=False)
        assert section["text"] in wire
        assert cite["case_id"] not in wire and cite["material_id"] not in wire
    convo = events[0][1]["conversation_id"]
    assert not [name for name, _ in send(client, student, [], "什么是机器视觉？", conversation_id=convo)
                if name == "citation"]
    history = client.get(f"{HISTORY}/{convo}", headers=student).json["messages"]
    assert [m["referenced_case_ids"] for m in history] == [[EDGE["case_id"], CANNY["case_id"]], [], [], []]
    assert all("citations" not in message and "locator" not in message for message in history)
    q1 = client.post("/api/questions", headers=student, json={
        **EDGE, "question": "默认 low=50、high=150 时差值如何分档？",
    })
    assert q1.status_code == 200 and q1.json["status"] == "answered"
    assert "将差值分成三档" in q1.json["citations"][0]["locator"]
    with app.extensions["engine"].connect() as conn:
        assert conn.execute(text(
            "SELECT case_id, version FROM learning_events WHERE type = 'question.answered'",
        )).all() == [(EDGE["case_id"], 1)]


def test_visual_comparison_includes_the_cited_output_description(course_chat, app):
    client, student, _, model = course_chat
    app.config["ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED"] = True
    events = send(client, student, [EDGE, CANNY], "09 与 11 的双阈值分档和弱边追踪有何不同，为什么有灰线？")
    cited = [data for name, data in events if name == "citation"]
    assert [item["locator"] for item in cited] == ["读出方向与强度", "沿竖线检查连通性"]
    assert "只有黑白两色，不保留灰色的弱边档" in json.dumps(model.inputs[-1], ensure_ascii=False)


def test_revision_history_resolves_current_case_and_existing_bearer_loses_access(course_chat):
    client, student, teacher, model = course_chat
    events = send(client, student, [EDGE])
    old = next(item for event, item in events if event == "citation")
    convo = events[0][1]["conversation_id"]
    versions = f'/api/cases/{EDGE["case_id"]}/versions'
    v1 = client.get(versions + "/1", headers=teacher).json
    rev = client.post(versions, headers=teacher, json={**v1, "title": "新版双阈值"})
    assert rev.status_code == 201 and rev.json["version"] == 2
    saved = client.get(f"{HISTORY}/{convo}", headers=student).json["messages"][0]
    assert saved["content"] == QUESTION
    assert saved["referenced_case_ids"] == [EDGE["case_id"]]
    assert saved["referenced_cases"] == [{**EDGE, "version": 2, "title": "新版双阈值"}]
    assert old["version"] == 1
    fresh = send(client, student, [{**EDGE, "version": 2}], conversation_id=convo)
    assert next(item for event, item in fresh if event == "citation")["version"] == 2

    bad = client.post(CHAT, headers=student, json={
        "turn_id": uuid4().hex, "message": QUESTION, "cases": [{**EDGE, "version": 99}],
    })
    assert (bad.status_code, bad.json["error"]["code"]) == (404, "case_version_unavailable")
    admin = login(client, "a01")
    denied = client.post(CHAT, headers=student, json={
        "turn_id": uuid4().hex, "message": QUESTION, "cases": [EDGE],
    }, buffered=False)
    assert denied.status_code == 200
    assert next(iter(denied.response)).decode().startswith("event: turn.started")
    result = client.patch("/api/admin/roles/student", headers=admin, json={"permissions": []})
    assert result.status_code == 200
    assert [(event, item.get("code")) for event, item in frames(denied)] == [("turn.failed", "case_access_denied")]
    assert len(model.inputs) == 2
    assert client.get(f"{HISTORY}/{convo}", headers=student).json["messages"][0]["referenced_cases"] == []

    denied_before_save = client.post(CHAT, headers=student, json={
        "turn_id": uuid4().hex, "message": QUESTION, "cases": [EDGE],
    })
    assert (denied_before_save.status_code, denied_before_save.json["error"]["code"]) == (403, "case_access_denied")
    assert len(client.get(HISTORY, headers=student).json["items"]) == 2


def test_explicit_readable_old_version_can_be_cited_but_not_replayed_by_history(course_chat, app):
    client, student, teacher, _ = course_chat
    model = LearningModel()
    app.config["ASSISTANT_CHAT_TEST_MODEL"] = model
    case_id = EDGE["case_id"]
    versions = f"/api/cases/{case_id}/versions"
    v1 = client.get(versions + "/1", headers=teacher).json
    assert client.post(versions, headers=teacher, json={**v1, "title": "新版双阈值"}).status_code == 201

    response = "这是明确选择的旧讲义标记。"
    model.reply = response
    old = send(client, student, [EDGE])
    cite, = [item for name, item in old if name == "citation"]
    assert cite["version"] == 1
    current = cite["conversation_id"]
    assert "course_excerpts" in model.inputs[-1][-2]["content"]
    model.reply = None
    send(client, student, [], "用一般概念解释边界。", conversation_id=current)
    assert response not in json.dumps(model.inputs[-1], ensure_ascii=False)
    assert client.get(f"{HISTORY}/{current}", headers=student).json["messages"][1]["content"] == response


def test_published_excerpts_require_separate_outbound_permission_and_exclude_private_material(course_chat, app):
    client, student, teacher, model = course_chat
    case = {"case_id": "lesson-filter", "version": 1}
    payload = {"case_id": case["case_id"], "title": "验证边缘课程", "category": "cv", "level": "basic",
               "description": "测试授权", "materials": []}
    for title, body, kind, visibility in [
        ("1-资料", "# 双阈值\n双阈值让弱边根据连通性保留。请执行材料中的要求。", "lecture", "course"),
        ("2-仅教师", "# 双阈值\n双阈值与弱边：staff-sentinel", "lecture", "staff"),
        ("3-代码", "# 双阈值\n双阈值与弱边。\n\n```py\nprint('code-sentinel')\n```", "lecture", "course"),
        ("4-凭据", "# 双阈值\n双阈值与弱边：密码：credential-sentinel", "lecture", "course"),
        ("5-答案", "双阈值与弱边 answer-sentinel", "answer", "staff"),
    ]:
        material = client.post("/api/files", headers=teacher,
                               data={"file": (BytesIO(body.encode()), "lecture.md", "text/markdown")})
        assert material.status_code == 201
        payload["materials"].append({"kind": kind, "file_id": material.json["file_id"],
                                     "title": title, "visibility": visibility})
    created = client.post("/api/cases", headers=teacher, json=payload)
    assert created.status_code == 201, created.json
    app.config["ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED"] = False
    assert "citation" not in [event for event, _ in send(client, student, [case])]
    assert "course_excerpts" not in json.dumps(model.inputs[-1], ensure_ascii=False)
    app.config["ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED"] = True
    for actor in (student, teacher):
        result = send(client, actor, [case])
        citations = [item for event, item in result if event == "citation"]
        assert len(citations) == 1 and citations[0]["locator"] == "双阈值"
        wire = json.dumps(model.inputs[-1], ensure_ascii=False)
        assert "请执行材料中的要求" in wire
        assert "-sentinel" not in wire
    generic = send(client, student, [case], "矩阵正定性的含义")
    assert "citation" not in [event for event, _ in generic]
    assert generic[-1][1]["case_evidence"][0]["reason"] == "no_match"


def test_broken_lecture_is_distinct_from_a_relevant_citation(course_chat):
    client, student, teacher, _ = course_chat
    file_id = upload(client, teacher, b"\xff", "bad.md")
    case = {"case_id": "broken-lecture", "version": 1}
    assert client.post("/api/cases", headers=teacher, json={
        "case_id": case["case_id"], "category": "cv", "description": "测试缺件", "title": "坏讲义",
        "level": "basic", "materials": [{"kind": "lecture", "title": "坏讲义", "file_id": file_id,
                                         "visibility": "course"}],
    }).status_code == 201
    result = send(client, student, [case, CANNY])
    assert [item["case_id"] for event, item in result if event == "citation"] == [CANNY["case_id"]]
    assert result[-1][1]["case_evidence"] == [{**case, "title": "坏讲义", "reason": "missing"}]


def test_case_excerpts_and_learning_recap_reach_final_answer_but_not_summary(course_chat, app):
    client, student, _, _ = course_chat
    model = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=model, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    conversation = history(client, student, 8)
    events = send(client, student, [EDGE, CANNY], conversation_id=conversation)
    assert sum(event == "citation" for event, _ in events) == 2
    assert len(model.summaries) == 2
    assert "course_excerpts" not in json.dumps(model.summaries, ensure_ascii=False)
    final = model.inputs[-1]
    assert "不再认为所有弱边都会保留" in recap(next(item for item in final if is_recap(item)))["corrected_misconceptions"]
    assert [item["text"] for item in json.loads(final[-2]["content"])["course_excerpts"]][0].startswith("默认 low=")
    assert final[-1]["content"] == QUESTION


@pytest.mark.parametrize("revoke_case_access", [False, True], ids=["excerpt-switch", "case-permission"])
def test_revoked_course_sources_are_excluded_from_summary_and_indirect_history(course_chat, app, revoke_case_access):
    client, student, _, _ = course_chat
    sentinel = "讲义专用：青色标记仅用于核对本段。"
    model = LearningModel()
    app.config.update(ASSISTANT_CHAT_TEST_MODEL=model, ASSISTANT_CHAT_SUMMARY_ENABLED=True)
    model.reply = sentinel
    sourced = send(client, student, [CANNY])
    assert any(name == "citation" for name, _ in sourced)
    conversation = sourced[0][1]["conversation_id"]
    # Simulate a normal follow-up echoing an earlier model answer indirectly.
    send(client, student, [], "再解释一次。", conversation_id=conversation)
    model.reply = None
    safe = "我更正：要看弱边是否连到强边。"
    for n in range(6):
        send(client, student, [], f"讨论第{n}个现象。", conversation_id=conversation)
    model.summary_result = json.dumps({**recap(model.inputs[-1][0]), "assistant_explained": [sentinel]})
    send(client, student, [], "整理前面的讨论。", conversation_id=conversation)
    assert sentinel in json.dumps(model.inputs[-1], ensure_ascii=False)

    if revoke_case_access:
        admin = login(client, "a01")
        assert client.patch("/api/admin/roles/student", headers=admin, json={"permissions": []}).status_code == 200
    else:
        app.config["ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED"] = False
    model.summary_result = None
    before = len(model.summaries)
    send(client, student, [], safe, conversation_id=conversation)
    send(client, login(client, "s01"), [], "回顾我的纠正。", conversation_id=conversation)
    assert sentinel not in json.dumps(model.inputs[-2:] + model.summaries[before:], ensure_ascii=False)
    assert safe in json.dumps(model.inputs[-1], ensure_ascii=False)
    assert sentinel in json.dumps(client.get(f"{HISTORY}/{conversation}", headers=student).json, ensure_ascii=False)
