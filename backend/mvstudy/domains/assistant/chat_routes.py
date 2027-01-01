"""G2 private conversations and G3 chat on the formal assistant Blueprint."""

import asyncio
import json
import logging
import re
from contextlib import aclosing
from time import monotonic

from flask import Response, current_app, jsonify, request
from sqlalchemy import func, select

from .chat_model import check_teaching_text, configured_chat_model, generate_answer
from .chat_store import (
    TURN_TIMEOUT, DuplicateTurn, accept_turn, append_delta, expire_turn, finish_turn, owned_conversation,
    stop_turn, turn_status,
)
from .learning_context import refresh_summary, teaching_input
from .models import Conversation, Message
from .turns import AssistantError


log = logging.getLogger(__name__)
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
    if not isinstance(body, dict) or body.keys() - {"conversation_id", "turn_id", "message"}:
        raise AssistantError("invalid_params", "只可发送问题和会话编号；源码及差异请使用代码评审。")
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
    return conversation_id, turn_id, message


def register_chat(api, actor_provider):
    def owner():
        actor = actor_provider()
        if actor is None:
            raise AssistantError("unauthenticated", "请登录。", 401)
        return actor["user_id"]

    @api.after_request
    def private_response(response):
        if request.endpoint in {"assistant.conversations", "assistant.conversation", "assistant.chat", "assistant.stop"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    @api.get("/assistant/conversations")
    def conversations():
        owner_id = owner()
        with current_app.extensions["session_factory"]() as session:
            rows = session.scalars(select(Conversation).where(Conversation.owner_id == owner_id)
                                   .order_by(Conversation.updated_at.desc(), Conversation.conversation_id.desc()))
            return jsonify(items=[conversation_info(row) for row in rows])

    @api.route("/assistant/conversations/<conversation_id>", methods=["GET", "PATCH", "DELETE"])
    def conversation(conversation_id):
        owner_id = owner()
        if not IDENTIFIER.fullmatch(conversation_id):
            raise AssistantError("not_found", "会话不存在。", 404)
        with current_app.extensions["session_factory"].begin() as session:
            row = owned_conversation(session, owner_id, conversation_id, lock=True)
            if request.method == "PATCH":
                body = request.get_json(silent=True)
                if not isinstance(body, dict) or body.keys() != {"title"} or not valid_text(body["title"], 120):
                    raise AssistantError("invalid_title", "请输入 1～120 字的会话标题。")
                row.title, row.updated_at = body["title"].strip(), func.now()
                session.flush()
                return jsonify(conversation_info(row))
            if request.method == "DELETE":
                session.delete(row)
                return "", 204
            expire_turn(session, conversation_id)
            messages = session.scalars(select(Message).where(Message.conversation_id == conversation_id)
                                       .order_by(Message.seq))
            return jsonify(**conversation_info(row), messages=[message_info(message) for message in messages])

    @api.post("/assistant/turns/<turn_id>/stop")
    def stop(turn_id):
        owner_id = owner()
        if not IDENTIFIER.fullmatch(turn_id):
            raise AssistantError("not_found", "回合不存在。", 404)
        return jsonify(stop_turn(current_app.extensions["session_factory"], owner_id, turn_id))

    @api.post("/assistant/chat")
    def chat():
        owner_id = owner()
        conversation_id, turn_id, question = chat_input()
        factory = current_app.extensions["session_factory"]
        deadline = monotonic() + TURN_TIMEOUT
        try:
            conversation_id, message_id, context, settings = accept_turn(
                factory, owner_id, conversation_id, turn_id, question,
                lambda: configured_chat_model(current_app.config, current_app.testing),
                current_app.config.get("ASSISTANT_CHAT_SUMMARY_ENABLED") is True,
            )
        except DuplicateTurn as error:
            recovery = {"conversation_id": error.conversation_id} if error.conversation_id else {}
            return jsonify(error={"code": error.code, "message": str(error)}, **recovery), error.status

        def event(name, seq, **data):
            payload = {"conversation_id": conversation_id, "turn_id": turn_id, "message_id": message_id, "seq": seq, **data}
            return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        async def answer():
            summary = await refresh_summary(factory, owner_id, conversation_id, message_id, context, settings, deadline)
            if turn_status(factory, message_id) != "streaming":
                return
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            inputs = teaching_input(summary, context.recent, question)
            async with aclosing(generate_answer(settings, inputs, remaining)) as deltas:
                async for delta in deltas:
                    yield delta

        def stream():
            seq = 1
            failure = ("chat_failed", "回答未完成，可以继续提问。")
            try:
                yield event("turn.started", seq)
                status = turn_status(factory, message_id)
                if status == "streaming":
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    with asyncio.Runner() as runner:
                        deltas = answer()
                        pending = None
                        try:
                            while status == "streaming":
                                if pending is None:
                                    pending = runner.get_loop().create_task(anext(deltas))
                                remaining = deadline - monotonic()
                                if remaining <= 0:
                                    raise TimeoutError
                                ready, _ = runner.run(asyncio.wait({pending}, timeout=min(1, remaining)))
                                if not ready:
                                    status = turn_status(factory, message_id)
                                    if status == "streaming":
                                        yield ": keep-alive\n\n"
                                    continue
                                try:
                                    delta = pending.result()
                                except StopAsyncIteration:
                                    status = finish_turn(factory, message_id, "completed" if monotonic() < deadline else "failed")
                                    break
                                finally:
                                    pending = None
                                if monotonic() >= deadline:
                                    raise TimeoutError
                                if not append_delta(factory, message_id, delta):
                                    status = turn_status(factory, message_id)
                                    break
                                seq += 1
                                yield event("message.delta", seq, text=delta)
                        finally:
                            runner.run(close_deltas(deltas, pending))
            except GeneratorExit:
                finish_turn(factory, message_id, "stopped")
                raise
            except TimeoutError:
                failure = ("chat_timeout", "回答超时，可以继续提问。")
                status = finish_turn(factory, message_id, "failed")
            except Exception as error:
                # Provider errors can contain request text, auth headers or URLs.
                log.warning("聊天生成失败 (%s)", type(error).__name__)
                status = finish_turn(factory, message_id, "failed")
            if status in {"completed", "stopped"}:
                yield event("turn.completed", seq + 1, status=status)
            else:
                code, message = failure if status else ("turn_unavailable", "会话已删除。")
                yield event("turn.failed", seq + 1, code=code, message=message)

        return Response(stream(), mimetype="text/event-stream", headers={"X-Accel-Buffering": "no"})


async def close_deltas(deltas, pending):
    if pending is not None:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
    await deltas.aclose()
