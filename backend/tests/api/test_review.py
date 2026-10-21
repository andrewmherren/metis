"""Looking back at the lesson during a quick check (TECH_SPEC D68)."""

from .test_learning_flow import curriculum, lesson, pass_concept, start, start_at


def review(client, lesson_id):
    return client.post(f"/api/lessons/{lesson_id}/review")


def test_a_review_shows_the_lesson_the_learner_had(client, clock):
    cid = start(client)
    first = lesson(client, cid)  # foundations, taught
    pass_concept(client, cid, "foundations")
    clock.advance(days=30)  # past the first review (FSRS, D73)
    check = pass_concept(client, cid, "key_terms")["lesson"]
    assert (check["reason"], check["explanation"]) == ("review", None)  # a question only

    shown = review(client, check["id"]).json()["lesson"]
    assert shown["explanation"] == first["explanation"]  # the lesson they had, not a new one
    assert shown["example"] == first["example"]
    again = review(client, check["id"]).json()["lesson"]
    assert again["explanation"] == shown["explanation"]  # kept with the check


def test_an_idea_placement_skipped_gets_a_lesson_written_to_review(client):
    cid = start(client)
    probe = start_at(client, cid, "growth_basics")["lesson"]  # a quick check first
    assert probe["reason"] == "probe" and probe["explanation"] is None

    shown = review(client, probe["id"]).json()["lesson"]
    assert shown["explanation"].startswith("(Fake lesson)")  # written now: never taught
    assert curriculum(client, cid)["status"] == "active"


def test_a_lesson_has_its_text_already(client):
    cid = start(client)
    current = lesson(client, cid)
    refused = review(client, current["id"])
    assert refused.status_code == 409 and refused.json()["code"] == "nothing_to_review"
