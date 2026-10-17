"""lesson rounds and why

Lessons become ongoing sessions with check rounds and an "ask" mode (TECH_SPEC D21).
Existing messages are tagged as "answer" mode.

Revision ID: 915d795f293b
Revises: a7fc351db9b5
Create Date: 2026-10-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "915d795f293b"
down_revision: str | Sequence[str] | None = "a7fc351db9b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "lessons", sa.Column("round_start", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("lessons", sa.Column("why", sa.Text(), nullable=False, server_default=""))
    op.execute(
        """
        UPDATE lessons SET messages = (
          SELECT coalesce(jsonb_agg(m || '{"mode": "answer"}'::jsonb ORDER BY i), '[]'::jsonb)
          FROM jsonb_array_elements(messages) WITH ORDINALITY AS t(m, i)
        )
        """
    )


def downgrade() -> None:
    op.drop_column("lessons", "why")
    op.drop_column("lessons", "round_start")
