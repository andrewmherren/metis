"""End-to-end API flows with the fake LLM (see app/tutor/fake_llm.py for its curriculum):

    foundations → key_terms ──┬→ growth_basics → growth_advanced ─┐
                              └→ risk_basics ──→ risk_advanced ───┴→ putting_it_together
    Areas: Core (foundations, key_terms, putting_it_together), Growth, Risk

The fake checker scores by length: 12+ words → 0.9 (round done); 5-11 words → one
follow-up question, then 0.75; fewer than 5 words → 0.2 (round done). Lessons stay open:
each finished round updates confidence and a new question follows, until the learner
advances (TECH_SPEC D21).
"""

import pytest

from app.api.deps import get_policies, get_tutors
from app.audit.llm import AuditedLLM
from app.learning import LearningPolicies
from app.llm import LLMError
from app.llm.profiles import TierModels, profile_assignment
from app.main import app
from app.tutor.factory import Tutors
from app.tutor.fake_llm import FakeResearcher
from app.tutor.schemas import PriorityNudge, Reassessment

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


def reply(client, lesson_id, message, mode="answer"):
    response = client.post(
        f"/api/lessons/{lesson_id}/reply", json={"message": message, "mode": mode}
    )
    assert response.status_code == 200, response.json()
    return response.json()


def advance(client, lesson_id):
    response = client.post(f"/api/lessons/{lesson_id}/advance")
    assert response.status_code == 200, response.json()
    return response.json()


def statuses(client, cid):
    return {c["key"]: c["status"] for c in curriculum(client, cid)["concepts"]}


def pass_concept(client, cid, expected_key):
    """Two strong rounds in one lesson make the tutor confident; then advance."""
    current = lesson(client, cid)
    assert current["concept_key"] == expected_key
    result = [reply(client, current["id"], GOOD) for _ in range(2)][-1]
    assert result["lesson"]["can_advance"]
    assert statuses(client, cid)[expected_key] == "passed"
    return advance(client, current["id"])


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
    streamed = [c for c in counts if c][:6]
    assert streamed == [1, 2, 3, 4, 5, 6], "concepts should appear one commit at a time"


def test_generation_failure_is_reported_on_the_curriculum(client, llm, monkeypatch):
    def broken(**kwargs):
        raise LLMError("upstream exploded")

    monkeypatch.setattr(llm, "generate_streaming", broken)
    data = curriculum(client, create(client))
    assert data["status"] == "failed"
    assert data["error"] == "Something went wrong drawing the map. Please try again."
    assert "exploded" not in str(data)  # the provider's text stays in the logs (review S6)


@pytest.mark.parametrize("topic", ["", "   ", "x" * 1001])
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
    assert current["why"] == "The next step in Core."
    assert [(m["role"], m["mode"]) for m in current["messages"]] == [("tutor", "answer")]
    assert (current["confidence"], current["can_advance"]) == (0.0, False)


def test_confidence_grows_each_round_and_advance_unlocks_at_100_percent(client):
    cid = start(client)
    current = lesson(client, cid)

    first = reply(client, current["id"], GOOD)
    assert first["round_done"] and not first["passed"]
    assert 0 < first["lesson"]["confidence"] < 1
    assert not first["lesson"]["can_advance"]
    assert first["lesson"]["messages"][-1]["role"] == "tutor"  # a fresh question follows
    assert first["lesson"]["finished"] is False

    second = reply(client, current["id"], GOOD)
    assert second["passed"]
    assert (second["lesson"]["confidence"], second["lesson"]["can_advance"]) == (1.0, True)
    assert statuses(client, cid)["key_terms"] == "available"

    after = advance(client, current["id"])
    assert after["lesson"]["concept_key"] == "key_terms"


def test_lessons_preview_where_next_leads_and_the_map_counts_lessons_to_the_goal(client):
    cid = start(client)
    assert curriculum(client, cid)["lessons_to_goal"] == 4  # up to risk_advanced (goal 5)
    assert curriculum(client, cid)["recommended_to_goal"] == 7  # the capstone needs it all
    current = lesson(client, cid)
    assert current["up_next"] == {
        "kind": "lesson",
        "concept_key": "key_terms",
        "reason": "new",
        "options": [],
    }

    after = pass_concept(client, cid, "foundations")
    assert after["lesson"]["concept_key"] == "key_terms"  # the preview was right
    assert after["lesson"]["up_next"]["kind"] == "choice"  # Growth or Risk next
    assert curriculum(client, cid)["lessons_to_goal"] == 3


