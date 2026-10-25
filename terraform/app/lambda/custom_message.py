"""Cognito custom message trigger (TECH_SPEC D89): its code emails in the app's design.

Cognito writes the code emails itself (confirming an email, a password reset, a sign-in code).
This gives each the app's own look, from the same template as the app's other emails:
`emails.py` and `email_layout.html` are packaged beside this file from backend/app/accounts.
Cognito fills in the code where its placeholder is. Anything this doesn't know, or any
failure, leaves Cognito's plain message: an email must never fail to go out over its looks.
"""

import os

from emails import code_email

KINDS = {
    "CustomMessage_SignUp": "sign_up",
    "CustomMessage_ResendCode": "sign_up",
    "CustomMessage_ForgotPassword": "password",
    "CustomMessage_UpdateUserAttribute": "new_email",
    "CustomMessage_VerifyUserAttribute": "new_email",
    "CustomMessage_Authentication": "sign_in",
}


def handler(event, context):
    kind = KINDS.get(event.get("triggerSource", ""))
    if kind is None:
        return event
    try:
        email = code_email(
            os.environ["APP_NAME"], os.environ["APP_URL"], kind, event["request"]["codeParameter"]
        )
        event["response"]["emailSubject"] = email.subject
        event["response"]["emailMessage"] = email.html
    except Exception as exc:
        print(f"custom message failed, Cognito's own text goes out: {type(exc).__name__}")
    return event
