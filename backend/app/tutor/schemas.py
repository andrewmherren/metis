"""Structured-output shapes the model must return.

Kept free of validation constraints (min/max etc.) so the JSON schema stays within what
structured outputs supports; range and consistency checks happen in `Tutor` instead.
"""

from pydantic import BaseModel, Field


class GeneratedConcept(BaseModel):
    id: str = Field(description="Short snake_case identifier, unique within the curriculum")
    title: str = Field(description="Plain-language name a beginner would recognize")
    area: str = Field(
        description="Short name of the branch this concept belongs to; 'Core' for the trunk"
    )
    summary: str = Field(description="One sentence: what this concept is")
    why_it_matters: str = Field(description="One sentence: why a learner would want this")
    prerequisites: list[str] = Field(description="ids of concepts that must be learned first")
    importance: int = Field(
        description="1-5: 5 = essential for a well-rounded understanding, 1 = nice-to-know elective"
    )
    goal_relevance: int = Field(
        description="0-5: how directly it serves what the learner asked to learn about"
    )


class GeneratedCurriculum(BaseModel):
    title: str = Field(
        description="A short name for this map, 2-6 words, e.g. 'Stock investing basics'"
    )
    concepts: list[GeneratedConcept] = Field(
        description="Every concept listed after all of its prerequisites"
    )


# How the app shows the model's text (frontend RichText): paragraphs split on blank lines,
# and *italics* or **bold**. Anything else Markdown would mean is shown as typed.
_FORMAT = (
    "Plain text: separate paragraphs with a blank line; *italics* or **bold** for a key "
    "term are fine, but no headings, lists, tables or links"
)


class Lesson(BaseModel):
    explanation: str = Field(
        description="Short explanation, about 150 words, plain language, in two or three "
        f"short paragraphs. {_FORMAT}"
    )
    example: str = Field(
        description=f"One concrete, everyday example: a short paragraph, or two. {_FORMAT}"
    )
    key_points: list[str] = Field(
        description="The 1 to 3 distinct things the learner must understand from this "
        "lesson, each a short sentence, in the order taught. One for a small idea; more only "
        "for genuinely separate parts. Never the same point reworded"
    )
    check_question: str = Field(
        description="One question on the first key point, which the learner must answer in "
        "their own words (not yes/no)"
    )
    new_terms: list[str] = Field(description="Every term this lesson introduces and defines")


class CheckQuestion(BaseModel):
    question: str = Field(
        description="One open question that shows whether the learner understands the concept"
    )


class CheckTurn(BaseModel):
    """The tutor's next move in a knowledge-check conversation."""

    done: bool = Field(description="True when the check is finished")
    score: float = Field(description="0.0 to 1.0: understanding shown in the whole conversation")
    reply: str = Field(
        description="If not done: a follow-up question about what's missing. If done: "
        f"feedback. {_FORMAT}"
    )
    misconceptions: list[str] = Field(description="Specific misunderstandings shown, if any")


class QuestionRouting(BaseModel):
    concept_id: str = Field(description="id of the curriculum concept that answers this question")
    short_answer: str = Field(description="A one-sentence answer for now, in plain language")


class Discussion(BaseModel):
    """The tutor's reply to a question the learner asked during a lesson."""

    answer: str = Field(
        description=f"A helpful, plain-language reply: a few sentences at most. {_FORMAT}"
    )
    about_concept_id: str = Field(
        description="id of the curriculum concept the question is mainly about"
    )
    search_query: str = Field(
        description="A short web search query if a good answer needs facts the sources "
        "given don't cover; otherwise empty"
    )


class Advice(BaseModel):
    """The course advisor's answer to a question about the course as a whole (TECH_SPEC D59)."""

    answer: str = Field(
        description="A helpful answer pitched at the learner's level: a short paragraph or "
        f"two. {_FORMAT}"
    )
    concept_ids: list[str] = Field(
        description="ids of up to 3 concepts on the map whose lessons go deeper; empty if none"
    )
    search_query: str = Field(
        description="A short web search query if a good answer needs facts you're unsure of "
        "and searching is allowed; otherwise empty"
    )


class PriorityNudge(BaseModel):
    concept_id: str
    factor: float = Field(
        description="Multiplier on how much this concept matters to this learner: above 1 for "
        "interest or low confidence (up to 2), below 1 when they already have much of its "
        "value (down to 0.2)"
    )
    reason: str = Field(description="A few words on the evidence")


class AssessmentTurn(BaseModel):
    """The assessor's next move in a placement conversation."""

    done: bool = Field(description="True when you have enough evidence to place the learner")
    reply: str = Field(
        description="If not done: your next question. If done: a friendly summary of where "
        "they'll start and why"
    )
    level: str = Field(description="If done: their level in a few plain words; else empty")
    known_concept_ids: list[str] = Field(
        description="If done: ids of concepts they clearly already understand; else empty"
    )
    nudges: list[PriorityNudge] = Field(
        description="If done: priority adjustments for concepts with clear evidence; else empty"
    )


class Reassessment(BaseModel):
    """An update to the learner's placement from what their recent sessions showed."""

    known_concept_ids: list[str] = Field(
        description="ids of concepts not yet covered that the sessions give clear evidence "
        "the learner already understands; usually empty"
    )
    nudges: list[PriorityNudge] = Field(
        description="Revised priority adjustments, only where the evidence changed; usually "
        "few or none"
    )
    note: str = Field(description="A few words on what changed and why, or 'no change'")


class ConceptScore(BaseModel):
    id: str
    importance: int = Field(description="1-5: 5 = essential, 1 = nice-to-know elective")
    goal_relevance: int = Field(description="0-5: how directly it serves the learner's topic")


class ConceptScores(BaseModel):
    """Scores for an existing map that was generated before scores existed."""

    scores: list[ConceptScore]
