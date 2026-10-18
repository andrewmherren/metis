"""The learning gauge: how close the learner is to diminishing returns (dev note #253, D26).

A `LoadGauge` reads the learner's recent study events and returns a 0-100 load with a zone
and a reason code (phrased for the learner at the API edge). It is advisory only: it never
stops the learner. In yellow the picker weaves in a retrieval check (an attention reset); in
red the UI recommends a break.

This is expected to be replaced or offered in several variants as we learn what works, so
everything goes through the `LoadGauge` protocol and the `load_gauge` factory.
"""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal, Protocol

from app.domain import GaugeName
from app.engine.learner import MasteryPolicy


class LoadReason(StrEnum):
    """Why the gauge reads what it does: the signal that dominates."""

    FRESH = "fresh"  # nothing studied this session yet
    SHARP = "sharp"  # studying, and no signal is worrying
    ACCURACY = "accuracy"  # mistakes on ideas already mastered
    LATENCY = "latency"  # slower or erratic to start answering
    DAILY = "daily"  # a lot of study today (see today_minutes)


class Zone(StrEnum):
    GREEN = "green"  # learning effectively
    YELLOW = "yellow"  # returns declining
    RED = "red"  # past diminishing returns


@dataclass(frozen=True, slots=True)
class StudyEvent:
    """One learner message: an answer to a check, or a question they asked."""

    at: datetime
    kind: Literal["answer", "ask"] = "answer"
    mastered_before: bool = False  # the concept was already passed: a retention signal
    score: float | None = None  # set when a check round was graded
    latency_ms: int | None = None  # question shown → first keystroke, visible time only


@dataclass(frozen=True, slots=True)
class LoadReading:
    load: float  # 0-100: how much of the learner's effective capacity is used
    zone: Zone
    reason: LoadReason
    session_minutes: float
    today_minutes: float
    daily_low: bool  # the day's reserve is nearly spent: stop for today, not just a break


class LoadGauge(Protocol):
    def read(self, events: Sequence[StudyEvent], now: datetime) -> LoadReading:
        """`events` is the learner's history (any order), across all their maps."""
        ...


