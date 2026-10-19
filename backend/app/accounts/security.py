"""The security log (TECH_SPEC D27): who did what to which account, for audits.

Kept apart from the audit trail, which each learner can switch off: security events are
always recorded. They never hold tokens, passwords or other secrets.
"""

import logging
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session

from app.models import SecurityEventRow

logger = logging.getLogger(__name__)


class SecurityKind(StrEnum):
    ACCOUNT_CREATED = "account_created"
    SIGNED_IN = "signed_in"
    TOKEN_REJECTED = "token_rejected"
    ANONYMOUS_MERGED = "anonymous_merged"  # an anonymous learner's maps moved to an account
    MAPS_CLAIMED = "maps_claimed"  # maps from before accounts, claimed by the first account
    LIMIT_REACHED = "limit_reached"
    SETTINGS_CHANGED = "settings_changed"  # e.g. what the audit trail may record
    MAP_DELETED = "map_deleted"
    EMAIL_VERIFIED = "email_verified"
    ADMIN_REVOKED = "admin_revoked"  # by another admin (D45)
    ACCOUNT_DELETED = "account_deleted"  # by an admin, with its sign-in account (D45)
    ADMIN_GRANTED = "admin_granted"  # ADMIN_EMAIL signed in verified (D38), or another admin (D45)
    ADMIN_SETTINGS_CHANGED = "admin_settings_changed"  # runtime settings (D38)
    TWO_STEP_ENABLED = "two_step_enabled"  # an authenticator app set up (review S18)
    ADMIN_SECRET_CHANGED = "admin_secret_changed"  # a model key set or removed (D42)
    INVITED = "invited"  # an email added to the invite list
    INVITE_REVOKED = "invite_revoked"
    INVITE_ACCEPTED = "invite_accepted"  # first used: the account is a member now (D51)
    ADMIN_FEATURE_CHANGED = "admin_feature_changed"  # a feature flag set (D56)
    ACCOUNT_LOCKED = "account_locked"  # by an admin (D61)
    ACCOUNT_UNLOCKED = "account_unlocked"
    ACCOUNT_RELINKED = "account_relinked"  # moved to a new sign-in user (app.accounts.relink)
    PERSONAL_INFO_CHECKED = "personal_info_checked"  # what was found, what they chose (D62)


def record_security(
    session: Session,
    kind: SecurityKind,
    learner_id: uuid.UUID | None,
    at: datetime,
    **details: Any,
) -> SecurityEventRow:
    """Add a security event to the session; it's saved with the caller's commit.

    Its kind also goes to the log (never the details), where CloudWatch alarms watch for
    admin changes (terraform/app/monitoring.tf, review S24)."""
    row = SecurityEventRow(occurred_at=at, kind=kind.value, learner_id=learner_id, details=details)
    session.add(row)
    session.flush()
    logger.info("security event: %s", kind.value)
    return row


# Browsers and systems by the user agent's tell-tale tokens, most specific first. Only to
# label a sign-in for its learner ("Firefox on Windows"), so a rough guess is fine.
_BROWSERS = [
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
]
_SYSTEMS = [
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
]


def device_of(user_agent: str | None) -> str:
    """A sign-in's browser and system in a few words, for the learner's security log (D52)."""
    agent = user_agent or ""
    browser = next((name for token, name in _BROWSERS if token in agent), "a browser")
    system = next((name for token, name in _SYSTEMS if token in agent), None)
    return f"{browser} on {system}" if system else browser
