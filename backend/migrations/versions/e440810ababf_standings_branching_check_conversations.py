"""standings, branching, check conversations

Existing data is converted rather than dropped:
- concept standing derived from mastery (>= 0.75 passed, attempted → learning)
- curricula keep their status; new learning-path columns get defaults
- each lesson's question/answer/feedback becomes its check conversation

Revision ID: e440810ababf
Revises: bacc31258f21
Create Date: 2026-10-17 18:21:00.183372

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e440810ababf"
down_revision: str | Sequence[str] | None = "bacc31258f21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "concept_states",
        sa.Column("standing", sa.String(length=16), nullable=False, server_default="new"),
    )
    op.execute(
        "UPDATE concept_states SET standing = CASE "
        "WHEN mastery >= 0.75 THEN 'passed' WHEN attempts > 0 THEN 'learning' ELSE 'new' END"
    )
    op.add_column(
        "concepts",
        sa.Column("area", sa.String(length=100), nullable=False, server_default="Core"),
    )
    op.add_column("curricula", sa.Column("error", sa.Text(), nullable=True))
    op.add_column(
        "curricula",
        sa.Column("branch_mode", sa.String(length=16), nullable=False, server_default="branch"),
    )
    op.add_column("curricula", sa.Column("focus_concept", sa.String(length=100), nullable=True))
    op.add_column("curricula", sa.Column("focus_area", sa.String(length=100), nullable=True))

    op.add_column(
        "lessons",
        sa.Column(
            "messages",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
    )
    op.add_column(
        "lessons", sa.Column("follow_ups", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("lessons", sa.Column("passed", sa.Boolean(), nullable=True))
    op.add_column("lessons", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        """
        UPDATE lessons SET
          messages = jsonb_build_array(jsonb_build_object('role', 'tutor', 'text', check_question))
            || CASE WHEN answer IS NULL THEN '[]'::jsonb ELSE jsonb_build_array(
                 jsonb_build_object('role', 'learner', 'text', answer),
                 jsonb_build_object('role', 'tutor', 'text', coalesce(feedback, ''))) END,
          finished_at = answered_at,
          passed = CASE WHEN score IS NULL THEN NULL ELSE score >= 0.7 END
        """
    )
    op.alter_column("lessons", "explanation", existing_type=sa.TEXT(), nullable=True)
    op.alter_column("lessons", "example", existing_type=sa.TEXT(), nullable=True)
    op.drop_column("lessons", "feedback")
    op.drop_column("lessons", "check_question")
    op.drop_column("lessons", "answer")
    op.drop_column("lessons", "answered_at")


def downgrade() -> None:
    op.add_column(
        "lessons",
        sa.Column("answered_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
    )
    op.add_column("lessons", sa.Column("answer", sa.TEXT(), nullable=True))
    op.add_column(
        "lessons",
        sa.Column("check_question", sa.TEXT(), nullable=False, server_default=""),
    )
    op.add_column("lessons", sa.Column("feedback", sa.TEXT(), nullable=True))
    op.execute(
        """
        UPDATE lessons SET
          check_question = coalesce(messages->0->>'text', ''),
          answer = messages->1->>'text',
          feedback = messages->-1->>'text',
          answered_at = finished_at,
          explanation = coalesce(explanation, ''),
          example = coalesce(example, '')
        """
    )
    op.alter_column("lessons", "example", existing_type=sa.TEXT(), nullable=False)
    op.alter_column("lessons", "explanation", existing_type=sa.TEXT(), nullable=False)
    op.drop_column("lessons", "finished_at")
    op.drop_column("lessons", "passed")
    op.drop_column("lessons", "follow_ups")
    op.drop_column("lessons", "messages")
    op.drop_column("curricula", "focus_area")
    op.drop_column("curricula", "focus_concept")
    op.drop_column("curricula", "branch_mode")
    op.drop_column("curricula", "error")
    op.drop_column("concepts", "area")
    op.drop_column("concept_states", "standing")
