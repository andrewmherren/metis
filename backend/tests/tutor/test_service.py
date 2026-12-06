import pytest

from app.domain import Complexity
from app.engine import Concept, ConceptGraph
from app.llm import LLMError
from app.llm.profiles import PROFILES, TaskModels, TierModels
from app.tutor import CheckTurn, Lesson, QuestionRouting, Turn, Tutor
from app.tutor.schemas import CheckQuestion, GeneratedConcept, GeneratedCurriculum

from .fakes import FakeLLM


def generated(cid: str, *prereqs: str, area: str = "Core") -> GeneratedConcept:
    return GeneratedConcept(
        id=cid,
        title=cid.title(),
        area=area,
        summary=f"About {cid}",
        why_it_matters="It matters",
        prerequisites=list(prereqs),
        importance=9 if cid == "pe_ratio" else 3,  # out of range on purpose: clamped to 5
        goal_relevance=4,
    )


VALID = GeneratedCurriculum(
    title="Investing basics",
    concepts=[
        generated("shares"),
        generated("markets", "shares"),
        generated("earnings", "shares", area="Valuation"),
        generated("price", "markets"),
        generated("pe_ratio", "price", "earnings", area="Valuation"),
    ],
)
CYCLIC = GeneratedCurriculum(
    title="Cycles",
    concepts=[
        generated("a", "e"),
        generated("b", "a"),
        generated("c"),
        generated("d"),
        generated("e", "b"),
    ],
)

LESSON = Lesson(
    explanation="A share is a small piece of a company.",
    example="Owning 1 of 100 pizza slices.",
    key_points=["A share is part ownership of a company."],
    check_question="In your own words, what do you own when you buy a share?",
    new_terms=["share"],
)


def make_tutor(llm: FakeLLM) -> Tutor:
    return Tutor(llm, TaskModels(PROFILES["mixed"], TierModels("smart-model", "fast-model")))


@pytest.fixture
def graph() -> ConceptGraph:
    return ConceptGraph(
        [
            Concept("shares", "Shares", "Pieces of a company"),
            Concept(
                "markets", "Markets", "Where shares trade", prerequisites=frozenset({"shares"})
            ),
            Concept(
                "options", "Options", "Contracts on shares", prerequisites=frozenset({"markets"})
            ),
        ]
    )


# --- concept graphs ---


def test_generates_a_validated_graph_with_areas():
    llm = FakeLLM([VALID])
    graph = make_tutor(llm).generate_concept_graph("stock investing")

    assert graph.order[:2] == ("shares", "markets")
    assert graph["pe_ratio"].prerequisites == {"price", "earnings"}
    assert graph["earnings"].area == "Valuation"
    [call] = llm.calls
    assert call.model == "smart-model"
    assert "<learner_input>\nstock investing\n</learner_input>" in call.prompt
    assert "upside-down tree" in call.prompt


def test_concepts_are_reported_one_at_a_time_as_they_stream():
    seen: list[str] = []
    llm = FakeLLM([VALID])
    make_tutor(llm).generate_concept_graph("x", on_concept=lambda c: seen.append(c.id))

    assert seen == ["shares", "markets", "earnings", "price", "pe_ratio"]
    assert len(llm.partials) > 1, "expected several partial updates while streaming"


def test_invalid_graph_is_retried_with_the_error_fed_back_and_a_restart_signal():
    seen, restarts = [], []
    llm = FakeLLM([CYCLIC, VALID])
    graph = make_tutor(llm).generate_concept_graph(
        "stock investing", on_concept=lambda c: seen.append(c.id), on_restart=restarts.append
    )

    assert len(graph) == 5
    assert "previous attempt was invalid" not in llm.calls[0].prompt
    assert "cycle" in llm.calls[1].prompt
    assert len(restarts) == 1 and "cycle" in restarts[0]
    assert seen[-5:] == ["shares", "markets", "earnings", "price", "pe_ratio"]


def test_gives_up_after_the_configured_attempts():
    with pytest.raises(LLMError, match="No valid curriculum after 2 attempts"):
        make_tutor(FakeLLM([CYCLIC, CYCLIC])).generate_concept_graph("stock investing")


