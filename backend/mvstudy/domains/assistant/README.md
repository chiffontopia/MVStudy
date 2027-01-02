# 智能助教

登录打开 `/assistant` 即可进入聊天。会话只归本人；课程依据、实验必须确认的方案、真实产物和本地统计各有独立入口。[G2～G5 接口](../../../../docs/interfaces.md#智能助教-p0-增量) · [本地六步验收](#本地六步验收46) · [失败恢复与禁用](#失败恢复与禁用)。

从聊天的「工具」菜单进入课程问答、运行、代码评审、班级学情。已有 `tab=ask/run/review/stats` 深链及独立 `/reviews` 保持原入口和权限；旧工具的显式操作不依赖聊天模型。

## 助教的五种工具与服务状态（G1、H1）

带登录后的 Bearer 凭证向 `POST /api/assistant/turns` 发送一句 `message`，把页面上选好的对象作为独立字段传入。例如，使用 2 号自制案例种子时：

```json
{"message":"高阈值负责什么？","case_id":"demo-edge","version":1}
```

有依据时返回 `intent: "question"`、`state: "completed"`，可据 `result.citations` 中的材料编号和位置回到原版讲义。若页面已选定问答，在同一请求加上 `"intent":"question"` 即可跳过模型。**五种操作都支持显式入口。**

## 自然语言配置与输入输出

确认可外发的内容和费用额度后，仅在 Web 服务中配置以下环境变量，重启 Flask 生效。不要把凭据放入前端、仓库或 worker。

- `ASSISTANT_API_ENDPOINT`：兼容 Chat Completions 的 HTTPS 基址，包括供应方要求的版本路径（如 `/v1`），不含 `/chat/completions`、账号或查询参数。本机回环地址可用 HTTP。
- `ASSISTANT_API_KEY`：该服务签发的密钥。
- `ASSISTANT_MODEL`：该服务上支持函数工具选择的模型名。

省略 `intent` 时，SDK 发送[实际系统提示词 `ROUTING_PROMPT` 和工具定义](turns.py)，用户消息仅为 `message` 原文。要求模型只选一个工具，参数为 `{}`。例如，原理问题预期得到 `{"name":"ask_course","arguments":"{}"}`，不是答案。G1 每回合最多一次模型请求，不重试、不跟随重定向。缺配置或服务不可用时返回 503 `service_unavailable`；无法判断意图时返回 400 `unsupported_intent`，应让用户明确选择操作。

| intent → 工具 | 页面选择（不交给模型） | 原接口给出的证据 |
|---|---|---|
| `question` → `ask_course` | `case_id`、整数 `version`；可附本人所属 `class_id` | Q1 将原话作为 `question`，返回 `answer` 和带 `material_id`、`locator` 的 `citations`；无依据为 `insufficient_evidence` 和空引用 |
| `run` → `run_algorithm` | `case_id`、`version`、`algorithm_id`、字符串 `algorithm_version`、`input_file_id`、对象 `params`；可附 `class_id` | A2 返回 `run_id` 与排队状态 |
| `run_status` → `get_run` | `run_id` | A3 返回进度、产物或失败原因 |
| `review` → `review_submission` | 只传选定版本的 `submission_id`、`file_id` | 任课教师须有 `grade.write`。R1 在本地静态评审，返回 `review_id`、文件、行号、规则与建议，不执行作业 |
| `analytics` → `class_summary` | `class_id`、带时区的 `from` 和 `to`，左闭右开 | E2 先核对 `analytics.read` 与身份范围，限本班任课教师或获权管理员。返回 `as_of`、实验应交与已交的学生–任务对数、完成率、终态运行成功率、高频问题和成绩分档 |

缺项返回 `state:"needs_input"`、`missing` 和提示，不调用目标工具。提交成功为 `submitted`，其余工具完成为 `completed`，`result` 直接使用[原接口响应](../../../../docs/interfaces.md)。`ask_course` 和 `POST /api/questions` 共用 Q1，按当前身份筛选 C1 可见材料，在指定版本内做本地文本检索。图像讲解另属 31 号：不可读的 `file_id` 返回 404，可读但尚无图像服务时返回 503。

Q1 只引用 notebook 的单元格源码，不引用执行输出。损坏的 notebook 或无法解码的材料不参与检索；已登记文件在私有卷中丢失时返回 503，不能据此断言课程没有相关依据。

## 从助教提交并查回实验

按[实验启动说明](../experiments/COURSE_ALGORITHMS.md#启动)升级到 Alembic head，启动正式 Web 和独立 worker。两者共用数据库和 F1 私有卷。用户需要 `case.read`，提交另需 `run.create`。开发种子的学生和教师默认没有提交权限，可由管理员在角色权限页授权。

1. 带登录后的 Bearer 凭证，向 `POST /api/assistant/turns` 发送下例。换成实际发布并绑定了 `edge/1` 的案例和版本。已选图片但没选算法时，助教从 A1 提示这个版本可用的算法，不代选。

   ```json
   {"message":"运行边缘检测","intent":"run","case_id":"edge-case","version":1,"algorithm_id":"edge","algorithm_version":"1","params":{"low":50,"high":150}}
   ```

2. 返回 `state:"needs_input"`、`missing:["input_file_id"]`，此时没有入队。用 `POST /api/files` 上传本人图片，将返回的 `file_id` 作为 `input_file_id` 加到**原请求**，再发送一次。收到 `state:"submitted"` 后保存 `result.run_id`。使用算法默认参数时传 `"params":{}`。
3. 仍向 G1 发送 `{"message":"进度如何？","intent":"run_status","run_id":"实际编号"}`。`state:"completed"` 代表查询完成；看 `result.status` 区分 `queued / running / succeeded / failed`。成功后用 `GET /api/files/{file_id}` 下载 `result.outputs` 中的产物。失败时直接显示 A3 的 `result.error.message`，重查不会再次入队。

## H1 服务状态

- `GET /api/health` 只返回 `{"status":"ok"}`，即使携带令牌也不查库。它不代表实验可执行。
- `GET /api/admin/health` 需要管理员角色和 `admin.health`。已有库升级后，在「角色权限 → 管理员」勾选并保存，迁移不自动提权。未登录 401，权限不足 403。
- 详情列出 `database`、`runner`。数据库与调度器正常时为 200 `ok`。若调度器没有持有本库的会话锁或探测异常，为 200 `degraded`，`runner` 为 `down`。检查 worker 是否连到同一数据库；持有锁不代表每个算法或权重就绪，具体版本查 A1。身份库或助教表不可用时返回 503 `down`，错误码 `service_unavailable`。

## 复测

在仓库根目录，以 Python 3.12 运行固定模型测试：

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python -X utf8 -m pip install -r backend/requirements.txt
$env:PYTHONPATH = "backend"
.venv/Scripts/python -m pytest backend/mvstudy/domains/assistant -q
.venv/Scripts/python tools/check_layout.py
```

域内测试替代 SDK 的 `Model`。跨域测试另用本机回环 HTTP 固定响应，验证真实 SDK 发出的请求和五个工具的返回值。将 `TEST_DATABASE_URL` 指向专用 PostgreSQL 16 测试库；测试在独立 schema 和临时文件卷运行真实算法。以下命令不需要模型密钥，不访问真实模型。

```powershell
.venv/Scripts/python -m pytest -q tests/test_assistant_tools.py tests/test_analytics_snapshot.py
.venv/Scripts/python -m pytest -q tests/test_experiment_runs.py -k "assistant or health"
```

[六回合场景](../../../../tests/test_assistant_tools.py)和[固定、真实模型分开的验收记录](../../../../.scratch/mvstudy/issues/28-all-tools.md)可供复查。重新向供应方发请求前，需重新确认额度与可发送的内容。

### G3 课程发现和只读查证（39–40）

课程摘录与自动推荐的许可分开。获准后，在 G3 的模型配置之外设置 `ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED=1` 与 `ASSISTANT_CHAT_DISCOVERY_ENABLED=1`。未选案例时，助教从获准的上下文和可见版本词典识别知识点；显式选定的案例仍按所选版本取材。两项默认关闭，不影响 G1。A1 事实（公开算法显示名、是否部署）需要另设 `ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED=1`；只有指定案例或获准发现出的案例可查。需独立确认目的服务和费用上限。算法已部署不表示 worker 在线或当前账号有运行权限。

若服务只获准收取当前草稿的字段和参数，设 `ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED=1`、保持 `ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED=0`，助教仍可提出修改，部署状态留在本地。参数开关显式设为 `0` 可单独撤销；未设置时沿用旧算法事实开关。历史与摘要按两类来源分别复核；旧记录不能区分两类来源时，两类都获准才重发。

实验完成后，04、08、10、11 的卡片会用原分辨率 PNG 显示本地统计。点「分析结果」或问「右半区有多少边缘像素」之前，无须启用模型或外发任何数据。若已获准向 G3 服务发送像素计数、比例与直方图，再设置 `ASSISTANT_CHAT_MEASUREMENTS_ENABLED=1`；运行号、文件号、原始像素、回执和实验实参不随测量结果发送。关闭开关后，旧实测及其派生内容不再出站；卡片、私有聊天及符合当前许可的新提问与纠正照常使用。浏览器刷新后，有权读取的产物可重新测量，输入统计仅在有效回执与原图均可用时显示。

比较两次结果时，在同一会话的两张成功运行卡片上点「加入对比」，先选的是 A（基准），再选 B。点「查看对比」就能并排检查原图、范围和实测差异，交换 A/B 会交换新增与消失。可继续问「对比这两次右半区」；对话用相同 A/B，指标外发遵循同一开关。不同语义、极性或无法核实相同输入时，只分别查看，不按白像素多少评优。若需继续实验，从卡片新建方案再核对确认；比较本身不会创建运行。

单主 Agent 用同一次非流式请求完成语义映射和工具选择，无须工具协议兼容；SDK 决策和最终生成均禁用工具及 tracing。服务端整批校验后，才以当前身份执行只读操作：`find_cases` 推荐课程、`read_course` 查讲义或练习、`list_algorithms` 查 A1、`measure_run` 实测一项、`compare_runs` 比较两项。每轮最多 2 次决策、6 次逻辑调用及 1 次流式教学回答；独立摘要仍计入同一 60 秒。有足够依据、无新依据、无剩余额度时停止；澄清由服务端直接给出，不额外调用工具或模型。批次拒绝或失败不会自动重试。

G3 的实际查证沿用 E1 的 `tool.finished` 与现有待发队列；到达 E1 的只有最少元数据，恢复只补发事件，不重做工具。不写 Q1 提问、实验、评审或学情业务结果。SSE 逐步显示工具开始与安全状态，正文与真实课程引用随后到达；历史不保存工具流和原始证据。关闭 A1 外发许可时，显式案例仍照原规则读取摘录。

本地复测：`python -m pytest -q tests/test_assistant_guided_tools.py`。浏览器沿用下文的回环预览与隔离库，先安装课程包并用本地 worker 注册 A1 可用项，再运行 `python tests/assistant_discovery_fixture.py 19440 compare`。设置回环模型和上述三项许可后，用 `node tests/assistant_guided_tools.playwright.cjs <回环地址> <截图目录>` 检查先显示查证进度，再显示正文和课程依据。

校对课程新版时，对照[知识清单](../../../../docs/task-06-knowledge-map-v1.md)更新 [结构化画像](knowledge_map_v1.json)的版本、关系与可引用讲义/练习定位。只有源码位置的关系保留在画像供双向校对，不作为讲义摘录推荐。

## 宿主装配边界

`mvstudy.domains.assistant.create_assistant_blueprint` 供正式宿主注册，不能挂到匿名的 review demo：

- `actor_provider`：每次请求从服务端当前登录态取得 actor；未登录返回 `None`。请求体不能设置身份。权限与资源归属由能力提供方逐次核对。
- `tools`：正式宿主绑定[五个提供方 `ASSISTANT_TOOLS`](providers.py) 和只用于补选的 `run_catalog`。同步数据库工作在线程内使用独立会话，按回合剩余时间限制 SQL 等待并在提交前检查截止时间。
- `model`：支持注入固定的 Agents SDK Model；正式宿主仅在需要分类时用上面的环境配置建立客户端，回合结束即关闭。

## 运行与失败语义

- `timeout_s` 默认 30 秒，覆盖模型与工具的整个回合。提供方需遵守异步取消；超时为 503 `service_unavailable`，不会自动重试有副作用的调用。
- 提供方适配层可抛 `AssistantError(code, message, status)` 保留目标接口的 400/403/404 等错误；未知异常只返回通用 503，不暴露内部错误文本。
- G1 检查字段名、类型、必填与工具白名单。算法自己的 JSON Schema、版本绑定、阈值关系和资源授权由 A1/A2 提供方验证（22 号真实接入）；G1 不复制 Canny 业务规则。
- 模型只选择工具。对象标识、图片、算法版本和参数只取请求中的已有选择；问答内容只取用户原问题。模型补造的值不会进入提供方。未选图片返回 `needs_input` 和“请选择图片”；续答需带回已有选择。
- SDK 工具回调只收集选择；整批选择校验通过后才调用提供方。同批完全重复只调用一次，矛盾工具或参数整批拒绝，不会产生隐藏运行。跨 HTTP 重试不承诺幂等；超时后若提供方已受理，后续需按真实运行记录核对，不应盲目再次提交。
- 工具结果直接返回，不再经模型改写；模型自己生成的结果文本不会成为 G1 结果。SDK tracing 被关闭，避免隐式发送调用内容。
- 每次实际调用产生一条 `tool.finished`，追问不计。查到一次失败的运行仍是成功查询；算法终态只由 3 号写 `run.finished`。提问只由 Q1 写一次 `question.answered`，工具事件不计入高频问题。只有授权成功的结果才关联运行编号；入队成功时另带已验证的案例版本和可选班级。不写正文、源码、图片、模型输入或参数。
- A2 入队和 `pending_tool_events` 同事务提交。每次实际调用结束后，在回合剩余时间内尝试投递最多 100 条（补发预算上限 1 秒）。成功即移除待发项，超时或失败保留原编号和发生时间，下次调用自动补发。恢复后可查询一次本人运行触发补发，无需重新提交。退回 0010 前应先补发所有待发事件，再暂停新请求；有积压时迁移拒绝降级。
- H1 探测和 E1 补发异常在服务端记录异常类型、可用的 SQLSTATE 及相关事件编号，不记录异常正文、连接串或查询参数。

## 自由文本的披露边界

- 模型接收的是 `message` 原文。请把对象编号放在独立字段里，正文不要写入账号、编号、源码或其他未获准外发的信息。结构化字段、文件和工具结果留在本地。
- 中英文教学问题、括号、引号、冒号、空行、多句及公式保持原样；例如 `Explain Canny (edge detection)`、`What is a shell command?`、`y = x + 1`。提及函数、代码或脚本的原理讨论不会仅因术语被拒绝。句子整体交模型，未压缩成关键词。
- `source/before/after` 源材料通道始终在模型及 Q1 之前拒绝。对误粘贴到 message 的材料，逐行识别围栏、差异头、Python 语句/调用、残缺声明及常见的 C、Java、JavaScript 声明；带说明前缀的材料也提示本地评审。明确要求执行脚本或命令的请求返回 `unsupported_intent`，不因模型选择白名单运行而放行。显式 intent 遵守同一检查。
- 本地识别只能减少误粘贴，无法区分所有公式和程序表达式。没有外发许可时使用显式操作；源码与差异始终走 7 号本地评审入口。

固定模型回归通过 G1 和真实 SDK Runner，覆盖矛盾批次零调用、重复选择只提交一次、模型捏造对象、源码/脚本零外发、普通教学问题、超时取消和逐请求身份。

## G2/G3 私有聊天（35–37）

登录后访问 `/assistant?chat=new`。不填案例即可首发；受理后会话、问题和待回答占位一并入库。每段正文先保存再推送；停止和断开只结束本轮，刷新、重登可从历史找回已保存的部分。生成总时限为 60 秒，进程中断后读会话或续发时回收逾期占位。聊天流通过带 Bearer 的 POST 读取，不经 URL 传令牌；断流不会自动重发。原工具深链仍使用 G1。

聊天外发独立于 G1，默认关闭。仅对批准外发的课程文本，由部署方显式设置 `ASSISTANT_CHAT_ENABLED=1`、`ASSISTANT_CHAT_API_ENDPOINT`（获准的 Chat Completions 基址）、`ASSISTANT_CHAT_API_KEY`、`ASSISTANT_CHAT_MODEL`。教学答案流式生成一次，输出最多 1,200 token。只有同一服务获准生成并使用历史摘要时，才另设 `ASSISTANT_CHAT_SUMMARY_ENABLED=1`；关闭后既不生成摘要，也不外发现有摘要。现有 Compose 的 API 网络仍为 internal；实网准入属于 34/47。

- 教学输入保留当前问题、最近最多 6 个经检查的完整问答对，以及获准的会话摘要。超预算先舍弃较旧的完整对；当前问题不截断。未完成、停止或失败的问答不入上下文，原始消息仍可从 G2 阅读。
- 超过 6 个已完成问答才可能产生一次独立、不流式的摘要请求，最多生成 400 token、准备限时 5 秒且计入本轮 60 秒上限。它只读取尚未汇总的较旧问答与原摘要。校验失败保留现有摘要和游标，照常回答；条件更新要求会话仍属本人、回合仍在生成、游标未前移。删除后摘要不可回写。
- 摘要区分助教讲解、学生自述、待验证误解及明确纠正，不将实验成功或听过讲解记为掌握，不写学习评级或问答事件。决策输入与最终教学分开；首批只接收已过滤的上下文、角色、可用资源别名与获准词典，补查只补充别名和查证状态。
- 输入用离线字符估算：近似每四个 ASCII 字母、数字或空白计一单位，ASCII 标点计一，常见汉字约 1.5，其余非 ASCII 约二，另计角色和消息边界。分别记录规则及工具、摘要、近期、词典、课程和实验用量、完整当前问题与预留输出；不是模型的精确 token 数，不记录正文。模型仅收紧凑直方图，卡片仍用 256 档。源码、凭据、结构化业务标识和原始工具返回不作为上下文；固定模型和回环夹具不替代真实材料授权。

使用专用 `TEST_DATABASE_URL` 与临时文件卷；以下从仓库根运行，不调用真实模型。迁移用例分别验证空库及含原有账号的 0013 升级库，并在两库执行 `alembic check`。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
python -m pytest -q tests/test_assistant_chat.py tests/test_assistant_learning_context.py tests/test_assistant_tools.py backend/mvstudy/domains/assistant
python -m alembic heads
python tools/check_layout.py
npm.cmd ci --prefix frontend
npm.cmd test --prefix frontend -- src/features/assistant src/features/review
npm.cmd run build --prefix frontend
```

前端测试工具需要 Node 22.22.2+（22 系列）或 Node 24.15+（24 系列）。测试通过已登录路由、Vue 可见交互和本机模型替身验证；替身只能由测试宿主注入，不会在正式环境兜底。

### 实际代理与浏览器复测

使用隔离的 PostgreSQL 16 数据库和文件目录，升级至 head、写入开发种子后，只在本地启动 [OpenAI 兼容流式夹具](../../../../tests/assistant_stream_fixture.py)。夹具和 API 在同一网络命名空间内（夹具只监听 `127.0.0.1:19436`）；仅此 QA API 设置 `ASSISTANT_CHAT_ENABLED=1`、`ASSISTANT_CHAT_MODEL=local-fixture`、`ASSISTANT_CHAT_API_KEY=fixture-only` 和 `ASSISTANT_CHAT_API_ENDPOINT=http://127.0.0.1:19436/v1`。沿用 Gunicorn（4 threads、90 秒 worker timeout）及实际 [Nginx 配置](../../../../deploy/nginx.conf)；代理网络中的 API 别名为 `api:8000`，浏览器使用代理上的已构建前端。直连 API、代理端口都只发布到回环地址。

设置 `QA_STUDENT` 为隔离种子账号 `s01` 的密码，`PLAYWRIGHT_MODULE` 可指向已有 Playwright 安装；默认调用 Edge，可用 `PLAYWRIGHT_CHANNEL` 指定已安装频道。给出本地 API、实际代理和截图目录：

```powershell
node tests/assistant_stream.playwright.cjs http://127.0.0.1:19136 http://127.0.0.1:19036 <截图目录>
```

### 显式案例与课程依据（38）

在案例详情点击「问助教」预选该版本；也可在输入区按条增删最多三个案例。对话重开时只显示通过 C1 重查的「当前资料」，历史引用链接不恢复。

只有部署方另外设置 `ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED=1` 时，才允许把题目匹配到的公开讲义或练习摘录发往已获准的聊天模型。引用链接由服务端从本轮实际读到的章节生成。未获准时保留案例关联，不发送摘录。

```powershell
python -m pytest -q tests/test_assistant_citations.py
node tests/assistant_citations.playwright.cjs http://127.0.0.1:19038 <截图目录>
```

浏览器检查不会调用真实模型；其中 60 秒超时场景使用正式时限。前置环境和 fixture 约定也可用于 46；综合验收需换成对应六步教学的固定上游。

## 本地六步验收（46）

用独立的 **PostgreSQL 16 库与私有文件卷**，不使用部署的业务库或供应方凭据。API 与 CPU worker 共用同一隔离库与卷。以下从仓库根执行；Python 3.12 环境安装 `backend/requirements.txt` 和[实验 worker 依赖](../experiments/COURSE_ALGORITHMS.md#启动)。`TEST_DATABASE_URL` 和旧 Task 09 用的 `TASK09_TEST_DATABASE_URL` 指向单独的可清理测试库，不指向浏览器正在用的库。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
# 先设本地专用 DATABASE_URL、FILE_STORAGE_DIR、JWT_SECRET；关闭 .env 自动导入。
$env:PYTHON_DOTENV_DISABLED = "1"
python -m alembic upgrade head
python -m alembic heads
python -m alembic check
python -m mvstudy.domains.platform.seed
python -m mvstudy.domains.cases.course_pack --owner u-t01
npm.cmd ci --prefix frontend
npm.cmd test --prefix frontend
npm.cmd run build --prefix frontend
python tools/check_layout.py
```

在隔离站点用种子管理员给「学生」角色增加 `run.create`，保留原权限。启动 `python -m mvstudy.domains.experiments.worker`，等到管理员健康检查显示 runner 正常。Web 使用正式 Flask 应用、[现行 Nginx 配置](../../../../deploy/nginx.conf)和刚生成的 `frontend/dist`，不换预览服务器以代替 Nginx。容器复演时把配置与 dist 分别只读挂载至 `/etc/nginx/conf.d/default.conf`、`/usr/share/nginx/html`，使 Nginx 能解析 `api:8000`，只把代理端口发布到 `127.0.0.1`。

在 **API 的同一网络命名空间**启动 `python tests/assistant_acceptance_fixture.py 19446`；固定上游只监听回环。只在该 API 进程显式设置：

```text
ASSISTANT_CHAT_ENABLED=1
ASSISTANT_CHAT_API_ENDPOINT=http://127.0.0.1:19446/v1
ASSISTANT_CHAT_MODEL=local-fixture
ASSISTANT_CHAT_API_KEY=fixture-only
ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED=1
ASSISTANT_CHAT_DISCOVERY_ENABLED=1
ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED=1
ASSISTANT_CHAT_MEASUREMENTS_ENABLED=1
OPENAI_AGENTS_DISABLE_TRACING=1
```

沿用 `gunicorn --bind 0.0.0.0:8000 --workers 1 --threads 4 --timeout 90 'mvstudy.app:create_app()'`，API 不发布到外网。不填 G1 的模型配置。浏览器终端设置 `QA_STUDENT` 为隔离种子 `s01/s02` 的密码，`P0QA_PYTHON` 指向装有 Pillow 的 Python，`PLAYWRIGHT_MODULE` 指向已安装的 Playwright（默认用本机 Edge，可设 `PLAYWRIGHT_CHANNEL`）。

```powershell
node tests/assistant_acceptance.playwright.cjs http://127.0.0.1:19046 .work/p0-acceptance-screens
python -m pytest -q tests/test_assistant_chat.py -k chat_migration
python -m pytest -q tests backend/mvstudy
```

主场景同一会话严格只入队两次。核对下载的 384×240 PNG：阈值 50/150 → 50/80 后，左/右/全图的白边缘数 559/0/559 → 559/474/1033，新增 474、消失 0。迁移用例对空库运行全迁移；再在独立的 0013 副本里先登录、保存评审、完成真实运行并下载 PNG，升级到唯一 head `0016_assistant_sources` 后创建新的 Flask 应用实例，重新登录并读同一记录与 PNG。另运行 `python -m pytest -q tests/test_assistant_confirm_run.py -k upgrade` 核对 0014/0015 会话正文与旧关联，以及未知来源旧材料不上送。各次升级均执行 `alembic check`。

浏览器故障场景另走独立会话；回包丢失、A3 重查与直方图用另一学生，不改变主会话的两次运行。检查完整图表和数值须等待授权图片取回；直方图的 0 和 255 档各为 3,200 像素。固定上游要求收到实际课程摘录、运行证据和重登恢复的上下文，其话术仅用于本地链路校验。真实模型与真实部署另按 34、47 验收。

### 失败恢复与禁用

| 看到什么 | 怎么继续 |
|---|---|
| 回答中断、已停止或上游失败 | 重开会话查看已保存部分，手动继续提问。半条回答不会作为教学上下文；不会自动重发。 |
| 确认回包丢失 | 先「核对原方案」。若仍不确定，用「再次确认原方案」复用同一动作；不要新建运行来猜结果。 |
| 状态不可用、实验失败或切走 | 「重查状态」只查 A3 原运行；切回原会话可重新取状态和产物。失败原因以 A3 为准，确需重跑才新建方案、核对后确认。停止回答或删除会话不会取消已有运行。 |
| 重登后不能归因 | 旧 PNG 仍可按权限分别看，未保存的草稿和短期回执不恢复，不能用默认值补旧参数。 |

需要停用新模型时，只在 API 将 `ASSISTANT_CHAT_ENABLED=0`、移除新聊天模型配置后重启。保留现有迁移、F1 文件卷、G2 私有历史和 worker；G5 本地卡片与原工具继续按权限工作。若只撤销某类外发数据的授权，关掉对应开关再重启。近期与摘要按本轮目的服务、数据类别及可见课程重新准入；被拒的旧回答、摘要及派生内容不再送模型，G2 本地历史不删，同会话可以继续安全提问。禁用复测时另设隔离种子的 `QA_TEACHER`，运行同一浏览器命令加 `--disabled`；预期新自然语言回答不可用，旧问答、显式运行、静态评审和授权学情可用。
