"""Q1 服务：把检索结果包装成带出处的回答。

检索策略：默认语义检索（31 号票验证过的模型），关键词检索保留为可注入的
降级路径，用于无 ML 依赖环境、模型加载失败或旧测试。两种策略共用同一套
权限过滤与引用装配。
"""
import logging

from .retrieval import search

# 正式问答默认走语义；部署环境可在 app.extensions["knowledge_retriever"] 覆盖为 keyword。
DEFAULT_RETRIEVER = "semantic"

logger = logging.getLogger(__name__)


def _retrieve(question, materials, actor, retriever, case_id=None, version=None):
    """按策略取回 ((score, chunk), effective_retriever)。

    语义模型不可用（缺依赖 / 权重不可达 / 加载失败）时自动降级关键词检索，
    不抛出 500，也不编造答案；材料读取异常不在此捕获，交由上层转成 503。
    """
    if retriever == "keyword":
        # search() 已返回 (score, chunk) 列表，直接透传。
        return search(question, materials, actor), "keyword"
    from .semantic_service import SemanticModelUnavailable, semantic_retrieve

    try:
        return (
            semantic_retrieve(
                question, materials, actor, case_id=case_id, version=version
            ),
            "semantic",
        )
    except SemanticModelUnavailable as exc:
        logger.warning("语义模型不可用，正式问答降级关键词检索：%s", exc)
        return search(question, materials, actor), "keyword"


def answer_question(
    question, materials, actor, retriever=DEFAULT_RETRIEVER, *, case_id=None, version=None
):
    """回答一个问题，返回 status / answer / citations / retriever。"""
    if not question or not question.strip():
        raise ValueError("empty_question")

    hits, effective = _retrieve(
        question, materials, actor, retriever, case_id=case_id, version=version
    )
    if not hits:
        return {
            "status": "insufficient_evidence",
            "answer": "课程材料中未找到与该问题相关的依据。",
            "citations": [],
            "retriever": effective,
        }

    answer = "\n\n".join(chunk.content for _, chunk in hits)
    citations = [
        {"material_id": chunk.material_id, "locator": chunk.locator}
        for _, chunk in hits
    ]
    return {
        "status": "answered",
        "answer": answer,
        "citations": citations,
        "retriever": effective,
    }
