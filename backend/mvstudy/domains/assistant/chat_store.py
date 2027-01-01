"""Short owner-scoped transactions; never hold a database lock across a model call."""

from datetime import timedelta
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from .case_evidence import read_selected_cases
from .models import Conversation, Message, RunLink
from .turns import AssistantError

TURN_TIMEOUT = 60


class LearningWindow(NamedTuple):
    summary: dict
    through: int
    recent: list
    older: list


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


def _completed_pairs(conversation_id):
    user = aliased(Message)
    return select(Message.seq, user.content, Message.content).join(
        user, (user.turn_id == Message.turn_id) & (user.role == "user")
        & (user.conversation_id == Message.conversation_id) & (user.status == "completed"),
    ).where(Message.conversation_id == conversation_id, Message.role == "assistant", Message.status == "completed")


def _learning_context(session, row, summarize, allow_measurements):
    completed = _completed_pairs(row.conversation_id)
    if not allow_measurements:
        cutoff = session.scalar(select(func.min(Message.seq)).join(RunLink).where(
            Message.conversation_id == row.conversation_id, RunLink.run_id.is_not(None),
        ))
        if cutoff is not None:
            # Text remains in G2; without renewed permission only pre-run
            # complete pairs and summaries that cannot include measurements leave the host.
            completed = completed.where(Message.seq < cutoff)
            summarize = summarize and row.summary_through < cutoff
    recent = session.execute(completed.order_by(Message.seq.desc()).limit(6)).all()
    older = []
    if summarize and len(recent) == 6:
        older = session.execute(completed.where(
            Message.seq > row.summary_through, Message.seq < recent[-1][0],
        ).order_by(Message.seq).limit(6)).all()
    return LearningWindow(row.summary if summarize else {}, row.summary_through, recent, older)


def save_summary(factory, owner_id, conversation_id, message_id, expected, through, summary):
    with factory.begin() as session:
        return session.execute(update(Conversation).where(
            Conversation.conversation_id == conversation_id, Conversation.owner_id == owner_id,
            Conversation.summary_through == expected, Conversation.summary_through < through,
            select(Message.message_id).where(
                Message.message_id == message_id, Message.conversation_id == conversation_id,
                Message.status == "streaming",
            ).exists(),
        ).values(summary=summary, summary_through=through)).rowcount == 1


def accept_turn(factory, owner_id, conversation_id, turn_id, question, resolve_model, summarize, *, cases=(), allow_measurements=False):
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
            read_selected_cases(session, owner_id, cases)
            settings = resolve_model()
            if row:
                last_seq = session.scalar(select(func.max(Message.seq)).where(
                    Message.conversation_id == conversation_id,
                )) or 0
                context = _learning_context(session, row, summarize, allow_measurements)
                row.updated_at = func.now()
            else:
                conversation_id = uuid4().hex
                row = Conversation(conversation_id=conversation_id, owner_id=owner_id,
                                   title=" ".join(question.split())[:120])
                session.add(row)
                session.flush()
                last_seq, context = 0, LearningWindow({}, 0, [], [])
            message_id = uuid4().hex
            session.add_all([
                Message(message_id=uuid4().hex, conversation_id=conversation_id, turn_id=turn_id,
                        seq=last_seq + 1, role="user", content=question, status="completed",
                        referenced_case_ids=[case["case_id"] for case in cases]),
                Message(message_id=message_id, conversation_id=conversation_id, turn_id=turn_id,
                        seq=last_seq + 2, role="assistant", content="", status="streaming"),
            ])
        return conversation_id, message_id, context, settings
    except IntegrityError as error:
        # Concurrent first sends can both miss the replay until the unique key arbitrates.
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) != "uq_assistant_messages_turn_role":
            raise
        with factory() as session:
            _check_replay(session, owner_id, turn_id)
        raise DuplicateTurn(None) from None


def turn_status(factory, message_id):
    with factory() as session:
        return session.scalar(select(Message.status).where(Message.message_id == message_id))


def append_delta(factory, message_id, text):
    with factory.begin() as session:
        result = session.execute(update(Message).where(
            Message.message_id == message_id, Message.status == "streaming",
        ).values(content=Message.content + text, updated_at=func.now()))
        return result.rowcount == 1


def finish_turn(factory, message_id, status, *, knowledge_ids=()):
    with factory.begin() as session:
        changed = session.scalar(update(Message).where(
            Message.message_id == message_id, Message.status == "streaming",
        ).values(status=status, updated_at=func.now(),
                 knowledge_ids=list(knowledge_ids) if status == "completed" else []).returning(Message.status))
        return changed or session.scalar(select(Message.status).where(Message.message_id == message_id))


def stop_turn(factory, owner_id, turn_id):
    with factory.begin() as session:
        result = session.execute(select(
            Message, Message.created_at <= func.now() - timedelta(seconds=TURN_TIMEOUT),
        ).join(Conversation).where(
            Conversation.owner_id == owner_id, Message.turn_id == turn_id, Message.role == "assistant",
        ).with_for_update(of=Message)).one_or_none()
        if result is None:
            raise AssistantError("not_found", "回合不存在。", 404)
        row, expired = result
        if row.status == "streaming":
            row.status, row.updated_at = ("failed" if expired else "stopped"), func.now()
        return {"status": row.status, "conversation_id": row.conversation_id, "turn_id": turn_id,
                "message_id": row.message_id}
