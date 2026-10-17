import pytest

from app.engine import Concept, ConceptGraph
from app.llm import LLMError
from app.tutor import Grade, Lesson, QuestionRouting, Tutor
from app.tutor.schemas import GeneratedConcept, GeneratedCurriculum

from .fakes import FakeLLM


def generated(cid: str, *prereqs: str) -> GeneratedConcept:
    return GeneratedConcept(
        id=cid,
        title=cid.title(),
        summary=f"About {cid}",
        why_it_matters="It matters",
        prerequisites=list(prereqs),
    )


VALID = GeneratedCurriculum(
    concepts=[
        generated("shares"),
        generated("markets", "shares"),
        generated("earnings", "shares"),
        generated("price", "markets"),
        generated("pe_ratio", "price", "earnings"),
    ]
)
CYCLIC = GeneratedCurriculum(
    concepts=[
        generated("a", "e"),
        generated("b", "a"),
        generated("c"),
        generated("d"),
        generated("e", "b"),
    ]
)

LESSON = Lesson(
    explanation="A share is a small piece of a company.",
    example="Owning 1 of 100 pizza slices.",
    check_question="In your own words, what do you own when you buy a share?",
    new_terms=["share"],
)


def make_tutor(llm: FakeLLM) -> Tutor:
    return Tutor(llm, tutor_model="tutor-model", grader_model="grader-model")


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


def test_generates_a_validated_graph():
    llm = FakeLLM([VALID])
    graph = make_tutor(llm).generate_concept_graph("stock investing")

    assert graph.order[:2] == ("shares", "markets")
    assert graph["pe_ratio"].prerequisites == {"price", "earnings"}
    [call] = llm.calls
    assert call.model == "tutor-model"
    assert "<learner_input>\nstock investing\n</learner_input>" in call.prompt


def test_invalid_graph_is_retried_with_the_error_fed_back():
    llm = FakeLLM([CYCLIC, VALID])
    graph = make_tutor(llm).generate_concept_graph("stock investing")

    assert len(graph) == 5
    assert "previous attempt was invalid" not in llm.calls[0].prompt
    assert "cycle" in llm.calls[1].prompt


def test_gives_up_after_the_configured_attempts():
    llm = FakeLLM([CYCLIC, CYCLIC])
    with pytest.raises(LLMError, match="No valid curriculum after 2 attempts"):
        make_tutor(llm).generate_concept_graph("stock investing")


def test_rejects_a_trivially_small_curriculum():
    tiny = GeneratedCurriculum(concepts=[generated("a"), generated("b")])
    with pytest.raises(LLMError, match="need at least"):
        make_tutor(FakeLLM([tiny, tiny])).generate_concept_graph("x")


# --- lessons ---


def test_lesson_prompt_limits_vocabulary_to_what_the_learner_knows(graph):
    llm = FakeLLM([LESSON])
    make_tutor(llm).write_lesson(graph, "markets", mastered={"shares"})

    prompt = llm.calls[0].prompt
    known, not_yet = prompt.split("Do not teach or rely on")
    assert "Shares: Pieces of a company" in known
    assert "Options" not in known
    assert "Options: Contracts on shares" in not_yet
    assert "Teach this concept:\n- Markets" in prompt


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


# --- grading ---


def test_grading_uses_the_grader_model_and_wraps_the_answer(graph):
    llm = FakeLLM([Grade(score=0.7, feedback="Good.", misconceptions=[])])
    grade = make_tutor(llm).grade_answer(
        graph, "shares", "What is a share?", "A piece of a company"
    )

    assert grade.score == 0.7
    assert llm.calls[0].model == "grader-model"
    assert "<learner_input>\nA piece of a company\n</learner_input>" in llm.calls[0].prompt


def test_blank_answer_scores_zero_without_calling_the_model(graph):
    llm = FakeLLM()
    assert make_tutor(llm).grade_answer(graph, "shares", "Q?", "   ").score == 0.0
    assert llm.calls == []


@pytest.mark.parametrize("score", [-0.1, 1.5, float("nan")])
def test_out_of_range_scores_are_rejected(graph, score):
    llm = FakeLLM([Grade(score=score, feedback="", misconceptions=[])])
    with pytest.raises(LLMError, match="invalid score"):
        make_tutor(llm).grade_answer(graph, "shares", "Q?", "answer")


# --- question routing ---


def test_routes_a_question_to_a_concept(graph):
    llm = FakeLLM([QuestionRouting(concept_id="options", short_answer="A kind of contract.")])
    routing = make_tutor(llm).route_question(graph, "What are calls and puts?")
    assert routing.concept_id == "options"


def test_routing_to_an_unknown_concept_is_rejected(graph):
    llm = FakeLLM([QuestionRouting(concept_id="crypto", short_answer="...")])
    with pytest.raises(LLMError, match="unknown concept"):
        make_tutor(llm).route_question(graph, "Should I buy bitcoin?")
