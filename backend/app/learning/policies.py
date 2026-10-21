"""Every swappable rule the use cases need, built from settings in one place (TECH_SPEC D31)."""

from dataclasses import dataclass, field

from app.accounts import PlanLimits, UsagePolicy
from app.config import Settings
from app.engine import (
    CheckPolicy,
    KeyPointChecks,
    LoadGauge,
    PathPolicies,
    SessionPolicy,
    check_policy,
    load_gauge,
    path_policies,
)


@dataclass(frozen=True)
class LearningPolicies:
    path: PathPolicies = field(default_factory=PathPolicies)  # what to teach next
    session: SessionPolicy = field(default_factory=SessionPolicy)  # how a session runs
    checks: CheckPolicy = field(default_factory=KeyPointChecks)  # a lesson's questions (D65)
    gauge: LoadGauge = field(default_factory=load_gauge)  # the learning gauge (D26)
    usage: UsagePolicy = field(default_factory=PlanLimits)  # limits by learner/plan (D27)
    continuous_placement: bool = True  # reassess after each lesson learned (D24)
    time_zone: str = "America/Chicago"  # where a day starts, for the daily review limit (D73)


def build_policies(settings: Settings) -> LearningPolicies:
    return LearningPolicies(
        path=path_policies(
            verify_every_n_lessons=settings.verify_every_n_lessons,
            max_probes=settings.max_probes,
            retrieve_every_n_lessons=settings.retrieve_every_n_lessons,
        ),
        session=SessionPolicy(max_follow_ups=settings.max_check_follow_ups),
        checks=check_policy(settings.lesson_checks),
        gauge=load_gauge(settings.load_gauge, settings.daily_study_minutes),
        usage=PlanLimits(
            settings.anonymous_max_curricula,
            settings.account_max_curricula,
            settings.anonymous_daily_usd,
            settings.account_daily_usd,
            settings.daily_budget_usd,
            settings.anonymous_budget_usd,
        ),
        continuous_placement=settings.continuous_placement,
        time_zone=settings.analytics_time_zone,
    )