def test_advance_is_refused_until_the_tutor_is_confident(client):
    current = lesson(client, start(client))
    reply(client, current["id"], GOOD)
    assert client.post(f"/api/lessons/{current['id']}/advance").status_code == 409


def test_at_100_percent_the_learner_chooses_more_questions_or_the_next_lesson(client):
    current = lesson(client, start(client))
    reply(client, current["id"], GOOD)
    passed = reply(client, current["id"], GOOD)["lesson"]
    assert passed["can_advance"] and not passed["question_open"]
    assert passed["messages"][-1]["role"] == "tutor"  # feedback, no new question
    # Answering is refused until they ask for more; asking a question still works.
    response = client.post(
        f"/api/lessons/{current['id']}/reply", json={"message": GOOD, "mode": "answer"}
    )
    assert response.status_code == 409
    reply(client, current["id"], "Why does it matter?", mode="ask")

    more = client.post(f"/api/lessons/{current['id']}/more").json()["lesson"]
    assert more["question_open"] and len(more["messages"]) == len(passed["messages"]) + 3


def test_staying_after_100_percent_is_practice_that_cannot_lower_the_standing(client):
    cid = start(client)
    current = lesson(client, cid)
    for _ in range(2):
        reply(client, current["id"], GOOD)
    client.post(f"/api/lessons/{current['id']}/more")
    practice = reply(client, current["id"], WEAK)
    assert practice["passed"] and practice["lesson"]["confidence"] == 1.0
    assert statuses(client, cid)["foundations"] == "passed"


def test_partial_answers_get_a_follow_up_question(client):
    current = lesson(client, start(client))
    first = reply(client, current["id"], MEDIUM)
    assert not first["round_done"]
    assert [m["role"] for m in first["lesson"]["messages"]] == ["tutor", "learner", "tutor"]
    assert "tell me more" in first["lesson"]["messages"][-1]["text"]

    second = reply(client, current["id"], MEDIUM)
    assert second["round_done"]
    # question, answer, follow-up, answer, feedback, next question
    assert len(second["lesson"]["messages"]) == 6


def test_ask_mode_answers_questions_without_affecting_the_check(client):
    cid = start(client)
    current = lesson(client, cid)
    result = reply(client, current["id"], "How does this relate to daily life?", mode="ask")

    assert not result["round_done"]
    asked = result["lesson"]["messages"][-2:]
    assert [(m["role"], m["mode"]) for m in asked] == [("learner", "ask"), ("tutor", "ask")]
    assert "About foundations" in asked[1]["text"]
    assert result["lesson"]["confidence"] == 0.0

    # The check carries on from where it was: the ask didn't count as an answer.
    graded = reply(client, current["id"], GOOD)
    assert graded["round_done"] and graded["lesson"]["confidence"] > 0


def test_off_topic_questions_are_parked_for_the_lesson_that_covers_them(client):
    cid = start(client)
    current = lesson(client, cid)
    reply(client, current["id"], "Will we cover this later?", mode="ask")
    target = start_at(client, cid, "putting_it_together")  # learn the concept it was about
    while target["lesson"]["reason"] == "probe":
        target = {"lesson": reply(client, target["lesson"]["id"], WEAK)["lesson"]}
        target = next_step(client, cid)
    assert "Will we cover this later?" in target["lesson"]["explanation"]


def test_unfinished_session_is_resumed_not_regenerated(client):
    cid = start(client)
    assert lesson(client, cid)["id"] == lesson(client, cid)["id"]
    assert curriculum(client, cid)["current_concept"] == "foundations"


def test_a_finished_quick_check_cannot_be_answered_again(client):
    cid = start(client)
    probe = start_at(client, cid, "key_terms")["lesson"]
    assert probe["reason"] == "probe"
    reply(client, probe["id"], WEAK)
    response = client.post(f"/api/lessons/{probe['id']}/reply", json={"message": GOOD})
    assert response.status_code == 409


