"""Session rules: how a learning session runs (TECH_SPEC D21, D31).

A session is one sitting on one concept, of a kind given by its `Reason`:
- Lessons (new, continue) teach, then run check rounds for as long as the learner stays. Each
  graded round updates mastery; once the concept is passed, further rounds are practice and
  can't lower the standing. The learner leaves with "advance" (once passed) or "move on".
- Quick checks (review, early review, verify, probe) are a single graded round that
  finishes the session.

The service asks this policy instead of deciding itself, and the API passes the answers on
(`is_quick_check`, `can_advance`, `can_move_on`) so the UI never keeps its own copy.
"""

from dataclasses import dataclass
from datetime import datetime

from app.engine.graph import ConceptGraph
from app.engine.learner import LearnerModel, Standing
from app.engine.picker import Reason
from app.engine.probing import apply_probe

QUICK_CHECKS = frozenset({Reason.REVIEW, Reason.VERIFY, Reason.PROBE, Reason.RETRIEVAL})


def is_quick_check(reason: Reason) -> bool:
    return reason in QUICK_CHECKS


@dataclass(frozen=True, slots=True)
class RoundOutcome:
    """What a graded round did."""

    counted: bool  # False for practice after passing: the score changed nothing
    finishes_session: bool  # quick checks end after their one round
    probe_known: bool | None = None  # probes only: did the learner know it?
    confirmed: tuple[str, ...] = ()  # skipped foundations now shown known (TECH_SPEC D37)


@dataclass(frozen=True, slots=True)
class SessionPolicy:
    max_follow_ups: int = 2  # follow-up questions in one check round
    probe_follow_ups: int = 1  # probes are quick: at most one

    def __post_init__(self) -> None:
        if self.max_follow_ups < 0 or self.probe_follow_ups < 0:
            raise ValueError("follow-up limits can't be negative")

    def must_finish_round(self, reason: Reason, follow_ups_so_far: int) -> bool:
        """The grader has to conclude this round now: no more follow-up questions."""
        limit = self.probe_follow_ups if reason is Reason.PROBE else self.max_follow_ups
        return follow_ups_so_far >= limit

    def grade_round(
        self,
        graph: ConceptGraph,
        learner: LearnerModel,
        concept_id: str,
        reason: Reason,
        score: float,
        now: datetime,
        lesson_passes: bool | None = None,
    ) -> RoundOutcome:
        """Apply a graded round to the learner model (mutates `learner`). For a lesson,
        `lesson_passes` is its check policy's verdict (D65); None leaves it to the average."""
        if not is_quick_check(reason) and learner.standing(concept_id) is Standing.PASSED:
            return RoundOutcome(counted=False, finishes_session=False)  # practice
        probe_known = None
        match reason:
            case Reason.PROBE:
                probe_known = apply_probe(graph, learner, concept_id, score, now)
            case Reason.RETRIEVAL:
                learner.record_early_review(concept_id, score, now)
            case Reason.REVIEW | Reason.VERIFY:
                learner.record_check(concept_id, score, now)
            case _:
                learner.record_lesson_answer(concept_id, score, now, lesson_passes)
        confirmed: tuple[str, ...] = ()
        if not is_quick_check(reason) and learner.standing(concept_id) is Standing.PASSED:
            # Passing a whole lesson shows the skipped ideas it builds on are known: no
            # separate check (TECH_SPEC D37). A single quick check isn't enough: passing one
            # on a harder idea is what skips its foundations in the first place.
            confirmed = tuple(
                cid
                for cid in graph.order
                if cid in graph.ancestors_of(concept_id) and learner.confirm(cid, now)
            )
        return RoundOutcome(True, is_quick_check(reason), probe_known, confirmed)

    @staticmethod
    def confidence(learner: LearnerModel, concept_id: str) -> float:
        """How sure the tutor is that the learner has this concept: 1.0 once it's passed."""
        if learner.standing(concept_id) is Standing.PASSED:
            return 1.0
        return min(1.0, learner.state(concept_id).mastery / learner.policy.mastery_threshold)

    @staticmethod
    def asks_again(reason: Reason, standing: Standing) -> bool:
        """Whether a lesson goes straight on to a fresh question after a graded round.

        Until the tutor is confident it does. Once the concept is passed the learner chooses
        between more questions and the next lesson (TECH_SPEC D34), rather than being handed
        another question they didn't ask for. Quick checks are one round: never.
        """
        return not is_quick_check(reason) and standing is not Standing.PASSED

    @staticmethod
    def can_advance(reason: Reason, standing: Standing) -> bool:
        """Whether "Next lesson" is open: a lesson the tutor is confident about."""
        return not is_quick_check(reason) and standing is Standing.PASSED

    @staticmethod
    def can_move_on(reason: Reason, standing: Standing) -> bool:
        """Whether "Move on anyway" is open: a lesson not passed yet ("keep practicing")."""
        return not is_quick_check(reason) and standing in (Standing.NEW, Standing.LEARNING)
