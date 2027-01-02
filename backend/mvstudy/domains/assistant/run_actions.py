"""G4: a signed current selection, a durable association, and one A2 submission."""

from json import dumps
from time import monotonic
from uuid import uuid4

from flask import current_app, jsonify, request
from itsdangerous import BadData, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from mvstudy.domains.experiments import RunError, check_run_input, enqueue_run, get_run, require_access
from mvstudy.domains.platform import load_current_actor

from .chat_store import owned_conversation
from .events import limit_wait, publish_pending, stage_event
from .experiment_draft import TOKEN
from .models import Conversation, Message, RunLink
from .turns import AssistantError


CONFIRM_SECONDS = 300
RECEIPT_SECONDS = 3600
MAX_REVISION = 2**31 - 1
SELECTION = {"case_id", "version", "algorithm_id", "algorithm_version", "input_file_id", "params"}
ANCHOR = {"conversation_id", "message_id"}
EDIT = {"action_id", "expected_revision"}


def _identifier(value):
    return isinstance(value, str) and TOKEN.fullmatch(value)


def _revision(value):
    return type(value) is int and 1 <= value <= MAX_REVISION


def _not_found():
    return AssistantError("not_found", "实验方案不存在。", 404)


def _conflict():
    return AssistantError("stale_action", "实验方案已更新或已提交。", 409)


def _serializer(secret, purpose):
    return URLSafeTimedSerializer(secret, salt="mvstudy-assistant-g4-" + purpose)


def _owned_link(session, owner_id, action_id, *, lock=False):
    if not _identifier(action_id):
        raise _not_found()
    anchor = session.execute(select(Message.conversation_id, Message.message_id).join(RunLink).join(Conversation)
                             .where(RunLink.action_id == action_id, Conversation.owner_id == owner_id)).one_or_none()
    if anchor is None:
        raise _not_found()
    if lock:
        owned_conversation(session, owner_id, anchor.conversation_id, lock=True)
    link = session.get(RunLink, action_id)
    if link is None:
        raise _not_found()
    return link, anchor.conversation_id


def _visible(link):
    return {"action_id": link.action_id, "revision": link.revision, "run_id": link.run_id}


def _binding(actor, link, conversation_id):
    return {"owner_id": actor["user_id"], "conversation_id": conversation_id, "message_id": link.message_id,
            "action_id": link.action_id, "revision": link.revision}


def read_run_receipt(secret, actor, conversation_id, run_id, receipt):
    """G5 verifies a receipt before using selection; callers still reauthorize A3 and F1."""
    serializer = _serializer(secret, "receipt")
    expired = False
    try:
        if not isinstance(receipt, str) or len(receipt) > 8192:
            raise BadData("invalid receipt")
        try:
            claim = serializer.loads(receipt, max_age=RECEIPT_SECONDS)
        except SignatureExpired:
            expired = True
            claim = serializer.loads(receipt)  # Still verify signature and binding; expiry only drops input access.
    except BadData:
        raise AssistantError("invalid_receipt", "实验回执无效或已过期。") from None
    if (claim["owner_id"], claim["conversation_id"], claim["run_id"]) != (actor["user_id"], conversation_id, run_id):
        raise AssistantError("invalid_receipt", "实验回执不属于该运行。")
    return None if expired else claim["selection"]