def test_moving_on_without_passing_marks_the_concept_unproven(client):
    cid = start(client)
    result = reply(client, lesson(client, cid)["id"], WEAK)
    assert result["lesson"]["can_move_on"]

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


# --- learn anything: probe only what's needed, then teach the learner's pick ---


def test_picking_an_advanced_concept_asks_about_the_nearest_gap_first(client):
    cid = start(client)
    step = start_at(client, cid, "risk_advanced")
    probe = step["lesson"]
    assert (probe["concept_key"], probe["reason"]) == ("risk_basics", "probe")
    assert probe["explanation"] is None

    result = reply(client, probe["id"], GOOD)
    assert result["passed"]
    assert statuses(client, cid)["key_terms"] == "skipped"  # implied by knowing risk_basics

    target = lesson(client, cid)  # nothing else needed: teach the pick
    assert (target["concept_key"], target["reason"], target["gaps"]) == (
        "risk_advanced",
        "new",
        [],
    )


def test_unknown_prerequisites_lead_deeper_then_become_gaps_the_lesson_bridges(client):
    cid = start(client)
    start_at(client, cid, "risk_advanced")
    for expected in ("risk_basics", "key_terms", "foundations"):
        probe = lesson(client, cid)
        assert (probe["concept_key"], probe["reason"]) == (expected, "probe")
        result = reply(client, probe["id"], WEAK)
        assert result["round_done"] and not result["passed"] and not result["lesson"]["can_move_on"]

    target = lesson(client, cid)
    assert (target["concept_key"], target["reason"]) == ("risk_advanced", "new")
    assert target["gaps"] == ["foundations", "key_terms", "risk_basics"]
    assert statuses(client, cid)["foundations"] == "available"  # a gap, not "skipped"


def test_no_questions_when_the_groundwork_is_done(client):
    cid = start(client)
    for key in ("foundations", "key_terms", "growth_basics"):
        if next_step(client, cid)["kind"] == "choice":
            client.post(f"/api/curricula/{cid}/choose", json={"concept_key": key})
        pass_concept(client, cid, key)
    step = start_at(client, cid, "growth_advanced")
    assert (step["lesson"]["concept_key"], step["lesson"]["reason"]) == ("growth_advanced", "new")


def test_probes_get_at_most_one_follow_up(client):
    cid = start(client)
    probe = start_at(client, cid, "risk_basics")["lesson"]
    assert not reply(client, probe["id"], MEDIUM)["round_done"]
    assert reply(client, probe["id"], WEAK)["round_done"]


def test_passing_a_lesson_shows_the_skipped_ideas_under_it_are_known(client):
    """Feedback #9 (TECH_SPEC D37): no separate check for what a passed lesson built on."""
    cid = start(client)
    start_at(client, cid, "putting_it_together")
    for _ in range(2):  # both branch tips are probed and known: their foundations skipped
        probe = lesson(client, cid)
        assert probe["reason"] == "probe"
        assert reply(client, probe["id"], GOOD)["passed"]
    assert statuses(client, cid)["foundations"] == "skipped"

    pass_concept(client, cid, "putting_it_together")
    assert set(statuses(client, cid).values()) == {"passed"}  # nothing left to verify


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


def test_reviews_come_due_when_the_schedule_says(client, clock):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    assert not curriculum(client, cid)["concepts"][0]["review_due"]
    clock.advance(days=30)  # past any first review (FSRS, D73)
    concepts = {c["key"]: c for c in curriculum(client, cid)["concepts"]}
    assert concepts["foundations"]["review_due"]
    # Finishing the lesson already open (key_terms), the due review comes before new material.
    after = pass_concept(client, cid, "key_terms")
    review = after["lesson"]
    assert (review["concept_key"], review["reason"]) == ("foundations", "review")


def test_llm_failures_become_502_with_a_friendly_message(client, llm, monkeypatch):
    cid = start(client)

    def broken(**kwargs):
        raise LLMError("upstream exploded")

    monkeypatch.setattr(llm, "generate", broken)
    response = client.post(f"/api/curricula/{cid}/next")
    assert response.status_code == 502
    assert response.json() == {
        "detail": "The AI service failed. Please try again.",
        "code": "ai_failed",
    }


