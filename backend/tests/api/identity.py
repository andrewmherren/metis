"""Signing in, for tests: real RS256 tokens signed with a key made for the test, verified by
the same OidcIdentityProvider the app uses (only the key lookup is replaced)."""

import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "http://keycloak.test/realms/teacher"
CLIENT = "teacher-web"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(subject="user-1", email: str | None = "learner@example.test", key=KEY, **claims) -> str:
    now = int(time.time())
    payload = {
        "iss": ISSUER,
        "sub": subject,
        "azp": CLIENT,
        "email": email,
        "iat": now,
        "exp": now + 300,
        "auth_time": now,  # signed in just now (D75)
        **claims,
    }
    return jwt.encode(payload, key, algorithm="RS256")


def signed_in(client, subject="user-1"):
    client.headers["Authorization"] = f"Bearer {token(subject)}"
    return client
