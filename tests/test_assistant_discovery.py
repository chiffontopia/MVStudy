"""Cross-case discovery over G3 and its linked C1 material endpoint."""

import json
from threading import Thread

import pytest

from assistant_discovery_fixture import upstream
from test_assistant_chat import HISTORY, app
from test_assistant_citations import CANNY, EDGE, course_chat, send
from test_experiment_runs import login


@pytest.fixture
def discovery(course_chat, app):
    client, student, teacher, _ = course_chat
    with upstream() as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            app.config.update(
                ASSISTANT_CHAT_TEST_MODEL=None, ASSISTANT_CHAT_ENABLED=True,
                ASSISTANT_CHAT_API_KEY="fixture-only", ASSISTANT_CHAT_MODEL="local-fixture",
                ASSISTANT_CHAT_API_ENDPOINT=f"http://127.0.0.1:{server.server_port}/v1",
                ASSISTANT_CHAT_DISCOVERY_ENABLED=True,
            )
            yield client, student, teacher, server
        finally:
            server.shutdown()
            thread.join()


def test_unselected_colloquial_question_finds_real_weak_edge_lesson(discovery):
    client, student, _, server = discovery
    question = "同样暗的两条边为什么只留一条？"
    events = send(client, student, [], question)
    citation, = [data for event, data in events if event == "citation"]
    assert {key: citation[key] for key in CANNY} == CANNY
    assert citation["recommendation"] == "primary"
    assert "相连与孤立弱边" in citation["recommendation_reason"]
    lesson = client.get(
        f'/api/cases/{citation["case_id"]}/versions/1/materials/{citation["material_id"]}', headers=student,
    ).json
    section = lesson["sections"][citation["section"] - 1]
    assert section["locator"] == citation["locator"] == "从强边出发追踪弱边"
    decision, answer = server.calls
    assert decision["messages"][-1]["content"] == question
    assert section["text"] in json.dumps(answer, ensure_ascii=False)
    assert all("cv-11-canny" not in json.dumps(call) for call in server.calls)
    saved = client.get(f'{HISTORY}/{citation["conversation_id"]}', headers=student).json["messages"]
    assert saved[0]["referenced_case_ids"] == []
    assert saved[1]["knowledge_ids"] == ["hysteresis_thresholding"]


def sources(events):
    return [(data["case_id"], data["recommendation"], data["recommendation_reason"])
            for event, data in events if event == "citation"]


def inputs(call):
    return json.dumps(call["messages"][1:], ensure_ascii=False)


def test_revoked_draft_parameters_do_not_return_in_later_model_inputs(discovery, app):
    client, student, _, server = discovery
    from mvstudy.domains.experiments.worker import run_forever
    assert run_forever(once=True) == 0
    app.config["ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED"] = True
    server.experiment = True
    draft = {**CANNY, "algorithm_id": "canny", "algorithm_version": "1", "revision": 1,
             "params": {"low": 50, "high": 150}, "focus": "high"}
    events = send(client, student, [CANNY], "改为 80", draft=draft)
    conversation = events[0][1]["conversation_id"]
    sentinel = "高阈值改为 80，低阈值保持 50。"
    assert any(piece.get("text") == sentinel for _, piece in events)
    assert "experiment_parameters" in inputs(server.calls[-1])
    app.config["ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED"] = False
    server.experiment = False
    server.calls.clear()
    server.mapping = {"kind": "none", "primary": None, "related": []}
    send(client, student, [], "说明什么是连通性。", conversation_id=conversation)
    assert len(server.calls) == 2
    assert all(sentinel not in inputs(call) for call in server.calls)
    saved = client.get(f"{HISTORY}/{conversation}", headers=student).json
    assert saved["messages"][1]["content"] == sentinel


def test_comparison_uses_a_main_lesson_and_distinct_support(discovery):
    client, student, _, server = discovery
    server.mapping = {"kind": "compare", "primary": "hysteresis_thresholding",
                      "related": ["dual_threshold_classification"]}
    result = sources(send(client, student, [], "普通双门槛图里灰线还在，为什么坎尼里断着的那根消失？"))
    assert [(case, role) for case, role, _ in result] == [
        (CANNY["case_id"], "primary"), (EDGE["case_id"], "support"),
    ]
    assert "中间为灰色" in result[1][2]
    assert len(server.calls) == 2


