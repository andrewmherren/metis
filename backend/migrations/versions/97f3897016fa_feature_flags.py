"""feature flags (TECH_SPEC D56)

Revision ID: 97f3897016fa
Revises: 3af93a4fae1c
Create Date: 2026-10-19 17:01:49.087263

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "97f3897016fa"
down_revision: str | Sequence[str] | None = "3af93a4fae1c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "feature_flags",
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "feature_flag_groups",
        sa.Column("flag_key", sa.String(length=40), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["flag_key"], ["feature_flags.key"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("flag_key", "group_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("feature_flag_groups")
    op.drop_table("feature_flags")
