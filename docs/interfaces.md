# 接口清单｜提供方、消费方和联调样例

[开工索引](development.md) · [数据库字段和枚举](database.md)。以下为 **v1.0 目标契约**；7 号原型差异见 [7 号 Spec](task-07-spec.md)。同一进程可直接调用同名业务能力；HTTP 面只暴露给有权使用它的入口。

## 通用读法

所有 HTTP 路径加前缀 `/api`。表中对象是联调用例的简写（字符串用引号，正文已命名的对象用大写名引用）；字段类型、取值和关系按字典。GET 的输入在路径或查询参数，其余为 JSON；文件上传单独走 multipart。列表返回 `{items:[...]}`，无内容返回空数组。除登录与最小存活探针外，每次请求都从当前登录态取得身份。班级范围取当前关系，文件按实际关联资源再次授权。

| 共通响应 | 示例及使用场景 |
|---|---|
| 200 / 201 / 202 | 查询或更新成功 / 创建资源 / 已受理异步运行。创建时返回服务端编号。 |
| 400 / 409 / 413 | `{"error":{"code":"invalid_params","message":"低阈值应小于高阈值。"}}`；表内其他错误码沿用这个结构；409 表示当前状态冲突，413 表示体积超限。 |
| 401 / 403 / 404 | `unauthenticated`：请登录；`forbidden`：无功能权限；`not_found`：指定私有资源不存在或不在可读范围。 |
| 503 | `service_unavailable`：调用服务暂不可用；界面保留输入并提供重试。已受理的运行失败用运行终态返回。 |

**类型与缺省：** `*_id`、算法版本、枚举、名称和说明为字符串；案例 version、revision、计数和毫秒耗时为整数；score 与比例是数值；时间为带时区的 ISO 8601 字符串。数组为空用 []；可空值用 null；写接口只接收列出的可写字段，身份、状态和时间由服务端设置（事件发生时间由生产方设置）。POST 默认字段按数据库字典；PATCH 只更新传入的可写键。

### 身份、管理和文件｜1 号提供
| 键 · 方法/路径 | 调用方、权限与输入 | 成功示例 | 失败示例 |
|---|---|---|---|
| U1 POST /login | 登录页，login/password | 200 {access_token:"…"}；后续用 Bearer 凭证 | 401 invalid_credentials |
| U2 GET /me | 各模块，已登录；无入参 | {user_id:"u1",display_name:"李同学",role_id:"student",permissions:["case.read"],classes:[{class_id:"c1",relation:"student"}]} | 401 unauthenticated（含账号停用） |
| U3 GET /admin/users；POST /admin/users；PATCH /admin/users/{user_id} | 管理员；查询或创建 login/display_name/password/role_id，更新 display_name/role_id/enabled | 列表 items 或单个 {user_id:"u1",login:"s01",display_name:"李同学",role_id:"student",enabled:true}；创建 201 | 409 login_taken；403 forbidden |
| U4 GET /admin/roles；POST /admin/roles；PATCH /admin/roles/{role_id} | 管理员；创建 role_id/name/permissions 或修改 name/permissions | 角色数组包装在 items 或单个 {role_id:"teacher",name:"教师",permissions:["grade.write"]} | 400 invalid_permission；409 role_exists |
| U5 GET /classes/{class_id}/members | 4 发布名单、8、管理页；仅管理权限或所教班级，按 relation 筛选 | {items:[{user_id:"u1",display_name:"李同学",relation:"student"}]} | 404 not_found |
| F1 POST /files；GET /files/{file_id} | 2/3/9 上传 multipart 的 file；读者按资源授权下载。3 的产物、9 的解包文本可经同一内部存取函数写入 | 201 {file_id:"f1",name:"main.py",media_type:"text/x-python",byte_size:84}；GET 返回内容流，下载使用安全文件名 | 413 payload_too_large；404 not_found |

