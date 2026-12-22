# 三类图像看图回答留痕

> 口径：本地开源视觉模型 `Qwen/Qwen2.5-VL-3B-Instruct`（Apache-2.0），图片与材料均在本机处理、不外发。回答由模型依据可见像素生成，每条附模型版本与判断依据；缺件时如实记录，不伪造。

| 类别 | 案例 | 有本地图 | 状态 | 模型 | 回答摘要 | 判断依据 |
|---|---|---|---|---|---|---|
| plain_image | mv-01-lenet-mnist | 是 | answered | Qwen/Qwen2.5-VL-3B-Instruct | 这张图片显示了一个数学公式，公式为 \(\sum_{i=1}^{n}\)。我看到的是一个求和符号，通常用于表示从1到n的… | 我看到的是一个求和符号，通常用于表示从1到n的所有项的总和。 |
| annotated | mv-06-maskrcnn-coco | 是 | answered | Qwen/Qwen2.5-VL-3B-Instruct | 这张图片里有以下物体： - 一个装有冰淇淋和坚果的粉色盒子。 - 一个装有黄色水果（可能是芒果）的粉色盒子。 - 一个装… | 判断依据：这些物体是通过直接观察图片中的物品来确定的。 |
| curve | mv-02-resnet-imagenet | 是 | answered | Qwen/Qwen2.5-VL-3B-Instruct | 这张图展示了在ImageNet上训练的模型（plain-18和plain-34）以及ResNet-18和ResNet-3… | 判断依据：图中显示了不同层数的模型在训练过程中的误差变化，包括plain-18、plain-34、R… |

## 诚实性核对（人工复核回答与图片本体）

- **MNIST 样本识别错误**：模型把 28×28 的手写数字图（文件名 label5，真值为 5）描述成数学求和符号。这是 3B 小模型在极小低分辨率图上的真实误判——留痕如实保留，不修改回答。说明：看图回答能力有边界，不能当作可靠的事实来源。
- **COCO 原图**：用的是 COCO 2017 真实图片（饭盒），非叠加实例掩码的标注可视化图；模型描述到的物体与图中可见内容一致。这一条验证的是原图理解。
- **标注图（反馈 3 已补）**：另用 COCO val2017 官方 segmentation 在 #470924 图上叠加 55 个实例掩码生成标注可视化图，再由本地视觉模型做看图回答，验证的是「标注可视化理解」；逐项留痕见 `annotated_eval_report.md`，生成脚本见 `build_annotated_sample.py`。完整 20MB 标注 JSON 不进仓库，仅保留产物小图与脚本。
- **ResNet 曲线**：从论文 Figure 4 提取，模型正确识别出 plain-18/34 与 ResNet-18/34 在 ImageNet 上的训练误差曲线，回答与图一致。

## 权限验证

- 三类图台账均登记为 course 可见，学生与教师均可请求；staff 专用条目由 `visible_image_materials` 对学生过滤（见 test_image_understanding）。

## 复现说明

- 需先装 `backend/requirements-ml.txt`，并允许首次下载约 6–7GB 模型到本机缓存。
- 模型权重不进入 Git；本报告只记录模型名与许可，复现者按名下载。
- 图片样本来自公开来源（MNIST 公开、COCO CC BY 4.0、ResNet 论文 MIT/arXiv），仅取小样本用于教学检索验证，不代表全量数据集。
