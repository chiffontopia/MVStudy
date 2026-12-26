"""P1：按当前身份聚合首页指标（学① / 师① / 管①）。

口径以 docs/interfaces.md:28 为准，只返回契约里的字段，计数一律为 int，无数据为 0：
- student: role_id, case_count, assignment_count, to_submit
- teacher: role_id, case_count, pending_grades, active_students
- admin:   role_id, user_count, case_count, running_runs, open_assignments

本模块只读，不写库；案例、任务、提交、批改全部通过对方域的公开入口读取。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.orm import Session

from .models import User

ACTIVE_WINDOW = timedelta(days=7)


def _case_count(session: Session, actor: dict) -> int:
    """可见案例数：持 case.read 且存在当前已发布版本。"""
    if "case.read" not in (actor.get("permissions") or []):
        return 0
    # 延迟导入：避免 platform 包初始化时与 cases 域循环导入
    from ..cases import Case, CaseVersion

    statement = (
        select(func.count())
        .select_from(Case)
        .join(
            CaseVersion,
            (CaseVersion.case_id == Case.case_id)
            & (CaseVersion.version == Case.current_version),
        )
    )
    return int(session.scalar(statement) or 0)


def _student_home(session: Session, actor: dict) -> dict:
    from ..submissions import SubmissionError, list_latest_submissions
    from ..teaching import list_assignments

    assignments = list_assignments(session, actor)
    to_submit = 0
    for item in assignments:
        try:
            versions = list_latest_submissions(session, actor, item["assignment_id"])
        except SubmissionError:
            # 单个任务读取失败按“未提交”处理，不让整页 500
            versions = []
        if not versions:
            to_submit += 1
    return {
        "role_id": "student",
        "case_count": _case_count(session, actor),
        "assignment_count": len(assignments),
        "to_submit": to_submit,
    }


def _active_students(session: Session, actor: dict) -> int:
    """所教班级近 7 日有学习事件的去重学生数。

    analytics 域没有公开“活跃学生数”用例，这里用参数化只读 SQL 查 E1 表；
    同时 JOIN class_members 限定关系为 student，自动排除教师事件与其它班级。
    """
    class_ids = [
        item["class_id"]
        for item in (actor.get("classes") or [])
        if item.get("relation") == "teacher"
    ]
    if not class_ids:
        return 0
    since = datetime.now(timezone.utc) - ACTIVE_WINDOW
    statement = text(
        """
        SELECT COUNT(DISTINCT e.user_id)
        FROM learning_events e
        JOIN class_members m
          ON m.user_id = e.user_id
         AND m.class_id = e.class_id
        WHERE m.class_id IN :class_ids
          AND m.relation = 'student'
          AND e.occurred_at >= :since
        """
    ).bindparams(bindparam("class_ids", expanding=True))
    return int(session.scalar(statement, {"class_ids": class_ids, "since": since}) or 0)


def _teacher_home(session: Session, actor: dict) -> dict:
    from ..teaching import TeachingError, get_gradebook, list_assignments

    pending_grades = 0
    for item in list_assignments(session, actor):
        try:
            book = get_gradebook(session, actor, item["assignment_id"])
        except TeachingError:
            # 单个任务无权/不存在时跳过，不影响其余统计
            continue
        pending_grades += sum(1 for row in book["items"] if row["status"] == "pending")
    return {
        "role_id": "teacher",
        "case_count": _case_count(session, actor),
        "pending_grades": pending_grades,
        "active_students": _active_students(session, actor),
    }


def _admin_home(session: Session, actor: dict) -> dict:
    from ..teaching import Assignment

    now = datetime.now(timezone.utc)
    user_count = int(session.scalar(select(func.count()).select_from(User)) or 0)
    # experiments 域没有公开“按状态计数”用例，这里只读查询 runs 表
    running_runs = int(
        session.scalar(
            text("SELECT COUNT(*) FROM runs WHERE status IN ('queued', 'running')")
        )
        or 0
    )
    open_assignments = int(
        session.scalar(
            select(func.count())
            .select_from(Assignment)
            .where(Assignment.published_at <= now, Assignment.due_at > now)
        )
        or 0
    )
    return {
        "role_id": "admin",
        "user_count": user_count,
        "case_count": _case_count(session, actor),
        "running_runs": running_runs,
        "open_assignments": open_assignments,
    }


def build_home(session: Session, actor: dict) -> dict:
    """按角色返回 P1 指标；未知角色只回 role_id，不抛异常。"""
    role_id = actor.get("role_id")
    if role_id == "student":
        return _student_home(session, actor)
    if role_id == "teacher":
        return _teacher_home(session, actor)
    if role_id == "admin":
        return _admin_home(session, actor)
    return {"role_id": role_id or ""}
