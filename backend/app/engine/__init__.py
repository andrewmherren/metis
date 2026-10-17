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
from app.engine.load import LoadGauge, LoadReading, SignalLoadGauge, StudyEvent, Zone, load_gauge
from app.engine.picker import NextStep, PickerState, Reason, peek_after, pick_next_concept
from app.engine.placement import place
from app.engine.policies import (
    BranchMode,
    BranchPolicy,
    Choice,
    EveryForkPolicy,
    EveryNthLesson,
    EveryNthOrWhenTiring,
    NamedBranchPolicy,
    PathContext,
    RetrievalPolicy,
    VerificationCadence,
    branch_policy,
    retrieval_policy,
    verification_cadence,
)
from app.engine.priority import (
    PriorityModel,
    Suggestion,
    WeightedPriority,
    lessons_to_goal,
    priorities,
    recommended_lessons_to_goal,
    suggest,
)
from app.engine.probing import FrontierProbe, ProbeStrategy, apply_probe, gaps, probe_strategy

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
    "EveryNthOrWhenTiring",
    "FrontierProbe",
    "GraphError",
    "LearnerModel",
    "LoadGauge",
    "LoadReading",
    "MasteryPolicy",
    "NamedBranchPolicy",
    "NextStep",
    "PathContext",
    "PickerState",
    "PriorityModel",
    "ProbeStrategy",
    "RetrievalPolicy",
    "Reason",
    "SignalLoadGauge",
    "Standing",
    "StudyEvent",
    "Suggestion",
    "VerificationCadence",
    "WeightedPriority",
    "Zone",
    "branch_policy",
    "lessons_to_goal",
    "load_gauge",
    "peek_after",
    "pick_next_concept",
    "recommended_lessons_to_goal",
    "retrieval_policy",
    "place",
    "apply_probe",
    "gaps",
    "priorities",
    "probe_strategy",
    "suggest",
    "verification_cadence",
]
