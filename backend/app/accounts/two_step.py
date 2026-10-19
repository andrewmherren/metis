"""Two-step sign-in (TOTP), and the rule that admin tools need it (review S18).

Cognito's classic sign-in pages can ask for an authenticator code but can't set one up, so
the app does that with Cognito's own APIs, authorized by the learner's access token: no AWS
credentials, and only ever on the learner's own account. Once set up, Cognito asks for a
code at every sign-in (the pool's MFA is optional, so only those who set it up are asked).

Admin powers need it: one stolen password must not be enough to turn invite-only off, raise
the budgets or replace the model key. Having an authenticator isn't enough on its own (D48):
a session that signed in before it was set up never used a code, and its refresh token
would keep admin powers for weeks. So setting it up through the app records when, and signs
out every other session; admin routes then need Cognito to report an authenticator
(remembered a few minutes) and a session that signed in after that moment. Locally
(Keycloak, no sign-in) there's no check.

Swappable: `TwoStep` is a Protocol; Keycloak or another provider would be another
implementation.
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import quote, urlparse

import httpx

from app.config import Settings
from app.errors import AppError, ErrorCode

ENROLLED_TTL_SECONDS = 300.0


class TwoStepFailed(AppError):
    """The code didn't match, or the provider refused."""


@dataclass(frozen=True, slots=True)
class Enrollment:
    secret: str  # to type into an authenticator app
    uri: str  # otpauth://, which phones open in their authenticator app


class TwoStep(Protocol):
    @property
    def available(self) -> bool:
        """Whether learners can set it up here."""
        ...

    def enrolled(self, learner_id: uuid.UUID, token: str) -> bool: ...

    def start(self, token: str, label: str, issuer: str) -> Enrollment: ...

    def confirm(self, learner_id: uuid.UUID, token: str, code: str) -> None: ...

    def sign_out_everywhere(self, token: str) -> None:
        """End every session of the token's user, so none from before can be refreshed."""
        ...


def admin_refusal(
    enrolled: bool, since: datetime | None, signed_in_at: datetime | None
) -> ErrorCode | None:
    """Why this session can't use admin powers yet, or None if it can (D48).

    - No authenticator, or one never set up through the app (before D48, or straight at the
      provider with a stolen token): set it up here.
    - A session that signed in before it was set up may not have used a code: sign in again.
    """
    if not enrolled or since is None:
        return ErrorCode.ADMIN_NEEDS_MFA
    if signed_in_at is None or signed_in_at <= since:
        return ErrorCode.ADMIN_SIGN_IN_AGAIN
    return None


class NoTwoStep:
    """Local development: nothing to set up, nothing required."""

    available = False

    def enrolled(self, learner_id: uuid.UUID, token: str) -> bool:
        return True

    def start(self, token: str, label: str, issuer: str) -> Enrollment:
        raise TwoStepFailed(ErrorCode.MFA_CODE_WRONG)

    def confirm(self, learner_id: uuid.UUID, token: str, code: str) -> None:
        raise TwoStepFailed(ErrorCode.MFA_CODE_WRONG)

    def sign_out_everywhere(self, token: str) -> None:
        pass


Call = Callable[[str, dict[str, Any]], dict[str, Any]]  # (operation, body) -> response


class CognitoTwoStep:
    available = True

    def __init__(self, call: Call, clock: Callable[[], float] = time.monotonic) -> None:
        self._call, self._clock = call, clock
        self._known: dict[uuid.UUID, tuple[float, bool]] = {}
        self._lock = threading.Lock()

    def enrolled(self, learner_id: uuid.UUID, token: str) -> bool:
        now = self._clock()
        cached = self._known.get(learner_id)
        if cached is not None and cached[0] > now:
            return cached[1]
        user = self._call("GetUser", {"AccessToken": token})
        enrolled = "SOFTWARE_TOKEN_MFA" in (user.get("UserMFASettingList") or [])
        with self._lock:
            if len(self._known) > 10_000:
                self._known.clear()
            self._known[learner_id] = (now + ENROLLED_TTL_SECONDS, enrolled)
        return enrolled

    def start(self, token: str, label: str, issuer: str) -> Enrollment:
        secret = self._call("AssociateSoftwareToken", {"AccessToken": token})["SecretCode"]
        uri = (
            f"otpauth://totp/{quote(issuer)}:{quote(label)}?secret={secret}&issuer={quote(issuer)}"
        )
        return Enrollment(secret, uri)

    def confirm(self, learner_id: uuid.UUID, token: str, code: str) -> None:
        verified = self._call(
            "VerifySoftwareToken",
            {"AccessToken": token, "UserCode": code, "FriendlyDeviceName": "authenticator"},
        )
        if verified.get("Status") != "SUCCESS":
            raise TwoStepFailed(ErrorCode.MFA_CODE_WRONG)
        self._call(
            "SetUserMFAPreference",
            {
                "AccessToken": token,
                "SoftwareTokenMfaSettings": {"Enabled": True, "PreferredMfa": True},
            },
        )
        with self._lock:
            self._known.pop(learner_id, None)

    def sign_out_everywhere(self, token: str) -> None:
        # Revokes every refresh token of the user's, this session's too: they sign in again.
        self._call("GlobalSignOut", {"AccessToken": token})


def cognito_call(region: str) -> Call:
    """Cognito's JSON API for calls a user's own access token authorizes (no SigV4)."""
    endpoint = f"https://cognito-idp.{region}.amazonaws.com/"

    def call(operation: str, body: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(
            endpoint,
            json=body,
            headers={
                "Content-Type": "application/x-amz-json-1.1",
                "X-Amz-Target": f"AWSCognitoIdentityProviderService.{operation}",
            },
            timeout=10.0,
        )
        if response.status_code >= 400:
            # e.g. CodeMismatchException, NotAuthorizedException: the learner's problem to fix
            raise TwoStepFailed(ErrorCode.MFA_CODE_WRONG, reason=response.json().get("__type"))
        return response.json()

    return call


def two_step(settings: Settings) -> TwoStep:
    if settings.auth_provider != "cognito":
        return NoTwoStep()
    # The issuer is https://cognito-idp.<region>.amazonaws.com/<pool id>.
    region = urlparse(settings.oidc_issuer).netloc.split(".")[1]
    return CognitoTwoStep(cognito_call(region))
