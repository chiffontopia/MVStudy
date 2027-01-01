# 35 — 发出第一问并找回私有会话

**Parent:** [6 号智能助教 P0 Spec](../../../docs/task-06-p0-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 从已登录的 /assistant?chat=new 发送一个问题，得到一条可保存的答复，并从历史继续聊天。交付 G2、G3 首发与终态、会话和消息迁移、最小聊天界面及可复测入口。先用可控模型走通，保留原默认工具页至 45。

**Blocked by:** None — can start immediately

**Status:** done

- [x] 空白页不建记录，首发无须案例；成功后 URL 指向本人会话。第二轮承接第一轮；刷新、重登、切换、改名、确认删除、空状态均可操作。重放首发 turn_id 不产生第二个会话或第二次模型请求。
- [x] 首次接受回合即保存用户消息和助手占位；同一会话并发第二轮返回 409，正常结束后可续问。上游失败有终态，重启不永久卡在生成中。不得以固定答案冒充正式环境输出。
- [x] 登录前 401；甲乙互查、续写、改名、删除均不能命中对方记录。退出立即清空当前视图，迟到响应不串账号。伪造身份字段、粘贴源码或脚本请求不进入模型、摘要及工具。
- [x] 新频道默认不外发，未启用或配置不足给出可恢复提示并保留输入，旧显式工具可用。用固定模型验证正式 Flask 路由的输入/输出和历史隔离。
- [x] 按字段字典完成两张表及迁移注册；隔离空库和保留旧数据的升级库均单 head、alembic check 无差异。记录可复现的 Vue 测试与构建命令，复用 review 的 Vitest 工具，不假设已有 npm test。

## 验收记录

实现 `8737079`，由 `18a0261` 快进合入 `integrate/task-06-p0`。复测环境见[助教域说明](../../../backend/mvstudy/domains/assistant/README.md#g2g3-私有聊天35)：专用 PostgreSQL 16.15、临时文件卷，回环固定模型测试仅在测试进程取消代理。

- 后端红 → 绿：匿名 G2 实得 404、预期 401；G3 实得 503、预期 200；未实现 PATCH 实得 405、预期 404。修复后 `python -m pytest -q tests/test_assistant_chat.py tests/test_assistant_tools.py backend/mvstudy/domains/assistant` 通过 155 项（本票 12 项）；最后 ID 修订重跑首问、会话管理和回环传输，3 项通过。使用正式 Flask/Bearer 登录与 G2/G3/G1 路由。
- 迁移：`python -m alembic heads` 仅 `0014_assistant_chat`；从空库及含原账号的 `0013_assignment_policy` 升级后，`alembic check` 均无差异。`python tools/check_layout.py` 通过。
- 前端红 → 绿：入口模块未实现，改名、确认删除缺失。`npm.cmd ci --prefix frontend` 后，`npm.cmd test --prefix frontend -- src/features/assistant src/features/review` 通过 33 项；最后 SSE 类型及会话管理修订重跑 assistant，4 项通过。`npm.cmd run build --prefix frontend` 通过。
- Edge 回环固定模型（1360×900、390×844）：登录跳转；无案例首问 → 续问 → 刷新；改名、异账号 404、重登；窄屏切换历史；取消及确认删除；无参和显式旧工具入口均可用。聊天默认不外发；真实模型准入、教学复验分别留给 34、47。
