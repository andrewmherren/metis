"""one open lesson per curriculum

Concurrent "next" requests could each open a session for the same curriculum. Existing
duplicates are removed (keeping the newest open session) before the index is created.

Revision ID: ac2730053ee0
Revises: 108d574e93da
Create Date: 2026-10-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ac2730053ee0"
down_revision: str | Sequence[str] | None = "108d574e93da"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DELETE FROM lessons l
        WHERE l.finished_at IS NULL
          AND EXISTS (
            SELECT 1 FROM lessons newer
            WHERE newer.curriculum_id = l.curriculum_id
              AND newer.finished_at IS NULL
              AND (newer.created_at, newer.id) > (l.created_at, l.id)
          )
        """
    )
    op.create_index(
        "one_open_lesson_per_curriculum",
        "lessons",
        ["curriculum_id"],
        unique=True,
        postgresql_where=sa.text("finished_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "one_open_lesson_per_curriculum",
        table_name="lessons",
        postgresql_where=sa.text("finished_at IS NULL"),
    )