**P1 · GET /home（1 号提供给三类首页）。** 无请求体；凭当前用户返回对应角色的指标。学生示例：{role_id:"student",case_count:15,assignment_count:3,to_submit:1}（只计本人应交任务）；教师增加 pending_grades、active_students（所教班级、近 7 日有学习事件的去重学生）；管理员返回 user_count、case_count、running_runs、open_assignments，运行状态另读 H1。计数的 case_count 取可见案例，open_assignments 取已发布且未截止的任务；无活动为 0。失败：401 unauthenticated。个人任务由 T2 读取，班级完成率、成绩和高频问题由 E2 提供。

### 案例和算法｜2、3 号提供
| 键 · 方法/路径 | 调用方、权限与输入 | 成功示例 | 失败示例 |
|---|---|---|---|
| C1 GET /cases；GET /cases/{case_id}/versions/{version} | case.read；列表筛 q/category/level；详情指定版 | 列表 items 含 case_id/version/title/category/level；详情另含 current_version、can_publish（教师或有 case.write）、description、materials:[{material_id:"m1",kind:"lecture",file_id:"f1",title:"原理"}]、algorithms:[{algorithm_id:"edge",algorithm_version:"1"}] | 404 not_found |
| C1 GET /cases/{case_id}/versions/{version}/materials/{material_id} | case.read；只取该版可见的材料，staff 另需教师角色或 case.write | available、format、章节或正文等；不超过 1 MiB 的 PNG 数据样图在 binary 结果附 png_base64，可预览、下载或作为本人 F1 上传。其他二进制不内嵌 | 404 not_found（含越权、错版）；缺件返回 available=false |
| C2 POST /cases；POST /cases/{case_id}/versions | 案例维护权限；title/category/level/description、materials:[{kind,file_id,title,visibility}]、algorithms:[{algorithm_id,algorithm_version}]；修订可附正整数 base_version（网页传入编辑时的版本）；2 写，3/4/5 引用 | 201 {case_id:"edge-case",version:1}；修订产生下一版本 | 400 unknown_algorithm / invalid_material；409 stale_case_version（基于旧版） |
| A1 GET /algorithms | 3 提供给 2/6 和实验页；已授权用户，可按 case_id/version 筛 | {items:[{algorithm_id:"edge",algorithm_version:"1",name:"边缘检测",input_schema:{…},output_schema:{…},timeout_s:30}]} | 404 not_found（指定案例版本不可见） |
| A2 POST /runs | 实验页、6；有 case.read 和 run.create。{case_id:"edge-case",version:1,algorithm_id:"edge",algorithm_version:"1",input_file_id:"img1",params:{low:50,high:150}}，课堂情境可附本人所属的 class_id | 202 {run_id:"r1",status:"queued"} | 400 invalid_params；404 not_found（文件、班级或绑定）；413 payload_too_large；503 service_unavailable（未部署） |
| A3 GET /runs/{run_id}；GET /runs | 实验页、6；按当前账号取单条或个人记录，列表可筛案例版本 | {run_id:"r1",status:"succeeded",outputs:[{file_id:"out1",label:"边缘图"}],elapsed_ms:320,error:null}；列表 items 同型 | 404 not_found；超时查询仍为 200，status:"failed",outputs:[],error:{code:"timeout",message:"运行超时"} |

A1 和 A3 需要 `case.read`。案例筛选必须同时传 `case_id`、`version`。C2 可以绑定已登记、尚未部署的版本；A1 的 `items` 只给可运行版本，筛选案例时另以可选的 `unavailable:[{algorithm_id,algorithm_version,name}]` 标明未部署项。没有绑定的阅读版返回空清单。每项的 `param_constraints` 可用于即时表单反馈：`{kind,field,message,other?}`；`gt` 要求 field 大于 other，`lte` 要求 field 不大于 other，`odd` 要求 field 是奇数。A2 最终校验。

