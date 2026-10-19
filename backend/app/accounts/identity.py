"""Who's signed in: verifying identity-provider tokens (TECH_SPEC D27).

Sign-up, sign-in, passwords and MFA all live in an OpenID Connect provider; this app never
sees a password. It only verifies the signed access token the browser sends, with PyJWT
against the provider's published keys (JWKS). Keycloak (local dev and testing) and AWS
Cognito (planned for AWS) are both plain OIDC, so they differ only in configuration:

- Keycloak puts the client's id in `azp`; Cognito puts it in `client_id` (its access tokens
  carry no `aud`), so the claim naming the client is part of the preset.
- In Docker, the browser reaches Keycloak at localhost while the backend reaches it by
  service name, so the issuer the tokens carry and the JWKS URL can differ.
- Cognito's access tokens carry no email, so it's read from the provider's userinfo
  endpoint with the same token, and remembered for a few minutes per user (TECH_SPEC D41).
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
import jwt

from app.config import ConfigError, Settings
from app.domain import AuthProviderName

logger = logging.getLogger(__name__)
USERINFO_TTL_SECONDS = 600.0
# A token naming a key we don't have re-reads the provider's keys at most this often, so
# made-up tokens can't make every request an outbound call (review S21). Providers publish
# a new key well before signing with it.
KEYS_REFRESH_SECONDS = 300.0
UserInfoFetch = Callable[[str], dict[str, Any]]  # access token -> the userinfo claims


class InvalidToken(Exception):
    """The token is missing, expired, forged, or for another app."""


@dataclass(frozen=True, slots=True)
class Identity:
    issuer: str
    subject: str  # the provider's stable user id
    email: str | None
    email_verified: bool = False  # the provider vouches for the email (D38)
    # When this session signed in (`auth_time`); refreshed tokens keep the first value.
    # Admin powers need it to come after two-step was set up (D48).
    signed_in_at: datetime | None = None


class IdentityProvider(Protocol):
    def verify(self, token: str) -> Identity: ...


@dataclass(frozen=True, slots=True)
class PublicAuthConfig:
    """What the browser needs to sign in (no secrets: public PKCE clients have none)."""

    provider: AuthProviderName
    authority: str  # the issuer; the browser discovers endpoints from it
    client_id: str
    logout_url: str | None = None  # when discovery has no end_session_endpoint (Cognito)
    sign_in_url: str | None = None  # the sign-in pages' own address, over discovery's (D46)


class OidcIdentityProvider:
    def __init__(
        self,
        issuer: str,
        client_id: str,
        client_claim: str,
        jwks_url: str = "",
        keys: Any = None,  # tests: a fixed key instead of fetching the JWKS
        userinfo: UserInfoFetch | None = None,  # where the email is, if not in the token
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._issuer = issuer
        self._client_id = client_id
        self._client_claim = client_claim
        self._keys = keys
        self._jwks = None if keys is not None else jwt.PyJWKClient(jwks_url, timeout=5)
        self._known: dict[str, Any] = {}  # kid -> key
        self._keys_read_at = float("-inf")
        self._keys_lock = threading.Lock()
        self._userinfo, self._clock = userinfo, clock
        self._emails: dict[str, tuple[float, str | None, bool]] = {}  # sub -> (until, ...)

    def verify(self, token: str) -> Identity:
        try:
            key = self._keys if self._jwks is None else self._signing_key(token)
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self._issuer,
                options={"require": ["exp", "iat", "iss", "sub"], "verify_aud": False},
                leeway=30,
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken(str(exc)) from exc
        if claims.get(self._client_claim) != self._client_id:
            raise InvalidToken(f"token was issued to another client ({self._client_claim})")
        if claims.get("token_use", "access") != "access":  # Cognito also issues id tokens
            raise InvalidToken("not an access token")
        email, verified = claims.get("email"), _true(claims.get("email_verified"))
        if email is None and self._userinfo is not None:
            email, verified = self._email_of(claims["sub"], token)
        return Identity(claims["iss"], claims["sub"], email, verified, _moment(claims))

    def _signing_key(self, token: str) -> Any:
        kid = jwt.get_unverified_header(token).get("kid")
        key = self._known.get(kid) if kid else None
        if key is not None:
            return key
        with self._keys_lock:
            if self._clock() - self._keys_read_at >= KEYS_REFRESH_SECONDS:
                self._keys_read_at = self._clock()
                assert self._jwks is not None
                keys = self._jwks.get_jwk_set(refresh=True).keys
                self._known = {k.key_id: k.key for k in keys if k.key_id}
        key = self._known.get(kid) if kid else None
        if key is None:
            raise jwt.InvalidKeyError("unknown signing key")
        return key

    def _email_of(self, subject: str, token: str) -> tuple[str | None, bool]:
        """From the userinfo endpoint, remembered a while: not one call per request."""
        now = self._clock()
        cached = self._emails.get(subject)
        if cached is not None and cached[0] > now:
            return cached[1], cached[2]
        assert self._userinfo is not None
        try:
            info = self._userinfo(token)
        except (httpx.HTTPError, ValueError) as exc:
            # Signed in, but without an email for now: invite checks will refuse them.
            logger.warning("userinfo lookup failed: %s", exc)
            return None, False
        email, verified = info.get("email"), _true(info.get("email_verified"))
        if len(self._emails) > 10_000:
            self._emails.clear()
        self._emails[subject] = (now + USERINFO_TTL_SECONDS, email, verified)
        return email, verified


def _true(value: Any) -> bool:
    """Cognito's userinfo sends booleans as strings."""
    return value is True or value == "true"


def http_userinfo(url: str) -> UserInfoFetch:
    def fetch(token: str) -> dict[str, Any]:
        response = httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=5.0)
        response.raise_for_status()
        return response.json()

    return fetch


# Per provider: the claim naming the client a token was issued to, and where the signing
# keys are published relative to the issuer.
_CLIENT_CLAIM: dict[str, str] = {"keycloak": "azp", "cognito": "client_id"}
_JWKS_PATH: dict[str, str] = {
    "keycloak": "/protocol/openid-connect/certs",
    "cognito": "/.well-known/jwks.json",
}


def identity_provider(settings: Settings) -> IdentityProvider | None:
    """None when accounts are switched off (AUTH_PROVIDER=none): everyone is anonymous."""
    if settings.auth_provider == "none":
        return None
    if not settings.oidc_issuer or not settings.oidc_client_id:
        raise ConfigError("Set OIDC_ISSUER and OIDC_CLIENT_ID to use accounts")
    provider = settings.auth_provider
    jwks_url = settings.oidc_jwks_url or settings.oidc_issuer.rstrip("/") + _JWKS_PATH[provider]
    userinfo = http_userinfo(settings.oidc_userinfo_url) if settings.oidc_userinfo_url else None
    return OidcIdentityProvider(
        settings.oidc_issuer,
        settings.oidc_client_id,
        _CLIENT_CLAIM[provider],
        jwks_url,
        userinfo=userinfo,
    )


def public_auth_config(settings: Settings) -> PublicAuthConfig | None:
    if settings.auth_provider == "none" or not settings.oidc_issuer:
        return None
    return PublicAuthConfig(
        settings.auth_provider,
        settings.oidc_issuer,
        settings.oidc_client_id or "",
        settings.oidc_logout_url or None,
        settings.oidc_sign_in_url or None,
    )


def _moment(claims: dict[str, Any]) -> datetime | None:
    auth_time = claims.get("auth_time")
    if isinstance(auth_time, int | float) and not isinstance(auth_time, bool):
        return datetime.fromtimestamp(auth_time, UTC)
    return None
