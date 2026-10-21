"""A course's review settings: how due reviews are spread, and how many a day (D73)."""

import pytest

from .test_learning_flow import curriculum, start


def settings(client, cid, **body):
    return client.put(f"/api/curricula/{cid}/settings", json=body)


def test_a_new_course_spreads_five_reviews_a_day_between_lessons(client):
    course = curriculum(client, start(client))
    assert (course["review_mode"], course["review_limit"]) == ("between_lessons", 5)


def test_the_learner_chooses_the_mode_and_the_limit(client):
    cid = start(client)
    response = settings(client, cid, review_mode="all_at_once", review_limit=10)
    assert response.status_code == 200
    assert (response.json()["review_mode"], response.json()["review_limit"]) == ("all_at_once", 10)

    assert settings(client, cid, review_limit=0).json()["review_limit"] == 0  # no limit
    assert settings(client, cid, complexity="hard").json()["review_limit"] == 0  # unchanged


@pytest.mark.parametrize("body", [{"review_mode": "random"}, {"review_limit": 7}])
def test_only_the_offered_choices_are_accepted(client, body):
    assert settings(client, start(client), **body).status_code == 422
