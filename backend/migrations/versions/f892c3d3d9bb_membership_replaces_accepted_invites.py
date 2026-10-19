"""membership replaces accepted invites (TECH_SPEC D51)

Accounts whose invite was accepted become members, and those invites are deleted.

Revision ID: f892c3d3d9bb
Revises: 9f520c7341e0
Create Date: 2026-10-19 13:01:06.066601

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f892c3d3d9bb"
down_revision: str | Sequence[str] | None = "9f520c7341e0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "learners",
        sa.Column("member", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute(
        """
        UPDATE learners SET member = true
        WHERE kind = 'account' AND lower(email) IN
            (SELECT email FROM invites WHERE accepted_at IS NOT NULL)
        """
    )
    op.execute("DELETE FROM invites WHERE accepted_at IS NOT NULL")
    op.drop_column("invites", "accepted_at")


def downgrade() -> None:
    """Downgrade schema."""
    # Members' invites aren't recreated: they'd need inviting again.
    op.drop_column("learners", "member")
    op.add_column(
        "invites",
        sa.Column(
            "accepted_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True
        ),
    )
