"""反馈 3：在"叠加真实掩码"的 COCO 标注图上做看图回答留痕。

与 run_image_eval.py 用原图不同，本脚本验证标注可视化理解：
向视觉模型展示叠加了 COCO 官方 segmentation 掩码的图，问"被彩色高亮标注的是哪些物体"。
回答、模型版本、依据、权限写入 data/annotated_eval_report.md。

用法（需装 requirements-ml.txt 且模型已下载）：
    HF_ENDPOINT=https://hf-mirror.com PYTHONPATH=backend .venv/Scripts/python.exe \
        -m mvstudy.domains.knowledge.run_annotated_eval
"""
from __future__ import annotations

from pathlib import Path

from .image_understanding import ANNOTATED, understand
from .visual_adapter import LocalVisionAdapter

STUDENT = {"user_id": "demo-student", "role_id": "student"}
CASE_ID = "mv-06-maskrcnn-coco"
QUESTION = (
    "这张图片上叠加了彩色半透明的标注区域。请指出被高亮标注的物体主要有哪些类别，"
    "并说明你是从图中哪些可见区域判断的。"
)
REPORT = Path(__file__).resolve().parent / "data" / "annotated_eval_report.md"


def build_report(record) -> str:
    return "\n".join([
        "# 标注图看图回答留痕（COCO 官方实例掩码叠加）",
        "",
        "> 口径：本地 `Qwen/Qwen2.5-VL-3B-Instruct`（Apache-2.0），图片与标注均本机处理、不外发。",
        "> 与 `image_eval_report.md` 的 COCO 原图不同，本图叠加了 COCO val2017 官方 segmentation 掩码，",
        "> 验证的是「标注可视化理解」而非原图理解。",
        "",
        f"- 案例：{CASE_ID}",
        f"- 图片来源：COCO 2017 val2017 / 000000470924.jpg（CC BY 4.0）",
        f"- 标注来源：COCO instances_val2017.json（{record.material.source if record.material else '—'}）",
        f"- 标注图：由 `build_annotated_sample.py` 叠加 55 个实例掩码生成（person/chair/pizza/dining table 等 9 类）",
        f"- 提问：{QUESTION}",
        f"- 状态：{record.status}",
        f"- 模型：{record.model_id or '缺件'}（许可：{record.model_license or '—'}）",
        f"- 回答：{record.answer or '（无回答）'}",
        f"- 判断依据：{record.basis or '—'}",
        f"- 缺件：{record.missing or '无'}",
        "",
        "## 权限验证",
        "",
        "- 该图像材料登记为 course 可见；staff 专用条目由 `visible_image_materials` 对学生过滤。",
        "",
        "## 复现",
        "",
        "- 生成标注图：先取得 instances_val2017.json 与 000000470924.jpg，运行 `build_annotated_sample.py`。",
        "- 看图回答：装 `requirements-ml.txt`，首次下载约 6–7GB 模型到本机缓存（不进 Git）。",
        "- 完整标注 JSON（20MB）不进仓库，仅保留生成脚本与本报告，产物为一张小图。",
    ]) + "\n"


def main():
    adapter = LocalVisionAdapter()
    record = understand(ANNOTATED, QUESTION, STUDENT, CASE_ID, vision_adapter=adapter)
    print(f"[{record.status}] model={record.model_id} missing={record.missing}")
    print("回答：", record.answer)
    REPORT.write_text(build_report(record), encoding="utf-8")
    print("报告已写入", REPORT)


if __name__ == "__main__":
    main()
