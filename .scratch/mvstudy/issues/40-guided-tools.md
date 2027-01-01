# 40 — 组合只读工具并按证据停止

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 在新聊天中让单主 Agent 先判断问题，再按需组合找案例、读讲义和查可用算法，必要时补查一次；用证据组织教学答复并显示真实进度。后续票将实验能力接入同一边界。

**Blocked by:** [39 — 不选案例也能找到合适的课](39-case-discovery.md)

**Status:** done

- [x] “什么是灰度”可直接答；“哪两课用了双阈值，哪里能运行”能合并课程与 A1 证据。模型只拿可用别名、获准材料和所需事实；工具实际取得身份及对象后再执行。工具缺失、服务故障和无依据能区分。
- [x] 覆盖首批够用、缺一项后补查、证据仍不足、需澄清四条路径。最多 2 次决策、6 次逻辑工具、1 次禁用工具的最终生成；相同操作同输入去重。额度耗尽或无新证据时停止并给可证部分。
- [x] 用固定响应注入未知工具、矛盾选择、伪造对象、越权材料和脚本请求，整批拒绝且不产生实际业务操作。不得仅依靠 SDK 禁用并行。调用超时不自动重试；关闭 tracing，错误不含密钥、正文或内部异常。
- [x] SSE 显示工具实际开始、成功或失败，再显示正文与核验引用；无内部推理。每次实际助教工具调用按原口径写 tool.finished，追问不计；E1 故障只重投事件。明确的旧工具请求仍免模型，原 G1 五意图回归不变。

## 验收记录

实现 `0db9da6`，已快进合入 `integrate/task-06-p0`。

- 红 → 绿：新聊天原先无法组合 C1 讲义与 A1 可用算法，Vue 原先不显示工具进度；实现后均通过。隔离 PostgreSQL 16 上运行 `python -m pytest -q tests/test_assistant_guided_tools.py tests/test_assistant_discovery.py tests/test_assistant_citations.py tests/test_assistant_chat.py tests/test_assistant_learning_context.py tests/test_assistant_tools.py backend/mvstudy/domains/assistant --tb=short -ra -p no:cacheprovider`：192 项通过；最终修改后对显式 C1 直读与补查知识点相关路径定向复验，8 项通过。覆盖 A1 超时不重试、停止、E1 原事件 ID 补发、非法整批拒绝、权限及原 G1/G2/G3 回归。
- `npm.cmd ci --prefix frontend` 后运行 `npm.cmd test --prefix frontend -- src/features/assistant src/features/review`：42 项通过；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- 真实 C1/A1 与本地回环固定 SDK 模型上运行 `node tests/assistant_guided_tools.playwright.cjs <回环地址> <截图目录>`。Edge 375px 实测并检查截图：先显示查证进度，再显示正文和两条实际引用；键盘可打开 Canny 讲义及“启动实验”。未调用真实模型。
