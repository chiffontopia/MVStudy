"""把一次 Q1 回答记成 E1 的 question.answered 事件（一次回答只记一次）。

契约来源：interfaces.md E1 单一生产方清单——5 号负责 question.answered，
status 取回答状态（answered / insufficient_evidence），可带 topic；
"同一条提问经过 Agent 和 RAG 时，高频问题只数 5 号事件。事件发送失败使用原 event_id 补发。"

所以 event_id 必须由服务端为"这一次提问"生成一次，重试/补发复用同一个；
E1 的 record_event 按 event_id 去重，同编号同内容重放返回 inserted=False。

事件只含 E1 白名单的最小元信息：不写题干、答案、材料原文、提示词。
"""
from __future__ import annotations

from typing import Any

from ..analytics import record_event
from .service import answer_question


def make_answer_event(
    result: dict[str, Any],
    actor: dict[str, Any],
    event_id: str,
    *,
    class_id: str = "",
    occurred_at: str,
    topic: str = "",
) -> dict[str, Any]:
    """把回答结果转成一条 E1 事件；只放白名单字段，绝不带原文。"""
    event: dict[str, Any] = {
        "event_id": event_id,
        "type": "question.answered",
        "occurred_at": occurred_at,
        "user_id": actor["user_id"],
        "status": result["status"],  # answered / insufficient_evidence
    }
    if class_id:
        event["class_id"] = class_id
    if topic:
        event["topic"] = topic
    return event


def answer_with_event(
    question: str,
    materials: list[Any],
    actor: dict[str, Any],
    event_id: str,
    store: dict[str, dict[str, Any]],
    *,
    class_id: str = "",
    occurred_at: str,
    topic: str = "",
    retriever: str = "semantic",
) -> dict[str, Any]:
    """回答一次，并记一条幂等事件；返回结果附带 event={event_id, inserted}。

    重放同一个 event_id 时：回答照常返回（可重算），但事件只记一条。
    retriever 透传给检索策略，默认语义；旧测试可显式指定 keyword。
    """
    result = answer_question(question, materials, actor, retriever=retriever)
    event = make_answer_event(
        result, actor, event_id,
        class_id=class_id, occurred_at=occurred_at, topic=topic,
    )
    recorded = record_event(event, store)
    result["event"] = recorded
    return result
