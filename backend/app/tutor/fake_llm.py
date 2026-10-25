"""Canned, deterministic "LLM" for UI development and end-to-end tests (LLM_PROVIDER=fake).

Produces plausible-shaped output for every tutor task without a model or API cost, so the
whole app can be clicked through offline. It is obviously fake in its wording on purpose.

The fake curriculum is a small inverted tree:

    foundations → key_terms ──┬→ growth_basics → growth_advanced ─┐
                              └→ risk_basics ──→ risk_advanced ───┴→ putting_it_together

Checks score by length: 12+ words → 0.9 (done); 5-11 words → a follow-up question, then
0.75; under 5 words → 0.2 (done).
"""

import re
import time

from pydantic import BaseModel

from app.llm import Effort, LLMError
from app.llm.client import PartialCallback, T, Usage, UsageCallback
from app.llm.research import Source
from app.llm.streaming import consume_json_stream
from app.tutor.resources import ResourceSuggestions, SuggestedLink
from app.tutor.schemas import (
    Advice,
    AssessmentTurn,
    CheckQuestion,
    CheckTurn,
    ConceptScore,
    ConceptScores,
    Discussion,
    GeneratedConcept,
    GeneratedCurriculum,
    Lesson,
    PriorityNudge,
    QuestionRouting,
    Reassessment,
)

_SOURCE_NUMBER = re.compile(r"^\[(\d+)\] ", re.MULTILINE)
_LEARNER_INPUT = re.compile(r"<learner_input>\n(.*?)\n</learner_input>", re.DOTALL)
_CONCEPT_TO_TEACH = re.compile(r"Teach this concept:\n- (.+?):")
_CONCEPT_CHECKED = re.compile(
    r"(?:Concept being checked: |understands this concept, without teaching it first:\n- )(.+?):"
)
_CURRENT_LESSON = re.compile(r"in a lesson on this concept \(id: ([a-z0-9_]+)\)")
_CATALOG_ID = re.compile(r"^- ([a-z0-9_]+): ", re.MULTILINE)
_ADVISOR_IDS = re.compile(r"^- (\S+): .* \[\w+\] \(", re.MULTILINE)  # the advisor's map

# (id, title, area, prerequisites, importance, goal relevance)
_CURRICULUM = [
    ("foundations", "What {topic} is", "Core", [], 5, 3),
    ("key_terms", "Key terms in {topic}", "Core", ["foundations"], 5, 3),
    ("growth_basics", "How {topic} creates growth", "Growth", ["key_terms"], 4, 3),
    ("risk_basics", "The risks in {topic}", "Risk", ["key_terms"], 3, 2),
    ("growth_advanced", "Advanced growth ideas", "Growth", ["growth_basics"], 2, 2),
    ("risk_advanced", "Managing risk", "Risk", ["risk_basics"], 4, 5),
    (
        "putting_it_together",
        "Putting {topic} together",
        "Core",
        ["growth_advanced", "risk_advanced"],
        5,
        4,
    ),
]


