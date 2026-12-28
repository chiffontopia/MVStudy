"""One-time bootstrap for an empty, local rehearsal database."""
from sqlalchemy import select

from mvstudy.db import build_engine, build_session_factory
from mvstudy.domains.cases.course_pack import install
from mvstudy.domains.platform import Role, User, load_current_actor
from mvstudy.domains.platform.admin import update_role
from mvstudy.domains.platform.seed import seed

with build_session_factory(build_engine())() as session:
    if session.scalar(select(User.user_id).limit(1)):
        raise SystemExit("已有账号，拒绝初始化演示数据。")
    seed(session)
    admin = load_current_actor(session, "u-a01")
    for name in ("student", "teacher"):
        permissions = session.get(Role, name).permissions
        if "run.create" not in permissions:
            update_role(session, admin, name, {"permissions": [*permissions, "run.create"]})
    print("新增自制案例：", install(session, "u-t01"))
