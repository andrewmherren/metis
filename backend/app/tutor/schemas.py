"""Structured-output shapes the model must return.

Kept free of validation constraints (min/max etc.) so the JSON schema stays within what
structured outputs supports; range and consistency checks happen in `Tutor` instead.
"""

from pydantic import BaseModel, Field


class GeneratedConcept(BaseModel):
    id: str = Field(description="Short snake_case identifier, unique within the curriculum")
    title: str = Field(description="Plain-language name a beginner would recognize")
    summary: str = Field(description="One sentence: what this concept is")
    why_it_matters: str = Field(description="One sentence: why a learner would want this")
    prerequisites: list[str] = Field(description="ids of concepts that must be learned first")


class GeneratedCurriculum(BaseModel):
    concepts: list[GeneratedConcept] = Field(description="Listed in a sensible teaching order")


class Lesson(BaseModel):
    explanation: str = Field(description="Short explanation, about 150 words, plain language")
    example: str = Field(description="One concrete, everyday example")
    check_question: str = Field(
        description="One question the learner must answer in their own words (not yes/no)"
    )
    new_terms: list[str] = Field(description="Every term this lesson introduces and defines")


class Grade(BaseModel):
    score: float = Field(description="0.0 (no understanding) to 1.0 (full understanding)")
    feedback: str = Field(description="Two or three encouraging, specific sentences")
    misconceptions: list[str] = Field(description="Specific misunderstandings shown, if any")


class QuestionRouting(BaseModel):
    concept_id: str = Field(description="id of the curriculum concept that answers this question")
    short_answer: str = Field(description="A one-sentence answer for now, in plain language")
