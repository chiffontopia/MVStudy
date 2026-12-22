"""从 COCO val2017 官方实例标注生成"叠加掩码"的标注可视化图。

用途：31 号票反馈要求"标注图真正验证"——此前用的是 COCO 原图，未叠加掩码。
本脚本用真实 segmentation 多边形叠加半透明彩色掩码，产物可交给视觉模型做
"被高亮标注的物体是什么"的看图回答，验证的是标注可视化理解，而非原图理解。

来源与合规：
  - 图片：COCO 2017 val2017 / 000000470924.jpg，CC BY 4.0（图片版权归原主）。
  - 标注：COCO instances_val2017.json（官方标注，HF 镜像 merve/coco 获取）。
  - 完整标注 JSON（20MB）不进 Git；本脚本记录生成参数与类别统计，产物仅一张小图。

可复现：
  python -m mvstudy.domains.knowledge.build_annotated_sample \
      --annotation /path/to/instances_val2017.json \
      --image /path/to/000000470924.jpg \
      --output data/samples/coco_annotated_470924.png
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parent / "data" / "samples"
TARGET_IMAGE_ID = 470924
PALETTE = [
    (255, 0, 0), (0, 200, 0), (0, 100, 255), (255, 180, 0), (200, 0, 200),
    (0, 200, 200), (255, 100, 100), (100, 255, 100), (150, 100, 255), (255, 150, 50),
]


def build_annotated(image_path: Path, annotation_path: Path, output: Path) -> dict:
    """叠加真实 segmentation 掩码，返回留痕元数据。"""
    import json

    from PIL import Image, ImageDraw

    image = Image.open(image_path).convert("RGBA")
    data = json.loads(annotation_path.read_text(encoding="utf-8"))
    categories = {c["id"]: c["name"] for c in data["categories"]}
    anns = [
        a for a in data["annotations"]
        if a["image_id"] == TARGET_IMAGE_ID
        and not a.get("iscrowd", 0)
        and isinstance(a.get("segmentation"), list)
        and a["segmentation"]
    ]

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    counts: Counter = Counter()
    for idx, ann in enumerate(anns):
        color = PALETTE[idx % len(PALETTE)]
        counts[categories[ann["category_id"]]] += 1
        for polygon in ann["segmentation"]:
            if len(polygon) < 6:  # 至少需要 3 个点
                continue
            pts = [(polygon[i], polygon[i + 1]) for i in range(0, len(polygon), 2)]
            draw.polygon(pts, fill=(*color, 110), outline=(*color, 220))
            draw.line(pts + [pts[0]], fill=(*color, 255), width=2)

    merged = Image.alpha_composite(image, overlay).convert("RGB")
    output.parent.mkdir(parents=True, exist_ok=True)
    merged.save(output, format="PNG")

    return {
        "image_id": TARGET_IMAGE_ID,
        "source_image": image_path.name,
        "annotation_source": annotation_path.name,
        "annotation_count": len(anns),
        "category_counts": dict(sorted(counts.items())),
        "output": str(output),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotation", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=SAMPLE_DIR / "coco_annotated_470924.png")
    args = parser.parse_args()
    meta = build_annotated(args.image, args.annotation, args.output)
    print("标注图已生成：", meta["output"])
    print("标注实例数：", meta["annotation_count"])
    print("类别统计：", meta["category_counts"])


if __name__ == "__main__":
    main()
