# 44 — 对比两次已有实验并限定归因

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 学生明确选中同一会话内两项已有实验或用可唯一解析的追问指定它们，查看并排结果、实测差异和有条件的解释。对比只读，不批量运行、不自动调参。

**Blocked by:** [43 — 用四案实测解释单次结果](43-measure-run.md)

**Status:** done

- [x] 对话与面板选中相同 A/B，标明基准、来源、区域及方向。指代不明先问；交换基准时新增与消失互换。无权限、仍运行、任一失败或文件缺失，不输出双结果结论；成功项仍可单独看。
- [x] 同一输入、算法版本、对齐和掩膜语义下统计新增/消失，验证净变化等于新增减消失。04 同图未反选 150→151，白像素减少量等于输入灰度 150 的频数。10 比较直方图与变化像素数，不称前景。
- [x] 11 同一原图分别确认 50/150 与 50/80，右侧变化以真实 PNG 为准，结合 K31/K33 解释；提议继续实验只生成草稿。对比前后运行总数不变。
- [x] 同一输入、同算法版本且唯一改动可核验才归因于单一参数。多参数变化只讲综合差异；不同尺寸、坐标、输入、极性、输出语义或丢失回执时按证据降级，不自动缩放、套默认值或按白像素评优。
- [x] 挑战样例：09 三档与 11 二值不可同口径排名；学生口述数字与测量冲突时按实测纠正。工具输出与模型解释分别可核验，未获准的统计值不外发。

## 验收记录

实现 `65ab792`，已快进合入 `integrate/task-06-p0`。

- 红 → 绿：G5、G3 正式双项入口，09/11 双课别名，以及缺 PNG 时停止模型解释。隔离 PostgreSQL 16 运行 `python -m pytest -q tests/test_assistant_compare_runs.py`：7 项通过，含唯一指代、只读、越权与缺件、可核验单参归因及多参/尺寸/输入/极性/回执/输出语义降级。既有 43/39/40 回归 `python -m pytest -q tests/test_assistant_measure_run.py tests/test_assistant_discovery.py tests/test_assistant_guided_tools.py`：28 项通过。
- 真实 worker 下载 PNG 独立复算：04 阈值 150→151 少 2 个白像素，等于输入灰度 150 频数；10 强度 0→100 由 100/128 变为 0/255，各档 3200 像素，改变 6400 像素；11 同图高阈值 150→80（低阈值 50），左/右/全图边缘数由 559/0/559 变为 559/474/1033，新增 474、消失 0，交换基准时右半区消失 474。对比不增加运行，后续实验建议只生成草稿。
- `npm.cmd test --prefix frontend -- src/features/assistant src/features/review`：47 项通过；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- `node tests/assistant_compare_runs.playwright.cjs <回环地址> <截图目录>`：Edge 1440/375px、固定 SDK 与本地 worker，实测并核图，包括右半区指标标识及 10 的两档直方图。未调用真实模型。
