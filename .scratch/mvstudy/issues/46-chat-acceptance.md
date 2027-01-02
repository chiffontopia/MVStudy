# 46 — 在本地完成六步教学与兼容验收

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 在不外发任何内容的环境完成一条可复演的 P0 教学任务。使用固定模型、正式 Flask、迁移后的 PG16、真实自制课程、文件卷、worker 与构建后 Vue，经代理实测；修复本次增量的集成缺口。

**Blocked by:** [37 — 长对话中承接并纠正学生理解](37-learning-context.md)；[44 — 对比两次已有实验并限定归因](44-compare-runs.md)；[45 — 从聊天进入原工具并保留深链](45-tool-entrypoints.md)

**Status:** done

- [x] 从空库和一份保留旧数据的升级副本启动，记录迁移单 head、ORM 与库结构一致、既有用户、运行、评审和产物仍可读。提供清楚的启动、测试、失败恢复和禁用新模型说明。
- [x] 按 Spec 六步主线走完未选案例→讲义→第一次确认→区域计数→第二次确认→对比→重登追问；只有两次真实运行，独立核对 PNG 与卡片，记录流中途可见和停止恢复的浏览器证据。
- [x] 复验双账号隔离、撤权、旧版本不串、提交回包丢失、失败重查、切换会话后返回、删除后迟到结果、无模型时旧工具。使用两个视口检查卡片、图表与文字数值对应，不以测试替身证明真实模型质量。
- [x] 附相关助教、课程、实验、旧工具 pytest，Vue/Vitest、构建、布局检查及实际浏览器复测结果；明确隔离环境和未覆盖项。不访问付费模型，不在真实部署或业务库操作。

## 验收记录

