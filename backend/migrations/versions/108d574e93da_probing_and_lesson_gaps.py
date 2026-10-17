"""probing and lesson gaps

Placement checks on the chosen concept are replaced by probing its prerequisites
(TECH_SPEC D19); existing placement sessions are relabeled as probes.

Revision ID: 108d574e93da
Revises: e440810ababf
Create Date: 2026-10-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "108d574e93da"
down_revision: str | Sequence[str] | None = "e440810ababf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "curricula",
        sa.Column(
            "probe_results",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
    )
    op.add_column(
        "lessons",
        sa.Column(
            "gaps", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"
        ),
    )
    op.execute("UPDATE lessons SET reason = 'probe' WHERE reason = 'placement'")


def downgrade() -> None:
    op.execute("UPDATE lessons SET reason = 'placement' WHERE reason = 'probe'")
    op.drop_column("lessons", "gaps")
    op.drop_column("curricula", "probe_results")
