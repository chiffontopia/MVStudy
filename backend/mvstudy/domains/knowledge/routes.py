"""Q1 的 HTTP 面：POST /api/questions、POST /api/images/understand。"""
from flask import Blueprint, current_app, g, jsonify, request

from mvstudy.domains.cases import CatalogError

from .course import QuestionError, ask_course
from .service import DEFAULT_RETRIEVER, answer_question

knowledge_api = Blueprint("knowledge", __name__, url_prefix="/api")


def _understanding_payload(record):
    """把 UnderstandingRecord 序列化为响应；绝不返回模型内部或私有材料。"""
    material = record.material
    return {
        "kind": record.kind,
        "case_id": material.case_id if material else None,
        "status": record.status,
        "answer": record.answer,
        "basis": record.basis,
        "model_id": record.model_id,
        "model_license": record.model_license,
        "missing": record.missing,
    }


@knowledge_api.post("/questions")
def post_question():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": {"code": "invalid_json", "message": "请求内容必须是 JSON 对象。"}}), 400

    question = body.get("question")
    if not isinstance(question, str) or not question.strip():
        return jsonify({"error": {"code": "empty_question", "message": "question 不能为空。"}}), 400

    factory = current_app.extensions.get("session_factory")
    if factory is None:
        materials = current_app.extensions.get("knowledge_materials", [])
        actor = current_app.extensions.get("knowledge_actor", {"role_id": "student"})
        retriever = current_app.extensions.get("knowledge_retriever", DEFAULT_RETRIEVER)
        return jsonify(
            answer_question(
                question,
                materials,
                actor,
                retriever=retriever,
                case_id=body.get("case_id"),
                version=body.get("version"),
            )
        )
    try:
        with factory.begin() as session:
            return jsonify(ask_course(session, g.current_actor, body))
    except (CatalogError, QuestionError) as error:
        return jsonify({"error": {"code": error.code, "message": str(error)}}), error.status


@knowledge_api.post("/images/understand")
def post_image_understand():
    """看图回答：按请求身份过滤可见材料后交给视觉适配器。

    身份一律取应用 before_request 注入的 g.current_actor（JWT 校验后的真实身份），
    不接受请求体伪造 actor / role_id；未登录 401、缺权限 403。
    视觉适配器默认用本地 Qwen2.5-VL（可注入替身）；无模型/缺件时适配器返回
    insufficient_evidence，路由照常 200 返回，不伪造回答、不抛 503。
    """
    actor = getattr(g, "current_actor", None)
    if not actor:
        return jsonify({"error": {"code": "unauthenticated", "message": "请先登录。"}}), 401
    if "case.read" not in actor.get("permissions", []):
        return jsonify({"error": {"code": "forbidden", "message": "缺少 case.read 权限。"}}), 403

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": {"code": "invalid_json", "message": "请求内容必须是 JSON 对象。"}}), 400
    if body.keys() - {"kind", "question", "case_id"}:
        return jsonify({"error": {"code": "invalid_params", "message": "请求包含未知字段。"}}), 400

    kind = body.get("kind")
    question = body.get("question")
    case_id = body.get("case_id")
    if not isinstance(kind, str) or not kind:
        return jsonify({"error": {"code": "invalid_kind", "message": "kind 不能为空。"}}), 400
    if not isinstance(question, str) or not question.strip():
        return jsonify({"error": {"code": "empty_question", "message": "question 不能为空。"}}), 400
    if not isinstance(case_id, str) or not case_id:
        return jsonify({"error": {"code": "invalid_case", "message": "case_id 不能为空。"}}), 400

    from .image_understanding import IMAGE_KINDS, understand

    if kind not in IMAGE_KINDS:
        return jsonify({"error": {"code": "invalid_kind", "message": "未知图像类别。"}}), 400

    adapter = current_app.extensions.get("vision_adapter")
    if adapter is None:
        from .visual_adapter import get_default_adapter

        adapter = get_default_adapter()

    record = understand(kind, question, actor, case_id, vision_adapter=adapter)
    return jsonify(_understanding_payload(record))
