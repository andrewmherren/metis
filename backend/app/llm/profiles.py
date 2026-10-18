"""Which model does which job: model profiles (TECH_SPEC D32).

**To change which model a task uses, edit the tables below.** Each task names a tier (the
smart model or the fast one) and how hard it should think. SMART_MODEL and FAST_MODEL in
.env name the actual models; MODEL_PROFILE picks the profile everyone gets.

To try a different configuration on a few learners first:
- assign one learner a profile: `python -m app.llm.assign <email or learner id> <profile>`
- or put a share of learners on one: MODEL_PROFILE_TRIAL=fast:10 (10% of learners, picked by
  learner id, so each learner always gets the same one)
A learner's own assignment wins over the trial, and the trial over the default. Every model
call in the audit trail records the model it used, so the configurations can be compared.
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
        """`assigned` is the learner's own assignment, if an operator gave them one."""
        ...


@dataclass(frozen=True)
class DefaultWithTrial:
    """The default profile, a trial profile for a stable share of learners, and individual
    assignments over both."""

    default: ModelProfile
    trial: ModelProfile | None = None
    trial_percent: int = 0

    def profile_for(self, learner_id: uuid.UUID | None, assigned: str | None) -> ModelProfile:
        if assigned is not None and assigned in PROFILES:
            return PROFILES[assigned]
        if self.trial and learner_id is not None and learner_id.int % 100 < self.trial_percent:
            return self.trial
        return self.default


def profile_assignment(default: str, trial: str = "") -> DefaultWithTrial:
    """From MODEL_PROFILE and MODEL_PROFILE_TRIAL ("<profile>:<percent>", or empty)."""
    if not trial.strip():
        return DefaultWithTrial(profile(default))
    name, _, percent = trial.partition(":")
    try:
        share = int(percent)
    except ValueError:
        raise ConfigError(f"MODEL_PROFILE_TRIAL should look like fast:10, not {trial!r}") from None
    if not 0 <= share <= 100:
        raise ConfigError("MODEL_PROFILE_TRIAL's percent must be between 0 and 100")
    return DefaultWithTrial(profile(default), profile(name.strip()), share)