def test_rejects_a_trivially_small_curriculum():
    tiny = GeneratedCurriculum(title="A map", concepts=[generated("a"), generated("b")])
    with pytest.raises(LLMError, match="need at least"):
        make_tutor(FakeLLM([tiny, tiny])).generate_concept_graph("x")


# --- lessons and check questions ---


def test_lesson_prompt_limits_vocabulary_to_what_the_learner_knows(graph):
    llm = FakeLLM([LESSON])
    make_tutor(llm).write_lesson(graph, "markets", known={"shares"})

    prompt = llm.calls[0].prompt
    known, not_yet = prompt.split("Do not teach or rely on")
    assert "Shares: Pieces of a company" in known
    assert "Options" not in known
    assert "Options: Contracts on shares" in not_yet


def test_parked_questions_are_passed_to_the_lesson(graph):
    llm = FakeLLM([LESSON])
    make_tutor(llm).write_lesson(graph, "markets", {"shares"}, ["Who sets the price?", "  "])
    prompt = llm.calls[0].prompt
    assert "<learner_input>\nWho sets the price?\n</learner_input>" in prompt
    assert prompt.count("<learner_input>") == 1


def test_lesson_without_a_check_question_is_rejected(graph):
    broken = LESSON.model_copy(update={"check_question": " "})
    with pytest.raises(LLMError, match="check question"):
        make_tutor(FakeLLM([broken])).write_lesson(graph, "shares", set())


def test_standalone_check_question(graph):
    llm = FakeLLM([CheckQuestion(question="What does a market do?")])
    assert make_tutor(llm).write_check_question(graph, "markets", {"shares"}) == (
        "What does a market do?"
    )
    assert "Markets: Where shares trade" in llm.calls[0].prompt


# --- check conversations ---

TRANSCRIPT = [Turn("tutor", "What is a share?"), Turn("learner", "A piece of a company")]


def test_check_turn_grades_on_the_smart_model_and_wraps_learner_text(graph):
    turn = CheckTurn(
        done=False, score=0.5, reply="Good. What do you get with it?", misconceptions=[]
    )
    llm = FakeLLM([turn])
    result = make_tutor(llm).continue_check(graph, "shares", TRANSCRIPT, must_finish=False)

    assert result == turn
    call = llm.calls[0]
    assert call.model == "smart-model"
    assert "TUTOR: What is a share?" in call.prompt
    assert "LEARNER: <learner_input>\nA piece of a company\n</learner_input>" in call.prompt
    assert "ask about the specific missing piece" in call.prompt


def test_last_turn_is_forced_to_finish(graph):
    llm = FakeLLM([CheckTurn(done=False, score=0.5, reply="Hmm.", misconceptions=[])])
    result = make_tutor(llm).continue_check(graph, "shares", TRANSCRIPT, must_finish=True)
    assert result.done
    assert "This is the last turn" in llm.calls[0].prompt


def test_blank_reply_finishes_with_zero_without_calling_the_model(graph):
    llm = FakeLLM()
    transcript = [Turn("tutor", "Q?"), Turn("learner", "  ")]
    result = make_tutor(llm).continue_check(graph, "shares", transcript, must_finish=False)
    assert (result.done, result.score) == (True, 0.0)
    assert llm.calls == []


def test_transcript_must_end_with_the_learner(graph):
    with pytest.raises(ValueError):
        make_tutor(FakeLLM()).continue_check(graph, "shares", TRANSCRIPT[:1], must_finish=False)


@pytest.mark.parametrize("score", [-0.1, 1.5, float("nan")])
def test_out_of_range_scores_are_rejected(graph, score):
    llm = FakeLLM([CheckTurn(done=True, score=score, reply="ok", misconceptions=[])])
    with pytest.raises(LLMError, match="invalid score"):
        make_tutor(llm).continue_check(graph, "shares", TRANSCRIPT, must_finish=False)


# --- question routing ---


def test_routes_a_question_to_a_concept(graph):
    llm = FakeLLM([QuestionRouting(concept_id="options", short_answer="A kind of contract.")])
    assert make_tutor(llm).route_question(graph, "What are puts?").concept_id == "options"