实现 `51b2804`，已快进合入 `integrate/task-06-p0`。按[本地六步验收](../../../backend/mvstudy/domains/assistant/README.md#本地六步验收46)准备隔离库、文件卷、测试环境和服务；[失败恢复与禁用](../../../backend/mvstudy/domains/assistant/README.md#失败恢复与禁用)说明如何核对原方案、重查 A3、停用模型并保留原入口。

- 红 → 绿：第二次确认时，脚本在已展开的草稿上等待被隐藏的内联按钮而超时；改从已打开的「编辑实验」面板确认，并等待对比指标和两张 PNG 解码后再验值，浏览器用例通过。布局检查曾无法识别 README 的助教业务域，恢复原表格首列格式后通过。
- 后端：`python -m pytest -q tests/test_assistant_chat.py tests/test_assistant_citations.py tests/test_assistant_confirm_run.py tests/test_assistant_tools.py tests/test_course_pack.py tests/test_private_review.py tests/test_experiment_runs.py`，最终候选 82 项通过，包含双账号隔离、撤权、旧版本隔离及失败回归。`python -m pytest -q tests/test_assistant_chat.py -k chat_migration`：2 项通过，空库与保留旧账号、评审、成功运行及同一 PNG 的 0013 副本均到唯一 head `0015_assistant_run_links`，`alembic check` 均通过。全仓 `python .work/p0qa/pytest-with-torch.py -q tests backend/mvstudy -ra --tb=short -p no:cacheprovider`：613 项通过（524.63 秒）；该本机入口使用离线 CPU PyTorch，配好依赖后可直接用 `python -m pytest -q tests backend/mvstudy` 复演。
- 前端：`npm.cmd test --prefix frontend` 48 项通过；`npm.cmd run build --prefix frontend`、`python tools/check_layout.py` 通过。
- 浏览器：`node tests/assistant_acceptance.playwright.cjs http://127.0.0.1:19046 <截图目录>`；同一命令加 `--disabled` 复验停用后兼容。Edge 1440×950、375×812 实看，使用构建后的 Vue、Nginx 1.30.8、Flask/Gunicorn、隔离 PostgreSQL 16.15、15 份自制课程、真实 CPU worker 和严格回环固定模型。首段比尾段早 3969 ms；停止后可找回已保存内容。
- 主线：未选案例 → 11 号讲义 → 确认样例 50/150 → 右半区 0 → 追问但不运行 → 确认 50/80 → 对比 → 重登续问。同一会话只入队两次。独立下载并复算 384×240 PNG：左/右/全图从 559/0/559 到 559/474/1033，新增 474、消失 0，与卡片一致。
- 故障与兼容：断流切回、删除后迟到、确认回包丢失后原动作恢复、A3 重查和直方图均通过；停用聊天模型后，旧问答、显式运行到 PNG、静态评审及授权学情仍可用。

本地验收无外发，未访问付费模型、真实部署或业务库。34 按用户要求暂缓；47 仍须等 34 完成后验收真实教学。

## 集成审查与复验

在 `51b2804` 的原验收后，快进合入审查修复 `fac3fb0`、`686dd15`、`ef124a9`。

- **Standards 六项规范：** 按实时权限和实际来源过滤历史与摘要；首问/标题数据库故障回滚并返回 503，日志只记异常类型；G2–G5 业务移入命名用例，HTTP 保留身份、解析及响应适配；两入口复用实验域的 A3 轮询、状态与产物预览；SSE 契约补齐 `measure_run`、`compare_runs`；G3 单域测试归助教域，跨域验收留在根测试目录。
- **五项维护建议：** 合并 E1 补发、共用工具名称/链接/可见条件、即时跨字段提示归实验域、共用会话清理、将各工具执行及其结果转换归于同一分支。A1 响应与 A2 校验保持原合同；即时提示仅用于 A1 返回的匹配算法及字段。
- **Spec 六项：** （A1）按类估算 token 并仅记录用量，模型输入压缩直方图而 G5 保留原 256 档；（A2）有明确知识缺口时才推荐先修课，Canny 主课的梯度幅值指向实际讲授的 06 Sobel；（B1）移除未被产品调用的 POST `{input_file_id}` 形态，保留 C1 样图、F1 自选图及跨属主拒绝；（C1）旧回答/摘要由仍能外发已撤销的合成资料改为逐次核验目的服务、类别与 C1 权限，G2 本地正文仍可读；（C2）首个运行后由整体截断改为按来源过滤，关闭指标许可后重登仍能带入新纠正而不重传旧实测；（C3）G4 普通回答由 201 改为 404，错案返回 400，真实提案仍支持确认和同键恢复。故障红测还复现了首问/标题出现在 Flask 日志，以及旧推荐给已掌握前置知识的学生附不必要辅课、拒收结构化先修意图；修复后复验通过。
- **后端与迁移：** 隔离环境中间候选相关回归 85 项通过；全仓 `python -m pytest -q tests backend/mvstudy` 等价离线入口 624 项通过，该进程在撤回临时 A1 字段前启动。最终保留原 A1，定向 10 项通过（15 份课程 A1、A2 原错误、错案/跨属主、同键并发、旧 G1 和实验 API）；集成分支 `python -m pytest --collect-only -q tests backend/mvstudy -p no:cacheprovider` 收集到 624 项。空库及含旧数据的 0013、0014、0015 升级用例通过，浏览器验收副本也到唯一 head `0016_assistant_sources`，`alembic check` 无差异。
- **前端与浏览器：** `npm.cmd test --prefix frontend` 49 项通过；`npm.cmd run build --prefix frontend` 和 `python tools/check_layout.py` 通过。46 专用 Nginx/Gunicorn、隔离 PG16、真实 CPU worker 和固定模型下，沿用上方命令在 Edge 以 1440×950、375×812 复测；首段早于尾段 3950 ms，主线只入队两次。独立复算 384×240 PNG 左/右/全图仍为 559/0/559 → 559/474/1033（新增 474、消失 0）；停止/断流、回包丢失恢复及直方图通过。加 `--disabled` 复验旧工具，独立实验页可恢复同一运行、下载并带原筛选返回。

本轮验收仍限本地固定模型。34 维持暂缓；47 仍受 34 阻塞。
