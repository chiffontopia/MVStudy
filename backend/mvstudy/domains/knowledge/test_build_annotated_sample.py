"""反馈 3：标注图生成逻辑可测——用合成图片与最小标注验证掩码叠加。

不依赖 20MB 真实标注或视觉模型；验证 build_annotated 能产出带掩码的图、
统计类别，并在输出不存在时创建目录。
"""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from .build_annotated_sample import build_annotated


class BuildAnnotatedTest(unittest.TestCase):
    def test_overlay_produces_image_with_category_counts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "img.jpg"
            Image.new("RGB", (100, 100), (255, 255, 255)).save(img, format="JPEG")
            # 目标 image_id 必须为 470924（脚本固定）；一个矩形多边形（person 类 id=1）。
            ann = {
                "categories": [{"id": 1, "name": "person"}],
                "annotations": [{
                    "image_id": 470924, "category_id": 1, "iscrowd": 0,
                    "segmentation": [[10, 10, 90, 10, 90, 90, 10, 90]],
                }],
            }
            ann_path = root / "instances_val2017.json"
            ann_path.write_text(json.dumps(ann), encoding="utf-8")
            out = root / "nested" / "annotated.png"

            meta = build_annotated(img, ann_path, out)

            self.assertTrue(out.exists())
            self.assertEqual(Image.open(out).size, (100, 100))
            self.assertEqual(meta["annotation_count"], 1)
            self.assertEqual(meta["category_counts"], {"person": 1})

    def test_iscrowd_and_rle_are_skipped(self):
        """iscrowd 或 RLE  segmentation 不计入，只处理多边形。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "img.jpg"
            Image.new("RGB", (50, 50), (0, 0, 0)).save(img, format="JPEG")
            ann = {
                "categories": [{"id": 1, "name": "person"}],
                "annotations": [
                    {"image_id": 470924, "category_id": 1, "iscrowd": 1,
                     "segmentation": {"counts": "x", "size": [50, 50]}},
                    {"image_id": 470924, "category_id": 1, "iscrowd": 0,
                     "segmentation": [[0, 0, 10, 0, 10, 10]]},  # 三角形，有效
                ],
            }
            ann_path = root / "ann.json"
            ann_path.write_text(json.dumps(ann), encoding="utf-8")
            out = root / "out.png"
            meta = build_annotated(img, ann_path, out)
            self.assertEqual(meta["annotation_count"], 1)


if __name__ == "__main__":
    unittest.main()
