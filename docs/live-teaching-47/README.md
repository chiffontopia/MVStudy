# 47 号 · 真实教学验收

在独立 QA 库中，用正式 Vue、Flask、Agents SDK、C1／F1／A3 与本机 CPU worker 走学生的完整教学会话。输入只用课程自制样图与自拟对话；课件与运行产物由平台按当前学生权限实际取回。

## 结果：六步、课程对照和两道反例通过

2027-01-02，从 `integrate/task-06-p0 @ f7020d5` 开始，使用构建后的 Vue、Edge 1440×950 / 375×812、Python 3.12、OpenAI Agents SDK 0.25.0、PostgreSQL 16.15，以及现有 15 个自制课程 v1。真实模型为 DeepSeek 官方 `deepseek-flash`。宿主 Flask 与构建后的前端用独立同源回环地址；Nginx 容器到宿主回环 API 返回 502，未为本轮扩大监听范围，部署代理仍以 46 的固定模型验收为准。

| 验收项 | 最终实测 |
|---|---|
| 1. 不选案例先问 | 定位 11「从强边出发追踪弱边」，点击打开实际 C1 讲义章节；正文解释阈值作用在梯度、弱边须与强边连通。浏览器在约 2449 ms 已见正文，约 4078 ms 到达终态，相差约 1629 ms。 |
| 2. 跑一次样图 | 准备不入队。学生核对并确认 50/150 一次，真实 CPU worker 完成，从 A3/F1 取回 384×240 PNG。 |
| 3. 问右半区 | 卡片定位 x=[192,384)、y=[0,240)，正文测得右半区 **0** 像素；独立数下载 PNG 得到同值。 |
| 4. 假设降低高阈值 | 真实模型建议 150→100，明确尚未应用或执行；建议出现后面板仍是 150，运行总数不变。学生手动改为 80，保留低阈值 50，再核对并确认一次。 |
| 5. 对比两次实测 | 同会话仅两次入队。独立 PNG 计数按左／右／全图为 **559/0/559 → 559/474/1033**，新增白像素 **474**、消失 **0**。右半区卡片和正文一致；正文区分真实观测、阈值效应与连通追踪的解释，不把白像素一律当作新物体边缘。 |
| 6. 重登续问 | 关闭整个浏览器上下文，以同一学生重新登录；原两条运行可找回，旧方案与回执未恢复，单独看各产物而不猜原实参。续问只降低低阈值是否一定保留，正文回答不一定，弱边仍要连到强边，不补填旧参数。 |
| 09 / 11 不同输出 | 只复测受影响的知识对照。真实 C1 引用分别是 09「读出方向与强度」、11「沿竖线检查连通性」；正文明确 09 按水平差分分档并显示灰线，11 追踪连通弱边，最后只有黑白两色。对比规则要求从摘录核对输出，没有预写这两课的结论。 |
| 34 原题 22 / 15 | ORB：说明渲染标记可能重叠，拒绝编造精确关键点数。无上下文的阈值问题：只问「你在用哪个案例或算法？想筛掉什么？」，没有提交或读取课程。 |

首个成功版本实测见[第 7 轮正文和观察、第 8 轮补验](answers.jsonl)。截图和原始 PNG 留在本机 QA 证据目录，未提交。独立 PNG 统计由浏览器下载后用 Pillow 数 255 和逐点比较，未把这个结果送给模型。

### 失败和修正

- 首轮教学请求在 SDK 出站时被护栏拦下；随后补全 QA 白名单中的固定缺证标记。第二轮证实浏览器流式，但发现后台工具读取没有设置 QA 进程的私有卷路径。修正 QA 宿主配置，不把用户数据或部署状态列入许可。
- 第三轮模型尝试取 A1 部署状态，准备外发的状态被护栏拦截。现可独立授权当前草稿参数，不向模型提供 A1；旧开关语义兼容，旧混合来源只有两类均获准才重发。新增回归分别撤销两类许可，检查近期与摘要。
- 第四、五轮某些决策不可解析；按 [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/) 为 G3 非流式决策及摘要声明 JSON 对象，继续严格校验。供应商也曾在 JSON 模式返回空白，保留失败并回退有证据的解释；第 7 轮假设收到有效结构化建议，不自动执行。第 4 轮浏览器诊断在无建议卡时等待不存在的面板，之后补上从已有运行手动新建方案的真实交互。
- 第五轮对比未传区域，因全图和右半区恰好都新增 474，单看一个数字会得到假通过；实际正文明确缺右半区。已补齐唯一可确认半区、对多半区要求澄清，并要求卡片明确标为右半区、正文给出该区数字。歧义题的四候选仍整批拒绝，优化决策提示后实际输出简单澄清。ORB 第五轮正确拒绝精确计数，但旧验收词表未识别「叠加／缩放」，已修正断言。
- 初次 09/11 解释缺 Canny 的黑白输出；第六轮诊断使用过具体机制提示，不记为通过。最终改为通用的输出对比规则；C1 在显式选案的问题里优先选确实描述指定颜色的相关段落，第 8 轮通过，原失败仍保留。

