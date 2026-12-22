"""语义嵌入适配器：把句向量模型接到 ControlledEmbedder 的同一接口上。

接口约定（与 21 号票一致）：model_id + embed(text) -> tuple[float, ...]。
只要接口不变，index.py / vector_search.py / course_evaluation.py 都无需改动。

为什么要真模型：
  哈希嵌入只数字面重叠，证明不了"意思相近"。31 号票要在真实讲义正文上
  检验语义检索是否优于关键词，必须换成能把"换说法"问题与原文对齐的模型。

模型选型（成本与合规）：
  默认 BAAI/bge-small-zh-v1.5，本地开源权重、0 API 费用、可离线复现，
  课程材料不外发。库若未安装则导入本模块不报错，只有构造时才失败，
  这样 21 号票的自制测试在没有 ML 环境的机器上仍能跑。
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any


DEFAULT_MODEL = "BAAI/bge-small-zh-v1.5"


@contextmanager
def _offline_hub(enabled: bool):
    """加载期间禁止 huggingface_hub 访问远端。

    正式问答不能因为远端 HEAD 请求超时（5 分钟重试）把请求拖成 503；
    本地有缓存就离线加载，没缓存就立刻失败以便上层降级关键词检索。
    """
    previous = os.environ.get("HF_HUB_OFFLINE")
    if enabled:
        os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        yield
    finally:
        if enabled:
            if previous is None:
                os.environ.pop("HF_HUB_OFFLINE", None)
            else:
                os.environ["HF_HUB_OFFLINE"] = previous


class SemanticEmbedder:
    """用 sentence-transformers 把文本编码成单位向量。"""

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        model_id: str | None = None,
        *,
        local_files_only: bool = True,
    ) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - 环境相关
            raise RuntimeError(
                "语义嵌入需要 sentence-transformers，请先安装依赖"
            ) from exc

        self.model_name = model_name
        # model_id 是索引的版本标识：换模型必须换 id，否则新旧向量混用会出错
        self.model_id = model_id or f"semantic:{model_name}"
        with _offline_hub(local_files_only):
            self._model: Any = SentenceTransformer(
                model_name, local_files_only=local_files_only
            )

    def embed(self, text: str) -> tuple[float, ...]:
        import numpy as np

        vec = self._model.encode(
            text, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
        )
        return tuple(float(x) for x in np.asarray(vec, dtype=float))
