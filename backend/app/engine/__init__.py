"""Curriculum engine: decides *what* to teach next.

Pure, deterministic domain logic with no I/O, LLM calls or clock reads (callers pass `now`).
The LLM generates the concept graph and grades answers; this package owns everything else.
"""

from app.engine.graph import Concept, ConceptGraph, GraphError
from app.engine.learner import ConceptState, LearnerModel, MasteryPolicy
from app.engine.parking import ParkedQuestion, ParkingLot
from app.engine.picker import NextStep, Reason, pick_next_concept

__all__ = [
    "Concept",
    "ConceptGraph",
    "ConceptState",
    "GraphError",
    "LearnerModel",
    "MasteryPolicy",
    "NextStep",
    "ParkedQuestion",
    "ParkingLot",
    "Reason",
    "pick_next_concept",
]
