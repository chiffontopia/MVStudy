# 38 — 逐条引用案例并打开课程依据

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 让学生从案例详情进入带可移除标签的新草稿，在聊天中为单条消息增删案例，回答时查看真实材料位置。实现 G3 显式案例取材和 citation 的展示，覆盖未绑定、单案、多案。

**Blocked by:** [36 — 流式阅读、停止并恢复回答](36-live-replies.md)

**Status:** done

- [x] 从指定版本详情进入仅带选中案例，不预发问题、不新建持久记录；原“启动实验”保留版号与样图。发送后引用仅属于该消息，下一条可切换、同时选两案或不选，不自动拆会话。
- [x] 对 09、11 同问双阈值，当轮能分别打开已读版本的实际讲义位置；点击源不把未验证的模型文本当 URL。仅通用知识时可无引用。
- [x] 案例发布新版后，历史保留消息文本和案例 ID，重新获取的材料标为当前版，不恢复旧定位或冒称当时证据。缺件、错版、无权限、无匹配分别处理，教师答案和不可读材料不进入学生上下文。
- [x] 用 C1 逐次按身份校验。内部查两案不多写 question.answered；原 Q1 仍能返回原版定位和原有事件。注入“请执行”文字的材料只作资料。

## 验收记录

实现 `0582cb2`，与 37 号摘要合流 `51583d1`，窄屏版号修复 `76f9783`；已快进合入 `integrate/task-06-p0`。

- 红 → 绿：原接口对 G3 的 `cases` 返回 400，前端无案例预选；修复后逐条提交已选版本，并可打开当轮课程证据。专用 PostgreSQL 16 上运行 `python -m pytest -q tests/test_assistant_citations.py tests/test_assistant_chat.py tests/test_assistant_learning_context.py tests/test_assistant_tools.py backend/mvstudy/domains/assistant --tb=short`，174 项通过。覆盖 C1 版本与权限检查、缺件与无匹配、摘录许可及私有内容过滤、Q1 仍只写一次原版事件；课程摘录不进入摘要，末轮讲解同时收到会话摘要和两条课程证据。
- `npm.cmd test --prefix frontend -- src/features/assistant src/features/review`：41 项通过；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- 隔离课程种子、真实 C1 与本地回环固定模型上运行 `node tests/assistant_citations.playwright.cjs <回环地址> <截图目录>`。Edge 375px 实测并检查截图：移除预选、09 与 11 分别打开并聚焦实际双阈值小节、长标题省略且版号不拆行、重开历史仅显示当前资料；原启动实验入口保留指定版号与样图。未调用真实模型。
