"""Short owner-scoped transactions; never hold a database lock across a model call."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from .models import Conversation, Message
from .turns import AssistantError

TURN_TIMEOUT = 60


class DuplicateTurn(AssistantError):
    def __init__(self, conversation_id):
        super().__init__("duplicate_turn", "这次提问已受理，请打开对应会话。"
                         if conversation_id else "回合编号不可用，请重新发送。", 409)
        self.conversation_id = conversation_id


def owned_conversation(session, owner_id, conversation_id, *, lock=False):
    query = select(Conversation).where(
        Conversation.owner_id == owner_id, Conversation.conversation_id == conversation_id,
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise AssistantError("not_found", "会话不存在。", 404)
    return row


def expire_turn(session, conversation_id):
    session.execute(update(Message).where(
        Message.conversation_id == conversation_id, Message.status == "streaming",
        Message.created_at <= func.now() - timedelta(seconds=TURN_TIMEOUT),
    ).values(status="failed", updated_at=func.now()))


def _check_replay(session, owner_id, turn_id):
    saved = session.execute(select(Conversation.owner_id, Conversation.conversation_id)
                            .join(Message).where(Message.turn_id == turn_id, Message.role == "user")).one_or_none()
    if saved:
        raise DuplicateTurn(saved.conversation_id if saved.owner_id == owner_id else None)


def _recent_pairs(session, conversation_id):
    user = aliased(Message)
    pairs = session.execute(select(user.content, Message.content).join(
        user, (user.turn_id == Message.turn_id) & (user.role == "user"),
    ).where(Message.conversation_id == conversation_id, Message.role == "assistant", Message.status == "completed")
      .order_by(Message.seq.desc()).limit(6)).all()
    return pairs


def accept_turn(factory, owner_id, conversation_id, turn_id, question, resolve_model):
    try:
        with factory.begin() as session:
            row = owned_conversation(session, owner_id, conversation_id, lock=True) if conversation_id else None
            _check_replay(session, owner_id, turn_id)
            if row:
                expire_turn(session, conversation_id)
                if session.scalar(select(Message.message_id).where(
                    Message.conversation_id == conversation_id, Message.status == "streaming",
                )):
                    raise AssistantError("turn_in_progress", "当前回答尚未结束。", 409)
            settings = resolve_model()
            if row:
                last_seq = session.scalar(select(func.max(Message.seq)).where(
                    Message.conversation_id == conversation_id,
                )) or 0
                pairs = _recent_pairs(session, conversation_id)
                row.updated_at = func.now()
            else:
                conversation_id = uuid4().hex
                row = Conversation(conversation_id=conversation_id, owner_id=owner_id,
                                   title=" ".join(question.split())[:120])
                session.add(row)
                session.flush()
                last_seq, pairs = 0, []
            message_id = uuid4().hex
            session.add_all([
                Message(message_id=uuid4().hex, conversation_id=conversation_id, turn_id=turn_id,
                        seq=last_seq + 1, role="user", content=question, status="completed"),
                Message(message_id=message_id, conversation_id=conversation_id, turn_id=turn_id,
                        seq=last_seq + 2, role="assistant", content="", status="streaming"),
            ])
        return conversation_id, message_id, pairs, settings
    except IntegrityError as error:
        # Concurrent first sends can both miss the replay until the unique key arbitrates.
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) != "uq_assistant_messages_turn_role":
            raise
        with factory() as session:
            _check_replay(session, owner_id, turn_id)
        raise DuplicateTurn(None) from None


def is_streaming(factory, message_id):
    with factory() as session:
        return session.scalar(select(Message.status).where(Message.message_id == message_id)) == "streaming"


def finish_turn(factory, message_id, status, content=""):
    with factory.begin() as session:
        result = session.execute(update(Message).where(
            Message.message_id == message_id, Message.status == "streaming",
        ).values(status=status, content=content, updated_at=func.now()))
        return result.rowcount == 1
