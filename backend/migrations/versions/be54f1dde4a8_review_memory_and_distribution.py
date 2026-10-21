"""review memory and distribution (TECH_SPEC D73)

Reviews move from a doubling interval to FSRS, which keeps a stability and a difficulty per
learned concept. Existing schedules carry over: the due date stays, the last review is the
due date minus the old interval, and the interval becomes the stability (at FSRS's 90%
target, a memory's stability is the gap that schedules it). Difficulty starts mid-scale.
Courses get a review mode and a daily limit, defaulting to between lessons and 5.

Revision ID: be54f1dde4a8
Revises: 71d436220a19
Create Date: 2026-10-21 14:22:05.090942

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "be54f1dde4a8"
down_revision: str | Sequence[str] | None = "71d436220a19"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MID_DIFFICULTY = 5.0  # FSRS difficulty runs 1 to 10


def upgrade() -> None:
    op.add_column(
        "concept_states", sa.Column("last_review", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("concept_states", sa.Column("review_stability", sa.Double(), nullable=True))
    op.add_column("concept_states", sa.Column("review_difficulty", sa.Double(), nullable=True))
    op.execute(
        f"""
        UPDATE concept_states
        SET review_stability = review_interval_seconds / 86400.0,
            review_difficulty = {MID_DIFFICULTY},
            last_review = next_review - make_interval(secs => review_interval_seconds)
        WHERE next_review IS NOT NULL AND review_interval_seconds IS NOT NULL
        """
    )
    op.execute("UPDATE concept_states SET next_review = NULL WHERE review_stability IS NULL")
    op.drop_column("concept_states", "review_interval_seconds")
    op.add_column(
        "curricula",
        sa.Column(
            "review_mode", sa.String(length=20), server_default="between_lessons", nullable=False
        ),
    )
    op.add_column(
        "curricula", sa.Column("review_limit", sa.Integer(), server_default="5", nullable=True)
    )


def downgrade() -> None:
    op.drop_column("curricula", "review_limit")
    op.drop_column("curricula", "review_mode")
    op.add_column(
        "concept_states",
        sa.Column("review_interval_seconds", sa.DOUBLE_PRECISION(precision=53), nullable=True),
    )
    op.execute("UPDATE concept_states SET review_interval_seconds = review_stability * 86400.0")
    op.drop_column("concept_states", "review_difficulty")
    op.drop_column("concept_states", "review_stability")
    op.drop_column("concept_states", "last_review")
