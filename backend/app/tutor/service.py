"""Tutor: the LLM tasks the app needs, with model output validated before the engine sees it."""

import logging
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.domain import Complexity
from app.engine import (
    MAX_PRIORITY_ADJUSTMENT,
    MIN_PRIORITY_ADJUSTMENT,
    Concept,
    ConceptGraph,
    GraphError,
)
from app.llm import LLMError, StructuredLLM
from app.llm.profiles import Task, TaskModels
from app.llm.research import NoResearch, Researcher, Source
from app.tutor import prompts
from app.tutor.conversation import SessionEvidence, Taught, Turn
from app.tutor.resources import LessonResources, LinkSource, ResourceSuggestions, link_strategy
from app.tutor.schemas import (
    Advice,
    AssessmentTurn,
    CheckQuestion,
    CheckTurn,
    ConceptScores,
    Discussion,
    GeneratedConcept,
    GeneratedCurriculum,
    Lesson,
    PriorityNudge,
    QuestionRouting,
    Reassessment,
)

MIN_CONCEPTS = 5
MAX_TITLE_LENGTH = 120
MAX_SOURCES = 6  # per search: enough to cite, few enough to read
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceLookup:
    """A lesson's web search (TECH_SPEC D33). `failed`: the search errored, so the lesson goes
    ahead without sources and says so (D88)."""

    sources: list[Source]
    failed: bool = False


ConceptCallback = Callable[[Concept], None]
RestartCallback = Callable[[str], None]


