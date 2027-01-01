"""Persist private assistant conversations and paired turns."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0014_assistant_chat"
down_revision = "0013_assignment_policy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversations",
        sa.Column("conversation_id", sa.Text, primary_key=True),
        sa.Column("owner_id", sa.Text, sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("summary", postgresql.JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("summary_through", sa.BigInteger, server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_assistant_conversations_owner_recent", "assistant_conversations",
                    ["owner_id", sa.text("updated_at DESC"), sa.text("conversation_id DESC")])
    op.create_table(
        "assistant_messages",
        sa.Column("message_id", sa.Text, primary_key=True),
        sa.Column("conversation_id", sa.Text,
                  sa.ForeignKey("assistant_conversations.conversation_id", ondelete="CASCADE"), nullable=False),
        sa.Column("turn_id", sa.Text, nullable=False),
        sa.Column("seq", sa.BigInteger, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("referenced_case_ids", postgresql.ARRAY(sa.Text), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("knowledge_ids", postgresql.ARRAY(sa.Text), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_assistant_messages_conversation_seq"),
        sa.UniqueConstraint("turn_id", "role", name="uq_assistant_messages_turn_role"),
        sa.CheckConstraint("seq > 0", name="ck_assistant_messages_seq"),
        sa.CheckConstraint("(role = 'user' AND status = 'completed') OR "
                           "(role = 'assistant' AND status IN ('streaming', 'completed', 'stopped', 'failed'))",
                           name="ck_assistant_messages_role_status"),
    )
    op.create_index("ux_assistant_messages_streaming", "assistant_messages", ["conversation_id"], unique=True,
                    postgresql_where=sa.text("status = 'streaming'"))


def downgrade() -> None:
    op.drop_table("assistant_messages")
    op.drop_table("assistant_conversations")
