# 32 — 三种首页读取真实数据

**Parent:** [1 号 Spec](../../../docs/task-01-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 在 P1 按身份显示各自的案例、教学活动或平台状态；管理员通过 H1 看实际健康信息。

**Blocked by:** [10 — 在管理页启停账号并调整角色](10-admin.md)；[22 — 从助教运行实验并查看真实进度](22-agent-run.md)；[26 — 教师读取真实班级统计和周报](26-analytics.md)

**Status:** done

- [x] 同一组种子数据中，学生计本人任务、教师计其班待批、管理员计平台总数；无数据为 0。
- [x] 健康异常或状态未知有独立提示；一个学生无法读取其他班级的个人统计。

**验收证据：** 分支 `feat/task-32-role-home`，实现提交 `0faa901`，经 fork `hhhjayson/MVStudy` 提交 PR #45 合入 `main`（合并提交 `8e76c8a`）。
`PYTHONPATH=backend python -m pytest tests/test_platform_home.py -q` → 6 passed；
`PYTHONPATH=backend python -m pytest tests -q` → 134 passed, 23 skipped（0 failed / 0 error；跳过为缺少可选依赖 `cv2` 的 17 条与未设置 `TASK09_TEST_DATABASE_URL` 的 6 条环境门控）；
`python tools/check_layout.py` → 项目结构检查通过；
`python -m alembic heads` → 0012_course_pack (head) 单 head；
`npm --prefix frontend run build` → 通过（vue-tsc 0 错误）。
口径：teacher.pending_grades 统计本人发布且所教班级的任务中最新提交无成绩的条数；active_students 为所教班级近 7 日有 learning_events 的去重学生；admin.running_runs 取 queued/running；open_assignments 取已发布且未截止。
手工验证（Edge + Playwright 真实登录）：s01 只统计本人任务且 `?class_id=c2` 不影响结果；t01/t02 名册互相隔离仅见本班 4 名学生；a01 首页用户数与 users 表一致（11）；取消 admin.health 后健康卡显示“无权限查看健康状态”，调度器离线（runner down）显示 degraded，503 显示“服务未就绪”，网络失败显示“状态未知”；三种角色首页均保留“智能助教”（教师另有“教师助教”）入口，且不再出现“将在 32 号票接入 P1”占位文案。