def test_delete_and_unknown_ids(client):
    cid = start(client)
    assert client.delete(f"/api/curricula/{cid}").status_code == 204
    assert client.get(f"/api/curricula/{cid}").status_code == 404
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.post(f"/api/lessons/{missing}/reply", json={"message": "x"}).status_code == 404


def test_only_one_session_can_be_open_per_curriculum(client, session, clock):
    """Guards against racing "next" requests (e.g. React StrictMode's double effects)."""
    import uuid

    from sqlalchemy.exc import IntegrityError

    from app.models import LessonRow

    cid = uuid.UUID(start(client))
    lesson(client, str(cid))
    session.add(
        LessonRow(
            curriculum_id=cid,
            concept_key="foundations",
            reason="new",
            new_terms=[],
            gaps=[],
            messages=[],
            follow_ups=0,
            created_at=clock(),
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


# --- placement assessment ---

LONG = "I have invested for years and understand the basic ideas and the key terms very well"


def assess(client, cid):
    response = client.post(f"/api/curricula/{cid}/assessment")
    assert response.status_code == 200
    return response.json()


def assessment_reply(client, aid, message):
    response = client.post(f"/api/assessments/{aid}/reply", json={"message": message})
    assert response.status_code == 200, response.json()
    return response.json()


def test_assessment_is_a_short_conversation_that_places_the_learner(client):
    cid = start(client)
    first = assess(client, cid)
    assert [m["role"] for m in first["messages"]] == ["tutor"]
    assert (first["finished"], first["questions_left"]) == (False, 4)
    assert assess(client, cid)["id"] == first["id"]  # resumes the open one

    middle = assessment_reply(client, first["id"], LONG)
    assert not middle["finished"]
    done = assessment_reply(client, first["id"], LONG)

    assert done["finished"] and done["level"] == "Solid on the basics"
    assert done["placed"] == ["foundations", "key_terms"]
    assert statuses(client, cid)["key_terms"] == "skipped"
    # Placed past the trunk: the first decision is which branch to take.
    assert next_step(client, cid)["kind"] == "choice"


def test_a_beginner_is_placed_at_the_start(client):
    cid = start(client)
    aid = assess(client, cid)["id"]
    assessment_reply(client, aid, "not much")
    done = assessment_reply(client, aid, "no idea")
    assert (done["level"], done["placed"]) == ("New to this", [])
    assert lesson(client, cid)["concept_key"] == "foundations"


def test_assessment_can_be_finished_early_and_not_answered_after(client):
    cid = start(client)
    aid = assess(client, cid)["id"]
    done = client.post(f"/api/assessments/{aid}/finish").json()
    assert done["finished"] and done["questions_left"] == 0
    after = client.post(f"/api/assessments/{aid}/reply", json={"message": "more"})
    assert after.status_code == 409


def test_assessment_restarts_the_path_from_the_new_placement(client):
    cid = start(client)
    abandoned = lesson(client, cid)  # untouched lesson on foundations
    aid = assess(client, cid)["id"]
    assessment_reply(client, aid, LONG)
    assessment_reply(client, aid, LONG)
    response = client.post(f"/api/lessons/{abandoned['id']}/reply", json={"message": GOOD})
    assert response.status_code == 404  # replaced by the new placement


# --- resources ---


def test_lesson_resources_are_generated_once_and_follow_the_link_setting(client, llm, monkeypatch):
    cid = start(client)
    current = lesson(client, cid)

    first = client.post(f"/api/lessons/{current['id']}/resources").json()
    assert first["source"] == "search"
    assert first["practice_ideas"]
    assert first["links"][0]["kind"] == "search"
    assert first["links"][0]["url"].startswith("https://duckduckgo.com/?q=")

    calls = []
    original = llm.generate
    monkeypatch.setattr(llm, "generate", lambda **kw: calls.append(1) or original(**kw))
    assert client.post(f"/api/lessons/{current['id']}/resources").json() == first  # cached
    assert calls == []

    client.put(f"/api/curricula/{cid}/settings", json={"resource_links": "model"})
    switched = client.post(f"/api/lessons/{current['id']}/resources").json()
    assert switched["source"] == "model"
    assert switched["links"][0] == {
        "title": "(Fake) Beginner guide",
        "why": "A gentle overview.",
        "url": "https://example.com/guide",
        "kind": "direct",
    }
    assert curriculum(client, cid)["resource_links"] == "model"


# --- concept scores (TECH_SPEC D24) ---


def test_older_maps_are_scored_once_in_the_background(client, session):
    import uuid

    from app.models import ConceptRow

    cid = start(client)
    rows = session.query(ConceptRow).filter_by(curriculum_id=uuid.UUID(cid)).all()
    assert {r.key: r.importance for r in rows}["foundations"] == 5  # from generation
    for row in rows:  # pretend it predates scores
        row.importance = row.goal_relevance = None
    session.flush()

    next_step(client, cid)  # learning on it triggers the one-time scoring (GETs only read)
    session.expire_all()
    rescored = session.query(ConceptRow).filter_by(curriculum_id=uuid.UUID(cid)).all()
    assert {r.key: (r.importance, r.goal_relevance) for r in rescored}["risk_advanced"] == (4, 5)


def test_assessment_nudges_priorities_for_this_learner(client, session):
    import uuid

    from app.models import ConceptStateRow

    cid = start(client)
    aid = assess(client, cid)["id"]
    assessment_reply(client, aid, "I mostly want to understand the risk side of things")
    assessment_reply(client, aid, "risk is what worries me")
    state = session.get(ConceptStateRow, (uuid.UUID(cid), "putting_it_together"))
    assert state.priority_adjustment == 1.8


def test_branch_choices_come_with_tags_and_a_suggested_path(client):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    pass_concept(client, cid, "key_terms")

    step = next_step(client, cid)
    assert step["kind"] == "choice"
    tags = {o["key"]: [(t["code"], t["label"]) for t in o["tags"]] for o in step["options"]}
    # Both lead to the essential "putting it together"; risk reaches the goal concept sooner.
    assert tags == {
        "growth_basics": [("most_important", "Most important next")],
        "risk_basics": [("shortest_to_goal", "Shortest path to your goal")],
    }
    assert step["suggested"] == "growth_basics"
    assert "most important idea still ahead" in step["suggestion_reason"]
    assert all(0 <= o["priority"] <= 100 for o in step["options"])


# --- the learning gauge and retrieval checks (TECH_SPEC D26) ---


def test_answers_are_recorded_for_the_learning_gauge(client, session):
    from app.models import StudyEventRow

    assert client.get("/api/load").json() == {
        "load": 0.0,
        "zone": "green",
        "reason_code": "fresh",
        "reason": "Fresh and ready",
        "session_minutes": 0.0,
        "today_minutes": 0.0,
        "daily_low": False,
    }
    cid = start(client)
    current = lesson(client, cid)
    client.post(f"/api/lessons/{current['id']}/reply", json={"message": GOOD, "latency_ms": 4200})
    reply(client, current["id"], "What's a share?", mode="ask")

    events = session.query(StudyEventRow).order_by(StudyEventRow.id).all()
    assert [(e.kind, e.score, e.latency_ms, e.zone) for e in events] == [
        ("answer", 0.9, 4200, "green"),
        ("ask", None, None, "green"),
    ]
    assert client.get("/api/load").json()["session_minutes"] > 0

    client.delete(f"/api/curricula/{cid}")
    assert session.query(StudyEventRow).count() == 0  # the learner's data goes with the map


def test_a_retrieval_check_is_woven_in_after_a_few_lessons(client):
    cid = start(client)
    pass_concept(client, cid, "foundations")
    pass_concept(client, cid, "key_terms")
    client.post(f"/api/curricula/{cid}/choose", json={"concept_key": "growth_basics"})
    pass_concept(client, cid, "growth_basics")
    pass_concept(client, cid, "growth_advanced")

    check = lesson(client, cid)
    assert (check["concept_key"], check["reason"]) == ("foundations", "retrieval")
    assert check["up_next"] is None  # a quick check, not a lesson
    result = reply(client, check["id"], WEAK)
    assert result["lesson"]["finished"]
    assert statuses(client, cid)["foundations"] == "passed"  # a miss never undoes a pass


def test_lesson_complexity_is_a_map_setting(client):
    cid = start(client)
    assert curriculum(client, cid)["complexity"] == "medium"  # new maps start at medium (D53)
    response = client.put(f"/api/curricula/{cid}/settings", json={"complexity": "hard"})
    assert response.json()["complexity"] == "hard"
    assert (
        client.put(f"/api/curricula/{cid}/settings", json={"complexity": "extreme"}).status_code
        == 422
    )


# --- revisiting a learned concept ---


def test_revisiting_a_learned_concept_shows_its_lesson_and_takes_questions(client):
    cid = start(client)
    first = lesson(client, cid)
    reply(client, first["id"], GOOD)
    reply(client, first["id"], GOOD)
    following = advance(client, first["id"])["lesson"]

    history = client.get(f"/api/curricula/{cid}/concepts/foundations/history").json()
    assert history["lesson"]["id"] == first["id"] and history["lesson"]["finished"]
    assert history["lesson"]["explanation"] and history["earlier"] == []

    # It still takes questions (not answers), and the lesson in progress stays open.
    asked = reply(client, first["id"], "How does this connect to the rest?", mode="ask")
    assert asked["lesson"]["messages"][-1]["mode"] == "ask"
    answer = client.post(
        f"/api/lessons/{first['id']}/reply", json={"message": GOOD, "mode": "answer"}
    )
    assert answer.status_code == 409
    assert lesson(client, cid)["id"] == following["id"]


def test_revisiting_includes_refreshers_and_offers_practice_when_never_taught(client):
    cid = start(client)
    first = lesson(client, cid)
    reply(client, first["id"], GOOD)
    reply(client, first["id"], GOOD)
    advance(client, first["id"])
    practice = client.post(
        f"/api/curricula/{cid}/start", json={"concept_key": "foundations"}
    ).json()["lesson"]
    reply(client, practice["id"], GOOD)

    history = client.get(f"/api/curricula/{cid}/concepts/foundations/history").json()
    assert [p["reason"] for p in history["earlier"]] == ["review"]
    assert history["earlier"][0]["messages"][1]["role"] == "learner"

    never = client.get(f"/api/curricula/{cid}/concepts/key_terms/history").json()
    assert never == {"lesson": None, "earlier": []}


# --- continuous placement (TECH_SPEC D24) ---


def learn_foundations(client):
    cid = start(client)
    first = lesson(client, cid)
    reply(client, first["id"], GOOD)
    reply(client, first["id"], GOOD)
    return cid


def test_learning_a_lesson_revises_placement_from_recent_sessions(client, llm, monkeypatch):
    seen = []

    def reassess(**kwargs):
        if kwargs["output_type"] is not Reassessment:
            return original(**kwargs)
        seen.append(kwargs["prompt"])
        return Reassessment(
            known_concept_ids=["risk_basics", "not_a_concept"],
            nudges=[PriorityNudge(concept_id="growth_basics", factor=9, reason="keen")],
            note="knows risk already",
        )

    original = llm.generate
    monkeypatch.setattr(llm, "generate", reassess)
    cid = learn_foundations(client)

    assert len(seen) == 1 and GOOD in seen[0]  # the learner's answers are the evidence
    concepts = {c["key"]: c for c in curriculum(client, cid)["concepts"]}
    assert concepts["risk_basics"]["status"] == "skipped"
    assert concepts["key_terms"]["status"] == "skipped"  # what it builds on comes too
    assert concepts["foundations"]["status"] == "passed"  # never downgraded


def test_continuous_placement_can_be_turned_off(client, llm, monkeypatch):
    app.dependency_overrides[get_policies] = lambda: LearningPolicies(continuous_placement=False)
    calls = []
    original = llm.generate
    monkeypatch.setattr(
        llm, "generate", lambda **kw: calls.append(kw["output_type"].__name__) or original(**kw)
    )
    learn_foundations(client)
    assert "Reassessment" not in calls


# --- citations (TECH_SPEC D33) ---


@pytest.fixture
def citing(client, llm):
    """The client, with lessons that search (the fake researcher) and cite."""
    tutors = Tutors(
        AuditedLLM(llm, "fake"), TierModels("s", "f"), profile_assignment("mixed"), FakeResearcher()
    )
    app.dependency_overrides[get_tutors] = lambda: tutors
    return client


def test_a_lesson_cites_only_the_sources_it_used(citing):
    current = lesson(citing, start(citing))
    assert current["explanation"].endswith("A fact from the first source [1]. A marker to nowhere.")
    assert [s["number"] for s in current["sources"]] == [1]  # the uncited source is dropped
    assert current["sources"][0]["url"].startswith("https://example.org/")


def test_a_question_the_sources_dont_cover_is_looked_up_and_cited(citing):
    current = lesson(citing, start(citing))
    plain = reply(citing, current["id"], "Why does it matter?", mode="ask")["lesson"]
    assert len(plain["sources"]) == 1  # no search needed

    looked_up = reply(citing, current["id"], "Can you look it up for me?", mode="ask")["lesson"]
    assert looked_up["messages"][-1]["text"].endswith("A sourced fact [2].")
    assert [s["number"] for s in looked_up["sources"]] == [1, 2]


class _BrokenSearch:
    def research(self, **kwargs):
        raise LLMError("search is down")


def test_a_failed_web_search_still_gives_the_lesson(client, llm):
    """A web search that errors leaves the lesson without sources, not without a lesson."""
    tutors = Tutors(
        AuditedLLM(llm, "fake"), TierModels("s", "f"), profile_assignment("mixed"), _BrokenSearch()
    )
    app.dependency_overrides[get_tutors] = lambda: tutors
    current = lesson(client, start(client))
    assert current["explanation"] and current["sources"] == [] and current["sources_failed"]
    asked = reply(client, current["id"], "Can you look it up for me?", mode="ask")["lesson"]
    assert asked["messages"][-1]["role"] == "tutor"  # answered without the lookup


def test_without_citations_nothing_is_searched_or_cited(client):
    current = lesson(client, start(client))
    assert current["sources"] == [] and "[" not in current["explanation"]


def test_a_long_topic_gets_a_short_title(client):
    """Feedback #10 (TECH_SPEC D37): a paragraph of context, and a short name for lists."""
    topic = "how to prepare an AI web app for release, " + "with context " * 60
    cid = create(client, topic.strip())
    assert curriculum(client, cid)["topic"] == topic.strip()
    assert len(curriculum(client, cid)["title"]) <= 120


def test_my_courses_shows_where_the_learner_is(client):
    """TECH_SPEC D39: name, description, progress, place, distance to goal, last studied."""
    cid = start(client)
    current = lesson(client, cid)
    reply(client, current["id"], GOOD)
    [course] = client.get("/api/courses").json()
    assert course["id"] == cid and course["topic"] == TOPIC and course["title"]
    assert course["concepts"] == 7 and course["learned"] == 0
    assert course["current_title"] and course["last_studied_at"]
    assert course["lessons_to_goal"] is not None

    assert client.delete(f"/api/curricula/{cid}").status_code == 204
    assert client.get("/api/courses").json() == []


# --- rewriting a lesson after the level changed (TECH_SPEC D54) ---


def test_a_lesson_is_rewritten_at_the_maps_new_level(client):
    cid = start(client)
    first = lesson(client, cid)
    assert first["level"] == "medium" and first["rewritten_at"] is None
    same = client.post(f"/api/lessons/{first['id']}/rewrite").json()["lesson"]
    assert len(same["messages"]) == 1  # already at the map's level: nothing to do

    client.put(f"/api/curricula/{cid}/settings", json={"complexity": "hard"})
    rewritten = client.post(f"/api/lessons/{first['id']}/rewrite").json()["lesson"]
    assert rewritten["level"] == "hard" and rewritten["explanation"]
    # The waiting question is asked again after the marker; the old one stays in history.
    assert rewritten["rewritten_at"] == 1
    assert [m["role"] for m in rewritten["messages"]] == ["tutor", "tutor"]
    assert rewritten["question_open"]


def test_a_finished_lesson_isnt_rewritten(client):
    cid = start(client)
    first = lesson(client, cid)
    reply(client, first["id"], GOOD)
    reply(client, first["id"], GOOD)
    advance(client, first["id"])
    client.put(f"/api/curricula/{cid}/settings", json={"complexity": "easy"})
    refused = client.post(f"/api/lessons/{first['id']}/rewrite")
    assert refused.status_code == 409 and refused.json()["code"] == "nothing_to_rewrite"
