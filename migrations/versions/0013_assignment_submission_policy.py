"""Make late submissions and resubmitting graded work per-assignment settings."""

from alembic import op
import sqlalchemy as sa

revision = "0013_assignment_policy"
down_revision = "0012_course_pack"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assignments", sa.Column(
        "allow_late", sa.Boolean(), nullable=False, server_default=sa.false(),
    ))
    op.add_column("assignments", sa.Column(
        "allow_resubmit_after_grade", sa.Boolean(), nullable=False, server_default=sa.true(),
    ))


def downgrade() -> None:
    op.drop_column("assignments", "allow_resubmit_after_grade")
    op.drop_column("assignments", "allow_late")