@dataclass(frozen=True, slots=True)
class SignalLoadGauge:
    """Default gauge, after the minimal spec in TECH_SPEC D26.

    - Primary: error rate on already-mastered ideas over the last `window` graded answers,
      above the learner's own baseline. It separates "tired" from "doesn't know it yet".
    - Secondary: answer latency drifting slower, or becoming erratic, against the learner's
      baseline. Only once `baseline_sessions` earlier sessions exist. Slow and erratic
      together can reach yellow on their own, never red.
    - Daily reserve: active minutes since the last sleep-sized gap, against `daily_minutes`.

    Load is the larger of the session load (accuracy + latency) and the daily load.
    """

    window: int = 10
    min_mastered: int = 3  # mastered answers in the window before accuracy counts
    pass_score: float = MasteryPolicy().passing_score  # below this, a mastered idea was missed
    prior_error_rate: float = 0.15  # baseline until the learner has their own
    baseline_sessions: int = 3
    min_latencies: int = 5
    session_gap: timedelta = timedelta(minutes=30)  # a longer pause starts a new session
    day_gap: timedelta = timedelta(hours=6)  # a longer pause (sleep) refills the reserve
    idle_cap: timedelta = timedelta(minutes=5)  # longer gaps count as this much activity
    daily_minutes: float = 180  # adult prior for high-effort study per day (2-4 hours)
    yellow_at: float = 75
    red_at: float = 100
    latency_cap: float = 80  # latency alone can't go red

    def read(self, events: Sequence[StudyEvent], now: datetime) -> LoadReading:
        events = sorted(events, key=lambda e: e.at)
        sessions = _split(events, self.session_gap)
        current = sessions[-1] if sessions and now - sessions[-1][-1].at < self.session_gap else []
        earlier = sessions[:-1] if current else sessions
        today = _split(events, self.day_gap)
        today = today[-1] if today and now - today[-1][-1].at < self.day_gap else []

        accuracy = self._accuracy_load(current, earlier)
        latency = self._latency_load(current, earlier)
        session_load = accuracy + latency
        today_minutes = self._active_minutes(today)
        daily_load = 100 * today_minutes / self.daily_minutes
        load = round(min(100.0, max(session_load, daily_load)), 1)

        if load >= self.red_at:
            zone = Zone.RED
        elif load >= self.yellow_at:
            zone = Zone.YELLOW
        else:
            zone = Zone.GREEN
        return LoadReading(
            load=load,
            zone=zone,
            reason=self._reason(accuracy, latency, daily_load, current),
            session_minutes=round(self._active_minutes(current), 1),
            today_minutes=round(today_minutes, 1),
            daily_low=daily_load >= self.yellow_at,
        )

    # --- signals ---

    def _accuracy_load(self, current, earlier) -> float:
        graded = [e for e in current if e.score is not None][-self.window :]
        mastered = [e for e in graded if e.mastered_before]
        if len(mastered) < self.min_mastered:
            return 0.0  # judge trends, not single answers
        error = self._error_rate(mastered)
        excess = max(0.0, error - self._baseline_error(earlier))
        return min(100.0, 250 * excess)

    def _baseline_error(self, earlier) -> float:
        rated = [s for s in earlier if sum(e.mastered_before and e.score is not None for e in s)]
        if len(rated) < self.baseline_sessions:
            return self.prior_error_rate
        mastered = [e for s in rated for e in s if e.mastered_before and e.score is not None]
        return self._error_rate(mastered)

    def _error_rate(self, events) -> float:
        return sum(e.score < self.pass_score for e in events) / len(events)

    def _latency_load(self, current, earlier) -> float:
        recent = [e.latency_ms for e in current if e.latency_ms][-self.window :]
        with_latency = [s for s in earlier if sum(1 for e in s if e.latency_ms) >= 3]
        if len(recent) < self.min_latencies or len(with_latency) < self.baseline_sessions:
            return 0.0  # no personal baseline yet
        baseline = [e.latency_ms for s in with_latency for e in s if e.latency_ms]
        drift = statistics.median(recent) / statistics.median(baseline) - 1
        erratic = _spread(recent) / max(_spread(baseline), 1e-9) - 1
        load = min(60.0, max(0.0, 100 * drift)) + min(20.0, max(0.0, 30 * erratic))
        return min(self.latency_cap, load)

    def _active_minutes(self, events) -> float:
        if not events:
            return 0.0
        total = timedelta(minutes=1)  # the first message took some effort too
        for before, after in zip(events, events[1:], strict=False):
            total += min(after.at - before.at, self.idle_cap)
        return total.total_seconds() / 60

    @staticmethod
    def _reason(accuracy, latency, daily, current) -> LoadReason:
        top = max(accuracy, latency, daily)
        if top < 25:
            return LoadReason.SHARP if current else LoadReason.FRESH
        if top == daily:
            return LoadReason.DAILY
        return LoadReason.ACCURACY if top == accuracy else LoadReason.LATENCY


def _split(events: Sequence[StudyEvent], gap: timedelta) -> list[list[StudyEvent]]:
    """Group time-ordered events into runs separated by pauses of at least `gap`."""
    runs: list[list[StudyEvent]] = []
    for event in events:
        if runs and event.at - runs[-1][-1].at < gap:
            runs[-1].append(event)
        else:
            runs.append([event])
    return runs


def _spread(values: Sequence[int]) -> float:
    """Relative variability (coefficient of variation): erratic answering, not just slow."""
    mean = statistics.fmean(values)
    return statistics.pstdev(values) / mean if mean else 0.0


def load_gauge(name: GaugeName = "signals", daily_minutes: float = 180) -> LoadGauge:
    if name == "signals":
        return SignalLoadGauge(daily_minutes=daily_minutes)
    raise ValueError(f"Unknown load gauge {name!r}")
