"""G2 private conversations and G3 chat on the formal assistant Blueprint."""

import json
import re

from flask import Response, current_app, jsonify, request

from .case_evidence import selected_cases
from .chat_model import check_teaching_text
from .chat_store import DuplicateTurn, delete_conversation, list_conversations, read_history, rename_conversation, stop_turn
from .chat_turn import start_chat
from .experiment_draft import draft_input, register_experiment_inputs
from .measurement_routes import register_measurements
from .measurements import run_targets
from .run_actions import register_run_actions
from .turns import AssistantError


IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")


def conversation_info(row):
    return {"conversation_id": row.conversation_id, "title": row.title, "updated_at": row.updated_at.isoformat()}


def message_info(row):
    return {key: getattr(row, key) for key in (
        "message_id", "turn_id", "seq", "role", "content", "status", "referenced_case_ids", "knowledge_ids",
    )} | {key: getattr(row, key).isoformat() for key in ("created_at", "updated_at")}


def valid_text(value, limit):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= limit
            and "\0" not in value and value.encode("utf-8", errors="ignore").decode() == value)


def chat_input():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or body.keys() - {"conversation_id", "turn_id", "message", "cases", "draft", "targets"}:
        raise AssistantError("invalid_params", "只可发送问题、案例、实验方案和会话编号；源码及差异请使用代码评审。")
    turn_id, message = body.get("turn_id"), body.get("message")
    conversation_id = body.get("conversation_id")
    if not isinstance(turn_id, str) or not IDENTIFIER.fullmatch(turn_id):
        raise AssistantError("invalid_params", "回合编号格式无效。")
    if "conversation_id" in body and (
        not isinstance(conversation_id, str) or not IDENTIFIER.fullmatch(conversation_id)
    ):
        raise AssistantError("invalid_params", "会话编号格式无效。")
    if not valid_text(message, 4000):
        raise AssistantError("invalid_params", "请输入 1～4000 字的课程问题。")
    message = message.strip()
    check_teaching_text(message)
    targets = run_targets(body.get("targets", []))
    if targets and not conversation_id:
        raise AssistantError("invalid_target", "请指定当前会话中的运行。")
    return (conversation_id, turn_id, message, selected_cases(body.get("cases", []), IDENTIFIER),
            draft_input(body.get("draft")), targets)


def register_chat(api, actor_provider):
    register_experiment_inputs(api, actor_provider)
    register_run_actions(api, actor_provider)
    register_measurements(api, actor_provider)
    def signed_in():
        actor = actor_provider()
        if actor is None:
            raise AssistantError("unauthenticated", "请登录。", 401)
        return actor

    @api.after_request
    def private_response(response):
        if (request.endpoint in {"assistant.conversations", "assistant.conversation", "assistant.chat", "assistant.stop", "assistant.experiment_input", "assistant.measurements"}
                or (request.endpoint or "").startswith("assistant.actions_")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @api.get("/assistant/conversations")
    def conversations():
        owner_id = signed_in()["user_id"]
        rows = list_conversations(current_app.extensions["session_factory"], owner_id)
        return jsonify(items=[conversation_info(row) for row in rows])

    @api.route("/assistant/conversations/<conversation_id>", methods=["GET", "PATCH", "DELETE"])
    def conversation(conversation_id):
        owner_id = signed_in()["user_id"]
        if not IDENTIFIER.fullmatch(conversation_id):
            raise AssistantError("not_found", "会话不存在。", 404)
        factory = current_app.extensions["session_factory"]
        if request.method == "PATCH":
            body = request.get_json(silent=True)
            if not isinstance(body, dict) or body.keys() != {"title"} or not valid_text(body["title"], 120):
                raise AssistantError("invalid_title", "请输入 1～120 字的会话标题。")
            return jsonify(conversation_info(rename_conversation(factory, owner_id, conversation_id, body["title"].strip())))
        if request.method == "DELETE":
            delete_conversation(factory, owner_id, conversation_id)
            return "", 204
        row, messages, current, links = read_history(factory, owner_id, conversation_id)
        return jsonify(**conversation_info(row), messages=[
            message_info(message) | ({"referenced_cases": [current[case_id] for case_id in message.referenced_case_ids
                                                            if case_id in current]}
                                     if message.referenced_case_ids else {})
            | ({"action_id": link.action_id, "run_id": link.run_id} if (link := links.get(message.message_id)) else {})
            for message in messages
        ])

    @api.post("/assistant/turns/<turn_id>/stop")
    def stop(turn_id):
        owner_id = signed_in()["user_id"]
        if not IDENTIFIER.fullmatch(turn_id):
            raise AssistantError("not_found", "回合不存在。", 404)
        return jsonify(stop_turn(current_app.extensions["session_factory"], owner_id, turn_id))

    @api.post("/assistant/chat")
    def chat():
        actor = signed_in()
        conversation_id, turn_id, question, cases, draft, targets = chat_input()
        try:
            conversation_id, message_id, progress = start_chat(
                current_app.extensions["session_factory"], current_app.config, current_app.testing,
                actor, conversation_id, turn_id, question, cases, draft, targets,
            )
        except DuplicateTurn as error:
            recovery = {"conversation_id": error.conversation_id} if error.conversation_id else {}
            return jsonify(error={"code": error.code, "message": str(error)}, **recovery), error.status

        def stream():
            seq = 0
            try:
                for name, data in progress:
                    if name is None:
                        yield ": keep-alive\n\n"
                        continue
                    seq += 1
                    payload = {"conversation_id": conversation_id, "turn_id": turn_id, "message_id": message_id,
                               "seq": seq, **data}
                    yield f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
            finally:
                progress.close()

        return Response(stream(), mimetype="text/event-stream", headers={"X-Accel-Buffering": "no"})
