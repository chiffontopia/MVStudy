"""Link a private assistant message to one confirmed experiment."""

from alembic import op
import sqlalchemy as sa

revision = "0015_assistant_run_links"
down_revision = "0014_assistant_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_run_links",
        sa.Column("action_id", sa.Text, primary_key=True),
        sa.Column("message_id", sa.Text, sa.ForeignKey("assistant_messages.message_id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.run_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("message_id", name="uq_assistant_run_links_message"),
        sa.UniqueConstraint("run_id", name="uq_assistant_run_links_run"),
        sa.CheckConstraint("revision > 0", name="ck_assistant_run_links_revision"),
    )


def downgrade() -> None:
    op.drop_table("assistant_run_links")
