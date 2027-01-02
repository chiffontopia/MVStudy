"""Tests never make a model request."""

import json

import pytest

from live_guard import OutboundRejected
from live_teaching import Approval, QUESTIONS, RULES, approved_measurement


def test_shape_matched_parameter_history_and_prompt_suffix_are_not_approved(tmp_path):
    approve = Approval(tmp_path)
    question = {"role": "user", "content": QUESTIONS[3]}
    system = {"role": "system", "content": RULES["teaching"]}
    for messages in (
        [{"role": "system", "content": system["content"] + "多问一个无关的问题。"}, question],
        [system, {"role": "user", "content": '{"experiment_parameters":{"low":49,"high":150}}'}, question],
        [system, {"role": "user", "content": QUESTIONS[1]}, {"role": "assistant", "content": "没有收到的历史。"}, question],
    ):
        with pytest.raises(OutboundRejected):
            approve({"messages": messages, "stream": True})


def test_qa_egress_accepts_known_course_and_rejects_other_state(tmp_path):
    approve = Approval(tmp_path)
    system = {"role": "system", "content": RULES["teaching"]}
    last = {"role": "user", "content": QUESTIONS[1]}

    def body(evidence):
        return {"messages": [system, {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)}, last],
                "stream": True}

    approve(body({"course_excerpts": [{"case": "case_1", "excerpt": 1, "text": next(iter(approve.excerpts["canny"]))}],
                  "evidence_limits": ["course_incomplete"]}))
    for prohibited in (
        {"algorithm_facts": [{"case": "case_1", "status": "available"}]},
        {"course_excerpts": [{"case": "case_1", "excerpt": 1, "text": "自造的私有材料"}]},
        {"course_excerpts": [{"case": "case_1", "excerpt": 1, "text": next(iter(approve.excerpts["orb"]))}]},
        {"run_measurements": [{"run_id": "abc"}]},
    ):
        with pytest.raises(OutboundRejected):
            approve(body(prohibited))
    with pytest.raises(OutboundRejected):
        approve({"stream": True, "messages": [system, {"role": "user", "content": "不在许可范围的聊天"}]})


def test_approved_metric_shape_does_not_replace_a_verified_run(tmp_path):
    approve = Approval(tmp_path)
    body = {"stream": True, "messages": [
        {"role": "system", "content": RULES["teaching"]},
        {"role": "user", "content": json.dumps({"run_measurements": [approved_measurement(150, "verified")],
                                               "experiment_parameters": {"low": 50, "high": 150}})},
        {"role": "user", "content": QUESTIONS[2]},
    ]}
    with pytest.raises(OutboundRejected, match="Unapproved measured evidence"):
        approve(body)
