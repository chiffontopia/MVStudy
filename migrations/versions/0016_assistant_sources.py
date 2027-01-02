"""Track outbound ancestry and identify original experiment proposal messages."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016_assistant_sources"
down_revision = "0015_assistant_run_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assistant_conversations", sa.Column("summary_sources", JSONB))
    op.add_column("assistant_messages", sa.Column("outbound_sources", JSONB))
    op.add_column("assistant_messages", sa.Column("draft_case_id", sa.Text))


def downgrade() -> None:
    op.drop_column("assistant_messages", "draft_case_id")
    op.drop_column("assistant_messages", "outbound_sources")
    op.drop_column("assistant_conversations", "summary_sources")