A3 在 queued/running 时 outputs=[]、elapsed_ms=null、error=null；成功后经 F1 取产物。实验页的 `GET /runs/{run_id}/outputs/{file_id}` 还会检查文件确属该运行。input_schema 采用 JSON Schema 描述输入文件及 params；3 号负责参数间限制和版本校验。这里的 edge/1 是水平梯度双阈值样例；各算法以实际登记值为准。

**算法目录样例（A1.items 中的一项）：** 3 号交这份定义后，实验页据此画出两个输入框，6 号据此校验工具参数。下例的 `input_schema.properties.params` 与 A2 的 `params` 对应，服务端还校验图片实际内容及 low < high。

```json
{"algorithm_id":"edge","algorithm_version":"1","name":"边缘检测",
 "input_schema":{"type":"object","required":["input_file_id","params"],"properties":{
   "input_file_id":{"type":"string","description":"获准读取的 PNG 或 JPEG 文件编号"},
   "params":{"type":"object","additionalProperties":false,"properties":{
     "low":{"type":"integer","minimum":0,"maximum":255,"default":50},
     "high":{"type":"integer","minimum":0,"maximum":255,"default":150}}}}},
 "output_schema":{"type":"array","items":{"type":"object","required":["file_id","label"],"properties":{"file_id":{"type":"string"},"label":{"type":"string"}}}},
 "timeout_s":30}
```

### 教学任务、提交、批改｜4、9 号提供
| 键 · 方法/路径 | 调用方、权限与输入 | 成功示例 | 失败示例 |
|---|---|---|---|
| T1 POST /assignments | 4；所教班级教师提交 class_id/case_id/version/kind/title/instructions/due_at；可附本版 reference_file_id、allow_late（默认 false）、allow_resubmit_after_grade（默认 true） | 201 {assignment_id:"a1",recipient_count:4}；按发布时名单生成应交记录 | 400 invalid_params / invalid_deadline / invalid_reference；404 not_found |
| T1 PATCH /assignments/{assignment_id} | 4；仍任教且有 grade.write 的原发布教师，可修改 title/instructions/due_at/allow_late/allow_resubmit_after_grade。变更截止时间必须晚于当前时间并带时区；其他字段不变 | 200 返回 T2 详情；保留应交名单、历次提交与评分 | 400 invalid_params / invalid_deadline；403 forbidden（同班非发布人）；404 not_found（非任教班） |
| T2 GET /assignments；GET /assignments/{assignment_id} | 4 提供给 4/9；学生仅在读班级中本人被分配的任务，教师详情限任教班级；教师列表默认本人发布，scope=teaching 扩至任教班级所有已发布任务，可按 class_id 过滤 | 单条 {assignment_id:"a1",class_id:"c1",case_id:"edge-case",version:1,kind:"experiment",title:"边缘实验",instructions:"交源码及结果图",due_at:"2026-12-01T12:00:00Z",allow_late:false,allow_resubmit_after_grade:true}；列表 items 同型。教师另见 can_edit，详情另含 reference_file_id | 404 not_found |
| S1 POST /assignments/{assignment_id}/submissions | 9；名单内本人，已上传附件 {files:[{file_id:"f1",kind:"code"}],note:"我的实验"}；截止后须允许补交，最新提交已批（含 0 分）还须允许批改后重交 | 201 {submission_id:"s2",assignment_id:"a1",revision:2,submitted_at:"2026-11-21T10:00:00Z"} | 409 deadline_passed / resubmit_after_grade_forbidden；400 invalid_files；404 not_found |
| S2 GET /assignments/{assignment_id}/submissions；GET /submissions/{submission_id} | 9 提供给 4/7/9；本人或该班授权教师；学生列表为本人历史，教师可按 student_id 筛选 | 详情 {submission_id:"s2",assignment_id:"a1",student_id:"u1",revision:2,note:"我的实验",submitted_at:"2026-11-21T10:00:00Z",files:[{file_id:"f1",name:"main.py",kind:"code",language:"python",encoding:"utf-8",byte_size:84,parent_file_id:null}]}；列表 items 同型 | 404 not_found |
| S3 服务函数 read_submission_text(actor,submission_id,file_id) | 9 提供给 7；每次核对当前权限及归属，在已选版本读取有限文本 | {file_id:"f1",name:"main.py",language:"python",encoding:"utf-8",source:"x = 1"} | 404 not_found；400 unsupported_encoding；413 payload_too_large |
| T3 GET /assignments/{assignment_id}/gradebook | 4；教师按应交名单批改和查看成绩 | {items:[{student_id:"u1",submission_id:"s2",revision:2,status:"pending",score:null,comment:null}]}；未交 missing、已批 graded | 404 not_found |
| T4 PUT /submissions/{submission_id}/grade；GET /submissions/{submission_id}/grade | 4 提供；教师写 {score:0,comment:"请补实验说明"}；教师或本人读指定版本 | {submission_id:"s2",status:"graded",score:0,comment:"请补实验说明"}；待批 GET 为 pending，score/comment=null | 400 invalid_score；404 not_found；409 stale_submission（教师保存前已有新版本） |

