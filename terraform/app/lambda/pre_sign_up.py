"""Cognito pre sign-up trigger (TECH_SPEC D45): may this email make an account?

The app decides: while it's invite only, only invited emails and ADMIN_EMAIL may. This asks
the API (POST /api/internal/sign-up-check) with a shared secret read from SSM once per
container. If the app can't answer, sign-up is refused: closed is the safe way to fail.
Cognito shows the exception's message on its sign-up page.
"""

import json
import os
import urllib.request

import boto3

_secret: str | None = None


def handler(event, context):
    global _secret
    if _secret is None:
        _secret = boto3.client("ssm").get_parameter(
            Name=os.environ["SECRET_PARAMETER"], WithDecryption=True
        )["Parameter"]["Value"]
    email = event["request"]["userAttributes"].get("email", "")
    request = urllib.request.Request(
        os.environ["CHECK_URL"],
        data=json.dumps({"email": email}).encode(),
        headers={"Content-Type": "application/json", "X-Internal-Secret": _secret},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            allowed = json.load(response).get("allowed") is True
    except Exception as exc:
        print(f"sign-up check failed: {type(exc).__name__}")
        raise Exception("Sign-up isn't available right now. Please try again later.") from None
    if not allowed:
        raise Exception("We're invite only right now. Sign up with the email your invite went to.")
    return event
