"""Short owner-scoped transactions; never hold a database lock across a model call."""

import logging
from contextlib import contextmanager
from datetime import timedelta
from itertools import islice
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import aliased

from mvstudy.domains.platform import load_current_actor

from .case_evidence import current_cases, read_selected_cases
from .models import Conversation, Message, RunLink
from .outbound import OutboundAccess
from .turns import AssistantError

TURN_TIMEOUT = 60
TURN_ROLE_CONSTRAINT = "uq_assistant_messages_turn_role"
log = logging.getLogger(__name__)


class LearningWindow(NamedTuple):
    summary: dict
    through: int
    recent: list
    older: list
    summary_sources: set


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


def _duplicate_constraint(error):
    return (isinstance(error, IntegrityError)
            and getattr(getattr(error.orig, "diag", None), "constraint_name", None) == TURN_ROLE_CONSTRAINT)


@contextmanager
def _chat_write(factory, *, allow_replay=False):
    try:
        with factory.begin() as session:
            yield session
    except DBAPIError as error:
        if allow_replay and _duplicate_constraint(error):
            raise
        log.warning("聊天写入失败 (%s)", type(error).__name__)
        raise AssistantError("service_unavailable", "暂时无法保存会话，请稍后重试。", 503) from None


def list_conversations(factory, owner_id):
    with factory() as session:
        return list(session.scalars(select(Conversation).where(Conversation.owner_id == owner_id)
                                    .order_by(Conversation.updated_at.desc(), Conversation.conversation_id.desc())))


def rename_conversation(factory, owner_id, conversation_id, title):
    with _chat_write(factory) as session:
        row = owned_conversation(session, owner_id, conversation_id, lock=True)
        row.title, row.updated_at = title, func.now()
        session.flush()
        session.refresh(row, ["updated_at"])
        return row


def delete_conversation(factory, owner_id, conversation_id):
    with _chat_write(factory) as session:
        session.delete(owned_conversation(session, owner_id, conversation_id, lock=True))


def linked_runs(session, conversation_id, *, include_pending=False):
    """Call only after verifying conversation ownership."""
    query = select(RunLink).join(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
    return session.scalars(query if include_pending else query.where(RunLink.run_id.is_not(None)))


def read_history(factory, owner_id, conversation_id):
    with _chat_write(factory) as session:
        row = owned_conversation(session, owner_id, conversation_id, lock=True)
        expire_turn(session, conversation_id)
        messages = list(session.scalars(select(Message).where(Message.conversation_id == conversation_id)
                                        .order_by(Message.seq)))
        actor = load_current_actor(session, owner_id)
        current = current_cases(session, actor, (case for message in messages for case in message.referenced_case_ids))
        links = {}
        if actor and "case.read" in actor["permissions"]:
            links = {link.message_id: link for link in linked_runs(session, conversation_id, include_pending=True)}
        return row, messages, current, links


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
    return select(Message.seq, user.content, Message.content, Message.outbound_sources).join(
        user, (user.turn_id == Message.turn_id) & (user.role == "user")
        & (user.conversation_id == Message.conversation_id) & (user.status == "completed"),
    ).where(Message.conversation_id == conversation_id, Message.role == "assistant", Message.status == "completed",
            Message.outbound_sources.is_not(None))


def _allowed_pairs(session, query, permits):
    rows = session.execute(query, execution_options={"yield_per": 24})
    try:
        return list(islice(((seq, question, answer, provenance["sources"])
                            for seq, question, answer, provenance in rows if permits(provenance)), 6))
    finally:
        rows.close()


def learning_window(factory, owner_id, conversation_id, config, settings):
    with factory() as session:
        row = owned_conversation(session, owner_id, conversation_id)
        permits = OutboundAccess(session, owner_id, config, settings)
        completed = _completed_pairs(row.conversation_id)
        recent = _allowed_pairs(session, completed.order_by(Message.seq.desc()), permits)
        summarize = config.get("ASSISTANT_CHAT_SUMMARY_ENABLED") is True
        keep_summary = summarize and permits(row.summary_sources)
        older = []
        if summarize and len(recent) == 6:
            older = _allowed_pairs(session, completed.where(
                Message.seq > (row.summary_through if keep_summary else 0), Message.seq < recent[-1][0],
            ).order_by(Message.seq), permits)
        return LearningWindow(row.summary if keep_summary else {}, row.summary_through, recent, older,
                              {tuple(item) for item in row.summary_sources["sources"]} if keep_summary else set())


def save_summary(factory, owner_id, conversation_id, message_id, expected, through, summary, provenance):
    with factory.begin() as session:
        return session.execute(update(Conversation).where(
            Conversation.conversation_id == conversation_id, Conversation.owner_id == owner_id,
            Conversation.summary_through == expected,
            select(Message.message_id).where(
                Message.message_id == message_id, Message.conversation_id == conversation_id,
                Message.status == "streaming",
            ).exists(),
        ).values(summary=summary, summary_through=through, summary_sources=provenance)).rowcount == 1


def accept_turn(factory, owner_id, conversation_id, turn_id, question, resolve_model, *, cases=()):
    try:
        with _chat_write(factory, allow_replay=True) as session:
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
                row.updated_at = func.now()
            else:
                conversation_id = uuid4().hex
                row = Conversation(conversation_id=conversation_id, owner_id=owner_id,
                                   title=" ".join(question.split())[:120])
                session.add(row)
                session.flush()
                last_seq = 0
            message_id = uuid4().hex
            session.add_all([
                Message(message_id=uuid4().hex, conversation_id=conversation_id, turn_id=turn_id,
                        seq=last_seq + 1, role="user", content=question, status="completed",
                        referenced_case_ids=[case["case_id"] for case in cases]),
                Message(message_id=message_id, conversation_id=conversation_id, turn_id=turn_id,
                        seq=last_seq + 2, role="assistant", content="", status="streaming"),
            ])
        return conversation_id, message_id, settings
    except IntegrityError:
        # Concurrent first sends can both miss the replay until the unique key arbitrates.
        with _chat_write(factory) as session:
            _check_replay(session, owner_id, turn_id)
        raise DuplicateTurn(None) from None


def turn_status(factory, message_id):
    with factory() as session:
        return session.scalar(select(Message.status).where(Message.message_id == message_id))


def append_delta(factory, message_id, text):
    with _chat_write(factory) as session:
        result = session.execute(update(Message).where(
            Message.message_id == message_id, Message.status == "streaming",
        ).values(content=Message.content + text, updated_at=func.now()))
        return result.rowcount == 1


def finish_turn(factory, message_id, status, *, knowledge_ids=(), provenance=None, draft_case_id=None):
    with _chat_write(factory) as session:
        changed = session.scalar(update(Message).where(
            Message.message_id == message_id, Message.status == "streaming",
        ).values(status=status, updated_at=func.now(),
                 knowledge_ids=list(knowledge_ids) if status == "completed" else [],
                 outbound_sources=provenance if status == "completed" else None,
                 draft_case_id=draft_case_id if status == "completed" else None).returning(Message.status))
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
