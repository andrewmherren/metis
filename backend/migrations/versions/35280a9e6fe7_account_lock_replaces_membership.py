"""account lock replaces membership (TECH_SPEC D61)

Every existing account counts as let in: active accounts keep using the app.

Revision ID: 35280a9e6fe7
Revises: 7816996e5e22
Create Date: 2026-10-19 19:46:42.958305

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "35280a9e6fe7"
down_revision: str | Sequence[str] | None = "7816996e5e22"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("learners", sa.Column("admitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("learners", sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("learners", sa.Column("locked_by", sa.Uuid(), nullable=True))
    op.execute("UPDATE learners SET admitted_at = now() WHERE kind = 'account'")
    op.drop_column("learners", "member")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "learners",
        sa.Column(
            "member",
            sa.BOOLEAN(),
            server_default=sa.text("false"),
            autoincrement=False,
            nullable=False,
        ),
    )
    op.execute("UPDATE learners SET member = admitted_at IS NOT NULL")
    op.drop_column("learners", "locked_by")
    op.drop_column("learners", "locked_at")
    op.drop_column("learners", "admitted_at")