def test_routing_to_an_unknown_concept_is_rejected(graph):
    llm = FakeLLM([QuestionRouting(concept_id="crypto", short_answer="...")])
    with pytest.raises(LLMError, match="unknown concept"):
        make_tutor(llm).route_question(graph, "Should I buy bitcoin?")


def test_gaps_are_bridged_in_the_lesson_not_forbidden(graph):
    llm = FakeLLM([LESSON])
    make_tutor(llm).write_lesson(graph, "options", known=set(), gaps=["shares", "markets"])

    prompt = llm.calls[0].prompt
    forbidden, rest = prompt.split("Rules:")
    assert "Markets" not in forbidden.split("Do not teach or rely on")[1]
    assert "doesn't know them yet" in rest
    assert "- Markets: Where shares trade" in rest


def test_discuss_answers_in_the_context_of_the_lesson(graph):
    from app.tutor import Discussion

    reply = Discussion(answer="Options come later.", about_concept_id="options", search_query="")
    llm = FakeLLM([reply])
    result = make_tutor(llm).discuss(
        graph, "markets", "What's an option?", {"shares"}, "Markets are where shares trade."
    )
    assert result.about_concept_id == "options"
    prompt = llm.calls[0].prompt
    assert "in a lesson on this concept (id: markets)" in prompt
    assert "Markets are where shares trade." in prompt
    assert "<learner_input>\nWhat's an option?\n</learner_input>" in prompt
    assert "- options: Options: Contracts on shares" in prompt


def test_discuss_treats_an_unknown_concept_id_as_on_topic(graph):
    from app.tutor import Discussion

    llm = FakeLLM([Discussion(answer="Sure.", about_concept_id="nonsense", search_query="")])
    result = make_tutor(llm).discuss(graph, "markets", "Why?", set())
    assert result.about_concept_id == "markets"


def test_assess_keeps_only_real_concepts_and_must_place_when_out_of_questions(graph):
    from app.tutor.schemas import AssessmentTurn

    early = AssessmentTurn(
        done=False, reply="Tell me more?", level="", known_concept_ids=["shares"], nudges=[]
    )
    final = AssessmentTurn(
        done=False,
        reply="You know the basics.",
        level="Basics",
        known_concept_ids=["shares", "x"],
        nudges=[],
    )
    llm = FakeLLM([early, final])
    tutor = make_tutor(llm)

    first = tutor.assess(graph, "investing", [], turns_left=5)
    assert (first.done, first.known_concept_ids) == (False, [])  # no placement mid-way
    assert "advisor" in llm.calls[0].system

    last = tutor.assess(graph, "investing", [Turn("tutor", "Q?"), Turn("learner", "A")], 0)
    assert (last.done, last.known_concept_ids) == (True, ["shares"])
    assert "place the learner now" in llm.calls[1].prompt


def test_discuss_sees_the_learners_check_answers_not_just_their_questions(graph):
    from app.tutor import Discussion

    llm = FakeLLM([Discussion(answer="Right.", about_concept_id="markets", search_query="")])
    history = [
        Turn("tutor", "What is a market?", "answer"),
        Turn("learner", "Where buyers meet sellers", "answer"),
        Turn("learner", "Who sets prices?", "ask"),
        Turn("tutor", "Buyers and sellers together.", "ask"),
    ]
    make_tutor(llm).discuss(graph, "markets", "And then?", {"shares"}, history=history)

    prompt = llm.calls[0].prompt
    assert "LEARNER (answer): <learner_input>\nWhere buyers meet sellers" in prompt
    assert "LEARNER (question): <learner_input>\nWho sets prices?" in prompt
    assert "TUTOR (check): What is a market?" in prompt


def test_generated_scores_are_kept_and_clamped():
    graph = make_tutor(FakeLLM([VALID])).generate_concept_graph("stocks")
    assert (graph["shares"].importance, graph["shares"].goal_relevance) == (3, 4)
    assert graph["pe_ratio"].importance == 5


def test_score_concepts_ignores_unknown_ids_and_clamps(graph):
    from app.tutor.schemas import ConceptScore, ConceptScores

    reply = ConceptScores(
        scores=[
            ConceptScore(id="shares", importance=7, goal_relevance=-2),
            ConceptScore(id="crypto", importance=5, goal_relevance=5),
        ]
    )
    assert make_tutor(FakeLLM([reply])).score_concepts(graph, "stocks") == {"shares": (5, 0)}


