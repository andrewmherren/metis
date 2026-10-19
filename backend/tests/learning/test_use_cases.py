"""Use-case tests below the HTTP layer: transactions, locking, background work (D31)."""

from contextlib import nullcontext
from datetime import timedelta

import pytest

from app.accounts import Learners
from app.domain import CurriculumStatus
from app.learning import (
    Conflict,
    Curricula,
    CurriculumGenerator,
    CurriculumScorer,
    LearningPolicies,
    Lessons,
    Path,
)
from app.learning.background import STALE_AFTER, resume_interrupted_generation
from app.llm.profiles import PROFILES, TaskModels, TierModels
from app.models import ConceptRow, CurriculumRow, LessonRow
from app.tutor import Tutor

GOOD = "a long and thoughtful answer that clearly explains the idea in my own words here"


@pytest.fixture
def tutor(llm) -> Tutor:
    return Tutor(llm, TaskModels(PROFILES["mixed"], TierModels("s", "f")))


@pytest.fixture
def principal(session, clock):
    return Learners(session, clock, None).create_anonymous()[0]


@pytest.fixture
def make(session, tutor, clock, principal):
    def make(cls):
        return cls(session, tutor, clock, LearningPolicies(), principal)

    return make


@pytest.fixture
def curriculum_id(session, tutor, clock, make):
    view = make(Curricula).start("stock investing")
    CurriculumGenerator(lambda: nullcontext(session), tutor, clock).run(view.id)
    make(Curricula).approve(view.id, "branch")
    return view.id


def test_no_transaction_is_open_while_the_tutor_writes(session, tutor, make, curriculum_id):
    seen = []
    write_lesson = tutor.write_lesson

    def watching(*args, **kwargs):
        seen.append(session.in_transaction())
        return write_lesson(*args, **kwargs)

    tutor.write_lesson = watching  # type: ignore[method-assign]
    make(Path).next(curriculum_id)
    assert seen == [False]


def test_a_reply_that_raced_another_is_refused_not_lost(session, tutor, make, curriculum_id):
    lesson = make(Path).next(curriculum_id)
    continue_check = tutor.continue_check

    def meanwhile_another_reply(*args, **kwargs):
        row = session.get(LessonRow, lesson.id)
        row.messages = [*row.messages, {"role": "learner", "text": "x", "mode": "answer"}]
        row.version += 1  # what the other reply's write did
        session.commit()
        return continue_check(*args, **kwargs)

    tutor.continue_check = meanwhile_another_reply  # type: ignore[method-assign]
    with pytest.raises(Conflict):
        make(Lessons).reply(lesson.id, GOOD)

    messages = session.get(LessonRow, lesson.id).messages
    assert [m["text"] for m in messages][-1] == "x"  # the other reply's message survived


def test_a_map_whose_generation_died_shows_as_failed_until_startup_draws_it_again(
    session, make, clock
):
    view = make(Curricula).start("gardening")  # generation never runs: the process "died"
    row = session.get(CurriculumRow, view.id)
    row.concepts.append(
        ConceptRow(
            key="half",
            title="Half",
            area="A",
            position=0,
            summary="",
            why_it_matters="",
            prerequisites=[],
        )
    )
    session.commit()
    assert make(Curricula).get(view.id).status is CurriculumStatus.GENERATING

    clock.advance(seconds=STALE_AFTER.total_seconds() + 1)
    stale = make(Curricula).get(view.id)
    assert stale.status is CurriculumStatus.FAILED
    assert "interrupted" in (stale.error or "")
    assert row.status is CurriculumStatus.GENERATING  # looking never writes (review B3)

    # The next process to start claims it to be drawn again, from the start (D66).
    started = clock.now
    assert resume_interrupted_generation(session, started) == [view.id]
    session.refresh(row)
    assert row.status is CurriculumStatus.GENERATING and row.concepts == []
    assert make(Curricula).get(view.id).status is CurriculumStatus.GENERATING
    # Claimed once: the same start never claims it twice (a later process would).
    assert resume_interrupted_generation(session, started) == []


def test_an_unexpected_generation_error_still_ends_in_failed(session, tutor, clock, make):
    view = make(Curricula).start("gardening")

    def broken(*args, **kwargs):
        raise KeyError("a bug")

    tutor.generate_concept_graph = broken  # type: ignore[method-assign]
    CurriculumGenerator(lambda: nullcontext(session), tutor, clock).run(view.id)
    assert make(Curricula).get(view.id).status is CurriculumStatus.FAILED


def test_scoring_is_claimed_so_it_runs_once_at_a_time(session, tutor, clock, curriculum_id):
    row = session.get(CurriculumRow, curriculum_id)
    for concept in row.concepts:
        concept.importance = None  # an older map, from before scores
    row.scoring_claimed_at = clock() - timedelta(minutes=1)  # another worker is on it
    session.commit()

    scorer = CurriculumScorer(lambda: nullcontext(session), tutor, clock)
    scorer.run(curriculum_id)
    assert all(c.importance is None for c in session.get(CurriculumRow, curriculum_id).concepts)

    clock.advance(minutes=10)  # that claim has been abandoned
    scorer.run(curriculum_id)
    row = session.get(CurriculumRow, curriculum_id)
    assert all(c.importance is not None for c in row.concepts)
    assert row.scoring_claimed_at is None


def test_a_lessons_questions_and_grading_see_what_it_taught(tutor, make, curriculum_id):
    """D53: the grader and the next question get the lesson and the learner's own questions,
    so they stay within what was taught and agree with the tutor's replies."""
    lesson = make(Path).next(curriculum_id)
    seen: dict = {}
    continue_check, write_check_question = tutor.continue_check, tutor.write_check_question

    def grading(*args, **kwargs):
        seen["grading"] = args[5] if len(args) > 5 else kwargs.get("taught")
        return continue_check(*args, **kwargs)

    def asking(*args, **kwargs):
        seen["question"] = args[4] if len(args) > 4 else kwargs.get("taught")
        return write_check_question(*args, **kwargs)

    tutor.continue_check = grading  # type: ignore[method-assign]
    tutor.write_check_question = asking  # type: ignore[method-assign]
    make(Lessons).reply(lesson.id, "Is this the same as a bond?", "ask")
    make(Lessons).reply(lesson.id, GOOD)

    taught = seen["grading"]
    assert taught is not None and taught.explanation
    assert [t.role for t in taught.discussion] == ["learner", "tutor"]
    assert taught.discussion[0].text == "Is this the same as a bond?"
    if "question" in seen:  # asked only while the lesson continues
        assert seen["question"] == taught
