"""Private G2–G4 persistence; shared Base, owned by the assistant domain."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mvstudy.db import Base


class Conversation(Base):
    __tablename__ = "assistant_conversations"

    conversation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    summary_through: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    summary_sources: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_assistant_conversations_owner_recent", owner_id, updated_at.desc(), conversation_id.desc()),)


class Message(Base):
    __tablename__ = "assistant_messages"

    message_id: Mapped[str] = mapped_column(Text, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("assistant_conversations.conversation_id", ondelete="CASCADE"))
    turn_id: Mapped[str] = mapped_column(Text)
    seq: Mapped[int] = mapped_column(BigInteger)
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    referenced_case_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    knowledge_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    outbound_sources: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    draft_case_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("conversation_id", "seq", name="uq_assistant_messages_conversation_seq"),
        UniqueConstraint("turn_id", "role", name="uq_assistant_messages_turn_role"),
        CheckConstraint("seq > 0", name="ck_assistant_messages_seq"),
        CheckConstraint("(role = 'user' AND status = 'completed') OR "
                        "(role = 'assistant' AND status IN ('streaming', 'completed', 'stopped', 'failed'))",
                        name="ck_assistant_messages_role_status"),
        Index("ux_assistant_messages_streaming", conversation_id, unique=True,
              postgresql_where=text("status = 'streaming'")),
    )


class RunLink(Base):
    __tablename__ = "assistant_run_links"

    action_id: Mapped[str] = mapped_column(Text, primary_key=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("assistant_messages.message_id", ondelete="CASCADE"))
    revision: Mapped[int]
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.run_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("message_id", name="uq_assistant_run_links_message"),
        UniqueConstraint("run_id", name="uq_assistant_run_links_run"),
        CheckConstraint("revision > 0", name="ck_assistant_run_links_revision"),
    )
