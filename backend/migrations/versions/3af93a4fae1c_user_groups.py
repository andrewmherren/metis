"""user groups (TECH_SPEC D55)

The admins become the built-in Admin group's members; the is_admin column goes.

Revision ID: 3af93a4fae1c
Revises: 4c42df9f168c
Create Date: 2026-10-19 16:55:29.120306

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

ADMIN_GROUP = "00000000-0000-0000-0000-00000000ad01"  # app.models.ADMIN_GROUP, as it was

# revision identifiers, used by Alembic.
revision: str = "3af93a4fae1c"
down_revision: str | Sequence[str] | None = "4c42df9f168c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("builtin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "group_members",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("learner_id", sa.Uuid(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["learner_id"], ["learners.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("group_id", "learner_id"),
    )
    op.create_index(
        op.f("ix_group_members_learner_id"), "group_members", ["learner_id"], unique=False
    )
    op.create_table(
        "invite_groups",
        sa.Column("invite_email", sa.String(length=320), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invite_email"], ["invites.email"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("invite_email", "group_id"),
    )
    op.execute(
        f"INSERT INTO groups (id, name, builtin, created_at) "
        f"VALUES ('{ADMIN_GROUP}', 'Admin', true, now())"
    )
    op.execute(
        f"INSERT INTO group_members (group_id, learner_id, added_at) "
        f"SELECT '{ADMIN_GROUP}', id, now() FROM learners WHERE is_admin"
    )
    op.drop_column("learners", "is_admin")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "learners",
        sa.Column(
            "is_admin",
            sa.BOOLEAN(),
            server_default=sa.text("false"),
            autoincrement=False,
            nullable=False,
        ),
    )
    op.execute(
        f"UPDATE learners SET is_admin = true WHERE id IN "
        f"(SELECT learner_id FROM group_members WHERE group_id = '{ADMIN_GROUP}')"
    )
    op.drop_table("invite_groups")
    op.drop_index(op.f("ix_group_members_learner_id"), table_name="group_members")
    op.drop_table("group_members")
    op.drop_table("groups")
