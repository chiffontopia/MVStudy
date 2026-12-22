"""正式 Q1：按 C1 可见版本读取材料，答案与提问事件共用调用方事务。"""

import logging
from datetime import datetime, timezone
from uuid import uuid4

from mvstudy.domains.analytics import record_event
from mvstudy.domains.cases import NOTEBOOK_TYPE, read_text_materials
from mvstudy.domains.platform import read_file

from .answer_events import make_answer_event
from .models import Material
from .service import answer_question


class QuestionError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code, self.status = code, status


def _materials(session, actor, case_id, version):
    for item, raw, media in read_text_materials(session, actor, case_id, version):
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            logging.getLogger(__name__).warning("跳过无法解码的课程材料 (UTF-8)")
            continue
        kind = "notebook" if media == NOTEBOOK_TYPE else item["kind"]
        yield Material(item["material_id"], case_id, version, kind, item["title"],
                       item["visibility"], content)


def ask_course(session, actor, params):
    if not actor:
        raise QuestionError("unauthenticated", "请先登录。", 401)
    if params.keys() - {"question", "case_id", "version", "class_id", "file_id"}:
        raise QuestionError("invalid_params", "请求包含未知字段。", 400)
    case_id, version = params.get("case_id"), params.get("version")
    if not isinstance(case_id, str) or not case_id.strip() or type(version) is not int or not 1 <= version <= 2**31 - 1:
        raise QuestionError("invalid_params", "请选择案例和版本。", 400)
    class_id = params.get("class_id")
    if "class_id" in params and not any(c["class_id"] == class_id for c in actor["classes"]):
        raise QuestionError("not_found", "班级不存在或不在可读范围。", 404)
    if "file_id" in params:
        # Q1 不编造图像解释：文件不可读 404，可读但本接口不提供图像讲解时 503。
        # 视觉能力走正式的 /api/images/understand（带身份授权），
        # 这与 tests/test_assistant_tools.py 的既有契约一致。
        file_id = params["file_id"]
        if not isinstance(file_id, str) or not read_file(session, actor, file_id):
            raise QuestionError("not_found", "文件不存在或不可读。", 404)
        raise QuestionError("service_unavailable", "图像讲解尚未接入。", 503)

    result = answer_question(
        params["question"],
        _materials(session, actor, case_id, version),
        actor,
        case_id=case_id,
        version=version,
    )
    event = make_answer_event(result, actor, f"question.answered:{uuid4().hex}",
                              class_id=class_id or "", occurred_at=datetime.now(timezone.utc).isoformat())
    record_event({**event, "case_id": case_id, "version": version}, session)
    return result
