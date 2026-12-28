"""票 32 验收：三种首页读取真实数据（P1）。

使用 TEST_DATABASE_URL 指定 PostgreSQL，在独立 schema 执行迁移并调用公开 HTTP 接口；
不使用 create_all()，不以 SQLite 替代。
运行：python -m pytest tests/test_platform_home.py -q
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url

from mvstudy.app import create_app
from mvstudy.db import build_engine, build_session_factory
from mvstudy.domains.analytics import record_event
from mvstudy.domains.platform.seed import seed

TEST_URL = os.getenv("TEST_DATABASE_URL")

ACCOUNTS = {
    "a01": {"login": "a01", "password": "Admin@123"},
    "t01": {"login": "t01", "password": "Teach@123"},
    "t02": {"login": "t02", "password": "Teach@123"},
    "s01": {"login": "s01", "password": "Stud@123"},
    "s04": {"login": "s04", "password": "Stud@123"},
    "s05": {"login": "s05", "password": "Stud@123"},
}

STUDENT_KEYS = {"role_id", "case_count", "assignment_count", "to_submit"}
TEACHER_KEYS = {"role_id", "case_count", "pending_grades", "active_students"}
ADMIN_KEYS = {"role_id", "user_count", "case_count", "running_runs", "open_assignments"}


@unittest.skipUnless(TEST_URL, "Set TEST_DATABASE_URL to a PostgreSQL test database.")
class HomeTicketTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        base_engine = build_engine(TEST_URL)
        cls.addClassCleanup(base_engine.dispose)
        schema = f"task32_{uuid4().hex}"
        with base_engine.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))

        def drop_test_schema():
            with base_engine.begin() as connection:
                connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))

        cls.addClassCleanup(drop_test_schema)
        url = make_url(TEST_URL)
        options = url.query.get("options", "")
        scoped = url.update_query_dict({"options": f"{options} -csearch_path={schema}".strip()})
        dsn = scoped.render_as_string(hide_password=False)
        previous_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = dsn
        try:
            command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        finally:
            if previous_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = previous_url

        cls.app = create_app({"DATABASE_URL": dsn, "TESTING": True})
        cls.addClassCleanup(cls.app.extensions["engine"].dispose)
        factory = cls.app.extensions["session_factory"]
        with factory() as session:
            seed(session)
        cls._seed_home_data(factory)

    @staticmethod
    def _seed_home_data(factory) -> None:
        """固定的一小组数据：2 个案例、3 个任务、4 个提交、1 条成绩、4 个运行、6 条事件。"""
        now = datetime.now(timezone.utc)
        past = now - timedelta(days=2)
        future = now + timedelta(days=3)
        expired = now - timedelta(days=1)

        with factory.begin() as session:
            # 1) 两个案例：先写 cases，再写 case_versions（循环外键 DEFERRABLE，同一事务内合法）
            session.execute(text("""
                INSERT INTO cases (case_id, current_version) VALUES ('lab', 1), ('vision', 1)
            """))
            session.execute(text("""
                INSERT INTO case_versions
                    (case_id, version, title, category, level, description, published_at)
                VALUES
                    ('lab', 1, '车道线检测', '传统视觉', '入门', '示例案例', :published),
                    ('vision', 1, '模板匹配', '传统视觉', '入门', '示例案例', :published)
            """), {"published": past})
            session.execute(text("""
                INSERT INTO case_algorithms (case_id, version, algorithm_id, algorithm_version)
                VALUES ('lab', 1, 'edge', '1')
            """))

            # 2) 一个最小的受控文件行，供 runs.input_file_id 外键使用（不落磁盘、不读字节）
            session.execute(text("""
                INSERT INTO files (file_id, owner_id, name, media_type, byte_size, storage_key)
                VALUES ('f-home-input', 'u-a01', 'in.png', 'image/png', 1, 'test/home-input')
            """))

            # 3) 三个任务：a1 进行中(c1)、a2 已截止(c1)、a3 进行中(c2)
            session.execute(text("""
                INSERT INTO assignments
                    (assignment_id, teacher_id, class_id, case_id, version, kind, title,
                     instructions, due_at, published_at)
                VALUES
                    ('a1', 'u-t01', 'c1', 'lab', 1, 'experiment', '实验一', 'x', :future, :past),
                    ('a2', 'u-t01', 'c1', 'lab', 1, 'homework', '作业一', 'x', :expired, :past),
                    ('a3', 'u-t02', 'c2', 'lab', 1, 'experiment', '实验二', 'x', :future, :past)
            """), {"future": future, "expired": expired, "past": past})
            session.execute(text("""
                INSERT INTO assignment_recipients (assignment_id, student_id) VALUES
                    ('a1', 'u-s01'), ('a1', 'u-s02'), ('a1', 'u-s03'),
                    ('a2', 'u-s01'), ('a3', 'u-s05')
            """))

            # 4) 提交与成绩：
            #    a1: s02 已交未批(pending)，s03 已交已批(graded)，s01 未交(missing)
            #    a2: s01 已交未批(pending)；a3: s05 已交未批(pending)
            session.execute(text("""
                INSERT INTO submissions
                    (submission_id, assignment_id, student_id, revision, submitted_at)
                VALUES
                    ('sub-a1-s02', 'a1', 'u-s02', 1, :past),
                    ('sub-a1-s03', 'a1', 'u-s03', 1, :past),
                    ('sub-a2-s01', 'a2', 'u-s01', 1, :past),
                    ('sub-a3-s05', 'a3', 'u-s05', 1, :past)
            """), {"past": past})
            session.execute(text("""
                INSERT INTO grades (submission_id, grader_id, score)
                VALUES ('sub-a1-s03', 'u-t01', 90)
            """))

            # 5) 运行：2 个进行中状态 + 2 个已结束状态
            session.execute(text("""
                INSERT INTO runs
                    (run_id, owner_id, class_id, case_id, version, algorithm_id, algorithm_version,
                     input_file_id, params, timeout_s, status, ended_at)
                VALUES
                    ('r1', 'u-s01', 'c1', 'lab', 1, 'edge', '1', 'f-home-input', '{}'::jsonb, 30, 'queued', NULL),
                    ('r2', 'u-s01', 'c1', 'lab', 1, 'edge', '1', 'f-home-input', '{}'::jsonb, 30, 'running', NULL),
                    ('r3', 'u-s01', 'c1', 'lab', 1, 'edge', '1', 'f-home-input', '{}'::jsonb, 30, 'succeeded', :past),
                    ('r4', 'u-s01', 'c1', 'lab', 1, 'edge', '1', 'f-home-input', '{}'::jsonb, 30, 'failed', :past)
            """), {"past": past})

            # 6) 学习事件：用 8 号公开的 record_event 写入，保证符合 E1 契约
            events = [
                ("e-home-1", "u-s01", "c1", now - timedelta(days=1)),    # 活跃（s01）
                ("e-home-2", "u-s02", "c1", now - timedelta(days=3)),    # 活跃（s02）
                ("e-home-3", "u-s03", "c1", now - timedelta(days=10)),   # 超过 7 日，不计
                ("e-home-4", "u-s01", "c1", now - timedelta(days=2)),    # 同一学生重复，去重
                ("e-home-5", "u-t01", "c1", now - timedelta(hours=1)),   # 教师事件，不计
                ("e-home-6", "u-s05", "c2", now - timedelta(days=1)),    # 其它班，t01 不计
            ]
            for event_id, user_id, class_id, occurred in events:
                result = record_event({
                    "event_id": event_id,
                    "type": "question.answered",
                    "occurred_at": occurred.isoformat(),
                    "user_id": user_id,
                    "class_id": class_id,
                    "status": "answered",
                    "topic": "阈值",
                }, session)
                assert result["inserted"], result

    # ---------- 测试辅助 ----------

    def client(self):
        return self.app.test_client()

    def token(self, key: str) -> str:
        response = self.client().post("/api/login", json=ACCOUNTS[key])
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["access_token"]

    def home(self, key: str, query: dict | None = None):
        return self.client().get(
            "/api/home",
            headers={"Authorization": f"Bearer {self.token(key)}"},
            query_string=query or {},
        )

    # ---------- 验收用例 ----------

    def test_anonymous_is_unauthenticated(self):
        response = self.client().get("/api/home")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["error"]["code"], "unauthenticated")

    def test_student_counts_only_own_assignments(self):
        # s01 在 c1：应交 a1、a2 两个任务；只交了 a2，所以待交 1 个
        response = self.home("s01")
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(set(response.json), STUDENT_KEYS)
        self.assertEqual(
            response.json,
            {"role_id": "student", "case_count": 2, "assignment_count": 2, "to_submit": 1},
        )

    def test_student_query_parameter_ignored_and_other_class_invisible(self):
        plain_response = self.home("s01")
        with_response = self.home("s01", {"class_id": "c2"})
        self.assertEqual(plain_response.status_code, 200, plain_response.json)
        self.assertEqual(with_response.status_code, 200, with_response.json)
        self.assertEqual(with_response.json, plain_response.json)

        # s05 属于 c2，只看得到 c2 的 a3，而且已经提交
        s05_response = self.home("s05")
        self.assertEqual(s05_response.status_code, 200, s05_response.json)
        s05 = s05_response.json
        self.assertEqual((s05["assignment_count"], s05["to_submit"]), (1, 0))

    def test_student_without_data_gets_zero_not_null(self):
        # s04 是种子学生，但不在任何任务名单里
        response = self.home("s04")
        self.assertEqual(response.status_code, 200, response.json)
        data = response.json
        self.assertEqual((data["assignment_count"], data["to_submit"]), (0, 0))
        for value in data.values():
            if isinstance(value, int):
                self.assertIsInstance(value, int)
                self.assertIsNotNone(value)

    def test_teacher_counts_only_own_classes(self):
        # t01 教 c1：a1 有 1 条 pending（s02），a2 有 1 条 pending（s01）→ 2
        # 近 7 日去重学生：s01、s02 → 2（s03 超 7 日；t01 是教师；s05 属 c2）
        t01_response = self.home("t01")
        self.assertEqual(t01_response.status_code, 200, t01_response.json)
        t01 = t01_response.json
        self.assertEqual(set(t01), TEACHER_KEYS)
        self.assertEqual(
            t01,
            {"role_id": "teacher", "case_count": 2, "pending_grades": 2, "active_students": 2},
        )
        # t02 教 c2：a3 有 1 条 pending（s05），活跃学生 1
        t02_response = self.home("t02")
        self.assertEqual(t02_response.status_code, 200, t02_response.json)
        t02 = t02_response.json
        self.assertEqual(set(t02), TEACHER_KEYS)
        self.assertEqual(
            t02,
            {"role_id": "teacher", "case_count": 2, "pending_grades": 1, "active_students": 1},
        )

    def test_teacher_counts_pending_assignments_from_coteachers(self):
        factory = self.app.extensions["session_factory"]
        with factory.begin() as session:
            session.execute(text("""
                INSERT INTO class_members (class_id, user_id, relation)
                VALUES ('c1', 'u-t02', 'teacher')
            """))
        try:
            response = self.home("t02")
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json["pending_grades"], 3)
        finally:
            with factory.begin() as session:
                session.execute(text("""
                    DELETE FROM class_members WHERE class_id = 'c1' AND user_id = 'u-t02'
                """))

    def test_admin_counts_platform_totals(self):
        response = self.home("a01")
        self.assertEqual(response.status_code, 200, response.json)
        data = response.json
        self.assertEqual(set(data), ADMIN_KEYS)
        # user_count 必须等于 users 表实际行数（当前种子为 11；不写死，避免后续种子增删账号误报）
        with self.app.extensions["engine"].connect() as connection:
            actual_users = connection.scalar(text("SELECT COUNT(*) FROM users"))
        self.assertEqual(data["user_count"], actual_users)
        # running_runs 只算 queued/running（r1、r2）
        self.assertEqual(data["running_runs"], 2)
        # open_assignments：a1、a3 已发布未截止；a2 已截止不计
        self.assertEqual(data["open_assignments"], 2)
        self.assertEqual(data["case_count"], 2)
        self.assertEqual(data["role_id"], "admin")
