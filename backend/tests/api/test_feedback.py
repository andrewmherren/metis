"""Feedback with the context the learner chooses to share (TECH_SPEC D29)."""

import pytest

from app.models import FeedbackRow

from .test_learning_flow import GOOD, lesson, reply, start


def send(client, level, cid=None, lesson_id=None):
    response = client.post(
        "/api/feedback",
        json={
            "text": "The second question repeated the first\nsecond line",
            "page": f"/learn/{cid}",
            "context_level": level,
            "curriculum_id": cid,
            "lesson_id": lesson_id,
            "client": {"phase": "lesson", "lessonId": lesson_id},
        },
    )
    assert response.status_code == 201, response.json()
    return response.json()["id"]


@pytest.fixture
def in_a_lesson(client):
    cid = start(client)
    current = lesson(client, cid)
    reply(client, current["id"], GOOD)
    return cid, current["id"]


def test_full_context_keeps_everything_to_reproduce_and_follow_up(client, session, in_a_lesson):
    cid, lesson_id = in_a_lesson
    row = session.get(FeedbackRow, send(client, "full", cid, lesson_id))
    assert (str(row.curriculum_id), str(row.lesson_id)) == (cid, lesson_id)
    assert row.learner_id is not None and row.page == f"/learn/{cid}"
    snapshot = row.context["snapshot"]
    assert snapshot["topic"] == "stock investing"
    assert GOOD in [m["text"] for m in snapshot["open_session"]["messages"]]


def test_anonymous_context_keeps_the_state_but_nothing_typed_or_identifying(
    client, session, in_a_lesson
):
    cid, lesson_id = in_a_lesson
    row = session.get(FeedbackRow, send(client, "anonymous", cid, lesson_id))
    assert (row.learner_id, row.curriculum_id, row.lesson_id) == (None, None, None)
    snapshot = row.context["snapshot"]
    assert snapshot["concepts"]["foundations"] == "learning"  # the app's state survives
    assert snapshot["topic"] == "[15 chars]"
    assert GOOD not in str(row.context)
    assert "lesson_id" not in snapshot["open_session"]
    assert "lessonId" not in row.context["client"]
    assert row.page == "/learn/<id>"


def test_no_context_is_just_the_note(client, session, in_a_lesson):
    cid, lesson_id = in_a_lesson
    row = session.get(FeedbackRow, send(client, "none", cid, lesson_id))
    assert row.context == {}
    assert (row.learner_id, row.curriculum_id) == (None, None)
    assert row.page == "/learn/<id>"
    assert row.text.startswith("The second question")


def test_feedback_never_snapshots_someone_elses_map(client, session, in_a_lesson):
    from fastapi.testclient import TestClient

    from app.main import app

    cid, _ = in_a_lesson
    stranger = TestClient(app)
    response = stranger.post(
        "/api/feedback",
        json={"text": "hi", "page": "/", "context_level": "full", "curriculum_id": cid},
    )
    row = session.get(FeedbackRow, response.json()["id"])
    assert "snapshot" not in row.context  # someone else's map: not even its id (review S11)
    assert row.curriculum_id is None and row.lesson_id is None
