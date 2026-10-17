"""End-to-end API flows with the fake LLM (see app/tutor/fake_llm.py for its curriculum):

    foundations → key_terms ──┬→ growth_basics → growth_advanced ─┐
                              └→ risk_basics ──→ risk_advanced ───┴→ putting_it_together
    Areas: Core (foundations, key_terms, putting_it_together), Growth, Risk

The fake checker scores by length: 12+ words → 0.9 (done); 5-11 words → one follow-up
question, then 0.75; fewer than 5 words → 0.2 (done).
"""

import pytest

from app.llm import LLMError

GOOD = "a long and thoughtful answer that clearly explains the idea in my own words here"
MEDIUM = "it is about the basic idea"
WEAK = "not sure"
TOPIC = "stock investing"


# --- helpers ---


def create(client, topic=TOPIC):
    response = client.post("/api/curricula", json={"topic": topic})
    assert response.status_code == 202
    return response.json()["id"]


def curriculum(client, cid):
    response = client.get(f"/api/curricula/{cid}")
    assert response.status_code == 200
    return response.json()


def start(client, mode="branch"):
    cid = create(client)
    response = client.post(f"/api/curricula/{cid}/approve", json={"branch_mode": mode})
    assert response.status_code == 200
    return cid


def next_step(client, cid):
    response = client.post(f"/api/curricula/{cid}/next")
    assert response.status_code == 200
    return response.json()


def lesson(client, cid):
    step = next_step(client, cid)
    assert step["kind"] == "lesson", step
    return step["lesson"]


def reply(client, lesson_id, message):
    response = client.post(f"/api/lessons/{lesson_id}/reply", json={"message": message})
    assert response.status_code == 200
    return response.json()


def statuses(client, cid):
    return {c["key"]: c["status"] for c in curriculum(client, cid)["concepts"]}


def pass_concept(client, cid, expected_key):
    for _ in range(2):  # two strong answers pass a lesson
        current = lesson(client, cid)
        assert current["concept_key"] == expected_key
        reply(client, current["id"], GOOD)
    assert statuses(client, cid)[expected_key] == "passed"


def start_at(client, cid, key):
    response = client.post(f"/api/curricula/{cid}/start", json={"concept_key": key})
    assert response.status_code == 200
    return response.json()


# --- generation ---


def test_new_curriculum_is_generated_in_the_background_into_a_draft_map(client):
    cid = create(client)
    data = curriculum(client, cid)

    assert data["status"] == "draft"
    keys = [c["key"] for c in data["concepts"]]
    assert keys[0] == "foundations" and keys[-1] == "putting_it_together"
    assert {c["area"] for c in data["concepts"]} == {"Core", "Growth", "Risk"}
    assert data["concepts"][0]["status"] == "available"
    assert data["concepts"][1]["status"] == "locked"
    assert [c["topic"] for c in client.get("/api/curricula").json()] == [TOPIC]


def test_concepts_are_saved_while_generation_streams(client, llm, session, monkeypatch):
    from app.models import ConceptRow

    counts = []
    original = session.commit

    def counting_commit():
        original()
        counts.append(session.query(ConceptRow).count())

    monkeypatch.setattr(session, "commit", counting_commit)
    create(client)
    assert counts[:7] == [0, 1, 2, 3, 4, 5, 6], "concepts should appear one commit at a time"


def test_generation_failure_is_reported_on_the_curriculum(client, llm, monkeypatch):
    def broken(**kwargs):
        raise LLMError("upstream exploded")

    monkeypatch.setattr(llm, "generate_streaming", broken)
    data = curriculum(client, create(client))
    assert data["status"] == "failed"
    assert "upstream exploded" in data["error"]


@pytest.mark.parametrize("topic", ["", "   ", "x" * 201])
def test_invalid_topics_are_rejected(client, topic):
    assert client.post("/api/curricula", json={"topic": topic}).status_code == 422


def test_lessons_require_an_approved_map(client):
    cid = create(client)
    response = client.post(f"/api/curricula/{cid}/next")
    assert response.status_code == 409
    assert "Approve" in response.json()["detail"]


# --- the lesson and check conversation ---


def test_a_lesson_opens_with_the_tutor_asking_the_check_question(client):
    current = lesson(client, start(client))
    assert (current["concept_key"], current["reason"]) == ("foundations", "new")
    assert current["explanation"]
    assert [m["role"] for m in current["messages"]] == ["tutor"]


def test_two_strong_answers_pass_a_concept_and_unlock_the_next(client):
    cid = start(client)
    first = lesson(client, cid)
    result = reply(client, first["id"], GOOD)
    assert result["done"] and result["passed"] is False
    assert result["status"] == "learning" and result["can_move_on"]

    second = lesson(client, cid)
    assert (second["concept_key"], second["reason"]) == ("foundations", "continue")
    assert reply(client, second["id"], GOOD)["passed"]
    assert statuses(client, cid)["key_terms"] == "available"


def test_partial_answers_get_a_follow_up_question(client):
    current = lesson(client, start(client))
    first = reply(client, current["id"], MEDIUM)
    assert not first["done"]
    assert [m["role"] for m in first["lesson"]["messages"]] == ["tutor", "learner", "tutor"]
    assert "tell me more" in first["lesson"]["messages"][-1]["text"]

    second = reply(client, current["id"], MEDIUM)
    assert second["done"]
    assert len(second["lesson"]["messages"]) == 5


def test_unfinished_session_is_resumed_not_regenerated(client):
    cid = start(client)
    assert lesson(client, cid)["id"] == lesson(client, cid)["id"]
    assert curriculum(client, cid)["current_concept"] == "foundations"