**4 → 9 → 7 的共用样例：** a1 分配给 u1，参考文件 ref1 属于 a1 固定的案例版本。u1 第一次交 s1，重交得到 s2，后者含 f1。教师从 T3 选 s2，S2 列出 f1，随后按下例请求。故意把 s1 和只属于 s2 的 f1 配在一起，预期 404。

```json
{"submission_id":"s2","file_id":"f1","reference_file_id":"ref1"}
```

以上是 R3 的作业模式；同一文件做 R1 时只传 submission_id 和 file_id。若 ref1 内容为 `x=1`、f1 为 `x=2`，则 R3 预期 added=1、removed=1、truncated=false。教师评分始终通过 T4 写入选定提交版本。

S1 的 code/archive/image 对应源码、代码包、截图。9 号保存提交和可评审文件映射后才返回成功。教师从 T3 取 submission_id、从 S2 选 file_id 进入评审；参考文件由 T2 取得，7 号校验任务绑定及材料权限后读取。详情中的代码来源只在本地服务间传递。

### 知识问答、路由与运行配置｜5、6 号提供
| 键 · 方法/路径 | 调用方、权限与输入 | 成功示例 | 失败示例 |
|---|---|---|---|
| Q1 POST /questions | 5 提供给学⑧、师⑨、独⑥及 6；问题 {question:"高阈值的作用？",case_id:"edge-case",version:1}，可附班级 class_id；图像理解阶段可附可读 file_id | {status:"answered",answer:"…",citations:[{material_id:"m1",locator:"参数设置/第2段"}]}；无依据为 insufficient_evidence，说明写入 answer，citations:[] | 400 empty_question；404 not_found；503 service_unavailable |
| G1 POST /assistant/turns | 6 提供给师⑨、独⑦及自由对话；{message:"运行边缘检测",case_id:"edge-case",version:1}，按需附 input_file_id/algorithm_id/algorithm_version/params 或 run_id、submission_id/file_id、class_id/from/to；显式入口可传 intent | {intent:"run",state:"submitted",result:{run_id:"r1",status:"queued"}}；缺图为 {intent:"run",state:"needs_input",missing:["input_file_id"],message:"请选择图片"} | 400 unsupported_intent；404 not_found；503 service_unavailable |
| H1 GET /health；GET /admin/health | 6 汇总，1 号首页读；前者仅存活，后者需管理员角色及 admin.health 权限 | {status:"ok"}；管理员另有 services:[{name:"database",status:"ok"},{name:"runner",status:"ok"}]；调度器离线或探测异常时整体为 degraded | 403 forbidden（详细状态）；503 service_unavailable（未就绪，status:"down"） |

