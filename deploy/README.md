# 本机交付与恢复演练

这是带演示账号的独立平台。使用 Docker Desktop（Linux 容器，支持 Compose `--wait`、`start_interval`）和 Python 3.12+。从仓库根运行。首次构建需要联网拉取镜像、npm、PyPI 和 Debian 依赖；日常启动复用已有镜像。

## 打开平台

```powershell
# 仅首次：创建独立项目、迁移空库、初始化演示账号和 15 个自制案例
python deploy/stack.py demo
python deploy/stack.py status
```

打开 [http://127.0.0.1:18033](http://127.0.0.1:18033)。已有部署用 `up`，不用再执行 `demo`。

| [演示账号](../backend/mvstudy/domains/platform/seed.py) | 答辩路径 |
| --- | --- |
| s01 学生 | 课程案例 → Canny → 启动实验 → 运行算法 → 下载结果；我的任务与成绩 → 选择任务查看提交和分数 |
| t01 教师 | 首页 → 发布任务；作业管理 → 选任务 → 查看提交 → 评审源码或保存成绩；首页 → 班级学情与周报 → 生成近 7 天周报 |
| a01 管理员 | 首页 → 服务健康。数据库和 runner 均正常才算整套就绪；课程案例 → 最新版详情 → 编辑案例 |

教师在「作业管理」打开本人发布的任务，点「修改任务」可更改标题、要求、截止时间和提交规则。逾期且已批改的学生需要同时允许补交和批改后重交，或先延长截止时间再允许重交。改设置不会重置应交名单、提交记录或成绩。升级前的任务沿用原规则：截止后关闭提交，截止前允许批改后重交。

「智能助教」按权限显示班级学情；旧书签 `/teacher/assistant` 自动跳转。案例编辑需要查看案例权限，且为教师或有维护案例权限。修订会发布新版，已布置的任务仍引用原版。

`status` 应有 db、api、worker、web 四个 healthy。匿名 `GET /api/health` 仅检查 Web 存活；管理员 `GET /api/admin/health` 还检查迁移和调度器。若 runner 异常，检查 worker 日志，勿为同一数据库启动第二个调度器。

```powershell
# 日常停止和冷启动。等实验结束再停机；不删除卷。
python deploy/stack.py down
python deploy/stack.py up
```

每个 `--port` 对应独立项目 `mvstudy-端口`、数据库卷和 F1 文件卷。端口默认 18033，只有网关映射到本机回环地址。保留 `deploy/.local/mvstudy-端口.env` 中自动生成的数据库和 JWT 配置，不要提交或共享。只有首次 `demo` 会按现有平台种子创建账号、给师生保留原权限并增加 `run.create`、以 u-t01 导入课程。禁止把演示账号用于公网。

## 备份、验证、升级

选一个只有本人可读的本地备份位置。每次用新目录，一次只运行一个管理命令。备份会短暂停止写入；有排队或运行中的实验时拒绝备份并恢复服务。成功后同一目录内有 `database.dump` 和 `files.zip`，必须成对保管，另记当前源码版本。不要把备份放入仓库或公开目录。

```powershell
# 管理脚本不依赖宿主的 pip 包。下列路径和恢复端口须尚未使用。
$dir = 'E:\MVStudy-Backups\practice-01'
python deploy/stack.py backup $dir
python deploy/stack.py restore $dir --port 18034
python deploy/stack.py status --port 18034
```

仅恢复自己生成的可信备份。使用对应版本的代码和空闲新端口。恢复只在新项目中启动 PostgreSQL 16，以单事务导入数据库，按库内登记的 F1 对象键逐一校验 ZIP 条目及长度、写入新卷，执行 Alembic 迁移，再启动业务服务。不会重置权限、重灌课程或复用旧令牌；在新地址重新登录。验证完可执行 `python deploy/stack.py down --port 18034`。

先在恢复副本上切到待交付代码并演练升级，确认历史记录能读取再升级主实例。每次升级都会先备份，再构建、替换容器并执行 `alembic upgrade head`。

```powershell
python deploy/stack.py upgrade E:\MVStudy-Backups\before-upgrade-01 --port 18034
```

- 构建失败时，升级脚本尝试重新启动原容器。迁移失败时不要强行启动或降级旧库；保留原卷，用升级前的代码和备份恢复到另一空闲端口。
- 首次初始化或恢复中途失败时，会留下 `.initializing` 标记。不要把它改成 `.env` 或覆盖卷。先排查终端错误，核对项目名，再用新端口重试。需要停止未完成的项目时，用该端口的标记文件执行下列命令，不加 `-v`：

```powershell
docker compose -p mvstudy-18034 --env-file deploy/.local/mvstudy-18034.initializing -f deploy/compose.yaml down
```

## 通过同一网关重放答辩

仅在隔离演示数据中使用。首次命令会新增一次真实运行、一份任务、一份提交、评审和评分。验收文件只用于记录合成数据及核对结果，不代替备份。`--check` 不创建业务记录。

```powershell
python tools/verify_deployment.py http://127.0.0.1:18033 .before.json
# 先 down / up，再验证冷启动
python tools/verify_deployment.py http://127.0.0.1:18033 .before.json --check
# 将此时的备份恢复到新端口，再按原编号复读并独立重走流程
python tools/verify_deployment.py http://127.0.0.1:18034 .before.json --check
python tools/verify_deployment.py http://127.0.0.1:18034 .after.json
```

预期：学生只见公开材料，有可打开的课程引用，真实 worker 返回 PNG；教师发布给 c1 的 4 人，评审定位未定义名称，学生读回 85 分。演练时间窗内周报显示 1/4 已交、运行成功率 100%。`--check` 对照任务、提交、成绩、评审、运行记录和附件、产物原始字节和原时间窗内的周报指标（重新查询的 as_of 除外），并验证跨班拒绝。

## 交付边界

- Nginx 提供 Vue 静态站、history 路由回退和同源 `/api/`。Gunicorn 承载正式 Flask。API 与单个 worker 共享私有文件卷和单文件 512 KiB 限额，数据库及文件不直接对外提供。算法环境为 CPU、OpenCV、Pillow 和 Noto CJK；[15 个算法和资源限制](../backend/mvstudy/domains/experiments/COURSE_ALGORITHMS.md)。
- 本机演练使用[显式助教工具](../backend/mvstudy/domains/assistant/README.md)、本地关键词问答和静态评审。后端运行网络隔离，不注入外部模型配置，不包含语义或视觉权重。自然语言模型路由和视觉推理不属于本次运行验证。
- [7 号单模块演示](../modules/task-07/README.md)仍使用自己的 Compose，不共用这些卷。
