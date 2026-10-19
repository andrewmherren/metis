"""dev options on the account (TECH_SPEC D57)

Revision ID: ea8a1a19b175
Revises: 97f3897016fa
Create Date: 2026-10-19 17:09:42.483962

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "ea8a1a19b175"
down_revision: str | Sequence[str] | None = "97f3897016fa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "learners",
        sa.Column(
            "dev_options",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("learners", "dev_options")