**[6 号工具映射与自然语言输入输出](../backend/mvstudy/domains/assistant/README.md)：** ask_course(question,case_id,version) → Q1；run_algorithm(case_id,version,algorithm_id,algorithm_version,input_file_id,params) → A2；get_run(run_id) → A3；review_submission(submission_id,file_id) → R1；class_summary(class_id,from,to) → E2。actor 由服务端传递。G1 的 intent 为 question/run/run_status/review/analytics；除提交和追问外 state=completed，result 直接使用目标接口响应。续答时客户端带回已有选择和补齐字段。粘贴源码及源码差异直接走 7 号本地入口；自然语言评审仅传授权文件标识。H1 在平台网关汇总，原型探针留在 7 号服务内部。

### 代码静态评审｜7 号提供
| 键 · 方法/路径 | 调用方、权限与输入 | 成功示例 | 失败示例 |
|---|---|---|---|
| R1 POST /reviews | 创建者粘贴 {source:"x=1",language:"python"}（language 默认 python）；作业模式 {submission_id:"s2",file_id:"f1"}。教师页、独立页或 6 调用 | 201 Review，空建议为 findings:[] | 400 invalid_source / invalid_language / unsupported_language / invalid_json；404 not_found；413 payload_too_large |
| R2 GET /reviews/{review_id} | 同入口；粘贴仅创建者读，作业记录按原提交当前授权 | 200 同一 Review | 401 unauthenticated；404 not_found |
| R3 POST /reviews/diff | 文本 {before:"x=1",after:"x=2"} 或作业 {submission_id:"s2",file_id:"f1",reference_file_id:"ref1"}，参考为旧侧 | {status:"completed",added:1,removed:1,summary:"共 1 行新增，1 行删除。",diff:[…],truncated:false}；缺参考：no_reference，added/removed=null，diff:[]，truncated:false | 400 invalid_diff（形式混用）；404 not_found（显式参考不可读或错版）；413 payload_too_large |

**Review 对象**沿用原型供页面读取的 review_id、submission_id、language、status、dimensions、summary、findings、created_at、is_ai_assisted:false、execution_performed:false；正式版增加 file_id、rule_version。每条 finding 含 id、rule、category（potential_correctness/style）、severity（warning/info）、file、line_start、line_end、title、description、suggestion，保留原型的 confidence；行号从 1 起。差异先计算全文增删数，再截取至多 1000 行详情；替换一行按一增一删。作业模式对比可省略 reference_file_id 来取得 no_reference。独立原型的 GET /health 返回 status 和 service；权限、持久化及兼容性要求见[7 号 Spec](task-07-spec.md)。

### 学情与周报｜8 号提供
| 键 · 方法/路径 | 调用方、权限与输入 | 成功示例 | 失败示例 |
|---|---|---|---|
| E1 服务函数 record_event(event)，仅服务内部 | 3/4/5/6/9；必填 event_id/type/occurred_at/user_id/status，关联字段按字典；class_id 从已验证业务上下文取 | {event_id:"e1",inserted:true}；同编号同内容重试 inserted:false | 400 invalid_event；409 event_conflict（同编号内容不同） |
| E2 GET /classes/{class_id}/analytics | 具备 analytics.read 的任课教师（限所教班级）或获权管理员；1/6/7/8 使用。from、to 为带时区的区间端点 | {class_id:"c1",as_of:"2026-11-21T10:00:00Z",submitted_pairs:2,assigned_pairs:4,completion_rate:0.5,run_success_rate:null,top_topics:[{topic:"阈值",count:2}],weekly:[{week:"2026-11-16",submitted_pairs:2,assigned_pairs:4}],scores:[{band:"90–100",count:1}]} | 400 invalid_range；403 forbidden；404 not_found |
| E3 POST /classes/{class_id}/weekly-report | 同 E2 权限，{from,to} 指定周区间，按同一统计快照生成 | {class_id:"c1",from:"2026-11-16T00:00:00+08:00",to:"2026-11-23T00:00:00+08:00",as_of:"…",summary:"4 个应交名额中已有 2 个提交。",suggestions:["课堂再演示双阈值效果"],metrics:〈E2 响应〉} | 404 not_found；400 invalid_range |

