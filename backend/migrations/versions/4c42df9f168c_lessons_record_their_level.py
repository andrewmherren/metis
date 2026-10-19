"""lessons record their level (TECH_SPEC D54)

Existing lessons take their map's level now: the best guess, and it offers no rewrites.

Revision ID: 4c42df9f168c
Revises: 0aaf39bd2bb4
Create Date: 2026-10-19 15:26:09.796866

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4c42df9f168c"
down_revision: str | Sequence[str] | None = "0aaf39bd2bb4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("lessons", sa.Column("level", sa.String(length=8), nullable=True))
    op.add_column("lessons", sa.Column("rewritten_at", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE lessons SET level = curricula.complexity FROM curricula "
        "WHERE lessons.curriculum_id = curricula.id"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("lessons", "rewritten_at")
    op.drop_column("lessons", "level")
