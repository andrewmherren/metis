"""Next-concept picker: the deterministic replacement for "the LLM decides what's next"."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.engine.graph import ConceptGraph
from app.engine.learner import LearnerModel


class Reason(StrEnum):
    REVIEW = "review"  # mastered earlier, now due for spaced review
    CONTINUE = "continue"  # started but not yet mastered
    NEW = "new"  # never attempted; all prerequisites mastered


@dataclass(frozen=True, slots=True)
class NextStep:
    concept_id: str
    reason: Reason


def pick_next_concept(graph: ConceptGraph, learner: LearnerModel, now: datetime) -> NextStep | None:
    """Choose what to teach next, or None when every concept is mastered and nothing is due.

    Priority:
    1. Due reviews, most overdue first: protect what's already learned.
    2. Unfinished concepts, weakest first: close gaps before adding material.
    3. New concepts whose prerequisites are all mastered, in teaching order.
    Every choice requires mastered prerequisites, including reviews: if a foundation slips
    (failed review), it is relearned before anything built on it is reviewed or taught.
    Ties always fall back to teaching order, so the same state gives the same answer.
    """
    mastered = learner.mastered()

    due = [
        cid
        for cid in graph.order
        if cid in mastered
        and graph.is_unlocked(cid, mastered)
        and learner.is_due_for_review(cid, now)
    ]
    if due:
        most_overdue = min(due, key=lambda cid: (learner.state(cid).next_review, graph.rank(cid)))
        return NextStep(most_overdue, Reason.REVIEW)

    teachable = [
        cid for cid in graph.order if cid not in mastered and graph.is_unlocked(cid, mastered)
    ]
    started = [cid for cid in teachable if learner.state(cid).attempts > 0]
    if started:
        weakest = min(started, key=lambda cid: (learner.state(cid).mastery, graph.rank(cid)))
        return NextStep(weakest, Reason.CONTINUE)

    if teachable:
        return NextStep(teachable[0], Reason.NEW)
    return None
