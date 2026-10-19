"""Feature flags (TECH_SPEC D56): features turned on for everyone, for some groups (D55), or
for nobody.

Every flag is defined here, with a label for the dashboard. A flag the admin hasn't set yet
is on for the Admin group only, so a new feature can be tried before anyone else sees it;
one that costs money (the deep personal-info check, D62) starts off for everyone.
Flags decide what learners see and may do; admin tools are never behind one (they need the
Admin group and two-step sign-in, D48).

"Everyone" means everyone signed in: anonymous learners get no flagged feature.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.accounts.learners import Principal
from app.domain import LearnerKind
from app.errors import AppError
from app.models import ADMIN_GROUP, FeatureFlagGroupRow, FeatureFlagRow


class FeatureOff(AppError):
    """A flagged feature this learner doesn't have (403)."""


Mode = Literal["off", "everyone", "groups"]
MODES: tuple[Mode, ...] = ("off", "everyone", "groups")


class Feature(StrEnum):
    DEV_SETTINGS = "dev_settings"
    INVITES = "invites"
    PERSONAL_INFO_DEEP_CHECK = "personal_info_deep_check"


@dataclass(frozen=True, slots=True)
class FlagState:
    mode: Mode
    groups: frozenset[uuid.UUID]


ADMINS_ONLY = FlagState("groups", frozenset({ADMIN_GROUP}))
OFF = FlagState("off", frozenset())


@dataclass(frozen=True, slots=True)
class FeatureInfo:
    label: str
    description: str
    default: FlagState = ADMINS_ONLY  # until an admin sets it


FEATURES: dict[Feature, FeatureInfo] = {
    Feature.DEV_SETTINGS: FeatureInfo(
        "Dev settings",
        "Alternatives to try before choosing one: the map's layout, which AI models teach "
        "you, whether the course advisor may search the web.",
    ),
    Feature.INVITES: FeatureInfo(
        "Sending invites",
        "Invite people by email from the Account page, and invite them when sharing a course "
        "with someone who has no account.",
    ),
    Feature.PERSONAL_INFO_DEEP_CHECK: FeatureInfo(
        "Deep personal-info check",
        "Before a message goes to the AI, Amazon Comprehend also looks for names, addresses "
        "and ID numbers the basic check misses (D62). Paid per message; needs "
        "PERSONAL_INFO_DEEP_CHECK=comprehend on the server.",
        default=OFF,
    ),
}


def states(session: Session) -> dict[Feature, FlagState]:
    rows = {row.key: row for row in session.scalars(select(FeatureFlagRow))}
    groups: dict[str, set[uuid.UUID]] = {}
    for key, group_id in session.execute(
        select(FeatureFlagGroupRow.flag_key, FeatureFlagGroupRow.group_id)
    ):
        groups.setdefault(key, set()).add(group_id)
    return {
        feature: (
            FlagState(rows[feature.value].mode, frozenset(groups.get(feature.value, ())))  # type: ignore[arg-type]
            if feature.value in rows
            else FEATURES[feature].default
        )
        for feature in Feature
    }


def is_on(state: FlagState, principal: Principal) -> bool:
    if principal.kind is not LearnerKind.ACCOUNT or principal.learner_id is None:
        return False
    if state.mode == "everyone":
        return True
    return state.mode == "groups" and bool(state.groups & principal.groups)


def features_of(session: Session, principal: Principal) -> frozenset[Feature]:
    """The features on for this learner."""
    if principal.kind is not LearnerKind.ACCOUNT:
        return frozenset()
    return frozenset(f for f, state in states(session).items() if is_on(state, principal))


def has(session: Session, principal: Principal, feature: Feature) -> bool:
    return is_on(states(session)[feature], principal)


def set_state(
    session: Session,
    feature: Feature,
    mode: Mode,
    group_ids: Iterable[uuid.UUID],
    by: uuid.UUID | None,
    now: datetime,
) -> None:
    """Set a flag; groups count only in "groups" mode, but are kept for switching back."""
    row = session.get(FeatureFlagRow, feature.value)
    if row is None:
        row = FeatureFlagRow(key=feature.value)
        session.add(row)
    row.mode, row.updated_at, row.updated_by = mode, now, by
    session.flush()
    session.execute(
        delete(FeatureFlagGroupRow).where(FeatureFlagGroupRow.flag_key == feature.value)
    )
    for group_id in set(group_ids):
        session.add(FeatureFlagGroupRow(flag_key=feature.value, group_id=group_id))
    session.flush()
