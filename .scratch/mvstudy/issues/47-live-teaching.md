# 47 — 用获准真实模型验收端到端教学

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 以 46 的同一候选版本在获准的隔离环境复验真实多轮教学。验证的是实际聊天入口与实验数据的结合，而非直接向模型发送预写结论。

**Blocked by:** [34 — 用固定题集验证获准模型](34-model-check.md)；[46 — 在本地完成六步教学与兼容验收](46-chat-acceptance.md)

**Status:** done

**外部前置：** 6 号核实本次新聊天服务、输入类别、费用与调用次数已获明确许可；34 的探测许可不自动沿用。仅自制样图、本地统计、允许的课程片段与自拟对话，不用真实学生资料。

- [x] 复核授权范围与剩余预算，经正式入口和真实服务执行 Spec 六步主线，记录模型、环境、实际请求与费用、版本、逐步结果和脱敏证据；不能用 34 的独立探测或 46 的固定响应代替。
- [x] 首问未选案例能找到 11、点开实际章节；能解释 09 分档与 11 追踪的差别。两次运行各需一次确认，假设问法绝不自动提交；流式内容能在结束前看到。
- [x] 右半区和双实验关键数值与另行计数一致，回答区分观测与推测；重登后承接学生问题，但不补造丢失的实参。追加一道 34 中的无依据题和一道歧义题，分别不伪造、能澄清。
- [x] 六步与两道反例均通过，无未授权内容外发、隐藏提交或越权；失败按问题归回原能力修复，保留原失败与获准复测结果。无实际许可、服务或剩余额度时保持未关闭，不将本地结果改称正式验收。

## 合入与复验（2027-01-02）

- 实现 `a559966` 已快进合入 `integrate/task-06-p0`。见[真实教学验收报告](../../../docs/live-teaching-47/README.md)、[逐轮实答](../../../docs/live-teaching-47/answers.jsonl)和[请求账本](../../../docs/live-teaching-47/request-ledger.jsonl)。
- 红 → 绿：`python tools/p0_acceptance/live_teaching.py <私有证据目录> --qa <专用p0qa目录> --port 19147 --live` 启动获准真实服务，`node tests/assistant_live_teaching.playwright.cjs http://127.0.0.1:19147 <私有证据目录>` 复验。早轮出现出站护栏拦截、无效决策及对比未定位右半区；修复来源校验、决策与区域证据后，第 7 轮六步和两道反例通过，通用输出对照规则已启用，但课程对照仍漏答 Canny 黑白输出。第 8 轮仅以 `--mechanism` 补验课程对照，调整相关课程选段和实际引用标题断言，确认 09 按水平差分分档保留灰线，11 按连通性追踪弱边并只输出黑白。后续颜色门槛和多半区澄清只用离线实际入口复验。
- 六步：未选案找到 11 并打开真实讲义章节，正文比终态早 1.629 秒；50/150 一次确认到真实 PNG，右半区为 0；问降低高阈值只给建议，不应用、不入队，学生改为 50/80 后再确认一次。独立下载 384×240 PNG，左／右／全图 **559/0/559 → 559/474/1033**，新增 474、消失 0，与卡片和正文一致；重登后仍承接弱边追踪，不补造旧实参。反例 22 不编造 ORB 精确点数，反例 15 先问算法及目标。
- 官方 DeepSeek `deepseek-flash` 专项预算 **64 次 / ¥2**；55 次出站均有用量（含失败复测），估 **¥0.06049692**，按峰价保守余 **¥1.87900616**、**9 次**。金额是估值，不是账单。未见未授权外发、越权或隐藏提交；仅两次学生确认入队。正式 Vue／Flask 使用同源回环，含隔离 PostgreSQL 16 和真实 CPU worker；未在部署代理或生产环境复验真实模型，代理验收沿用 46 的固定模型。
- 定向复验：`python -m pytest -q tests/test_assistant_experiment_draft.py tests/test_assistant_citations.py tests/test_assistant_compare_runs.py -k 'permission_does_not_enable or visual_comparison or two_cited or unique_run_references'`（隔离 PostgreSQL，4 项通过）；`python -m pytest -q backend/mvstudy/domains/assistant/test_deepseek_chat.py tools/p0_acceptance/test_live_guard.py tools/p0_acceptance/test_live_teaching.py`（离线，7 项通过）；`python tools/p0_acceptance/model_check.py`（34 号离线 24 题／37 个请求）。根目录 `python tools/check_layout.py`、`git diff --check` 通过；合入未重跑模型。

### 集成复审

- `0813138` 严核自制课程、已通过的合成历史、当前草稿参数及指定 Canny 样图的实际运行和右半区证据；未开课程且无草稿的显式选案回到通用教学；多个半区先澄清。独立参数许可不授予 A1 部署事实外发；续记本串行入账。另统一复测与护栏问句、共用 SDK 传输类型，校正报告的真实／离线时间线。
- [离线复测命令](../../../docs/live-teaching-47/README.md#集成复审后的离线回归)：隔离 PostgreSQL 49 项通过；最终焦点命令 `python -m pytest -q backend/mvstudy/domains/assistant/test_deepseek_chat.py tools/p0_acceptance tests/test_assistant_experiment_draft.py::test_parameters_only_without_draft_uses_general_teaching -p no:cacheprovider --tb=short` 通过 13 项，两组有重叠。另以相对 `PYTHONPATH=backend` 复验账本测试 4 项。
- 同源回环的实际 Vue、G3、隔离 PostgreSQL 和 CPU worker 通过六步、课程对照和两道反例的离线回放；13 个实际序列化 SDK 请求通过护栏，模型传输由归档回答替代。#46 另经实际 Nginx、固定模型通过主线、失败恢复和原实验页。未新增真实模型请求；#47 真实实测仍为第 7 轮六步与反例、第 8 轮课程对照。
