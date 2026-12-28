"""04 号业务逻辑：独立于 Flask 路由，方便测试和复用。"""
from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal
import logging
from sqlalchemy import false, select
from sqlalchemy.orm import Session
from ..platform import ClassMember
from .models import Assignment, AssignmentRecipient, Grade
from ..submissions import SubmissionError, get_submission, list_latest_submissions
from ..cases import Material, case_version_exists
from ..analytics import record_event
import uuid

# 模块级字典，暂存事件（等 8 号接入真实数据库后替换）
_EVENT_STORE: dict[str, dict] = {}

class TeachingError(Exception):
    def __init__(self, code: str, message: str, status: int):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)

def _require_teacher(actor: dict):
    if not actor or actor.get("role_id") != "teacher":
        raise TeachingError("forbidden", "需要教师权限。", 403)
    if "grade.write" not in actor.get("permissions", []):
        raise TeachingError("forbidden", "缺少 grade.write 权限。", 403)

def _teaching_classes(actor):
    return [c["class_id"] for c in actor.get("classes", []) if c.get("relation") == "teacher"]


_EDITABLE = {"title", "instructions", "due_at", "allow_late", "allow_resubmit_after_grade"}


def _assignment_changes(body, *, legacy_deadline=False):
    changes = {}
    for key, label in (("title", "任务名称"), ("instructions", "提交要求")):
        if key in body:
            value = body[key]
            if not isinstance(value, str) or "\x00" in value or (key == "title" and not value.strip()):
                raise TeachingError("invalid_params", f"请填写有效的{label}。", 400)
            changes[key] = value
    for key in ("allow_late", "allow_resubmit_after_grade"):
        if key in body:
            if not isinstance(body[key], bool):
                raise TeachingError("invalid_params", "提交规则必须为布尔值。", 400)
            changes[key] = body[key]
    if "due_at" in body:
        try:
            due_at = datetime.fromisoformat(body["due_at"])
            # Existing T1 clients may send an ISO value without an offset.
            if legacy_deadline and due_at.tzinfo is None:
                due_at = due_at.replace(tzinfo=timezone.utc)
            if due_at.tzinfo is None:
                raise ValueError
        except (TypeError, ValueError):
            raise TeachingError("invalid_deadline", "请填写带时区的有效截止时间。", 400) from None
        if due_at <= datetime.now(timezone.utc):
            raise TeachingError("invalid_deadline", "截止时间必须晚于当前时间。", 400)
        changes["due_at"] = due_at
    return changes


def create_assignment(session: Session, actor: dict, body: dict) -> dict:
    _require_teacher(actor)
    required = {"class_id", "case_id", "version", "kind", "title", "instructions", "due_at"}
    if not isinstance(body, dict) or not required <= body.keys():
        raise TeachingError("invalid_params", "缺少必填字段。", 400)
    if not body.keys() <= required | _EDITABLE | {"reference_file_id"}:
        raise TeachingError("invalid_params", "发布内容包含不支持的字段。", 400)
    changes = _assignment_changes(body, legacy_deadline=True)

    if body["class_id"] not in _teaching_classes(actor):
        raise TeachingError("not_found", "班级不存在或不在可教范围内。", 404)

    case_id, version, kind = body["case_id"], body["version"], body["kind"]
    if (
        not isinstance(case_id, str) or not case_id or "\x00" in case_id
        or type(version) is not int or not 1 <= version <= 2**31 - 1
        or kind not in ("experiment", "homework")
    ):
        raise TeachingError("invalid_params", "请选择有效的案例版本和任务类型。", 400)
    if not case_version_exists(session, case_id, version):
        raise TeachingError("not_found", "案例版本不存在。", 404)

    ref_id = body.get("reference_file_id")
    if ref_id is not None:
        if not isinstance(ref_id, str) or not ref_id or "\x00" in ref_id:
            raise TeachingError("invalid_reference", "请选择有效的参考文件。", 400)
        material = session.scalars(
            select(Material).where(
                Material.file_id == ref_id,
                Material.case_id == body["case_id"],
                Material.version == body["version"],
                Material.kind == "reference"
            )
        ).first()
        if not material:
            raise TeachingError("invalid_reference", "参考文件不属于该案例版本或不是参考材料。", 400)

    try:
        new_assign = Assignment(
            teacher_id=actor["user_id"], class_id=body["class_id"], case_id=body["case_id"],
            version=body["version"], kind=body["kind"], reference_file_id=ref_id, **changes,
        )
        session.add(new_assign)
        session.flush()

        students = session.scalars(select(ClassMember).where(
            ClassMember.class_id == body["class_id"], ClassMember.relation == "student"
        )).all()

        for stu in students:
            session.add(AssignmentRecipient(assignment_id=new_assign.assignment_id, student_id=stu.user_id))
        
        session.commit()
        
        # 【补全依赖 15 号】：发送发布事件
        try:
            record_event({
                "event_id": f"assignment.published:{new_assign.assignment_id}",
                "type": "assignment.published",
                "occurred_at": datetime.now().isoformat(),
                "user_id": actor["user_id"],
                "status": "published",
                "class_id": new_assign.class_id,
                "assignment_id": new_assign.assignment_id
            }, _EVENT_STORE)
        except Exception:
            pass

        return {"assignment_id": new_assign.assignment_id, "recipient_count": len(students)}
    except TeachingError:
        session.rollback()
        raise
    except Exception:
        session.rollback()
        logging.getLogger(__name__).exception("发布任务失败")
        raise TeachingError("server_error", "发布失败，请稍后重试。", 500) from None