### 额度

[独立请求台账](request-ledger.jsonl)记 **55/64 次**，剩 **9 次**。已知输入 **56,135** token（缓存命中 **29,696**、未命中 **26,439**），输出 **8,366** token，无未知用量。按[官方分时价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)估计北京时间周六空闲价 **¥0.06049692**，峰值保守 **¥0.12099384**，在 ¥2 上限下保守余 **¥1.87900616**。这是估值，不是账单。拦截的未发送请求不计入；已送达但后续校验失败的请求全部计入。34 账本独立且未变动。

## 复测

以下运行需要 Python 3.12 后端环境、已准备并迁移的隔离 PostgreSQL 16、15 个自制课程案例与可执行实验的种子学生。API 与 worker 必须共享该隔离库及私有文件卷；不要用业务库。此处记录的是本机隔离环境，应用与浏览器只监听或访问回环。真实端点不配置到 worker、前端或 G1。

```powershell
npm.cmd ci --prefix frontend --offline --no-audit --no-fund
npm.cmd run build --prefix frontend
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:PYTHONUTF8 = '1'
python tools/p0_acceptance/live_teaching.py <私有证据目录> --qa <专用p0qa目录> --port 19147
```

`--qa` 使用本机验收设施中现有的 `p0qa46_app` 与 `46/files-app`，不重置数据。先在另一终端使用同一 QA lane 启动 `python -m mvstudy.domains.experiments.worker`。浏览器进程设置已安装的 `PLAYWRIGHT_MODULE`、种子学生的 `QA_STUDENT` 和供独立 PNG 计数的 `P0QA_PYTHON`，并清除所有真实模型配置。

```powershell
node tests/assistant_live_teaching.playwright.cjs http://127.0.0.1:19147 <私有证据目录> --probe
```

预检时应用与浏览器均运行真实前端和后端；出站检查发生在 SDK 已序列化的实际请求上，传输层始终中止，因此预检会显示回答未完成。检查 `wire-checks.jsonl` 中的首问决策与最终流请求都获得批准；没有独立请求台账条目。

仅在本轮授权仍有效时，在 API 进程使用获准的 `ASSISTANT_API_ENDPOINT`、`ASSISTANT_API_KEY`、`ASSISTANT_MODEL` 环境，启动同一命令加 `--live`，再运行浏览器命令去掉 `--probe`。所有实际调用及复测必须使用同一个私有证据目录里的台账，不得以换目录重置额度。浏览器参数末尾可加 `--extras` 单独复测 09/11 和两道反例，或加 `--mechanism` 只核对 09/11；每次浏览器运行可用独立子目录保存截图和回复。

出站授权仅限官方 `https://api.deepseek.com` 的 `deepseek-flash`，47 独立限 **64 次 / ¥2**，含中断、失败与复测。授权材料为脱敏合成会话、只读工具协议、知识词典、自制学生可读的讲义／练习摘录、合成参数和本地 PNG 统计。护栏禁止发送部署状态、图片、源码、业务编号、账号、凭据、教师答案或评审。G1、摘要、SDK tracing、重定向和代理未启用；教学正文仍用 SSE。带不合法参数、无权别名或写操作的决策整批拒绝。

最终代码的离线回归（隔离测试库）：

```powershell
python -m pytest -q tests/test_assistant_experiment_draft.py tests/test_assistant_citations.py tests/test_assistant_compare_runs.py -k 'permission_does_not_enable or visual_comparison or two_cited or unique_run_references'
python -m pytest -q backend/mvstudy/domains/assistant/test_deepseek_chat.py tools/p0_acceptance/test_live_guard.py tools/p0_acceptance/test_live_teaching.py
python tools/p0_acceptance/model_check.py
python tools/check_layout.py
```

定向回归分别通过 **4 项**和 **7 项**。34 SDK 预检仍覆盖 24 题 / 37 个不联网请求；未重做 34 的付费准入。未在真实部署环境复验。
