# 37 — 长对话中承接并纠正学生理解

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 在同一会话连续学习超过六轮后，仍能承接早期讨论及学生主动纠正的误解。使用已有会话字段构建滚动摘要，不建全局画像或独立摘要任务队列。

**Blocked by:** [36 — 流式阅读、停止并恢复回答](36-live-replies.md)

**Status:** done

- [x] 构造至少 9 轮对话，末轮输入只带本会话滚动摘要、最近 6 轮完整问答及当前问题，旧轮不重复；短对话不触发摘要请求。决策、讲解、摘要各有可检查的输入边界。
- [x] 先说“所有弱边都会保留”，后自行修正为“弱边需要连到强边”。重登追问能区分学生纠正与助教讲解；仅运行成功、只听过解释都不标记成掌握。
- [x] 中止、失败及尚未完成的问答不作证据。摘要失败保留原摘要和游标、仍可阅读及续聊；迟到摘要不能覆盖较新纠正。删除会话后摘要不可再用。
- [x] 固定模型检查出站内容：无其他会话、凭据、源码、原始工具返回、成绩或教师答案；未获摘要内容许可不外发。无额外 question.answered 或学习评级。

## 验收记录

实现 `17c7b34`，由 `39ba569` 快进合入 `integrate/task-06-p0`。使用 37 号专用 PostgreSQL 16、固定模型和本地回环兼容端点。

- 红 → 绿：基线第 8、9 轮没有滚动摘要请求；回归测试发现助手正文中的 `tool_result`／`teacher_answer` JSON 曾原样进入模型请求，回环端点曾把 `finish_reason=length` 但 JSON 合法的非流式摘要误存。修复后验证第 9 轮重登纠正、六对完整问答、当前长问题不截断、撤销摘要许可、会话隔离、敏感记录过滤，以及流式讲解和独立非流式摘要请求的边界。
- 摘要缺损、含私密内容或超长时保留旧摘要和游标，下次续聊重试；停止与删除后不接受迟到结果。摘要仅在独立授权开启时使用，不写学情事件或画像。
- `python -m pytest -q tests/test_assistant_learning_context.py tests/test_assistant_chat.py tests/test_assistant_tools.py tests/test_deployment.py backend/mvstudy/domains/assistant --tb=short -ra`：173 项通过。最终将摘要降为用户级资料后，`python -m pytest -q tests/test_assistant_learning_context.py --tb=short -ra`：10 项通过。`python tools/check_layout.py`、`git diff --check` 通过。未调用真实模型。
