"""One-time bootstrap for an empty rehearsal database."""
import argparse
import json
import sys

from sqlalchemy import select

from mvstudy.db import build_engine, build_session_factory
from mvstudy.domains.cases.course_pack import install
from mvstudy.domains.platform import Role, User, load_current_actor
from mvstudy.domains.platform.admin import update_role
from mvstudy.domains.platform.seed import ACCOUNTS, seed

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--accounts", action="store_true", help="从标准输入读取已校验的私有账号")
accounts = ACCOUNTS
if parser.parse_args().accounts:
    credentials = json.load(sys.stdin)
    if not isinstance(credentials, dict) or credentials.keys() != {row[0] for row in ACCOUNTS}:
        raise SystemExit("私有账号清单与平台种子不一致。")
    accounts = [(uid, credentials[uid][0], name, role, credentials[uid][1])
                for uid, _, name, role, _ in ACCOUNTS]

with build_session_factory(build_engine())() as session:
    if session.scalar(select(User.user_id).limit(1)):
        raise SystemExit("已有账号，拒绝初始化演示数据。")
    seed(session, accounts=accounts)
    admin = load_current_actor(session, "u-a01")
    for name in ("student", "teacher"):
        permissions = session.get(Role, name).permissions
        if "run.create" not in permissions:
            update_role(session, admin, name, {"permissions": [*permissions, "run.create"]})
    print("新增自制案例：", install(session, "u-t01"))
