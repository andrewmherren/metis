"""maps start at medium (TECH_SPEC D53)

Only the default for new maps; existing maps keep their level.

Revision ID: 0aaf39bd2bb4
Revises: f892c3d3d9bb
Create Date: 2026-10-19 15:01:29.689615

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0aaf39bd2bb4"
down_revision: str | Sequence[str] | None = "f892c3d3d9bb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("curricula", "complexity", server_default="medium")


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("curricula", "complexity", server_default="easy")
