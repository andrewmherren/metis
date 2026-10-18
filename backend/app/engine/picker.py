"""Next-concept picker: the deterministic replacement for "the LLM decides what's next"."""

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from app.engine.graph import ConceptGraph
from app.engine.learner import NEEDS_VERIFICATION, LearnerModel, Standing
from app.engine.load import Zone
from app.engine.policies import (
    BranchMode,
    BranchPolicy,
    Choice,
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
from app.engine.probing import FrontierProbe, ProbeStrategy, probe_strategy


class _Always:
    def is_due(self, lessons_since_last_verification: int) -> bool:
        return True


_ALWAYS = _Always()


class Reason(StrEnum):
    NEW = "new"  # first lesson on this concept
    CONTINUE = "continue"  # being learned, not passed yet
    REVIEW = "review"  # passed earlier, now due for spaced review
    VERIFY = "verify"  # skipped or unproven; check whether it's really known
    PROBE = "probe"  # a quick question on a prerequisite, before teaching the learner's pick
    RETRIEVAL = "retrieval"  # a quick refresher on something passed, before it's due (D26)


@dataclass(frozen=True, slots=True)
class NextStep:
    concept_id: str
    reason: Reason


@dataclass(frozen=True, slots=True)
class PickerState:
    """Everything about the learner's path that isn't per-concept state."""

    focus_concept: str | None = None  # clicked by the learner, or chosen at a fork
    # Prerequisites already probed for the focus concept: concept -> known?
    probe_results: Mapping[str, bool] = field(default_factory=dict)
    path: PathContext = PathContext()
    lessons_since_verification: int = 0
    lessons_since_retrieval: int = 0
    load_zone: Zone = Zone.GREEN  # from the learning gauge (TECH_SPEC D26)


@dataclass(frozen=True, slots=True)
class PathPolicies:
    """Every swappable rule the picker uses, chosen together from settings (`path_policies`).

    The branch policy is per curriculum (the learner picks it), so it's swapped in with
    `for_branch_mode`; the rest come from app configuration.
    """

    branch: BranchPolicy = NamedBranchPolicy()
    cadence: VerificationCadence = EveryNthLesson()
    probes: ProbeStrategy = FrontierProbe()
    retrieval: RetrievalPolicy = EveryNthOrWhenTiring()

    def for_branch_mode(self, mode: BranchMode) -> "PathPolicies":
        return replace(self, branch=branch_policy(mode))


def path_policies(
    verify_every_n_lessons: int = 3, max_probes: int = 4, retrieve_every_n_lessons: int = 4
) -> PathPolicies:
    return PathPolicies(
        cadence=verification_cadence(verify_every_n_lessons),
        probes=probe_strategy(max_probes),
        retrieval=retrieval_policy(retrieve_every_n_lessons),
    )


def pick_next_concept(
    graph: ConceptGraph,
    learner: LearnerModel,
    now: datetime,
    state: PickerState | None = None,
    policies: PathPolicies | None = None,
) -> NextStep | Choice | None:
    """Choose what to teach next, ask the learner to choose, or None when nothing is left.

    Priority:
    1. The learner's focus concept, until it's passed: they asked for it. Taught even if
       its prerequisites aren't covered, after probing only the ones needed to pitch it.
    2. A verification check, every Nth lesson: confirm skipped/unproven concepts,
       foundations first.
    2b. A retrieval check every few lessons, sooner when the learning gauge leaves green:
       a quick refresher on a passed concept, the one closest to its review first.
    3. Due spaced reviews, most overdue first: protect what's been learned.
    4. Concepts being learned, weakest first: close gaps before adding material.
    5. New concepts whose prerequisites are cleared, chosen by the branch policy.
    6. Anything still skipped or unproven, so nothing stays unverified once the rest is done.
    Ties fall back to teaching order, so the same state always gives the same answer.
    """
    state = state or PickerState()
    policies = policies or PathPolicies()
    picker = _Picker(graph, learner, now)
    return (
        picker.focus(state.focus_concept, policies.probes, state.probe_results)
        or picker.verification(policies.cadence, state.lessons_since_verification)
        or picker.retrieval(policies.retrieval, state)
        or picker.due_review()
        or picker.continue_learning()
        or picker.new(policies.branch, state.path)
        or picker.verification(_ALWAYS, 0)
    )


def peek_after(
    graph: ConceptGraph,
    learner: LearnerModel,
    now: datetime,
    concept_id: str,
    state: PickerState | None = None,
    policies: PathPolicies | None = None,
) -> NextStep | Choice | None:
    """What comes after the learner leaves the lesson on `concept_id`, changing nothing.

    Leaving (advancing, or moving on) clears the concept, finishes a lesson and ends any
    focus on it, so the preview is the pick from that state. A preview for "up next"
    hints (TECH_SPEC D25); the real pick still happens when the learner leaves.
    """
    state = state or PickerState()
    after = copy.deepcopy(learner)
    after.move_on(concept_id)  # no-op once passed; otherwise cleared as "unproven"
    focus_ends = state.focus_concept == concept_id
    state = replace(
        state,
        focus_concept=None if focus_ends else state.focus_concept,
        probe_results={} if focus_ends else state.probe_results,
        path=replace(state.path, last_concept=concept_id),
        lessons_since_verification=state.lessons_since_verification + 1,
        lessons_since_retrieval=state.lessons_since_retrieval + 1,
    )
    return pick_next_concept(graph, after, now, state, policies)


class _Picker:
    def __init__(self, graph: ConceptGraph, learner: LearnerModel, now: datetime) -> None:
        self.graph, self.learner, self.now = graph, learner, now
        self.cleared = learner.cleared()

    def _unlocked(self, standing_filter) -> list[str]:
        return [
            cid
            for cid in self.graph.order
            if standing_filter(self.learner.standing(cid))
            and self.graph.is_unlocked(cid, self.cleared)
        ]

    def focus(
        self, focus: str | None, probes: ProbeStrategy, results: Mapping[str, bool]
    ) -> NextStep | None:
        if focus is None or focus not in self.graph:
            return None
        if self.learner.standing(focus) is Standing.PASSED:
            return None
        probe = probes.next_probe(self.graph, self.learner, focus, results)
        if probe is not None:
            return NextStep(probe, Reason.PROBE)
        reason = Reason.NEW if self.learner.state(focus).attempts == 0 else Reason.CONTINUE
        return NextStep(focus, reason)

    def verification(self, cadence: VerificationCadence, since: int) -> NextStep | None:
        if not cadence.is_due(since):
            return None
        to_verify = self._unlocked(lambda s: s in NEEDS_VERIFICATION)
        return NextStep(to_verify[0], Reason.VERIFY) if to_verify else None

    def retrieval(self, policy: RetrievalPolicy, state: PickerState) -> NextStep | None:
        if not policy.is_due(state.lessons_since_retrieval, state.load_zone):
            return None
        learned = [
            cid
            for cid in self._unlocked(lambda s: s is Standing.PASSED)
            if cid != state.path.last_concept  # not what they've only just learned
        ]
        if not learned:
            return None
        rank = self.graph.rank

        def closest_to_review(cid: str):
            due = self.learner.state(cid).next_review
            return (due is None, due or self.now, rank(cid))

        return NextStep(min(learned, key=closest_to_review), Reason.RETRIEVAL)

    def due_review(self) -> NextStep | None:
        due = [
            cid
            for cid in self._unlocked(lambda s: s is Standing.PASSED)
            if self.learner.is_due_for_review(cid, self.now)
        ]
        if not due:
            return None
        rank = self.graph.rank
        most_overdue = min(due, key=lambda c: (self.learner.state(c).next_review, rank(c)))
        return NextStep(most_overdue, Reason.REVIEW)

    def continue_learning(self) -> NextStep | None:
        learning = self._unlocked(lambda s: s is Standing.LEARNING)
        if not learning:
            return None
        rank = self.graph.rank
        weakest = min(learning, key=lambda c: (self.learner.state(c).mastery, rank(c)))
        return NextStep(weakest, Reason.CONTINUE)

    def new(self, policy: BranchPolicy, path: PathContext) -> NextStep | Choice | None:
        new = self._unlocked(lambda s: s is Standing.NEW)
        if not new:
            return None
        choice = policy.choose(self.graph, new, path)
        return choice if isinstance(choice, Choice) else NextStep(choice, Reason.NEW)
