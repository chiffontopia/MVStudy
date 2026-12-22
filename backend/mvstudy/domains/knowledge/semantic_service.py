"""正式问答的语义检索策略。

把 31 号票评测验证过的 SemanticEmbedder + build_index + vector_search_scored
接进 Q1 正式链路，消除"评测用语义、正式用关键词"两张皮。

设计要点：
  - 复用同一模型与打分函数，评测结论可直接迁移到正式问答。
  - 先过滤后打分（visibility 在 vector_search_scored 内完成），权限不泄露。
  - 模型与索引懒加载 + 进程内缓存：首次问答才载入嵌入模型，之后复用。
  - 缓存键取「模型身份 + 案例/版本 + 可见材料内容指纹」，绝不用 id(materials)：
    C1 每次请求现造生成器，id() 既不稳定也会在对象回收后被复用，
    会导致跨案例、跨版本、跨权限串索引（学生看到别的版本或 staff 答案）。
  - 无模型降级：缺依赖或权重加载失败时抛 SemanticModelUnavailable，
    由 service 层降级到关键词检索，不把正式问答打成 500。
  - 注入点：embedder 可由外部传入，测试用假模型即可验证语义路径，无需下载权重。
"""
from __future__ import annotations

import hashlib
from typing import Any

from .index import build_index
from .vector_search import vector_search_scored

# 与 31 号票 data/eval_report.md 的拒绝阈值一致：低于它视为无依据。
DEFAULT_MIN_SCORE = 0.45
# 进程内索引缓存上限，防止课程材料不断更新时内存无限增长。
MAX_INDEX_CACHE = 32

_EMBEDDER: Any = None
_INDEX_CACHE: dict[tuple, Any] = {}


class SemanticModelUnavailable(RuntimeError):
    """本地语义嵌入模型不可用（缺依赖、缺权重或加载失败）。"""


def get_embedder(embedder: Any = None) -> Any:
    """取嵌入器：外部注入优先，否则懒加载默认语义模型（进程内单例）。"""
    if embedder is not None:
        return embedder
    global _EMBEDDER
    if _EMBEDDER is None:
        from .semantic_embedding import SemanticEmbedder

        try:
            _EMBEDDER = SemanticEmbedder()
        except Exception as exc:  # 缺 sentence-transformers、权重不可达、OOM 等
            raise SemanticModelUnavailable(
                f"语义嵌入模型不可用：{type(exc).__name__}"
            ) from exc
    return _EMBEDDER


def _materials_fingerprint(materials) -> tuple[str, list]:
    """消费一次材料迭代，返回内容指纹与材料列表。

    指纹覆盖 material_id / case_id / version / visibility / title / content：
    只要案例、版本、可见范围或正文有一处不同，就是另一份索引。
    """
    items = list(materials)
    digest = hashlib.sha256()
    for item in items:
        row = "\0".join(
            str(getattr(item, field, ""))
            for field in ("material_id", "case_id", "version", "visibility", "title", "content")
        )
        digest.update(row.encode("utf-8"))
        digest.update(b"\1")
    return digest.hexdigest(), items


def semantic_retrieve(
    question: str,
    materials,
    actor: dict,
    *,
    embedder: Any = None,
    min_score: float = DEFAULT_MIN_SCORE,
    top_k: int = 3,
    case_id: str | None = None,
    version: int | None = None,
) -> list[tuple[float, Any]]:
    """在提问者可见范围内用语义相似度取前 top_k，返回 (score, chunk)。

    先取嵌入器再消费 materials：模型不可用时立刻抛 SemanticModelUnavailable，
    不会吞掉材料读取异常（C1 缺文件时应由上层转成 503 service_unavailable）。
    case_id/version 传 None 表示检索已由 materials 限定范围；
    显式传入时同时作为缓存键维度与检索过滤条件。
    """
    emb = get_embedder(embedder)
    fingerprint, items = _materials_fingerprint(materials)
    key = (emb.model_id, case_id, version, fingerprint)
    index = _INDEX_CACHE.get(key)
    if index is None or index.model_id != emb.model_id:
        index = build_index(items, emb)
        if len(_INDEX_CACHE) >= MAX_INDEX_CACHE:
            _INDEX_CACHE.pop(next(iter(_INDEX_CACHE)))
        _INDEX_CACHE[key] = index
    return vector_search_scored(
        question,
        index,
        actor,
        case_id=case_id,
        version=version,
        model_id=emb.model_id,
        top_k=top_k,
        min_score=min_score,
    )
