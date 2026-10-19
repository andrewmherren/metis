"""User groups (TECH_SPEC D55): named sets of accounts.

- The built-in Admin group's members are the admins. Admin rules apply however it changes
  (app.admin.service): a proven email, never yourself, and ADMIN_EMAIL always stays.
- Admins make other groups, to turn features on for some people (D56). A person can be in
  any number.
- An invite can name groups; they become the account's when the invite is used (D51).

Groups decide what someone sees, never whether they may use the app: that's membership
(D51), so leaving someone in a group never lets them back in.
"""

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import ADMIN_GROUP, GroupMemberRow, InviteGroupRow

__all__ = ["ADMIN_GROUP", "carry_over_invite", "groups_of", "join", "leave", "members_of"]


def groups_of(session: Session, learner_id: uuid.UUID) -> frozenset[uuid.UUID]:
    rows = session.scalars(
        select(GroupMemberRow.group_id).where(GroupMemberRow.learner_id == learner_id)
    )
    return frozenset(rows)


def members_of(group_id: uuid.UUID):
    """The learner ids in a group, for use inside a query."""
    return select(GroupMemberRow.learner_id).where(GroupMemberRow.group_id == group_id)


def join(session: Session, group_id: uuid.UUID, learner_id: uuid.UUID, now: datetime) -> bool:
    """Add to the session; True if they weren't in it already."""
    if session.get(GroupMemberRow, (group_id, learner_id)) is not None:
        return False
    session.add(GroupMemberRow(group_id=group_id, learner_id=learner_id, added_at=now))
    session.flush()
    return True


def leave(session: Session, group_id: uuid.UUID, learner_id: uuid.UUID) -> bool:
    row = session.get(GroupMemberRow, (group_id, learner_id))
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True


def carry_over_invite(
    session: Session, email: str, learner_id: uuid.UUID, now: datetime
) -> list[uuid.UUID]:
    """The groups an invite named, joined as the invite is used. Returns them."""
    group_ids = list(
        session.scalars(select(InviteGroupRow.group_id).where(InviteGroupRow.invite_email == email))
    )
    for group_id in group_ids:
        join(session, group_id, learner_id, now)
    return group_ids


def set_invite_groups(session: Session, email: str, group_ids: Iterable[uuid.UUID]) -> None:
    session.execute(delete(InviteGroupRow).where(InviteGroupRow.invite_email == email))
    for group_id in set(group_ids):
        session.add(InviteGroupRow(invite_email=email, group_id=group_id))
    session.flush()
