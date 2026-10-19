"""The sign-in provider's own copy of an account, for an admin deleting one (TECH_SPEC D45).

Deleting a learner here removes their data; their account at the sign-in provider is
separate, and while it exists they could sign straight back in. So deleting also removes
it there: signed out everywhere, then deleted.

Swappable: `AccountDirectory` is a Protocol. Cognito's needs AWS credentials (the API's
own task role, allowed only these two calls on this pool); locally, Keycloak's accounts
are left alone (the realm is a development fixture).
"""

import logging
from typing import Any, Protocol
from urllib.parse import urlparse

from app.config import Settings

logger = logging.getLogger(__name__)


class AccountDirectory(Protocol):
    def remove(self, subject: str) -> bool:
        """Sign the account out everywhere and delete it; True if it was there."""
        ...

    def sign_out(self, subject: str) -> bool:
        """Revoke every session of the account (when it's locked, D61); True if it was there."""
        ...


class LocalDirectory:
    """Keycloak locally, or no sign-in: nothing to remove."""

    def remove(self, subject: str) -> bool:
        return False

    def sign_out(self, subject: str) -> bool:
        return False


class CognitoDirectory:
    def __init__(self, pool_id: str, client: Any) -> None:
        self._pool_id, self._client = pool_id, client

    def sign_out(self, subject: str) -> bool:
        try:
            self._client.admin_user_global_sign_out(UserPoolId=self._pool_id, Username=subject)
        except self._client.exceptions.UserNotFoundException:
            return False
        return True

    def remove(self, subject: str) -> bool:
        # In a pool that signs in by email, the username is the user's `sub`.
        try:
            self._client.admin_user_global_sign_out(UserPoolId=self._pool_id, Username=subject)
            self._client.admin_delete_user(UserPoolId=self._pool_id, Username=subject)
        except self._client.exceptions.UserNotFoundException:
            return False
        return True


def account_directory(settings: Settings) -> AccountDirectory:
    if settings.auth_provider != "cognito":
        return LocalDirectory()
    import boto3  # only on AWS; credentials come from the task role

    # The issuer is https://cognito-idp.<region>.amazonaws.com/<pool id>.
    issuer = urlparse(settings.oidc_issuer)
    region, pool_id = issuer.netloc.split(".")[1], issuer.path.strip("/")
    return CognitoDirectory(pool_id, boto3.client("cognito-idp", region_name=region))
