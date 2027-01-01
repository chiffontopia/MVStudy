# 39 — 不选案例也能找到合适的课

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 让没有选课、只描述现象的学生得到可解释的主案例与必要对照。将[知识清单](../../../docs/task-06-knowledge-map-v1.md)落实为助教域一份受版本约束的结构化关系，双向查询共用，接回 38 的真实取材与定位。

**Blocked by:** [38 — 逐条引用案例并打开课程依据](38-case-citations.md)

**Status:** done

- [x] 核对 15 个案例、41 个唯一稳定 ID、72 条唯一关系（核 40、用 21、前 3、辨 8）。逐条双向可达，不出现孤立引用；K11/K32/K37 不伪装成核心专题。
- [x] 用固定模型测试口语、同义词、多知识点、歧义和零匹配：孤立弱边优先 11，比较灰线带出 09；min_area 区分 05 与 15；无上下文“阈值多少”先澄清；语音合成不强推课程。
- [x] 先按可见范围和版本筛选，再选一主至多两辅，展示具体推荐理由与可点击依据。主课缺失不能把仅“前/辨”的关联伪装成主课。更新到未复核版本后不套旧结论，允许直接读取明确选择的新讲义。
- [x] 未知知识点、猜测的案例 ID、不可见材料不能进入调用。无需在线向量库或 15 次 Q1；无 case.read 时仍允许一般概念问答，不声称看过课程。

## 验收记录

实现 `a5ce781`，已快进合入 `integrate/task-06-p0`。

- 知识清单逐对双向核对：15 案例、41 英文 ID、72 条关系。71 条有文本定位；12→K01 仅保留源码关系索引，不加入模型词典或取材。
- 红 → 绿：未选案例的口语首问原无 `citation` 和推荐理由，修复后返回 11 Canny 的理由与真实定位。专用 PostgreSQL 16 上运行 `python -m pytest -q tests/test_assistant_discovery.py tests/test_assistant_citations.py tests/test_assistant_chat.py tests/test_assistant_learning_context.py tests/test_assistant_tools.py backend/mvstudy/domains/assistant --tb=short`：既有 174 项通过；新用例初跑 3 项通过、3 项因将规则字段误认作实际载荷而失败，修正后以 `python -m pytest -q tests/test_assistant_discovery.py --tb=short` 重跑，新用例 6 项全过。
- `npm.cmd ci --prefix frontend` 后运行 `npm.cmd test --prefix frontend -- src/features/assistant src/features/review`：41 项通过；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- 真实 C1 与本地回环固定 SDK 模型上运行 `node tests/assistant_discovery.playwright.cjs <回环地址> <截图目录>`。Edge 375px 实测并检查截图：未选案例提问“同样暗的两条边为什么只留一条”，可见 11 Canny 与具体理由；用键盘打开链接，焦点落到真实讲义的“从强边出发追踪弱边”。未调用真实模型。