def test_assess_clamps_nudges_and_drops_unknown_concepts(graph):
    from app.tutor.schemas import AssessmentTurn, PriorityNudge

    reply = AssessmentTurn(
        done=True,
        reply="Placed.",
        level="Basics",
        known_concept_ids=[],
        nudges=[
            PriorityNudge(concept_id="options", factor=9, reason="keen"),
            PriorityNudge(concept_id="crypto", factor=1.5, reason="?"),
        ],
    )
    turn = make_tutor(FakeLLM([reply])).assess(graph, "x", [], turns_left=0)
    assert [(n.concept_id, n.factor) for n in turn.nudges] == [("options", 2.0)]


def test_discuss_sets_aside_the_check_question_the_learner_hasnt_answered(graph):
    from app.tutor import Discussion

    llm = FakeLLM([Discussion(answer="Sure.", about_concept_id="markets", search_query="")])
    history = [
        Turn("tutor", "What is a market?", "answer"),
        Turn("learner", "Where buyers meet sellers", "answer"),
        Turn("tutor", "Good. Now: who sets prices?", "answer"),
        Turn("learner", "What's a seller?", "ask"),
        Turn("tutor", "Someone with shares to sell.", "ask"),
    ]
    make_tutor(llm).discuss(graph, "markets", "And a buyer?", {"shares"}, history=history)

    prompt = llm.calls[0].prompt
    conversation, waiting = prompt.split("A check question is waiting")
    assert "who sets prices" not in conversation  # their questions follow the last reply
    assert "TUTOR (check): Good. Now: who sets prices?" in waiting
    # Not used as the example for something else, which gave answers away (learner feedback).
    assert "as your example or analogy" in waiting and "give a hint" in waiting


def test_lessons_and_checks_are_pitched_at_the_maps_complexity(graph):
    from app.domain import Complexity
    from app.tutor.schemas import CheckTurn, Lesson

    llm = FakeLLM(
        [
            Lesson(
                explanation="E", example="X", new_terms=[], key_points=["P"], check_question="Q?"
            ),
            CheckTurn(done=True, score=0.9, reply="Good.", misconceptions=[]),
        ]
    )
    tutor = make_tutor(llm)
    tutor.write_lesson(graph, "markets", {"shares"}, complexity=Complexity.HARD)
    tutor.continue_check(
        graph, "markets", [Turn("tutor", "Q?"), Turn("learner", "A")], False, Complexity.HARD
    )

    lesson, check = llm.calls
    assert "university" in lesson.system and "About 350 words" in lesson.prompt
    assert "trade-off" in lesson.prompt
    assert "precise, complete reasoning" in check.system


def test_easy_is_the_original_pitch(graph):
    from app.tutor import prompts

    assert "adult beginners" in prompts.TUTOR_SYSTEM
    assert "About 150 words" in prompts.lesson_prompt(graph["markets"], [], [], [])


class _Search:
    """A researcher that raises what it's given."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def research(self, **kwargs):
        raise self.error


def test_a_failed_web_search_means_no_sources_not_no_lesson(graph):
    tutor = Tutor(
        FakeLLM(),
        TaskModels(PROFILES["mixed"], TierModels("s", "f")),
        researcher=_Search(LLMError("search is down")),
    )
    found = tutor.find_lesson_sources(graph, "shares", "Investing", Complexity.MEDIUM)
    assert found.sources == [] and found.failed
    assert tutor.find_answer_sources(graph, "shares", "Why?", "shares definition") == []


def test_a_spend_limit_still_stops_the_lesson(graph):
    from app.accounts.usage import SpendLimitReached
    from app.errors import ErrorCode

    limit = SpendLimitReached(ErrorCode.SPEND_LIMIT_ACCOUNT)
    tutor = Tutor(
        FakeLLM(), TaskModels(PROFILES["mixed"], TierModels("s", "f")), researcher=_Search(limit)
    )
    with pytest.raises(SpendLimitReached):
        tutor.find_lesson_sources(graph, "shares", "Investing", Complexity.MEDIUM)
