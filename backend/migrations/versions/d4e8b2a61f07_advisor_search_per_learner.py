"""advisor search per learner

Revision ID: d4e8b2a61f07
Revises: c3a91d07e5b2
Create Date: 2026-11-02 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e8b2a61f07"
down_revision: str | Sequence[str] | None = "c3a91d07e5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Web search for the course advisor moves out of Dev settings to the account, set by an
    admin (TECH_SPEC D96). Those who had it on in Dev settings keep it."""
    op.add_column(
        "learners",
        sa.Column("advisor_search", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE learners SET advisor_search = true WHERE dev_options->>'advisor_search' = 'true'"
    )
    op.execute("UPDATE learners SET dev_options = dev_options - 'advisor_search'")


def downgrade() -> None:
    op.execute(
        "UPDATE learners SET dev_options = dev_options || '{\"advisor_search\": true}'::jsonb "
        "WHERE advisor_search"
    )
    op.drop_column("learners", "advisor_search")
