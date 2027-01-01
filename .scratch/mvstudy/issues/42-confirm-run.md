# 42 — 确认一次实验并找回真实运行

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 学生确认当前卡片后获得一个真实 run_id，刷新或切换会话能继续查回它。实现 G4、动作关联迁移、单次确认和 A3 卡片；不要从旧 G1 调用完成后再补写关联。

**Blocked by:** [41 — 用对话和面板编辑同一实验草稿](41-experiment-draft.md)

**Status:** done

- [x] 准备完整配置时由服务端绑定用户、消息、动作、修订和明确参数。未确认时运行数为零；旧凭据、篡改、错版、已删消息、撤权或 A2 校验失败均不产生新运行。改动使旧确认失效。
- [x] 在隔离 PG16 并发双击同一确认、提交后丢包再查、同键重试：只有一条运行、一个关联和一次成功提交工具事件；回滚无孤儿。查不到确定结果时显示待确认，不换新键重发。明确重跑创建新动作。
- [x] 用真实 worker 跑样图和自选图片，经 A3 观测排队至终态并下载对应 PNG；失败展示原错误，worker_lost 不无限等待，不臆造进度。状态查询、重连、停止回答不再入队。
- [x] 切换会话后任务继续，返回或刷新按原编号和当前权限恢复；迟到结果不写入别处。他人或失去 case.read 者不能经聊天读运行或产物；仅失去 run.create 者能查本人旧结果但不能重跑。删除聊天只删关联，原实验仍归本人。
- [x] 验证唯一 head、升级前已有会话与实验仍可读、alembic check 无差异。回执只在当前页面内存，刷新不从面板或历史推断实参。E1 故障恢复仅补发原事件。

## 验收记录

实现 `626292b`，已快进合入 `integrate/task-06-p0`。

- 红 → 绿：G4 实际路由由 404 到通过。隔离 PostgreSQL 16 上运行 `python -m pytest -q tests/test_assistant_confirm_run.py`：5 项通过。覆盖并发确认与同键恢复、回滚无孤儿及 E1 仅补发原事件、撤权与删聊后的访问、过期确认、413、算法未部署、停止回答、真实 worker 成功与 `worker_lost`。空库及 `0014_assistant_chat` → `0015_assistant_run_links` 升级通过，原会话与实验仍可读；唯一 head，`alembic check` 无差异。
- `npm.cmd test --prefix frontend -- src/features/assistant src/features/review`：45 项通过；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- `node tests/assistant_confirm_run.playwright.cjs <回环地址> <截图目录>`：Edge 1440/375px 实测并目视检查。截断已提交的确认回包，切换会话、刷新后找回同一运行；无法确认时保留待确认状态，只按原键核对。回执仅存页面内存。样图与自选图均由 worker 运行并下载 PNG；明确重跑创建新动作，跑后建议只产生草稿。未调用真实模型。