def experiment_recipients(session: Session, class_id: str, start: datetime, end: datetime):
    """E2 已授权班级在区间内发布实验时的应交名单。"""
    query = (
        select(Assignment.assignment_id, Assignment.published_at, AssignmentRecipient.student_id)
        .join(AssignmentRecipient)
        .where(Assignment.class_id == class_id, Assignment.kind == "experiment",
               Assignment.published_at >= start, Assignment.published_at < end)
    )
    return session.execute(query).mappings().all()


def submission_scores(session: Session, submission_ids: set[str]):
    query = select(Grade.submission_id, Grade.score).where(Grade.submission_id.in_(submission_ids))
    return session.execute(query).mappings().all()


def get_gradebook(session: Session, actor: dict, assignment_id: str) -> dict:
    _require_teacher(actor)
    assign = session.get(Assignment, assignment_id)
    if not assign:
        raise TeachingError("not_found", "作业不存在。", 404)
    if assign.class_id not in _teaching_classes(actor):
        raise TeachingError("not_found", "作业不存在或无权访问。", 404)

    recipients = session.scalars(select(AssignmentRecipient).where(AssignmentRecipient.assignment_id == assignment_id)).all()

    try:
        submissions = list_latest_submissions(session, actor, assignment_id)
    except SubmissionError as error:
        raise TeachingError(error.code, str(error), error.status) from error

    latest = {row["student_id"]: row for row in submissions}
    items: list[dict] = []

    for recipient in recipients:
        latest_sub = latest.get(recipient.student_id)

        if latest_sub is None:
            items.append({
                "student_id": recipient.student_id, "submission_id": None, "revision": None,
                "status": "missing", "score": None, "comment": None
            })
        else:
            grade = session.get(Grade, latest_sub["submission_id"])
            items.append({
                "student_id": recipient.student_id,
                "submission_id": latest_sub["submission_id"],
                "revision": latest_sub["revision"],
                "status": "graded" if grade else "pending",
                "score": float(grade.score) if grade else None,
                "comment": grade.comment if grade else None
            })
            
    return {"items": items}

def count_pending_grades(session: Session, actor: dict) -> int:
    if actor.get("role_id") != "teacher" or "grade.write" not in actor["permissions"]:
        return 0
    assignment_ids = session.scalars(
        select(Assignment.assignment_id).where(
            Assignment.class_id.in_(_teaching_classes(actor)),
            Assignment.published_at <= datetime.now(timezone.utc),
        )
    ).all()
    return sum(
        row["status"] == "pending"
        for assignment_id in assignment_ids
        for row in get_gradebook(session, actor, assignment_id)["items"]
    )


def _visible_assignments(actor, *, teaching=False):
    role = actor.get("role_id")
    classes = [c["class_id"] for c in actor["classes"] if c["relation"] == role]
    query = select(Assignment).where(Assignment.class_id.in_(classes))
    if role == "teacher" and "grade.write" in actor["permissions"]:
        if teaching:
            return query.where(Assignment.published_at <= datetime.now(timezone.utc))
        return query.where(Assignment.teacher_id == actor["user_id"])
    if role == "student" and "submission.write" in actor["permissions"]:
        return query.join(AssignmentRecipient).where(AssignmentRecipient.student_id == actor["user_id"])
    return query.where(false())


def _assignment_view(assign, actor, *, detail=False):
    result = {
        "assignment_id": assign.assignment_id, "class_id": assign.class_id,
        "case_id": assign.case_id, "version": assign.version, "kind": assign.kind,
        "title": assign.title, "instructions": assign.instructions,
        "due_at": assign.due_at.isoformat(),
        "allow_late": assign.allow_late,
        "allow_resubmit_after_grade": assign.allow_resubmit_after_grade,
    }
    if actor.get("role_id") == "teacher":
        result["can_edit"] = assign.teacher_id == actor["user_id"]
        if detail:
            result["reference_file_id"] = assign.reference_file_id
    return result


