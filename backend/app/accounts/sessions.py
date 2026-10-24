"""How long a sign-in lasts (TECH_SPEC D75), counted from the token's `auth_time`, which
refreshed tokens keep. The provider's refresh tokens last as long; checking here as well
means the limit holds whatever the provider does with a token it rotates."""

from datetime import datetime, timedelta

SIGN_IN_LASTS = timedelta(days=14)
ADMIN_SIGN_IN_LASTS = timedelta(hours=12)  # admin tools see other people's data


def signed_in_within(signed_in_at: datetime | None, now: datetime, lasts: timedelta) -> bool:
    """Whether this session signed in recently enough. Unknown counts as too long ago."""
    return signed_in_at is not None and now - signed_in_at <= lasts


def sign_in_expired(signed_in_at: datetime | None, now: datetime) -> bool:
    """A learner's sign-in has run out. A token without `auth_time` isn't refused: both
    providers send it, and refusing would lock everyone out if one stopped."""
    return signed_in_at is not None and not signed_in_within(signed_in_at, now, SIGN_IN_LASTS)