def test_canny_gradient_prerequisite_points_to_the_lesson_that_teaches_it(discovery):
    client, student, _, server = discovery
    concept = "image_gradient_magnitude"
    mapped = {"kind": "learn", "primary": "canny_edge_detection", "related": [concept]}
    server.mapping = mapped
    no_gap = sources(send(client, student, [], "我懂梯度幅值，想继续学 Canny。"))
    assert [(case, role) for case, role, _ in no_gap] == [(CANNY["case_id"], "primary")]
    server.mapping = mapped | {"prerequisite": concept}
    cited = sources(send(client, student, [], "我想学 Canny，但还不懂梯度幅值，它是不是像素灰度？"))
    assert [(case, role) for case, role, _ in cited] == [(CANNY["case_id"], "primary"), ("cv-06-sobel", "support")]
    assert cited[1][2].startswith("先了解：")


def test_area_context_and_ambiguity_do_not_match_by_parameter_name(discovery):
    client, student, _, server = discovery
    for question, point, case, reason in [
        ("字符笔画少，调高 min_area 框就不见了？", "component_pixel_area", "cv-05-template-ocr", "前景像素数"),
        ("垫圈中间是空的，min_area 怎么算？", "contour_geometric_area", "cv-15-contours", "轮廓几何面积"),
    ]:
        server.mapping = {"kind": "learn", "primary": point, "related": []}
        (found, role, why), = sources(send(client, student, [], question))
        assert (found, role) == (case, "primary")
        assert reason in why
    for question, kinds in [
        ("min_area 调大后为什么少了一个？", ["component_pixel_area", "contour_geometric_area"]),
        ("阈值多少？", ["intensity_thresholding", "gradient_response_thresholding"]),
    ]:
        server.calls.clear()
        server.mapping = {"kind": "clarify", "primary": None, "related": kinds}
        events = send(client, student, [], question)
        assert not sources(events)
        assert events[-2][1]["text"].endswith("中的哪一种？")
        assert len(server.calls) == 1


def test_zero_or_invalid_matches_never_turn_into_material_reads(discovery):
    client, student, _, server = discovery
    for mapping in [
        {"kind": "none", "primary": None, "related": []},
        {"kind": "learn", "primary": "not_a_knowledge_point", "related": []},
        {"kind": "learn", "primary": "hysteresis_thresholding", "related": [], "case_id": "cv-secret"},
        {"kind": "learn", "primary": "hysteresis_thresholding", "related": ["cv-secret"]},
    ]:
        server.calls.clear()
        server.mapping = mapping
        assert not sources(send(client, student, [], "语音合成怎么调音色？"))
        decision, answer = server.calls
        assert "course_dictionary" in inputs(decision)
        assert "course_excerpts" not in inputs(answer)


def test_current_unreviewed_revision_blocks_autoselection_but_is_explicitly_readable(discovery):
    client, student, teacher, server = discovery
    versions = f'/api/cases/{CANNY["case_id"]}/versions'
    old = client.get(versions + "/1", headers=teacher).json
    revised = client.post(versions, headers=teacher, json={**old, "title": "修订版的追踪实验"})
    assert revised.status_code == 201
    question = "双阈值的弱边要怎么追踪？"
    # K33 remains in the dictionary for 09's contrast: that does not make it a main lesson.
    automatic = send(client, student, [], question)
    assert not sources(automatic)
    assert "course_excerpts" not in inputs(server.calls[-1])
    server.calls.clear()
    selected = send(client, student, [{**CANNY, "version": 2}], question)
    citation, = [data for event, data in selected if event == "citation"]
    assert (citation["version"], citation["title"]) == (2, "修订版的追踪实验")
    assert "recommendation" not in citation
    assert len(server.calls) == 1 and "course_excerpts" in inputs(server.calls[-1])


def test_discovery_requires_both_opt_ins_and_case_read(discovery, app):
    client, student, _, server = discovery
    for flag in ["ASSISTANT_CHAT_DISCOVERY_ENABLED", "ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED"]:
        app.config[flag] = False
        server.calls.clear()
        assert not sources(send(client, student, [], "为什么弱边没有留下？"))
        call, = server.calls
        assert "course_dictionary" not in inputs(call)
        app.config[flag] = True
    assert client.patch("/api/admin/roles/student", headers=login(client, "a01"),
                        json={"permissions": []}).status_code == 200
    server.calls.clear()
    assert not sources(send(client, student, [], "为什么弱边没有留下？"))
    call, = server.calls
    assert "course_dictionary" not in inputs(call) and "course_excerpts" not in inputs(call)
