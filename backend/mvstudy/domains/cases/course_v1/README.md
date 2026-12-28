# 机器视觉实验课 · 自制课程 v1

15 个案例均由本项目自制。每个目录都有独立的讲义、可本地运行的示例、384×240 PNG 样图、习题和教师参考答案。无需下载原始课件、模型权重或数据集。

## 导入一次

从仓库根操作。按[平台说明](../../platform/README.md)配置数据库、私有文件卷和 Python 环境，先备份已有数据。空开发库可在迁移后运行 `python -m mvstudy.domains.platform.seed` 创建演示账号；已有库使用现有的课程维护者。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
python -m alembic upgrade head
# 空开发库在这里初始化账号。将 u-t01 换成实际教师用户编号，不是登录名。
python -m mvstudy.domains.cases.course_pack --owner u-t01
```

首次应显示「新增 15 项」。再执行同一导入命令应显示「新增 0 项，已存在且一致 15 项」。导入者必须已启用、有 case.read，且为教师或持有 case.write。文件经 F1 入私有卷，案例和绑定经 C2 在同一事务发布。编号相同而 v1 不符时整批回滚；已有新版本不会被拨回 v1。修订请通过 C2 发布新版，不改写此目录的归档。

启动 [Web 与实验 worker](../../experiments/COURSE_ALGORITHMS.md) 后，管理员在「角色权限」为需要实验的学生、教师勾选 `run.create` 并保存，保留 `case.read` 和原有权限。从首页「课程案例」打开一项，点「启动实验」，确认样图已带入后点「运行算法」。也可以点击样图换成自己的图片。

## 课堂与本地复现

- 有案例维护权限时，从最新版详情选择「编辑案例」，可调整案例信息，或展开「修订材料」换文件和改标题。发布保留原有算法、材料可见范围和历史版本；并发发布时，基于旧版的草稿会被拒绝。
- 学生可读 `lesson.md`、`example.py`、`sample.png`、`exercise.txt`。将代码和样图下载到同一目录，用装有 [worker 依赖](../../experiments/requirements-worker.txt) 的 Python 3.12 在该目录运行 `python example.py`，得到 `result.png`。重跑会覆盖这个本地输出。
- `answer.txt` 是为自制习题编写的参考解，仅通过教职工权限展示。源码目录包含答案，不能作为学生下载目录或静态站点发布。在线实验仅运行登记算子，不执行上传的代码。
- 材料与样图全部为本项目自编、自制，用于本平台课程教学与复现。下表每行对应上述 5 份实际文件、案例第 1 版与算法版本 `1`；目录名即算法编号。发布清单见 [course_pack.py](../course_pack.py)。

| 案例编号 | 主题与文件 |
|---|---|
| cv-01-preprocess | [高斯滤波与二值化](preprocess/) |
| cv-02-camera-calib | [棋盘格内角点检测](camera-calib/) |
| cv-03-image-annotate | [居中标注与像素坐标](image-annotate/) |
| cv-04-binary-segment | [灰度阈值分割](binary-segment/) |
| cv-05-template-ocr | [OCR 前处理：字符候选区](template-ocr/) |
| cv-06-sobel | [Sobel 方向梯度](sobel/) |
| cv-07-orb | [ORB 特征点检测](orb/) |
| cv-08-morphology | [形态学开闭运算](morphology/) |
| cv-09-edge | [水平差分与双阈值](edge/) |
| cv-10-equalize | [直方图均衡化](equalize/) |
| cv-11-canny | [Canny 边缘检测](canny/) |
| cv-12-hough-lines | [概率霍夫线段检测](hough-lines/) |
| cv-13-harris | [Harris 角点响应](harris/) |
| cv-14-hsv-segment | [HSV 颜色分割](hsv-segment/) |
| cv-15-contours | [外轮廓与面积筛选](contours/) |

案例页地址：`/cases/{案例编号}/versions/1`。教师能查看 5 份材料，普通学生为 4 份。验收时将 `TEST_DATABASE_URL` 指向隔离 PostgreSQL 16，在仓库根执行 `python -m pytest -q tests/test_course_pack.py`。
