"""31 号票：本地开源视觉模型的理解适配器。

设计原则（与 21/31 号票的可溯源取向一致）：
  - 模型本地运行、课程材料不外发；model_id / 许可如实写入留痕。
  - 依赖延迟导入：只有真正调用 load() 时才 import torch / transformers，
    没装这些依赖时，普通检索测试与关键词评测完全不受影响。
  - 允许注入 processor/model（测试替身），使契约可脱离 6-7GB 模型验证。
  - 任何异常都降级为 insufficient_evidence，绝不编造看图结论。
"""
from __future__ import annotations

from io import BytesIO
from typing import Any

MODEL_ID = "Qwen/Qwen2.5-VL-3B-Instruct"
MODEL_LICENSE = "Apache-2.0（Qwen 社区许可，可本地商用；权重以 HF 页面为准）"

_system_prompt = (
    "你是一个课程助教。只根据图片中可见的内容回答问题，"
    "不要猜测看不见的信息。回答后，用一句话说明你的判断依据来自图中的哪些可见内容。"
)


def build_qwen_prompt(question: str) -> str:
    """构造 Qwen2-VL 的 user 文本：明确要求依据可见内容。"""
    return f"{_system_prompt}\n\n问题：{question}"


class LocalVisionAdapter:
    """把本地 Qwen2.5-VL 包装成 (image_bytes, question, actor) -> dict 适配器。

    processor / model 可由外部注入（测试替身）；未注入时首次调用 load() 懒加载。
    """

    def __init__(self, processor: Any | None = None, model: Any | None = None):
        self._processor = processor
        self._model = model

    def load(self):
        """懒加载真实模型与 processor；只在需要看图时执行一次。"""
        if self._processor is None or self._model is None:
            import torch
            from transformers import AutoModelForImageTextToText, AutoProcessor

            self._processor = AutoProcessor.from_pretrained(MODEL_ID)
            # CPU 上用 bfloat16 整体加载：避免 device_map="auto" 在内存紧张时
            # 把 lm_head offload 到 meta device，导致 generate 时 KeyError。
            if torch.cuda.is_available():
                self._model = AutoModelForImageTextToText.from_pretrained(
                    MODEL_ID, torch_dtype=torch.float16, device_map="auto"
                )
            else:
                self._model = AutoModelForImageTextToText.from_pretrained(
                    MODEL_ID, torch_dtype=torch.bfloat16
                )
            self._model.eval()
        return self._processor, self._model

    def __call__(self, image_bytes: bytes | None, question: str, actor: dict) -> dict:
        base = {
            "status": "insufficient_evidence",
            "answer": "",
            "basis": "",
            "model_id": None,
            "model_license": None,
            "missing": [],
        }
        if image_bytes is None:
            base["missing"] = ["local_image_file"]
            return base

        try:
            from PIL import Image

            processor, model = self.load()
            image = Image.open(BytesIO(image_bytes)).convert("RGB")
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "image": image},
                        {"type": "text", "text": build_qwen_prompt(question)},
                    ],
                }
            ]
            # qwen-vl-utils 提供标准 chat 模板；缺失时退回 processor 直接处理。
            try:
                from qwen_vl_utils import process_vision_info

                text = processor.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True
                )
                image_inputs, _ = process_vision_info(messages)
                inputs = processor(
                    text=[text], images=image_inputs, padding=True, return_tensors="pt"
                )
            except ImportError:
                inputs = processor(text=build_qwen_prompt(question), images=image, return_tensors="pt")

            import torch

            inputs = {k: v.to(model.device) if hasattr(v, "to") else v
                      for k, v in inputs.items()}
            with torch.no_grad():
                out = model.generate(**inputs, max_new_tokens=256)
            # 真实 model.generate 返回 tensor；注入替身可能返回 list，均稳健处理。
            if hasattr(out, "shape") and "input_ids" in inputs and hasattr(inputs["input_ids"], "shape"):
                generated = out[:, inputs["input_ids"].shape[1]:]
            else:
                generated = out
            answer = processor.batch_decode(generated, skip_special_tokens=True)[0].strip()
            if isinstance(answer, list):
                answer = answer[0]

            # 拆出依据句：模型被要求回答后说明依据，识别多种常见措辞。
            basis = ""
            for marker in ("判断依据", "依据", "我看到", "从图片", "图中可见"):
                idx = answer.rfind(marker)
                if idx >= 0:
                    basis = answer[idx:].strip()
                    break
            return {
                "status": "answered",
                "answer": answer,
                "basis": basis or "模型未在回答中单独给出依据句",
                "model_id": MODEL_ID,
                "model_license": MODEL_LICENSE,
                "missing": [],
            }
        except Exception as exc:  # 缺依赖、OOM、图片损坏等一律降级，不伪造
            base["missing"] = [f"vision_model_error: {type(exc).__name__}: {exc}"]
            return base


# 模块级单例：真机调用时复用，避免重复加载 6-7GB 模型。
_DEFAULT_ADAPTER: LocalVisionAdapter | None = None


def get_default_adapter() -> LocalVisionAdapter:
    global _DEFAULT_ADAPTER
    if _DEFAULT_ADAPTER is None:
        _DEFAULT_ADAPTER = LocalVisionAdapter()
    return _DEFAULT_ADAPTER