E2、E3 和 G1 班级统计使用[同一口径](task-08-spec.md#implementation-decisions)：只统计 `[from,to)` 内发布的实验任务，按发布时应交名单计数；只计 `min(to,as_of)` 之前的提交，同一学生对同一任务重交只算一次。

E1 单一生产方：3 号 run.finished（succeeded/failed，带 run_id）；4 号 assignment.published / grade.saved（published/graded，带 assignment_id，评分另带 submission_id）；5 号 question.answered（answered/insufficient_evidence，可带 topic）；6 号 tool.finished（succeeded/failed，仅统计工具调用，附已有运行编号）；9 号 submission.created（submitted，带 assignment_id、submission_id）。同一条提问经过 Agent 和 RAG 时，高频问题只数 5 号事件。提交、成绩以业务事务为准，事件发送失败使用原 event_id 补发。

## 智能助教 P0 增量

[独立 Spec](task-06-p0-spec.md) · [字段与事务](database.md#智能助教-p0-增量) · [本地验收](../backend/mvstudy/domains/assistant/README.md#本地六步验收46)。聊天契约沿用本页 `/api`、Bearer、时间与错误约定。既有 G1 仍返回 JSON，显式工具无须会话或模型。新入口不循环调用 G1，不改其他域 HTTP 或事件口径。

### G2 私有会话

| 方法与路径 | 输入 → 成功响应 | 边界 |
|---|---|---|
| GET /assistant/conversations | 无 → items，每项含 conversation_id、title、updated_at，最近活动在前 | 只列本人，不返回摘要、他人标题或待发草稿 |
| GET /assistant/conversations/{id} | 无 → 会话基本信息、按 seq 正序的 messages（消息字段及已授权的 `action_id`、`run_id` 关联；待核对时 `run_id: null`） | 状态和图片另查 A3。对有历史案例 ID 的用户消息，另返回 C1 当前可读的 `referenced_cases: [{case_id,version,title}]`，不回传旧材料或内部摘要 |
| PATCH /assistant/conversations/{id}；DELETE 同址 | PATCH 仅 title → 更新后的基本信息；DELETE → 204 | 空白标题 400；未登录 401，他人或已删除 404。新建不单设 POST，首发走 G3 |

### G3 对话与停止

- **POST /assistant/chat**：必填随机唯一 `turn_id`、非空 `message`；续聊带 `conversation_id`。可选 `cases`（本轮用户选择的 case_id、version 对数组）、`targets`（同 G5）。`draft` 有两种输入：明确点击准备为 `{case_id,version}`，按 C1 检查后直接建立助手消息；对话传当前面板为 `{case_id,version,revision,algorithm_id,algorithm_version,params,focus?}`，未选算法时两个算法字段均为 null。`focus` 是最后编辑或建议的参数名，帮助解释“改为 80”指哪个字段。两种输入均不带图片、文件号或文件名；自然语言提案依赖聊天算法事实开关，模型只接收授权的案例别名与 A1 核验的参数，不接收实际对象编号或自由文本参数值。不收 actor、角色、历史、摘要、工具结果、任意指令字段或源码；材料和运行由服务端重取。首发仅在校验通过后建会话。重发同一回合不启动第二次生成；本人重复键返回 409 并给可恢复的会话编号；不同属主不透露编号。已有活动回合另发返回 409。
- **响应**：200 `text/event-stream`，浏览器用带 Bearer 的 POST 流读取。每条事件含 conversation_id、turn_id、助手 message_id 和流内递增 seq（不是数据库消息序号）。`turn.started` → 零或多条过程事件 → 唯一终态。连接中断以 G2 持久状态为准，不自动重放 POST。

| 事件 | 业务负载 |
|---|---|
| tool.started / tool.completed / tool.failed | `call_id`、`tool`（`find_cases`、`read_course`、`list_algorithms`、`measure_run`、`compare_runs`）。完成附 `status`（`available`、`partial`、`no_evidence`、`material_missing`、`not_deployed`）；失败附 `code`（`service_unavailable`、`scope_changed`）。只报告实际查证，不流出内部推理、原始工具参数或文件 |
| citation / artifact.created | 本轮已核验的 case_id、version、material_id、locator，及案例 title、章节序号 section（Markdown 从 1 起，0 表示全文）；或带来源、单位的本地测量结果。自动推荐的 citation 另带 `recommendation`（primary / support）与 `recommendation_reason`；仅本轮展示 |
| action.required | `needs_input` 给缺项；`experiment_draft` 在助手消息成功完成后、终态帧前产生。新卡 `{case:{case_id,version},base_revision:null}` 绑定本事件的 message_id；已有卡 `{base_revision,params,apply}` 给当轮参数建议，`apply:true` 仅用于语句明确指定值且参数无歧义。只有原卡当前 revision 仍等于 base_revision 才接收；假设提问只显示建议。两者都不入队 |
| message.delta | 追加正文 text。按回合路由，同一 seq 不重复追加 |
| turn.completed / turn.failed | 前者 status 为 completed 或 stopped；完成时可附 `case_evidence: [{case_id,version,title,reason}]`（missing / no_material / no_match / budget）。完成时可另附 `evidence_limits`（如 `decision_rejected`、`decision_unavailable`、`evidence_incomplete`）。后者给 code、message。先落终态再通知，追问或草稿也可正常结束本轮 |

- **POST /assistant/turns/{turn_id}/stop**：仅本人，返回当前终态；已结束不改写。停止或断流中止本轮生成，保留已经收到并落库的部分，标 stopped；进程中断遗留 streaming 超过整轮截止时间后在读回或续发前转 failed。发送首帧前走通用 HTTP 错误；首帧后不可改 HTTP 状态，以失败事件和恢复状态表示。停止生成不取消实验。

### G4 准备、确认与找回一次实验

**实验图片（41）**：`POST /assistant/experiment-inputs` 仅对具备 `case.read` 与 `run.create` 的本人开放。接受单文件 multipart `file`，或 `{case_id,version,material_id}` 指定 C1 可读样图；校验 PNG/JPEG 单帧、4096 像素边长和 F1 大小上限后，由 F1 为当前用户新建输入，返回 201 `{file_id,name,media_type}`。缺权限 403、不可见样图 404、无法解析 400、尺寸或体积超限 413。仅修改参数无须访问此入口；替换失败保留卡片上已选输入。此入口不创建运行或动作。

41 号卡片的 `message_id` 必须锚定已完成的对应案例方案消息；42 号从该卡的当前版本取 A2 实参准备确认，不从会话正文或默认值回填参数。

| 方法与路径 | 输入 → 成功响应 | 边界 |
|---|---|---|
| POST /assistant/actions | `conversation_id`、助手 `message_id`、A2 所需选择与完整参数；修订另带 `action_id`、`expected_revision` → 201 `{action_id,revision,confirmation}` | 仅准备，不入队。非方案消息返回 404，案例不匹配返回 400 `action_case_mismatch`。确认凭据有效 5 分钟，绑定本人、源消息、动作、修订及选择。重复初建、旧修订或已提交返回 409；本人同卡的冲突响应附当前 `action_id`、`revision`、`run_id`，可核对原动作 |
| POST /assistant/actions/{id}/confirm | `{revision,confirmation}` → 首次 202 `{action_id,run_id,status:"queued",receipt}`；已确认的同动作同修订返回 200 和同一 `run_id` | 当前身份与资源权限逐次重验；无效凭据拒绝，过期未提交须重新准备，错修订 409。已提交但凭据过期时不补发回执。A2 保留 400/403/404/413/503，模型无此工具 |
| GET /assistant/actions/{id} | 无 → action_id、revision、run_id（尚无可见提交时为 null） | 丢包查原动作，查不到确定结果时保持待确认；仅同键核对或重试，不能按最近运行猜测。已提交状态与产物由 A3 重查 |

`receipt` 是服务端对实际入队选择与 `run_id` 的签名回执，有效 1 小时，仅留在当前聊天页面内存。它绑定已明确提交的输入、算法版本和参数；分析仍须再次检查 A3 与 F1 权限。凭据和回执均不交给模型、不写日志或聊天历史。丢失回执仍能查 A3；不能从 A3 补造参数。

### G5 本地测量与两次对比

**POST /assistant/measurements**：conversation_id、targets（1 或 2 个不同的 {run_id,receipt?}）、可选 region（原图坐标 x、y、width、height 整数；左上原点、右下开区间）、可选 operations（仅像素、直方图、区域、差异白名单）。仅限该会话关联且本人可读的运行；服务端从 A3 和 read_output 选真实产物，不接收图片路径、客户端计数或程序。G3 的分析工具复用同一用例。

200 返回逐项运行来源、尺寸、区域、指标名、值、单位及比例分母；双结果另给可比范围、差值或受限原因。分母为 0 返回 null。无权 403/404，非法区域或操作 400，未成功 409，读取故障 503；任一项不可用不返回伪对比，单项卡片仍可独立查看。缺回执只做可证明的输出测量；伪造或错配回执拒绝。回执有效时仍按 F1 重新授权原图。

单项返回 `{items: [{run_id, source, size, region, metrics, histograms, input_basis?}]}`。来源给出运行真实使用的案例、算法版本及产物编号；坐标由原始 PNG 尺寸决定，`histograms.input/output` 按灰度 0～255 排列，空档计零。指标字典的每项为 `{value, unit, denominator?}`；`ratio` 为 0～1 的比值，显示时可转百分数。操作名为 `pixels`、`histogram`、`region`、`difference`；省略则取案例可证项。真回执过期与缺回执同样降级为仅输出；F1 原图不可读时标记 `input_unavailable`，不推定实参。A3 HTTP 原契约不变。

两个 `targets` 按 **A（基准）→ B** 排序，`items` 保持同序。增加 `comparison: {scope, metrics, attribution, reason?}`，`scope` 为 `binary_mask`（04、08、11；`added_pixels`、`removed_pixels`、`net_pixels`）、`aligned_gray`（10；`changed_pixels`，直方图分列）或 `output_only`（仅分别展示）。位置差异要求同案例及算法版本、可核验的相同原图字节、相同原始尺寸、已知相同对齐及掩膜语义。净变化为新增减消失。不同尺寸、语义或极性、输入不能核验或不同，分别返回 `size_mismatch`、`output_semantics`、`polarity_mismatch`、`input_unverified`、`input_mismatch`，不计算位置差异。仅验明唯一改动时返回 `attribution: {kind: "single_parameter", parameter, from, to}`，其余为 `multiple_parameters`、`same_parameters` 或 `unverified`。

G3 的 `measure_run`、`compare_runs` 只解析同一会话的运行别名；显式选择顺序优先，未选择且无法唯一解析时先问。默认关闭的 `ASSISTANT_CHAT_MEASUREMENTS_ENABLED` 控制指标外发，仅传口径、数值及改动类型（单一数值参数可带参数名和升降方向）；不传真实编号、回执、图片字节或实参。发送给模型的直方图按稀疏精确档或 16 档区间汇总；G5 和界面仍用原始 256 档。卡片和手动对比面板走 G5 本地路由，不调用模型。G3 通过 `artifact.created`（单项为 `kind: "run_measurement"`、`measurement`，两项为 `kind: "run_comparison"`、`comparison` 为完整 G5 响应）即时显示实测，模型解释与数据凭据分开。比较不调用 G4 或 A2。
