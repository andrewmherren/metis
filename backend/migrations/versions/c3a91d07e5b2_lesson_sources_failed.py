"""lesson sources failed

Revision ID: c3a91d07e5b2
Revises: be54f1dde4a8
Create Date: 2026-10-25 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3a91d07e5b2"
down_revision: str | Sequence[str] | None = "be54f1dde4a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """A lesson whose web search failed was written without sources (TECH_SPEC D88)."""
    op.add_column(
        "lessons",
        sa.Column("sources_failed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("lessons", "sources_failed")
