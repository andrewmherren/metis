"""course shares (TECH_SPEC D60)

Revision ID: 7816996e5e22
Revises: 7bb41b33c933
Create Date: 2026-10-19 17:27:39.615583

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "7816996e5e22"
down_revision: str | Sequence[str] | None = "7bb41b33c933"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "course_shares",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("from_learner_id", sa.Uuid(), nullable=False),
        sa.Column("source_curriculum_id", sa.Uuid(), nullable=True),
        sa.Column("to_email", sa.String(length=320), nullable=False),
        sa.Column("topic", sa.String(length=1000), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("concepts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("copy_curriculum_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["from_learner_id"], ["learners.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_course_shares_from_learner_id"), "course_shares", ["from_learner_id"], unique=False
    )
    op.create_index(
        op.f("ix_course_shares_source_curriculum_id"),
        "course_shares",
        ["source_curriculum_id"],
        unique=False,
    )
    op.create_index(op.f("ix_course_shares_to_email"), "course_shares", ["to_email"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_course_shares_to_email"), table_name="course_shares")
    op.drop_index(op.f("ix_course_shares_source_curriculum_id"), table_name="course_shares")
    op.drop_index(op.f("ix_course_shares_from_learner_id"), table_name="course_shares")
    op.drop_table("course_shares")