class FakeTutorLLM:
    def __init__(self, stream_delay: float = 0.0) -> None:
        # Seconds between streamed concepts, so the UI can show the map growing.
        self._stream_delay = stream_delay

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_usage: UsageCallback | None = None,
    ) -> T:
        # The canned response already is an `output_type`; validating it just proves so.
        result = output_type.model_validate(self._canned(prompt, output_type))
        if on_usage is not None:  # about 4 characters a token, so metering can be tested
            on_usage(Usage(len(system + prompt) // 4, len(result.model_dump_json()) // 4))
        return result

    def _canned(self, prompt: str, output_type: type[BaseModel]) -> BaseModel:
        inputs = _LEARNER_INPUT.findall(prompt)
        if output_type is GeneratedCurriculum:
            return _curriculum(inputs[0] if inputs else "this topic")
        if output_type is Lesson:
            return _lesson(prompt, inputs)
        if output_type is CheckQuestion:
            return CheckQuestion(question=f"In your own words, what is {_checked_title(prompt)}?")
        if output_type is CheckTurn:
            return _check_turn(prompt, inputs)
        if output_type is ConceptScores:
            return ConceptScores(
                scores=[
                    ConceptScore(id=cid, importance=imp, goal_relevance=goal)
                    for cid, *_rest, imp, goal in _CURRICULUM
                ]
            )
        if output_type is ResourceSuggestions:
            return ResourceSuggestions(
                practice_ideas=["(Fake) Try spotting this idea in the news today."],
                links=[
                    SuggestedLink(
                        title="(Fake) Beginner guide",
                        why="A gentle overview.",
                        search_query="beginner guide",
                        url="https://example.com/guide",
                    )
                ],
            )
        if output_type is Reassessment:
            return Reassessment(known_concept_ids=[], nudges=[], note="no change")
        if output_type is AssessmentTurn:
            return _assessment(prompt, inputs)
        if output_type is Discussion:
            current = _CURRENT_LESSON.search(prompt)
            assert current is not None, "the discuss prompt names the current lesson"
            question = inputs[-1] if inputs else ""
            # Mentioning "later" makes the fake treat the question as about the last concept.
            about = _CATALOG_ID.findall(prompt)[-1] if "later" in question else current.group(1)
            # "look it up" asks for a search; once sources are given, the answer cites the last.
            wants_search = "look it up" in question and "query in search_query" in prompt
            cited = _SOURCE_NUMBER.findall(prompt)
            answer = f"(Fake answer) About {about}: good question."
            if cited and "look it up" in question:
                answer += f" A sourced fact [{cited[-1]}]."
            return Discussion(
                answer=answer,
                about_concept_id=about,
                search_query="fake search" if wants_search else "",
            )
        if output_type is Advice:
            # "look it up" asks for a search; once sources are given, the answer cites the last.
            question = inputs[-1] if inputs else ""
            wants_search = "look it up" in question and "query in search_query" in prompt
            cited = _SOURCE_NUMBER.findall(prompt)
            answer = "(Fake advice) Here's how that fits the course."
            if cited and "look it up" in question:
                answer += f" A sourced fact [{cited[-1]}]."
            return Advice(
                answer=answer,
                concept_ids=_ADVISOR_IDS.findall(prompt)[:1],
                search_query="fake search" if wants_search else "",
            )
        if output_type is QuestionRouting:
            return QuestionRouting(
                concept_id=_CATALOG_ID.findall(prompt)[-1],
                short_answer="(Fake answer) Good question — we'll cover it properly later.",
            )
        raise TypeError(f"FakeTutorLLM can't produce {output_type.__name__}")

    def generate_streaming(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_partial: PartialCallback,
        on_usage: UsageCallback | None = None,
    ) -> T:
        full = self.generate(
            system=system,
            prompt=prompt,
            output_type=output_type,
            model=model,
            effort=effort,
            on_usage=on_usage,
        )
        text = full.model_dump_json()

        def chunks():
            # Stream one concept object at a time, the way a model's tokens would arrive.
            pieces = re.split(r"(?<=\}),", text)
            for i, piece in enumerate(pieces):
                if self._stream_delay:
                    time.sleep(self._stream_delay)
                yield piece + ("," if i < len(pieces) - 1 else "")

        return consume_json_stream(chunks(), output_type, on_partial)


def _checked_title(prompt: str) -> str:
    match = _CONCEPT_CHECKED.search(prompt)
    return match.group(1) if match else "this concept"


def _curriculum(topic: str) -> GeneratedCurriculum:
    return GeneratedCurriculum(
        title=topic[:60],
        concepts=[
            GeneratedConcept(
                id=cid,
                title=title.format(topic=topic),
                area=area,
                summary=f"(Fake) A one-sentence summary of {title.format(topic=topic).lower()}.",
                why_it_matters="(Fake) This unlocks the next ideas on your map.",
                prerequisites=prereqs,
                importance=importance,
                goal_relevance=goal,
            )
            for cid, title, area, prereqs, importance, goal in _CURRICULUM
        ],
    )


def _lesson(prompt: str, parked_questions: list[str]) -> Lesson:
    match = _CONCEPT_TO_TEACH.search(prompt)
    title = match.group(1) if match else "this concept"
    explanation = (
        f"(Fake lesson) This is where a short, plain-language explanation of {title} goes, "
        "built only on ideas you've already learned.\n\n"
        "A second paragraph, with a *key term* in it, as real lessons have."
    )
    if parked_questions:
        explanation += " Earlier you asked: " + "; ".join(parked_questions)
    if "Sources from a web search" in prompt:
        explanation += " A fact from the first source [1]. A marker to nowhere [99]."
    return Lesson(
        explanation=explanation,
        example=f"(Fake example) An everyday example of {title}.",
        # Two, so a lesson takes two strong answers, as it did before key points (D65).
        key_points=[f"(Fake) What {title} means.", f"(Fake) Why {title} matters."],
        check_question=f"In your own words, what is {title}?",
        new_terms=[],
    )


def _check_turn(prompt: str, inputs: list[str]) -> CheckTurn:
    words = len(inputs[-1].split()) if inputs else 0
    already_followed_up = prompt.count("LEARNER:") > 1
    last_turn = "This is the last turn" in prompt
    if words >= 12 or (already_followed_up and words >= 5):
        score = 0.9 if not already_followed_up else 0.75
        return CheckTurn(
            done=True,
            score=score,
            reply=f"(Fake) Nicely explained. Scored {score} by length.",
            misconceptions=[],
        )
    if words >= 5 and not last_turn:
        return CheckTurn(
            done=False,
            score=0.5,
            reply="(Fake follow-up) Good start. Can you tell me more about why it matters?",
            misconceptions=[],
        )
    return CheckTurn(
        done=True,
        score=0.2,
        reply="(Fake) Not quite. Here's the key idea in one sentence.",
        misconceptions=["(Fake) Answer was very short."],
    )


_ASSESS_ID = re.compile(r"^- ([a-z0-9_]+) \(", re.MULTILINE)


def _assessment(prompt: str, answers: list[str]) -> AssessmentTurn:
    """Two questions, then place by how much was said: 20+ words → knows the first two."""
    if "place the learner now" not in prompt and len(answers) < 2:
        return AssessmentTurn(
            done=False,
            reply=f"(Fake assessor) Question {len(answers) + 1}: what do you already know?",
            level="",
            known_concept_ids=[],
            nudges=[],
        )
    words = sum(len(a.split()) for a in answers)
    known = _ASSESS_ID.findall(prompt)[:2] if words >= 20 else []
    ids = _ASSESS_ID.findall(prompt)
    # Mentioning "risk" signals interest in the last concept.
    keen = any("risk" in a.lower() for a in answers)
    return AssessmentTurn(
        done=True,
        reply=f"(Fake assessor) Based on {words} words, you'll start after {len(known)} ideas.",
        level="Solid on the basics" if known else "New to this",
        known_concept_ids=known,
        nudges=[PriorityNudge(concept_id=ids[-1], factor=1.8, reason="(Fake) keen")]
        if keen
        else [],
    )


class FakeResearcher:
    """Canned "web search" (TECH_SPEC D33): two made-up pages on example.org per search. A
    topic with "web search fails" in it makes it fail, for the e2e case (D88)."""

    def research(
        self, *, system: str, prompt: str, model: str, on_usage: UsageCallback | None = None
    ) -> list[Source]:
        if "web search fails" in prompt.lower():
            raise LLMError("The fake web search failed, as the topic asked")
        if on_usage is not None:
            on_usage(Usage(len(prompt) // 4, 200, web_searches=1))
        slug = re.sub(r"[^a-z0-9]+", "-", prompt.splitlines()[-1].lower()).strip("-")[:40]
        return [
            Source(
                url=f"https://example.org/{slug}/{n}",
                title=f"(Fake source {n}) {slug.replace('-', ' ')}",
                excerpts=(f"A passage quoted from fake source {n}.",),
            )
            for n in (1, 2)
        ]