def linked_runs(session, conversation_id, *, include_pending=False):
    """Call only after verifying conversation ownership; no execution selection is stored here."""
    query = select(RunLink).join(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
    return session.scalars(query if include_pending else query.where(RunLink.run_id.is_not(None)))


def _prepare(session, owner_id, secret, body):
    required = SELECTION | ANCHOR
    if (not isinstance(body, dict) or (body.keys() - {"class_id"}) not in (required, required | EDIT)
            or not all(_identifier(body[key]) for key in ANCHOR)
            or ("action_id" in body and (not _identifier(body["action_id"]) or not _revision(body["expected_revision"])))):
        raise AssistantError("invalid_params", "请提供完整实验方案和对应消息。")
    conversation_id, message_id = body["conversation_id"], body["message_id"]
    owned_conversation(session, owner_id, conversation_id, lock=True)
    actor = load_current_actor(session, owner_id)
    require_access(actor, create=True)
    anchor = session.get(Message, message_id)
    if anchor is None or anchor.conversation_id != conversation_id or (anchor.role, anchor.status) != ("assistant", "completed"):
        raise _not_found()
    link = session.scalar(select(RunLink).where(RunLink.message_id == message_id))
    if link is not None:
        if link.run_id or link.revision == MAX_REVISION or (body.get("action_id"), body.get("expected_revision")) != (link.action_id, link.revision):
            # Same owner, same anchor: recover a lost prepare response without issuing a second action.
            return {"error": {"code": "stale_action", "message": str(_conflict())}, **_visible(link)}, 409
        link.revision += 1
    elif "action_id" in body:
        raise _conflict()
    else:
        link = RunLink(action_id="act_" + uuid4().hex, message_id=message_id, revision=1)
        session.add(link)
    selection = {key: value for key, value in body.items() if key in SELECTION | {"class_id"}}
    try:
        dumps(selection, ensure_ascii=False).encode("utf-8")
    except UnicodeError:
        raise AssistantError("invalid_params", "实验方案包含无效字符。") from None
    _, selection["params"] = check_run_input(session, actor, selection, explicit=True)
    credential = _serializer(secret, "confirmation").dumps({**_binding(actor, link, conversation_id), "selection": selection})
    return {"action_id": link.action_id, "revision": link.revision, "confirmation": credential}, 201


def _confirm(session, owner_id, secret, action_id, body):
    if (not isinstance(body, dict) or body.keys() != {"revision", "confirmation"} or not _revision(body["revision"])
            or not isinstance(body["confirmation"], str) or len(body["confirmation"]) > 8192):
        raise AssistantError("invalid_params", "请提供对应修订和确认凭据。")
    link, conversation_id = _owned_link(session, owner_id, action_id, lock=True)
    actor = load_current_actor(session, owner_id)
    require_access(actor, create=True)
    if link.revision != body["revision"]:
        raise _conflict()
    serializer = _serializer(secret, "confirmation")
    expired = False
    try:
        try:
            claim = serializer.loads(body["confirmation"], max_age=CONFIRM_SECONDS)
        except SignatureExpired:
            expired = True
            claim = serializer.loads(body["confirmation"])
        if any(claim[key] != value for key, value in _binding(actor, link, conversation_id).items()):
            raise BadData("wrong action binding")
    except BadData:
        raise AssistantError("invalid_confirmation", "实验确认凭据无效。") from None

    if link.run_id:
        result, status = get_run(session, actor, link.run_id), 200
    else:
        if expired:
            raise AssistantError("confirmation_expired", "确认已过期，请重新核对方案。", 409)
        result, status = enqueue_run(session, actor, claim["selection"], explicit=True), 202
        session.flush()  # The A2 row must exist before updating the G4 foreign key.
        link.run_id = result["run_id"]
        stage_event(session, "run_algorithm", actor, claim["selection"], result)
    response = {"action_id": action_id, "run_id": result["run_id"], "status": result["status"]}
    if not expired:
        response["receipt"] = _serializer(secret, "receipt").dumps({**claim, "run_id": result["run_id"]})
    return response, status


def register_run_actions(api, actor_provider):
    def route(operation, *, creates, publish=False):
        actor = actor_provider()
        factory = current_app.extensions["session_factory"]
        deadline = monotonic() + 10
        try:
            owner_id = require_access(actor, create=creates)
            with factory.begin() as session:
                limit_wait(session, deadline)
                payload, status = operation(session, owner_id, current_app.config["JWT_SECRET"])
        except RunError as error:
            raise AssistantError(error.code, str(error), error.status) from error
        except DBAPIError:
            raise AssistantError("service_unavailable", "暂时无法核对实验状态，请检查原方案。", 503) from None
        if publish:
            publish_pending(factory, deadline)
        return jsonify(payload), status

    @api.post("/assistant/actions")
    def actions_prepare():
        return route(lambda session, owner, secret: _prepare(session, owner, secret, request.get_json(silent=True)), creates=True)

    @api.post("/assistant/actions/<action_id>/confirm")
    def actions_confirm(action_id):
        return route(lambda session, owner, secret: _confirm(session, owner, secret, action_id, request.get_json(silent=True)),
                     creates=True, publish=True)

    @api.get("/assistant/actions/<action_id>")
    def actions_get(action_id):
        def get(session, owner, _secret):
            link, _ = _owned_link(session, owner, action_id)
            if link.run_id:
                get_run(session, actor_provider(), link.run_id)
            return _visible(link), 200

        return route(get, creates=False, publish=True)