def test_a_finished_check_cannot_be_answered_again(client):
    current = lesson(client, start(client))
    reply(client, current["id"], WEAK)
    response = client.post(f"/api/lessons/{current['id']}/reply", json={"message": GOOD})
    assert response.status_code == 409


def test_moving_on_without_passing_marks_the_concept_unproven(client):
    cid = start(client)
    result = reply(client, lesson(client, cid)["id"], WEAK)
    assert result["can_move_on"]

    response = client.post(f"/api/curricula/{cid}/move-on", json={"concept_key": "foundations"})
    assert response.status_code == 200
    assert statuses(client, cid)["foundations"] == "unproven"
    assert lesson(client, cid)["concept_key"] == "key_terms"


# --- branching ---


def test_named_branches_ask_which_way_then_stay_on_the_chosen_branch(client):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    pass_concept(client, cid, "key_terms")

    step = next_step(client, cid)
    assert step["kind"] == "choice"
    assert [(o["key"], o["area"]) for o in step["options"]] == [
        ("growth_basics", "Growth"),
        ("risk_basics", "Risk"),
    ]

    chosen = client.post(f"/api/curricula/{cid}/choose", json={"concept_key": "risk_basics"})
    assert chosen.json()["lesson"]["concept_key"] == "risk_basics"
    pass_concept(client, cid, "risk_basics")
    assert lesson(client, cid)["concept_key"] == "risk_advanced"  # same branch, no question


def test_branch_mode_can_be_changed_in_settings(client):
    cid = start(client)
    response = client.put(f"/api/curricula/{cid}/settings", json={"branch_mode": "fork"})
    assert response.json()["branch_mode"] == "fork"
    bad = client.put(f"/api/curricula/{cid}/settings", json={"branch_mode": "zigzag"})
    assert bad.status_code == 422


def test_clicking_an_available_concept_makes_it_next(client):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    pass_concept(client, cid, "key_terms")
    step = start_at(client, cid, "growth_basics")
    assert (step["lesson"]["concept_key"], step["lesson"]["reason"]) == ("growth_basics", "new")


def test_clicking_a_passed_concept_starts_a_practice_check(client):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    step = start_at(client, cid, "foundations")
    assert step["lesson"]["reason"] == "review"
    assert step["lesson"]["explanation"] is None


# --- start anywhere ---


def test_passing_a_start_check_skips_everything_before_it(client):
    cid = start(client)
    step = start_at(client, cid, "putting_it_together")
    assert step["lesson"]["reason"] == "placement"

    result = reply(client, step["lesson"]["id"], GOOD)
    assert result["passed"]
    assert statuses(client, cid) == {
        "foundations": "skipped",
        "key_terms": "skipped",
        "growth_basics": "skipped",
        "risk_basics": "skipped",
        "growth_advanced": "skipped",
        "risk_advanced": "skipped",
        "putting_it_together": "passed",
    }


def test_failing_a_start_check_teaches_that_concept_anyway(client):
    cid = start(client)
    step = start_at(client, cid, "risk_advanced")
    result = reply(client, step["lesson"]["id"], WEAK)
    assert result["status"] == "unproven"
    assert statuses(client, cid)["risk_basics"] == "skipped"

    current = lesson(client, cid)
    assert (current["concept_key"], current["reason"]) == ("risk_advanced", "continue")


def test_skipped_concepts_are_verified_and_turn_passed(client):
    cid = start(client)
    reply(client, start_at(client, cid, "putting_it_together")["lesson"]["id"], GOOD)

    check = lesson(client, cid)  # nothing else left, so verification comes up
    assert (check["concept_key"], check["reason"]) == ("foundations", "verify")
    assert reply(client, check["id"], GOOD)["passed"]
    assert statuses(client, cid)["foundations"] == "passed"


def test_switching_concepts_abandons_the_unanswered_session(client):
    cid = start(client)
    abandoned = lesson(client, cid)
    start_at(client, cid, "risk_basics")
    response = client.post(f"/api/lessons/{abandoned['id']}/reply", json={"message": GOOD})
    assert response.status_code == 404


# --- tangents and housekeeping ---


def test_parked_question_is_answered_briefly_and_parked(client):
    cid = start(client)
    body = client.post(f"/api/curricula/{cid}/questions", json={"question": "Is it risky?"}).json()
    assert body["parked"] and body["concept_key"] == "putting_it_together"
    assert body["short_answer"]


def test_reviews_come_due_after_a_day(client, clock):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    clock.advance(days=1)
    concepts = {c["key"]: c for c in curriculum(client, cid)["concepts"]}
    assert concepts["foundations"]["review_due"]
    review = lesson(client, cid)
    assert (review["concept_key"], review["reason"]) == ("foundations", "review")


def test_llm_failures_become_502_with_a_friendly_message(client, llm, monkeypatch):
    cid = start(client)

    def broken(**kwargs):
        raise LLMError("upstream exploded")

    monkeypatch.setattr(llm, "generate", broken)
    response = client.post(f"/api/curricula/{cid}/next")
    assert response.status_code == 502
    assert response.json() == {"detail": "The AI service failed. Please try again."}


def test_delete_and_unknown_ids(client):
    cid = start(client)
    assert client.delete(f"/api/curricula/{cid}").status_code == 204
    assert client.get(f"/api/curricula/{cid}").status_code == 404
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.post(f"/api/lessons/{missing}/reply", json={"message": "x"}).status_code == 404
