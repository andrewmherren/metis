"""Curriculum engine: decides *what* to teach next.

Pure, deterministic domain logic with no I/O, LLM calls or clock reads (callers pass `now`).
The LLM generates the concept graph and grades answers; this package owns everything else.
"""

from app.engine.graph import Concept, ConceptGraph, GraphError
from app.engine.learner import (
    CLEARED,
    NEEDS_VERIFICATION,
    ConceptState,
    LearnerModel,
    MasteryPolicy,
    Standing,
)
from app.engine.picker import NextStep, PickerState, Reason, pick_next_concept
from app.engine.placement import start_at
from app.engine.policies import (
    BranchMode,
    BranchPolicy,
    Choice,
    EveryForkPolicy,
    EveryNthLesson,
    NamedBranchPolicy,
    PathContext,
    VerificationCadence,
    branch_policy,
    verification_cadence,
)

__all__ = [
    "CLEARED",
    "NEEDS_VERIFICATION",
    "BranchMode",
    "BranchPolicy",
    "Choice",
    "Concept",
    "ConceptGraph",
    "ConceptState",
    "EveryForkPolicy",
    "EveryNthLesson",
    "GraphError",
    "LearnerModel",
    "MasteryPolicy",
    "NamedBranchPolicy",
    "NextStep",
    "PathContext",
    "PickerState",
    "Reason",
    "Standing",
    "VerificationCadence",
    "branch_policy",
    "pick_next_concept",
    "start_at",
    "verification_cadence",
]
