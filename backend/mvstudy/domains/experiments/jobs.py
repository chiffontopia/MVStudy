"""正式 A1–A3；HTTP 和助教传入宿主解析的 actor，不能从请求体指定所有者。"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from mvstudy.domains.cases import case_version_exists, is_algorithm_bound, list_algorithm_bindings
from mvstudy.domains.platform import read_file

from . import registry
from .models import Algorithm, Run, RunOutput

MAX_SIDE = 4096
RUNNER_LOCK = 310320
_FIELDS = {"case_id", "version", "algorithm_id", "algorithm_version", "input_file_id", "params", "class_id"}


def runner_online(session: Session) -> bool:
    """只读观察本库单调度器持有的 bigint 会话锁，探针不能抢锁。"""
    return bool(session.scalar(text("""
        SELECT EXISTS (
            SELECT FROM pg_locks
            WHERE locktype = 'advisory' AND granted AND mode = 'ExclusiveLock'
              AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
              AND classid = 0 AND objid = :key AND objsubid = 1
        )
    """), {"key": RUNNER_LOCK}))


class RunError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def require_access(actor: dict | None, *, create=False) -> str:
    if not actor or not actor.get("user_id"):
        raise RunError("unauthenticated", "请先登录。", 401)
    for permission in ("case.read", "run.create") if create else ("case.read",):
        if permission not in actor.get("permissions", []):
            raise RunError("forbidden", f"缺少 {permission} 权限。", 403)
    return actor["user_id"]


def _id(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


def validate_case(case_id, version):
    if not _id(case_id) or type(version) is not int or not 1 <= version <= 2**31 - 1:
        raise RunError("invalid_params", "需要案例编号和正整数版本。")


def catalog(session: Session, actor: dict, case_id=None, version=None) -> dict:
    require_access(actor)
    unavailable = []
    deployed = set(session.execute(select(
        Algorithm.algorithm_id, Algorithm.algorithm_version,
    ).where(Algorithm.deployed)))
    if case_id is None and version is None:
        specs = [spec for key in sorted(deployed) if (spec := registry.get_algorithm(*key))]
    else:
        validate_case(case_id, version)
        if not case_version_exists(session, case_id, version):
            raise RunError("not_found", "案例版本不可见。", 404)
        specs = []
        for key in list_algorithm_bindings(session, case_id, version):
            spec = registry.get_algorithm(**key)
            if spec and (key["algorithm_id"], key["algorithm_version"]) in deployed:
                specs.append(spec)
            else:
                unavailable.append({**key, "name": spec["name"] if spec else key["algorithm_id"]})
    public = ("algorithm_id", "algorithm_version", "name", "input_schema", "output_schema", "timeout_s")
    result = {"items": [
        {key: spec[key] for key in public} | {"param_constraints": [
            {key: value for key, value in rule.items() if key != "error"} for rule in registry.param_constraints(spec)
        ]}
        for spec in specs
    ]}
    if unavailable:
        result["unavailable"] = unavailable
    return result


def validate_input(body: dict) -> tuple[dict, dict]:
    if not isinstance(body, dict):
        raise RunError("invalid_json", "请求内容必须是 JSON 对象。")
    validate_case(body.get("case_id"), body.get("version"))
    if body.keys() - _FIELDS or not all(_id(body.get(k)) for k in
                                      ("algorithm_id", "algorithm_version", "input_file_id")):
        raise RunError("invalid_params", "请检查算法版本、输入文件和请求字段。")
    spec = registry.get_algorithm(body["algorithm_id"], body["algorithm_version"])
    if spec is None:
        raise RunError("not_found", "算法或版本不存在。", 404)
    params, error = registry.validate_params(spec, body.get("params", {}))
    if error:
        raise RunError("invalid_params", error)
    return spec, params


def validate_input_image(data: bytes) -> str:
    """Check the A2 image contract without enqueueing and return its verified media type."""
    from PIL import Image

    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as image:
            if max(image.size) > MAX_SIDE:
                raise RunError("payload_too_large", f"图片边长不能超过 {MAX_SIDE} 像素。", 413)
            if getattr(image, "n_frames", 1) != 1:
                raise RunError("invalid_params", "请选择单帧图片。")
            media_type = "image/png" if image.format == "PNG" else "image/jpeg"
            image.verify()
        # verify 检查容器与校验和，重新打开后实际解码，拒绝截断的 JPEG 等损坏输入。
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as image:
            image.load()
        return media_type
    except Image.DecompressionBombError as exc:
        raise RunError("payload_too_large", "图片尺寸过大。", 413) from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise RunError("invalid_params", "请选择完整、可读取的 PNG 或 JPEG 图片。") from exc


def submit_run(session: Session, actor: dict, body: dict) -> dict:
    result = enqueue_run(session, actor, body)
    session.commit()
    return result


def check_run_input(session: Session, actor: dict, body: dict, *, explicit=False) -> tuple[dict, dict]:
    """A2 校验，不写入运行；显式确认不允许服务端代填参数。"""
    require_access(actor, create=True)
    spec, params = validate_input(body)
    if explicit and ("params" not in body or params.keys() != body["params"].keys()):
        raise RunError("invalid_params", "请明确提供方案中的全部参数。")
    class_id = body.get("class_id")
    if class_id is not None:
        if not _id(class_id) or not any(c["class_id"] == class_id for c in actor.get("classes", [])):
            raise RunError("not_found", "不在该班级的可用范围内。", 404)
    if not is_algorithm_bound(session, body["case_id"], body["version"],
                              body["algorithm_id"], body["algorithm_version"]):
        raise RunError("not_found", "该案例版本未绑定此算法。", 404)
    algorithm = session.get(Algorithm, (body["algorithm_id"], body["algorithm_version"]))
    if algorithm is None or not algorithm.deployed:
        raise RunError("service_unavailable", "此算法尚未部署，暂时无法运行。", 503)
    source = read_file(session, actor, body["input_file_id"])
    if source is None:
        raise RunError("not_found", "输入文件不存在。", 404)
    validate_input_image(source[1])
    return spec, params


def enqueue_run(session: Session, actor: dict, body: dict, *, explicit=False) -> dict:
    """A2 入队；调用方可在同一事务中保存工具事件后再提交。"""
    spec, params = check_run_input(session, actor, body, explicit=explicit)
    run_id = f"run_{uuid4().hex}"
    session.add(Run(
        run_id=run_id, owner_id=actor["user_id"], class_id=body.get("class_id"),
        case_id=body["case_id"], version=body["version"],
        algorithm_id=body["algorithm_id"], algorithm_version=body["algorithm_version"],
        input_file_id=body["input_file_id"], params=params, timeout_s=spec["timeout_s"],
    ))
    return {"run_id": run_id, "status": "queued"}


def _public(row: Run) -> dict:
    elapsed = None
    if row.ended_at and row.started_at:
        elapsed = int((row.ended_at - row.started_at).total_seconds() * 1000)
    return {
        "run_id": row.run_id, "status": row.status,
        "outputs": [{"file_id": out.file_id, "label": out.label} for out in row.outputs],
        "elapsed_ms": elapsed,
        "error": {"code": row.error_code, "message": row.error_message} if row.status == "failed" else None,
    }


def get_run(session: Session, actor: dict, run_id: str, *, include_source=False) -> dict:
    owner_id = require_access(actor)
    if not _id(run_id):
        raise RunError("not_found", "运行记录不存在。", 404)
    row = session.scalar(select(Run).where(Run.run_id == run_id, Run.owner_id == owner_id))
    if row is None:
        raise RunError("not_found", "运行记录不存在。", 404)
    result = _public(row)
    if include_source:
        result["source"] = {key: getattr(row, key) for key in ("case_id", "version", "algorithm_id", "algorithm_version")}
    return result


def list_runs(session: Session, actor: dict, case_id=None, version=None) -> list[dict]:
    owner_id = require_access(actor)
    statement = select(Run).where(Run.owner_id == owner_id).options(selectinload(Run.outputs))
    if case_id is not None or version is not None:
        validate_case(case_id, version)
        statement = statement.where(Run.case_id == case_id, Run.version == version)
    return [_public(row) for row in session.scalars(statement.order_by(Run.created_at.desc()))]


def class_run_statuses(session: Session, class_id: str, start: datetime, end: datetime):
    """E2 仅需要授权班级在区间内结束的运行状态。"""
    query = select(Run.status).where(Run.class_id == class_id, Run.ended_at >= start, Run.ended_at < end)
    return session.execute(query).mappings().all()


def read_output(session: Session, actor: dict, run_id: str, file_id: str) -> bytes:
    owner_id = require_access(actor)
    if not _id(run_id) or not _id(file_id):
        raise RunError("not_found", "产物不存在。", 404)
    output = session.scalar(select(RunOutput).join(Run).where(
        Run.owner_id == owner_id, Run.status == "succeeded",
        RunOutput.run_id == run_id, RunOutput.file_id == file_id,
    ))
    result = read_file(session, actor, file_id) if output else None
    if result is None:
        raise RunError("not_found", "产物不存在。", 404)
    return result[1]
