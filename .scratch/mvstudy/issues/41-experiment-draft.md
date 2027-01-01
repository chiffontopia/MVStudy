# 41 — 用对话和面板编辑同一实验草稿

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 学生通过一句话准备实验，在卡片与参数面板里编辑同一份草稿。既可带入课程样图，也可以上传本人图片。只产生可确认的配置，不运行实验。

**Blocked by:** [40 — 组合只读工具并按证据停止](40-guided-tools.md)

**Status:** done

- [x] 以 15 案目录校验 A1 绑定与表单；在 04、08、11 验证数值、布尔、枚举和默认值。未选算法且存在多种时给出可用选择；未部署、缺图、无 run.create 时不显示可提交的假状态。
- [x] 样图从 C1 当前选定版本读取，再经 F1 上传为本人输入，不直接使用教师材料文件号。自选支持单帧 PNG/JPEG；处理无法解析、超过 4096 像素边长、F1 超限、无权文件和替换图片。仅调参数不重传图片。
- [x] “调高一点会怎样”只解释或给候选改动；“改为 80”可更新未提交草稿。参数、输入图、算法变更同步至卡片和面板，手动调整不发聊天消息、不调用模型；旧 base_revision 建议不能覆盖后来的手改。
- [x] 缺项时聚焦对应控件。输入无效或 low≥high 时可纠正，A2 最终校验仍由实验域负责。无论模型如何建议，编辑、切页、回车发送消息均不触发入队。每张新实验方案有独立助手消息锚点。

## 验收记录

实现 `5113ef0`，已快进合入 `integrate/task-06-p0`。

- 红 → 绿：原先 G3 没有实验方案事件、F1 准备入口返回 404、Vue 没有可编辑的实验参数控件；实现后均通过。隔离 PostgreSQL 16 上运行 `python -m pytest -q tests/test_assistant_experiment_draft.py --tb=short -ra -p no:cacheprovider`：5 项通过；相关回归两组分别通过 66、163 项。覆盖真实 15 案 A1 绑定与默认值、假设与明确修改的分流、单帧图片、F1 权限及尺寸/体积限额。
- `npm.cmd ci --prefix frontend` 后运行 `npm.cmd test --prefix frontend -- src/features/assistant src/features/review`：43 项通过，覆盖多算法选择、权限变化和迟到建议不覆盖手改；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- 用真实 C1/F1 与本地回环固定模型运行 `node tests/assistant_experiment_draft.playwright.cjs <回环地址> <截图目录>`。Edge 1440/375px 实测并目视检查：Canny 推荐后点入及口头准备、课程样图与本地 PNG 替换、拒绝坏图、手调不重传或调用模型、阈值纠错、假设不改值与“改为 80”、04 布尔及 08 枚举、三张独立消息锚点、刷新无空泡。全程零运行。未调用真实模型。
