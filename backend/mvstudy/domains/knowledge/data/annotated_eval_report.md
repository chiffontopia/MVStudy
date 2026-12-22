# 标注图看图回答留痕（COCO 官方实例掩码叠加）

> 口径：本地 `Qwen/Qwen2.5-VL-3B-Instruct`（Apache-2.0），图片与标注均本机处理、不外发。
> 与 `image_eval_report.md` 的 COCO 原图不同，本图叠加了 COCO val2017 官方 segmentation 掩码，
> 验证的是「标注可视化理解」而非原图理解。

- 案例：mv-06-maskrcnn-coco
- 图片来源：COCO 2017 val2017 / 000000470924.jpg（CC BY 4.0）
- 标注来源：COCO instances_val2017.json（COCO 官方站）
- 标注图：由 `build_annotated_sample.py` 叠加 55 个实例掩码生成（person/chair/pizza/dining table 等 9 类）
- 提问：这张图片上叠加了彩色半透明的标注区域。请指出被高亮标注的物体主要有哪些类别，并说明你是从图中哪些可见区域判断的。
- 状态：answered
- 模型：Qwen/Qwen2.5-VL-3B-Instruct（许可：Apache-2.0（Qwen 社区许可，可本地商用；权重以 HF 页面为准））
- 回答：被高亮标注的物体主要有以下类别：
1. 人物：图中有三个人物被高亮标注。
2. 食物：图中有多个食物物品被高亮标注，包括披萨、汉堡和饮料等。
3. 餐具：图中有多个餐具被高亮标注，包括刀、叉、勺子和餐巾纸等。

这些信息是从图中可见的物体和它们的位置来判断的。
- 判断依据：图中可见的物体和它们的位置来判断的。
- 缺件：无

## 权限验证

- 该图像材料登记为 course 可见；staff 专用条目由 `visible_image_materials` 对学生过滤。

## 复现

- 生成标注图：先取得 instances_val2017.json 与 000000470924.jpg，运行 `build_annotated_sample.py`。
- 看图回答：装 `requirements-ml.txt`，首次下载约 6–7GB 模型到本机缓存（不进 Git）。
- 完整标注 JSON（20MB）不进仓库，仅保留生成脚本与本报告，产物为一张小图。
