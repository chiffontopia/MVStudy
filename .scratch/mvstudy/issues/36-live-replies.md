# 36 — 流式阅读、停止并恢复回答

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 用户能在正式聊天入口边生成边读、主动停止，网络中断后重新打开会话。打通 G3 真实分片、浏览器解析、正文渲染和部署代理，不改变旧 G1 的 JSON 响应。

**Blocked by:** [35 — 发出第一问并找回私有会话](35-private-chat.md)

**Status:** done

- [x] 由本地可控上游延迟发送两段正文，在直连及现有 Nginx 代理下都能在结束前看到第一段。用 POST 携带 Bearer，凭据不进入 URL；仅流式路径处理缓冲和超时。
- [x] 拆开 UTF-8 字符、半条事件、多条同包、重复序号后，页面最终正文与 G2 保存文本一致。Markdown 列表、围栏代码、行内及块公式可读；恶意 HTML、危险链接或代码块不能执行或触发外部请求。
- [x] 点击停止仅终止目标回合，保留已落库部分并标记，不写成完整答复。停止与完成竞态只有一个终态；断网、上游错误、过期、60 秒超时后可继续提问，不自动重发请求。
- [x] 切换会话或删除后迟到文字不串页、不复活；无重复气泡。验证键盘发送与换行、停止按钮可聚焦、375px 宽代码块不撑破页面。

## 验收记录

实现 `6f1607f`，由 `6849d40` 快进合入 `integrate/task-06-p0`。使用专用 PostgreSQL 16、本机兼容上游和实际 Nginx 配置；环境与启动方式见[助教域说明](../../../backend/mvstudy/domains/assistant/README.md#实际代理与浏览器复测)。

- 后端红 → 绿：旧版真实兼容流在首块就返回 `turn.failed`；匿名停止实得 404、预期 401；兼容上游未发送结束帧就关闭连接时，SDK 曾误判为完成。修复后 `python -m pytest -q tests/test_assistant_chat.py tests/test_assistant_tools.py tests/test_deployment.py backend/mvstudy/domains/assistant` 通过 162 项；另单跑 `python -m pytest -q tests/test_assistant_chat.py -k stop_racing_completion` 通过，停止与完成只落一个终态。`python tools/check_layout.py` 通过。
- 前端红 → 绿：最初 Enter 不提交；改为可提交后，首段显示时 URL 仍停在 `chat=new`。修复后首段显示时已切到本人会话 URL，保持原流、按序号去重。`npm.cmd ci --prefix frontend` 后，`npm.cmd test --prefix frontend -- src/features/assistant src/features/review` 通过 34 项；`npm.cmd run build --prefix frontend` 与在 `frontend` 运行 `npx.cmd vue-tsc --noEmit` 均通过。
- `node tests/assistant_stream.playwright.cjs http://127.0.0.1:19136 http://127.0.0.1:19036 <截图目录>`：直连与实际 Nginx 首段分别为 74 / 75 ms，均早于约 2,600 ms 的整轮结束，两条路径最终正文与 G2 逐字一致。Edge 375px 验证键盘发送及换行、停止按钮聚焦、列表/围栏代码/公式和恶意正文不发出站请求，长回答时输入仍可操作；切换、断流重开、删除不串页。默认超时场景在 60,486 ms 结束，可继续提问。未调用真实模型。
