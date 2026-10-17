"""Canned, deterministic "LLM" for UI development and end-to-end tests (LLM_PROVIDER=fake).

Produces plausible-shaped output for every tutor task without a model or API cost, so the
whole app can be clicked through offline. It is obviously fake in its wording on purpose.
"""

import re

from pydantic import BaseModel

from app.llm import Effort
from app.tutor.schemas import GeneratedConcept, GeneratedCurriculum, Grade, Lesson, QuestionRouting

_LEARNER_INPUT = re.compile(r"<learner_input>\n(.*?)\n</learner_input>", re.DOTALL)
_CONCEPT_TO_TEACH = re.compile(r"Teach this concept:\n- (.+?):")
_CATALOG_ID = re.compile(r"^- ([a-z0-9_]+): ", re.MULTILINE)

_CURRICULUM = [
    ("foundations", "What {topic} is", []),
    ("key_terms", "Key terms in {topic}", ["foundations"]),
    ("how_it_works", "How {topic} works", ["foundations"]),
    ("putting_it_together", "Putting {topic} ideas together", ["key_terms", "how_it_works"]),
    ("common_mistakes", "Common beginner mistakes", ["putting_it_together"]),
    ("advanced_horizon", "Advanced {topic}", ["common_mistakes"]),
]


class FakeTutorLLM:
    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[BaseModel],
        model: str,
        effort: Effort,
    ) -> BaseModel:
        inputs = _LEARNER_INPUT.findall(prompt)
        if output_type is GeneratedCurriculum:
            return _curriculum(inputs[0] if inputs else "this topic")
        if output_type is Lesson:
            return _lesson(prompt, inputs)
        if output_type is Grade:
            return _grade(inputs[-1] if inputs else "")
        if output_type is QuestionRouting:
            return QuestionRouting(
                concept_id=_CATALOG_ID.findall(prompt)[-1],
                short_answer="(Fake answer) Good question — we'll cover it properly later.",
            )
        raise TypeError(f"FakeTutorLLM can't produce {output_type.__name__}")


def _curriculum(topic: str) -> GeneratedCurriculum:
    return GeneratedCurriculum(
        concepts=[
            GeneratedConcept(
                id=cid,
                title=title.format(topic=topic),
                summary=f"(Fake) A one-sentence summary of {title.format(topic=topic).lower()}.",
                why_it_matters="(Fake) This unlocks the next ideas on your map.",
                prerequisites=prereqs,
            )
            for cid, title, prereqs in _CURRICULUM
        ]
    )


def _lesson(prompt: str, parked_questions: list[str]) -> Lesson:
    match = _CONCEPT_TO_TEACH.search(prompt)
    title = match.group(1) if match else "this concept"
    explanation = (
        f"(Fake lesson) This is where a short, plain-language explanation of {title} goes, "
        "built only on ideas you've already mastered."
    )
    if parked_questions:
        explanation += " Earlier you asked: " + "; ".join(parked_questions)
    return Lesson(
        explanation=explanation,
        example=f"(Fake example) An everyday example of {title}.",
        check_question=f"In your own words, what is {title}?",
        new_terms=[],
    )


def _grade(answer: str) -> Grade:
    words = len(answer.split())
    score = 0.9 if words >= 12 else 0.6 if words >= 5 else 0.2
    return Grade(
        score=score,
        feedback=f"(Fake grade) Scored by length: {words} words → {score}. "
        "Write 12+ words to score high.",
        misconceptions=[] if score >= 0.9 else ["(Fake) Answer was short."],
    )
