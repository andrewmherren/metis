"""End-to-end API flow: topic → approve map → lessons → answers → mastery, with the fake LLM.

The fake curriculum (app/tutor/fake_llm.py):
    foundations → key_terms ──┐
               → how_it_works ┴→ putting_it_together → common_mistakes → advanced_horizon
The fake grader scores answers by length: 12+ words → 0.9, 5+ → 0.6, else 0.2.
"""

import pytest

from app.llm import LLMError

GOOD = "a long and thoughtful answer that clearly explains the idea in my own words here"
WEAK = "not sure"


def create(client, topic="stock investing"):
    response = client.post("/api/curricula", json={"topic": topic})
    assert response.status_code == 201
    return response.json()


def start(client):
    curriculum = create(client)
    assert client.post(f"/api/curricula/{curriculum['id']}/approve").status_code == 200
    return curriculum["id"]


def lesson(client, cid):
    response = client.post(f"/api/curricula/{cid}/lesson")
    assert response.status_code == 200
    return response.json()["lesson"]


def answer(client, lesson_id, text):
    response = client.post(f"/api/lessons/{lesson_id}/answer", json={"answer": text})
    assert response.status_code == 200
    return response.json()


def statuses(client, cid):
    concepts = client.get(f"/api/curricula/{cid}").json()["concepts"]
    return {c["key"]: c["status"] for c in concepts}


def test_new_curriculum_is_a_draft_map_in_teaching_order(client):
    curriculum = create(client)

    assert curriculum["status"] == "draft"
    assert curriculum["topic"] == "stock investing"
    keys = [c["key"] for c in curriculum["concepts"]]
    assert keys[0] == "foundations" and keys[-1] == "advanced_horizon"
    assert curriculum["concepts"][0]["status"] == "available"
    assert curriculum["concepts"][1]["status"] == "locked"
    assert [c["topic"] for c in client.get("/api/curricula").json()] == ["stock investing"]


def test_lessons_require_an_approved_map(client):
    cid = create(client)["id"]
    response = client.post(f"/api/curricula/{cid}/lesson")
    assert response.status_code == 409
    assert "Approve" in response.json()["detail"]


def test_lesson_loop_masters_a_concept_and_unlocks_the_next(client):
    cid = start(client)

    first = lesson(client, cid)
    assert (first["concept_key"], first["reason"]) == ("foundations", "new")
    result = answer(client, first["id"], GOOD)
    assert result["score"] == 0.9
    assert not result["mastered"]  # one strong answer isn't enough

    second = lesson(client, cid)
    assert (second["concept_key"], second["reason"]) == ("foundations", "continue")
    assert answer(client, second["id"], GOOD)["mastered"]

    assert statuses(client, cid)["foundations"] == "mastered"
    assert statuses(client, cid)["key_terms"] == "available"
    assert lesson(client, cid)["concept_key"] == "key_terms"


def test_unanswered_lesson_is_resumed_not_regenerated(client):
    cid = start(client)
    assert lesson(client, cid)["id"] == lesson(client, cid)["id"]


def test_a_lesson_cannot_be_answered_twice(client):
    cid = start(client)
    current = lesson(client, cid)
    answer(client, current["id"], WEAK)
    response = client.post(f"/api/lessons/{current['id']}/answer", json={"answer": GOOD})
    assert response.status_code == 409


def test_weak_answers_keep_the_learner_on_the_concept(client):
    cid = start(client)
    for _ in range(3):
        current = lesson(client, cid)
        assert current["concept_key"] == "foundations"
        assert answer(client, current["id"], WEAK)["score"] == 0.2
    assert statuses(client, cid)["foundations"] == "in_progress"


def test_reviews_come_due_after_a_day(client, clock):
    cid = start(client)
    for _ in range(2):
        answer(client, lesson(client, cid)["id"], GOOD)

    clock.advance(days=1)
    assert statuses(client, cid)["foundations"] == "review_due"
    review = lesson(client, cid)
    assert (review["concept_key"], review["reason"]) == ("foundations", "review")


def test_parked_question_is_answered_briefly_then_folded_into_its_lesson(client):
    cid = start(client)
    asked = client.post(f"/api/curricula/{cid}/questions", json={"question": "Is it risky?"})
    assert asked.status_code == 200
    body = asked.json()
    assert body["parked"] and body["concept_key"] == "advanced_horizon"
    assert body["short_answer"]


def test_parked_questions_reach_the_lesson_that_answers_them(client, llm, monkeypatch):
    cid = start(client)
    # Route the question to the very first concept so its lesson is next.
    from app.tutor.schemas import QuestionRouting

    original = llm.generate

    def route_to_foundations(**kwargs):
        if kwargs["output_type"] is QuestionRouting:
            return QuestionRouting(concept_id="foundations", short_answer="Soon!")
        return original(**kwargs)

    monkeypatch.setattr(llm, "generate", route_to_foundations)
    client.post(f"/api/curricula/{cid}/questions", json={"question": "Who sets prices?"})

    assert "Who sets prices?" in lesson(client, cid)["explanation"]


def test_finishing_everything_returns_no_lesson(client):
    cid = start(client)
    for _ in range(12):  # 6 concepts x 2 strong answers
        answer(client, lesson(client, cid)["id"], GOOD)
    assert client.post(f"/api/curricula/{cid}/lesson").json() == {"lesson": None}
    assert set(statuses(client, cid).values()) == {"mastered"}


def test_delete_removes_the_curriculum_and_its_progress(client):
    cid = start(client)
    answer(client, lesson(client, cid)["id"], GOOD)
    assert client.delete(f"/api/curricula/{cid}").status_code == 204
    assert client.get(f"/api/curricula/{cid}").status_code == 404


@pytest.mark.parametrize("topic", ["", "   ", "x" * 201])
def test_invalid_topics_are_rejected(client, topic):
    assert client.post("/api/curricula", json={"topic": topic}).status_code == 422


def test_llm_failures_become_502_with_a_friendly_message(client, llm, monkeypatch):
    def broken(**kwargs):
        raise LLMError("upstream exploded")

    monkeypatch.setattr(llm, "generate", broken)
    response = client.post("/api/curricula", json={"topic": "stocks"})
    assert response.status_code == 502
    assert response.json() == {"detail": "The AI service failed. Please try again."}


def test_unknown_ids_are_404(client):
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/curricula/{missing}").status_code == 404
    assert client.post(f"/api/lessons/{missing}/answer", json={"answer": "x"}).status_code == 404