def list_assignments(session: Session, actor: dict, *, teaching=False, class_id=None) -> list:
    query = _visible_assignments(actor, teaching=teaching)
    if class_id:
        query = query.where(Assignment.class_id == class_id)
    rows = session.scalars(query.order_by(Assignment.due_at.desc(), Assignment.assignment_id))
    return [_assignment_view(row, actor) for row in rows]


def get_assignment(session: Session, actor: dict, assignment_id: str) -> dict:
    assign = session.scalar(_visible_assignments(actor, teaching=True).where(Assignment.assignment_id == assignment_id))
    if not assign:
        raise TeachingError("not_found", "作业不存在或无权访问。", 404)
    return _assignment_view(assign, actor, detail=True)


def update_assignment(session: Session, actor: dict, assignment_id: str, body: dict) -> dict:
    _require_teacher(actor)
    # Wait for in-flight submissions reading these rules before replacing them.
    assign = session.scalar(
        _visible_assignments(actor, teaching=True).where(Assignment.assignment_id == assignment_id).with_for_update()
    )
    if not assign:
        raise TeachingError("not_found", "作业不存在或无权访问。", 404)
    if assign.teacher_id != actor["user_id"]:
        raise TeachingError("forbidden", "只有发布者能修改任务。", 403)
    if not isinstance(body, dict) or not body or not body.keys() <= _EDITABLE:
        raise TeachingError("invalid_params", "只能修改任务名称、提交要求、截止时间和提交规则。", 400)
    for field, value in _assignment_changes(body).items():
        setattr(assign, field, value)
    session.commit()
    return _assignment_view(assign, actor, detail=True)


def grade_submission(session: Session, actor: dict, submission_id: str, body: dict) -> dict:
    _require_teacher(actor)
    score = body.get("score") if isinstance(body, dict) else None
    if type(score) not in (int, float) or not (0 <= score <= 100):
        raise TeachingError("invalid_score", "分数必须在0-100之间。", 400)

    # 9 号的 S2 同时完成“提交存在”与“本人或该班教师”的校验。
    try:
        current_sub = get_submission(session, actor, submission_id)
    except SubmissionError as error:
        raise TeachingError(error.code, str(error), error.status) from error

    # 【补全越权校验】：查该提交对应的作业，校验当前老师有没有权限
    assign = session.get(Assignment, current_sub["assignment_id"])
    if not assign or assign.class_id not in _teaching_classes(actor):
        raise TeachingError("not_found", "班级不存在或无权批改。", 404)

    # Serialize the latest-version check and grade write with S1 resubmissions.
    session.execute(select(AssignmentRecipient).where(
        AssignmentRecipient.assignment_id == current_sub["assignment_id"],
        AssignmentRecipient.student_id == current_sub["student_id"],
    ).with_for_update()).scalar_one()
    try:
        revisions = list_latest_submissions(
            session, actor, current_sub["assignment_id"], current_sub["student_id"]
        )
    except SubmissionError as error:
        raise TeachingError(error.code, str(error), error.status) from error
    if any(item["revision"] > current_sub["revision"] for item in revisions):
        raise TeachingError("stale_submission", "教师保存前已有新版本。", 409)

    try:
        grade = session.get(Grade, submission_id)
        if not grade:
            grade = Grade(submission_id=submission_id, grader_id=actor["user_id"])
            session.add(grade)
        grade.score = Decimal(str(score))
        grade.comment = str(body.get("comment", ""))
        session.commit()
        
        # 【补全依赖 15 号】：发送批改事件
        try:
            record_event({
                "event_id": f"grade.saved:{submission_id}:{uuid.uuid4().hex[:4]}",
                "type": "grade.saved",
                "occurred_at": datetime.now().isoformat(),
                "user_id": actor["user_id"],
                "status": "graded",
                "assignment_id": current_sub["assignment_id"],
                "submission_id": submission_id
            }, _EVENT_STORE)
        except Exception:
            pass

        return {"submission_id": submission_id, "status": "graded", "score": float(grade.score), "comment": grade.comment}
    except Exception as e:
        session.rollback()
        raise TeachingError("server_error", f"批改失败: {str(e)}", 500)


def read_grade(session: Session, actor: dict, submission_id: str) -> dict:
    """T4 读：教师或提交本人按指定提交版本读取成绩；未批返回 pending。"""
    try:
        get_submission(session, actor, submission_id)
    except SubmissionError as error:
        raise TeachingError(error.code, str(error), error.status) from error

    grade = session.get(Grade, submission_id)
    if not grade:
        return {
            "submission_id": submission_id, "status": "pending",
            "score": None, "comment": None,
        }
    return {
        "submission_id": submission_id, "status": "graded",
        "score": float(grade.score), "comment": grade.comment,
    }
