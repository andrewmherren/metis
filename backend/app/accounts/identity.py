"""Who's signed in: verifying identity-provider tokens (TECH_SPEC D27).

Sign-up, sign-in, passwords and MFA all live in an OpenID Connect provider; this app never
sees a password. It only verifies the signed access token the browser sends, with PyJWT
against the provider's published keys (JWKS). Keycloak (local dev and testing) and AWS
Cognito (planned for AWS) are both plain OIDC, so they differ only in configuration:

- Keycloak puts the client's id in `azp`; Cognito puts it in `client_id` (its access tokens
  carry no `aud`), so the claim naming the client is part of the preset.
- In Docker, the browser reaches Keycloak at localhost while the backend reaches it by
  service name, so the issuer the tokens carry and the JWKS URL can differ.
"""

from dataclasses import dataclass
from typing import Any, Protocol

import jwt

from app.config import ConfigError, Settings
from app.domain import AuthProviderName


class InvalidToken(Exception):
    """The token is missing, expired, forged, or for another app."""


@dataclass(frozen=True, slots=True)
class Identity:
    issuer: str
    subject: str  # the provider's stable user id
    email: str | None
    email_verified: bool = False  # the provider vouches for the email (D38)


class IdentityProvider(Protocol):
    def verify(self, token: str) -> Identity: ...


@dataclass(frozen=True, slots=True)
class PublicAuthConfig:
    """What the browser needs to sign in (no secrets: public PKCE clients have none)."""

    provider: AuthProviderName
    authority: str  # the issuer; the browser discovers endpoints from it
    client_id: str


class OidcIdentityProvider:
    def __init__(
        self,
        issuer: str,
        client_id: str,
        client_claim: str,
        jwks_url: str = "",
        keys: Any = None,  # tests: a fixed key instead of fetching the JWKS
    ) -> None:
        self._issuer = issuer
        self._client_id = client_id
        self._client_claim = client_claim
        self._keys = keys
        self._jwks = None if keys is not None else jwt.PyJWKClient(jwks_url, cache_keys=True)

    def verify(self, token: str) -> Identity:
        try:
            key = self._keys if self._jwks is None else self._jwks.get_signing_key_from_jwt(token)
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
        return Identity(
            claims["iss"], claims["sub"], claims.get("email"), claims.get("email_verified") is True
        )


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
    return OidcIdentityProvider(
        settings.oidc_issuer, settings.oidc_client_id, _CLIENT_CLAIM[provider], jwks_url
    )


def public_auth_config(settings: Settings) -> PublicAuthConfig | None:
    if settings.auth_provider == "none" or not settings.oidc_issuer:
        return None
    return PublicAuthConfig(
        settings.auth_provider, settings.oidc_issuer, settings.oidc_client_id or ""
    )
