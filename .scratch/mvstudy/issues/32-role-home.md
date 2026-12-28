# 32 — 三种首页读取真实数据

**Parent:** [1 号 Spec](../../../docs/task-01-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 在 P1 按身份显示各自的案例、教学活动或平台状态；管理员通过 H1 看实际健康信息。

**Blocked by:** [10 — 在管理页启停账号并调整角色](10-admin.md)；[22 — 从助教运行实验并查看真实进度](22-agent-run.md)；[26 — 教师读取真实班级统计和周报](26-analytics.md)

**Status:** done

- [x] 同一组种子数据中，学生计本人任务、教师计其班待批、管理员计平台总数；无数据为 0。
- [x] 健康异常或状态未知有独立提示；一个学生无法读取其他班级的个人统计。


**复核验收（91cf4f9）**

- PostgreSQL 16 下用 `TEST_DATABASE_URL` 和 `TASK09_TEST_DATABASE_URL` 运行 `PYTHONPATH=backend python -m pytest tests/test_platform_home.py tests/test_task09_submissions.py backend/mvstudy/domains/submissions/test_inspect_files.py -q`，25 项通过。覆盖同班多教师待批计数、学生班级隔离、正式提交自动进入 E1、投递失败后由实验 worker 重试及幂等。
- 在测试数据库的 `public` schema 放入标记数据。首页回归结束后，标记行仍可读取，本轮创建的 `task32_*` schema 数量为 0。
- 前端启动后，用 Playwright CLI 执行 `run-code "$(cat tests/task32_admin_health.playwright.js)"`。P1 挂起期间 H1 已显示结果，P1 返回 500 后仍可见。覆盖正常、HTTP 503 与状态未知。
- `npm run build --prefix frontend` 和 `python tools/check_layout.py` 通过。全量回归 473 通过、18 跳过、1 失败。31 号视觉问答测试的同一失败已在原始 `main`（8e76c8a）独立复现。
