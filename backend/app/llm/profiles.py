"""Which model does which job: model profiles (TECH_SPEC D32).

**To change which model a task uses, edit the tables below.** Each task names a tier (the
smart model or the fast one) and how hard it should think. SMART_MODEL and FAST_MODEL in
.env name the actual models; MODEL_PROFILE picks the profile everyone gets.

A learner can have a profile of their own (TECH_SPEC D57): chosen in their Dev settings,
set by an admin in Users, or with `python -m app.llm.assign`. It wins over the default. To try
one on more people, turn Dev settings on for a group and let them choose. Every model call in
the audit trail records the model it used, so the configurations can be compared.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.config import ConfigError
from app.llm.client import Effort


class Task(StrEnum):
    """Every kind of model call the tutor makes."""

    MAP = "map"  # drawing a topic's concept map
    SCORING = "scoring"  # importance scores for maps made before scores existed
    LESSON = "lesson"  # writing a lesson
    QUESTION = "question"  # a standalone check question: refreshers, reviews, "More questions"
    GRADING = "grading"  # grading answers in a check conversation
    DISCUSSION = "discussion"  # answering the learner's own questions during a lesson
    PLACEMENT = "placement"  # the brief placement assessment
    REASSESSMENT = "reassessment"  # updating placement after each lesson
    RESOURCES = "resources"  # practice ideas and further-reading links
    ROUTING = "routing"  # which concept answers an out-of-order question
    RESEARCH = "research"  # finding sources for a lesson's citations
    ADVISOR = "advisor"  # the course advisor: questions about the course as a whole (D59)


class Tier(StrEnum):
    SMART = "smart"  # SMART_MODEL: best judgment, slower and dearer
    FAST = "fast"  # FAST_MODEL: quick and cheap, for routine replies


@dataclass(frozen=True)
class Choice:
    tier: Tier
    effort: Effort


SMART, FAST = Tier.SMART, Tier.FAST

# The default. Smart where a mistake changes what gets taught (the map, lessons, grading,
# placement) or where sources must be right; fast for conversational and routine work.
MIXED: Mapping[Task, Choice] = {
    Task.MAP: Choice(SMART, "high"),
    Task.SCORING: Choice(FAST, "low"),
    Task.LESSON: Choice(SMART, "medium"),
    Task.QUESTION: Choice(FAST, "low"),
    Task.GRADING: Choice(SMART, "medium"),
    Task.DISCUSSION: Choice(FAST, "medium"),
    Task.PLACEMENT: Choice(SMART, "medium"),
    Task.REASSESSMENT: Choice(SMART, "low"),
    Task.RESOURCES: Choice(FAST, "low"),
    Task.ROUTING: Choice(FAST, "low"),
    Task.RESEARCH: Choice(SMART, "low"),
    Task.ADVISOR: Choice(FAST, "medium"),  # conversational, like Ask mode
}


def _everything_on(tier: Tier) -> Mapping[Task, Choice]:
    """Same efforts as the default, all on one tier."""
    return {task: Choice(tier, choice.effort) for task, choice in MIXED.items()}


@dataclass(frozen=True)
class ModelProfile:
    name: str
    choices: Mapping[Task, Choice]

    def __post_init__(self) -> None:
        missing = set(Task) - set(self.choices)
        if missing:
            raise ValueError(f"Profile {self.name!r} has no choice for {sorted(missing)}")


PROFILES: Mapping[str, ModelProfile] = {
    profile.name: profile
    for profile in (
        ModelProfile("mixed", MIXED),
        ModelProfile("smart", _everything_on(SMART)),  # best quality, highest cost
        ModelProfile("fast", _everything_on(FAST)),  # cheapest, for comparison
    )
}


def profile(name: str) -> ModelProfile:
    if name not in PROFILES:
        raise ConfigError(f"Unknown model profile {name!r}; choose from {sorted(PROFILES)}")
    return PROFILES[name]


@dataclass(frozen=True)
class TierModels:
    """The actual model behind each tier, from SMART_MODEL and FAST_MODEL."""

    smart: str
    fast: str

    def __getitem__(self, tier: Tier) -> str:
        return self.smart if tier is Tier.SMART else self.fast


@dataclass(frozen=True)
class TaskModels:
    """A profile bound to real models: what the tutor uses for each task."""

    profile: ModelProfile
    tiers: TierModels

    def __call__(self, task: Task) -> tuple[str, Effort]:
        choice = self.profile.choices[task]
        return self.tiers[choice.tier], choice.effort


class ProfileAssignment(Protocol):
    """Decides which profile a learner gets."""

    def profile_for(self, learner_id: uuid.UUID | None, assigned: str | None) -> ModelProfile:
        """`assigned` is the learner's own profile, if they have one."""
        ...


@dataclass(frozen=True)
class DefaultOrOwn:
    """The learner's own profile if they have one (D57), otherwise the default."""

    default: ModelProfile

    def profile_for(self, learner_id: uuid.UUID | None, assigned: str | None) -> ModelProfile:
        if assigned is not None and assigned in PROFILES:
            return PROFILES[assigned]
        return self.default


def profile_assignment(default: str) -> DefaultOrOwn:
    """From MODEL_PROFILE (a dashboard setting)."""
    return DefaultOrOwn(profile(default))