class Tutor:
    def __init__(
        self,
        llm: StructuredLLM,
        models: TaskModels,  # which model and effort each task gets: the learner's profile
        *,
        researcher: Researcher | None = None,  # web search for citations; None: no citations
        graph_attempts: int = 2,
    ) -> None:
        self._llm = llm
        self._models = models
        self._researcher = researcher or NoResearch()
        self._graph_attempts = graph_attempts

    @property
    def cites(self) -> bool:
        """Whether lessons find and cite sources (TECH_SPEC D33)."""
        return not isinstance(self._researcher, NoResearch)

    def find_lesson_sources(
        self, graph: ConceptGraph, concept_id: str, topic: str, complexity: Complexity
    ) -> SourceLookup:
        """Search the web for what a lesson on this concept should be written from."""
        return self._research(prompts.lesson_research_prompt(topic, graph[concept_id], complexity))

    def find_answer_sources(
        self, graph: ConceptGraph, concept_id: str, question: str, query: str
    ) -> list[Source]:
        """Search the web for facts a learner's question needs; nothing found if it fails."""
        return self._research(
            prompts.question_research_prompt(graph[concept_id], question, query)
        ).sources

    def _research(self, prompt: str) -> SourceLookup:
        """A failed search (the provider's error or refusal) is no sources, not a failed
        lesson (D88): sources only back up the text. Anything else, a spend limit reached
        before the search included, still stops the request. The audit trail has the error."""
        if not self.cites:
            return SourceLookup([])
        model, _effort = self._models(Task.RESEARCH)
        try:
            found = self._researcher.research(
                system=prompts.RESEARCH_SYSTEM, prompt=prompt, model=model
            )
        except LLMError as exc:
            logger.warning("Web search failed, going on without sources: %s", type(exc).__name__)
            return SourceLookup([], failed=True)
        return SourceLookup(found[:MAX_SOURCES])

    @property
    def profile(self) -> str:
        return self._models.profile.name

    def _generate[T: BaseModel](
        self, task: Task, *, system: str, prompt: str, output_type: type[T]
    ) -> T:
        model, effort = self._models(task)
        return self._llm.generate(
            system=system, prompt=prompt, output_type=output_type, model=model, effort=effort
        )

    def generate_concept_graph(
        self,
        topic: str,
        on_concept: ConceptCallback | None = None,
        on_restart: RestartCallback | None = None,
        on_title: Callable[[str], None] | None = None,
    ) -> ConceptGraph:
        """Stream a curriculum, reporting each concept as soon as it's complete, and a short
        title for the map once it's valid (the topic itself may be a paragraph, D37).

        The finished graph is validated as a DAG; if it's invalid the error is fed back for
        another attempt, and `on_restart` tells the caller to discard what it has shown.
        """
        error: str | None = None
        for attempt in range(self._graph_attempts):
            if attempt > 0 and on_restart:
                on_restart(error or "")
            emitter = _ConceptEmitter(on_concept)
            model, effort = self._models(Task.MAP)
            curriculum = self._llm.generate_streaming(
                system=prompts.TUTOR_SYSTEM,
                prompt=prompts.curriculum_prompt(topic, previous_error=error),
                output_type=GeneratedCurriculum,
                model=model,
                effort=effort,
                on_partial=emitter.partial,
            )
            emitter.finish(curriculum)
            try:
                graph = _to_graph(curriculum)
            except GraphError as exc:
                error = str(exc)
                continue
            if on_title and curriculum.title.strip():
                on_title(curriculum.title.strip()[:MAX_TITLE_LENGTH])
            return graph
        raise LLMError(f"No valid curriculum after {self._graph_attempts} attempts: {error}")

    def write_lesson(
        self,
        graph: ConceptGraph,
        concept_id: str,
        known: Iterable[str],
        parked_questions: Iterable[str] = (),
        gaps: Iterable[str] = (),
        complexity: Complexity = Complexity.EASY,
        sources: Sequence[Source] = (),
    ) -> Lesson:
        """Write a lesson that builds only on what the learner knows.

        This is the fix for "it goes too deep": the model is told exactly what the learner
        knows and which later concepts are off limits. `gaps` are uncovered prerequisites
        (the learner chose to jump ahead); the lesson bridges just enough of each.
        """
        known_ids, gap_ids = set(known), set(gaps)
        known_concepts = [c for c in graph if c.id in known_ids]
        gap_concepts = [c for c in graph if c.id in gap_ids]
        not_yet = [c for c in graph if c.id not in known_ids | gap_ids and c.id != concept_id]
        lesson = self._generate(
            Task.LESSON,
            system=prompts.tutor_system(complexity),
            prompt=prompts.lesson_prompt(
                graph[concept_id],
                known_concepts,
                not_yet,
                parked_questions,
                gap_concepts,
                complexity,
                sources,
            ),
            output_type=Lesson,
        )
        if not lesson.explanation.strip() or not lesson.check_question.strip():
            raise LLMError("Lesson is missing its explanation or check question")
        return lesson

    def write_check_question(
        self,
        graph: ConceptGraph,
        concept_id: str,
        known: Iterable[str],
        complexity: Complexity = Complexity.EASY,
        taught: Taught | None = None,
        point: str | None = None,
        asked: Sequence[str] = (),
    ) -> str:
        """A question for placement, review or verification (no lesson first), or the next
        question in a lesson, kept to what it taught (`taught`, D53): about `point` when
        its check policy names one, and unlike the questions already `asked` (D65)."""
        known_ids = set(known)
        check = self._generate(
            Task.QUESTION,
            system=prompts.tutor_system(complexity),
            prompt=prompts.check_question_prompt(
                graph[concept_id],
                [c for c in graph if c.id in known_ids],
                complexity,
                taught,
                point,
                asked,
            ),
            output_type=CheckQuestion,
        )
        if not check.question.strip():
            raise LLMError("Check question is empty")
        return check.question

    def continue_check(
        self,
        graph: ConceptGraph,
        concept_id: str,
        transcript: Sequence[Turn],
        must_finish: bool,
        complexity: Complexity = Complexity.EASY,
        taught: Taught | None = None,
        point: str | None = None,
    ) -> CheckTurn:
        """The tutor's next move in a knowledge-check conversation: follow up, or finish.
        In a lesson, it sees what was taught, so it agrees with the tutor (D53)."""
        if not transcript or transcript[-1].role != "learner":
            raise ValueError("The transcript must end with the learner's reply")
        if not transcript[-1].text.strip():
            return CheckTurn(done=True, score=0.0, reply="No answer was given.", misconceptions=[])
        turn = self._generate(
            Task.GRADING,
            system=prompts.checker_system(complexity),
            prompt=prompts.check_turn_prompt(
                graph[concept_id], transcript, must_finish, taught, point
            ),
            output_type=CheckTurn,
        )
        # Scores feed the learner model directly; an out-of-range one means the output is broken.
        if not math.isfinite(turn.score) or not 0 <= turn.score <= 1:
            raise LLMError(f"Checker returned an invalid score: {turn.score}")
        if not turn.reply.strip():
            raise LLMError("Checker returned an empty reply")
        if must_finish and not turn.done:
            turn = turn.model_copy(update={"done": True})
        return turn

    def discuss(
        self,
        graph: ConceptGraph,
        concept_id: str,
        question: str,
        known: Iterable[str],
        explanation: str | None = None,
        history: Sequence[Turn] = (),
        complexity: Complexity = Complexity.EASY,
        sources: Sequence[Source] = (),
        may_search: bool = False,
    ) -> Discussion:
        """Answer a question the learner asks during a lesson, keeping them on track.

        With `may_search`, the reply may ask for a web search (search_query) when the
        lesson's sources don't cover the question; the caller searches and asks again."""
        known_ids = set(known)
        reply = self._generate(
            Task.DISCUSSION,
            system=prompts.tutor_system(complexity),
            prompt=prompts.discuss_prompt(
                graph[concept_id],
                explanation,
                [c for c in graph if c.id in known_ids],
                graph,
                history,
                question,
                sources,
                may_search and self.cites,
            ),
            output_type=Discussion,
        )
        if not reply.answer.strip():
            raise LLMError("Tutor returned an empty answer")
        if reply.about_concept_id not in graph:  # tolerate a bad id: treat as on-topic
            reply = reply.model_copy(update={"about_concept_id": concept_id})
        if not (may_search and self.cites):
            reply = reply.model_copy(update={"search_query": ""})
        return reply

    def advise(
        self,
        graph: ConceptGraph,
        topic: str,
        standings: Mapping[str, str],
        placement: Sequence[Turn],
        history: Sequence[Turn],
        question: str,
        complexity: Complexity,
        sources: Sequence[Source] = (),
        may_search: bool = False,
    ) -> Advice:
        """The course advisor's answer (D59). `standings` is each concept's status for the
        learner. Unknown concept ids are dropped."""
        advice = self._generate(
            Task.ADVISOR,
            system=prompts.advisor_system(complexity),
            prompt=prompts.advisor_prompt(
                topic,
                [(c, standings.get(c.id, "locked")) for c in graph],
                placement,
                history,
                question,
                sources,
                may_search and self.cites,
            ),
            output_type=Advice,
        )
        if not advice.answer.strip():
            raise LLMError("Advisor returned an empty answer")
        known = [cid for cid in dict.fromkeys(advice.concept_ids) if cid in graph][:3]
        query = advice.search_query if may_search and self.cites else ""
        return advice.model_copy(update={"concept_ids": known, "search_query": query})

    def find_advisor_sources(self, topic: str, question: str, query: str) -> list[Source]:
        """Search the web for facts a question about the course needs (D59); nothing found if it
        fails."""
        return self._research(prompts.advisor_research_prompt(topic, question, query)).sources

    def assess(
        self, graph: ConceptGraph, topic: str, transcript: Sequence[Turn], turns_left: int
    ) -> AssessmentTurn:
        """The assessor's next move: another question, or a placement (TECH_SPEC D22)."""
        turn = self._generate(
            Task.PLACEMENT,
            system=prompts.ASSESSOR_SYSTEM,
            prompt=prompts.assessment_prompt(topic, graph, transcript, turns_left),
            output_type=AssessmentTurn,
        )
        if not turn.reply.strip():
            raise LLMError("Assessor returned an empty reply")
        if turns_left <= 0 and not turn.done:
            turn = turn.model_copy(update={"done": True})
        known = [cid for cid in turn.known_concept_ids if cid in graph]
        nudges = _clamped(turn.nudges, graph)
        return turn.model_copy(
            update={
                "known_concept_ids": known if turn.done else [],
                "nudges": nudges if turn.done else [],
            }
        )

    def reassess(
        self,
        graph: ConceptGraph,
        topic: str,
        standings: Mapping[str, tuple[str, float]],
        evidence: Sequence[SessionEvidence],
    ) -> Reassessment:
        """Revise placement and priorities from recent sessions (continuous placement, D24).

        `standings` is each concept's standing and current priority adjustment. Unknown ids
        are dropped and factors clamped, like the placement assessment's."""
        result = self._generate(
            Task.REASSESSMENT,
            system=prompts.ASSESSOR_SYSTEM,
            prompt=prompts.reassessment_prompt(topic, graph, standings, evidence),
            output_type=Reassessment,
        )
        return result.model_copy(
            update={
                "known_concept_ids": [c for c in result.known_concept_ids if c in graph],
                "nudges": _clamped(result.nudges, graph),
            }
        )

    def suggest_resources(
        self,
        graph: ConceptGraph,
        concept_id: str,
        known: Iterable[str],
        source: LinkSource,
        complexity: Complexity = Complexity.EASY,
    ) -> LessonResources:
        """Practice ideas and further-reading links for a lesson (TECH_SPEC D23)."""
        strategy = link_strategy(source)
        known_ids = set(known)
        suggestions = self._generate(
            Task.RESOURCES,
            system=prompts.tutor_system(complexity),
            prompt=prompts.resources_prompt(
                graph[concept_id], [c for c in graph if c.id in known_ids], strategy.asks_for_urls
            ),
            output_type=ResourceSuggestions,
        )
        return LessonResources(
            source=source,
            practice_ideas=[idea for idea in suggestions.practice_ideas if idea.strip()],
            links=[strategy.to_link(s) for s in suggestions.links if s.title.strip()],
        )

    def score_concepts(self, graph: ConceptGraph, topic: str) -> dict[str, tuple[int, int]]:
        """Importance and goal relevance for a map made before scores existed."""
        result = self._generate(
            Task.SCORING,
            system=prompts.TUTOR_SYSTEM,
            prompt=prompts.scoring_prompt(topic, graph),
            output_type=ConceptScores,
        )
        return {
            s.id: (_clamp(s.importance, 1, 5), _clamp(s.goal_relevance, 0, 5))
            for s in result.scores
            if s.id in graph
        }

    def route_question(self, graph: ConceptGraph, question: str) -> QuestionRouting:
        """Find which concept answers an out-of-order question, plus a one-line answer for now."""
        routing = self._generate(
            Task.ROUTING,
            system=prompts.TUTOR_SYSTEM,
            prompt=prompts.routing_prompt(question, graph),
            output_type=QuestionRouting,
        )
        if routing.concept_id not in graph:
            raise LLMError(f"Question routed to unknown concept {routing.concept_id!r}")
        return routing


