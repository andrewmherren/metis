"""A lesson asks one question per key point (TECH_SPEC D65). The fake lesson lists two;
the fake grader scores by length (GOOD 0.9, WEAK 0.2: see test_learning_flow)."""

import uuid

from app.api.deps import get_policies
from app.engine import MovingAverageChecks
from app.learning import LearningPolicies
from app.main import app
from app.models import LessonRow

from .test_learning_flow import GOOD, WEAK, lesson, reply, start


def prompts_for(llm, monkeypatch, output_name: str) -> list[str]:
    """The prompts the fake model gets for one kind of output, as they're sent."""
    seen: list[str] = []
    original = llm.generate

    def spy(**kw):
        if kw["output_type"].__name__ == output_name:
            seen.append(kw["prompt"])
        return original(**kw)

    monkeypatch.setattr(llm, "generate", spy)
    return seen


def test_one_question_per_key_point_then_its_passed(client, session):
    cid = start(client)
    first = lesson(client, cid)
    assert (first["question_number"], first["questions"]) == (1, 2)
    row = session.get(LessonRow, uuid.UUID(first["id"]))
    assert len(row.check_progress["points"]) == 2

    after_one = reply(client, first["id"], GOOD)
    assert not after_one["passed"]  # one point of two
    assert (after_one["lesson"]["question_number"], after_one["lesson"]["questions"]) == (2, 2)
    assert after_one["lesson"]["confidence"] == 0.5

    after_two = reply(client, first["id"], GOOD)
    assert after_two["passed"]
    assert after_two["lesson"]["confidence"] == 1.0
    assert after_two["lesson"]["question_number"] is None  # they choose what's next
    assert [r["point"] for r in row.check_progress["rounds"]] == [0, 1]


def test_a_weak_answer_asks_about_the_same_point_with_the_earlier_questions_shown(
    client, llm, monkeypatch
):
    cid = start(client)
    first = lesson(client, cid)
    questions = prompts_for(llm, monkeypatch, "CheckQuestion")

    after = reply(client, first["id"], WEAK)
    assert not after["passed"]
    assert after["lesson"]["question_number"] == 1  # still the first point
    [prompt] = questions
    assert "Ask about this key point of the lesson:" in prompt
    assert "(Fake) What" in prompt  # the first key point, again
    assert "Questions already asked in this lesson" in prompt
    assert first["messages"][0]["text"] in prompt  # the question it must not reword

    reply(client, first["id"], GOOD)
    assert "(Fake) Why" in questions[-1]  # on to the second point


def test_the_grader_is_told_which_point_the_round_checks(client, llm, monkeypatch):
    cid = start(client)
    first = lesson(client, cid)
    grading = prompts_for(llm, monkeypatch, "CheckTurn")
    reply(client, first["id"], GOOD)
    assert "This question checks one key point of the lesson: (Fake) What" in grading[0]


def test_the_moving_average_policy_still_works_when_chosen(client):
    app.dependency_overrides[get_policies] = lambda: LearningPolicies(checks=MovingAverageChecks())
    cid = start(client)
    first = lesson(client, cid)
    assert first["question_number"] is None

    assert not reply(client, first["id"], GOOD)["passed"]
    assert reply(client, first["id"], GOOD)["passed"]  # two strong answers, as before


def test_a_lesson_from_before_key_points_finishes_by_the_average(client, session):
    cid = start(client)
    first = lesson(client, cid)
    row = session.get(LessonRow, uuid.UUID(first["id"]))
    row.check_progress = {}  # as lessons opened before D65 are
    session.commit()

    assert not reply(client, first["id"], WEAK)["passed"]
    assert not reply(client, first["id"], GOOD)["passed"]  # the average isn't there yet
    assert reply(client, first["id"], GOOD)["passed"]
