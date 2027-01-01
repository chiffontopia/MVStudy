# 45 — 从聊天进入原工具并保留深链

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 将无参数助教入口切到聊天，从聊天工具菜单回到原课程问答、运行、代码评审和学情面板。复用 review 公共入口与现有业务路由，保留无模型使用路径，不重写其他域。

**Blocked by:** [35 — 发出第一问并找回私有会话](35-private-chat.md)

**Status:** done

- [x] 用正式路由验证 /assistant 默认进入聊天、/teacher/assistant 重定向且保留查询参数，未登录时 redirect 保留完整原地址。原 tab=ask/run/review/stats 仍打开对应合法工具，工具页能返回原会话。
- [x] 首页学情链接、带 submission_id 与 file_id 的助教链接和独立 /reviews 均回到指定对象；缺项、重复参数、错配文件、跨班及学生越权不能操作其他对象。教师与独立入口同一评审仍同规则、行号且不执行源码。
- [x] 保留独立实验页的案例版本、sample 及筛选返回参数。未配置模型时旧问答、显式实验、评审和授权学情仍按原条件工作，无须先建会话或二次确认。保留 H1 真实健康状态。
- [x] 无 analytics.read 或角色不符时不显示班级入口，伪造链接也不能读数据。教师换班不串结果；学生源码、差异、成绩和评审详情不进入聊天历史或新模型。
- [x] 在 375px 与桌面实看新旧入口、历史、输入与工具返回。键盘可操作，关闭面板焦点回到触发处；保留旧组件回归并新增正式路由分流测试。

## 验收记录

实现 `6d3a1f7`，与 36 号流式页面在 `be2db58` 整合后快进合入 `integrate/task-06-p0`。

- 前端红 → 绿：新增正式路由和窄屏交互用例，覆盖无参默认入口、登录保留完整地址、工具返回原会话、拒绝重复评审参数和关闭历史后恢复焦点。整合 36 后修正长标题挤出停止按钮，路由测试等待异步入口加载。最终 `npm.cmd test --prefix frontend -- src/features/assistant src/features/review` 通过 40 项；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- 后端兼容：在 `6d3a1f7` 上使用独立 PostgreSQL 16，`python -m pytest -q tests/test_assistant_chat.py tests/test_assistant_tools.py tests/test_submission_review.py tests/test_private_review.py tests/test_analytics_snapshot.py tests/test_experiment_runs.py -ra --tb=short -p no:cacheprovider` 通过 56 项，覆盖私有聊天及原工具读写与权限。
- Edge（375×900、1360×900；本地测试脚本 `node .work/p0qa/45/browser.cjs`）：旧链接登录保留查询和锚点；助教内与独立评审命中同一文件、第 2 行和同一条规则，响应标记未执行源码；缺项、重复、错配、跨班及学生账号无法越权。教师换班结果隔离；原会话的已保存消息在查看评审和差异后保持原样，旧工具不经过聊天模型。关闭模型仍能走旧问答本地检索、G1 → CPU worker → 真实产物下载、静态评审及授权学情；独立实验保留版本、sample 和筛选返回，旧工具页显示 H1 健康结果。
- 整合后用生产构建在 Edge 375×900 复测（同一脚本加 `--merged`）：登录与旧工具不加载聊天分包；工具返回原会话，键盘关闭历史及工具面板后焦点归位；可控上游首段早于终态，公式可读，长标题不挤出停止按钮。未调用真实模型。