class _ConceptEmitter:
    """Turns partial curricula into "concept complete" events.

    While streaming, the last concept in the list may still be being written, so a concept
    is reported once a later one has started; the last one is reported at the end.
    """

    def __init__(self, on_concept: ConceptCallback | None) -> None:
        self._on_concept = on_concept
        self._emitted = 0

    def partial(self, partial: dict[str, Any]) -> None:
        concepts = partial.get("concepts")
        if isinstance(concepts, list):
            self._emit_up_to(concepts, len(concepts) - 1)

    def finish(self, curriculum: GeneratedCurriculum) -> None:
        concepts = [c.model_dump() for c in curriculum.concepts]
        self._emit_up_to(concepts, len(concepts))

    def _emit_up_to(self, concepts: list[Any], end: int) -> None:
        while self._emitted < end:
            raw = concepts[self._emitted]
            self._emitted += 1
            if self._on_concept and isinstance(raw, dict):
                try:
                    concept = _to_concept(GeneratedConcept.model_validate(raw))
                except ValueError, GraphError:
                    continue  # malformed in the stream; final validation will decide
                self._on_concept(concept)


def _to_concept(c: GeneratedConcept) -> Concept:
    if not c.id.strip() or not c.title.strip():
        raise GraphError("Every concept needs a non-empty id and title")
    return Concept(
        id=c.id.strip(),
        title=c.title.strip(),
        summary=c.summary.strip(),
        why_it_matters=c.why_it_matters.strip(),
        area=c.area.strip() or "Core",
        importance=_clamp(c.importance, 1, 5),
        goal_relevance=_clamp(c.goal_relevance, 0, 5),
        prerequisites=frozenset(p.strip() for p in c.prerequisites),
    )


def _to_graph(curriculum: GeneratedCurriculum) -> ConceptGraph:
    if len(curriculum.concepts) < MIN_CONCEPTS:
        raise GraphError(f"Only {len(curriculum.concepts)} concepts; need at least {MIN_CONCEPTS}")
    return ConceptGraph(_to_concept(c) for c in curriculum.concepts)


def _clamped(nudges: Iterable[PriorityNudge], graph: ConceptGraph) -> list[PriorityNudge]:
    """Nudges for known concepts, with factors kept in the engine's range."""
    low, high = MIN_PRIORITY_ADJUSTMENT, MAX_PRIORITY_ADJUSTMENT
    return [
        n.model_copy(update={"factor": min(high, max(low, n.factor))})
        for n in nudges
        if n.concept_id in graph and math.isfinite(n.factor)
    ]


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))
