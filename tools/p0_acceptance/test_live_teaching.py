"""Tests never make a model request."""

import json

import pytest

from live_guard import OutboundRejected
from live_teaching import Approval, QUESTIONS


def test_qa_egress_accepts_known_course_and_rejects_other_state(tmp_path):
    approve = Approval(tmp_path)
    system = {"role": "system", "content": "用中文回答机器视觉课程问题。"}
    last = {"role": "user", "content": QUESTIONS[1]}

    def body(evidence):
        return {"messages": [system, {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)}, last],
                "stream": True}

    approve(body({"course_excerpts": [{"case": "case_1", "excerpt": 1, "text": next(iter(approve.excerpts))}],
                  "evidence_limits": ["course_incomplete"]}))
    for prohibited in (
        {"algorithm_facts": [{"case": "case_1", "status": "available"}]},
        {"course_excerpts": [{"case": "case_1", "excerpt": 1, "text": "自造的私有材料"}]},
        {"run_measurements": [{"run_id": "abc"}]},
    ):
        with pytest.raises(OutboundRejected):
            approve(body(prohibited))
    with pytest.raises(OutboundRejected):
        approve({"stream": True, "messages": [system, {"role": "user", "content": "不在许可范围的聊天"}]})
