"""What the app's emails say and how they look (TECH_SPEC D74): one design for all of them.

Each email has a plain-text version and an HTML one in the app's colors, with the start
page's brain at the top (served from the site, frontend/public/email/brain.jpg, so the email
stays small; mail apps that hide images until asked still show everything that matters) and
the link as a button. The layout is `email_layout.html`. Everything that isn't the app's own
markup is escaped, since a course's title or an inviter's email comes from people.

Cognito's code emails use it too (`code_email`, D89): a Lambda trigger packages this file and
the layout as they are (terraform/app/sign_up.tf), so it imports only the standard library.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path
from string import Template
from typing import Literal

# The app's light theme (frontend/src/styles/base.css). Mail apps' dark modes vary too much
# to follow, so emails keep the light one.
BACKGROUND = "#f6f5f1"
SURFACE = "#ffffff"
TEXT = "#1f2328"
MUTED = "#5f6670"
BORDER = "#e3e1da"
ACCENT = "#2f6f5e"
ACCENT_TEXT = "#ffffff"
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
WIDTH = 560

PARAGRAPH = f"margin:0 0 16px;font-size:16px;line-height:1.55;color:{TEXT}"
FOOTNOTE = f"margin:0;font-size:13px;line-height:1.5;color:{MUTED}"
CODE = (
    f"margin:0 0 20px;padding:12px 0;font-size:30px;font-weight:700;letter-spacing:6px;"
    f"text-align:center;color:{TEXT};background:{BACKGROUND};border-radius:10px;"
    "font-family:ui-monospace,Menlo,Consolas,monospace"
)
BUTTON_CELL = f"border-radius:10px;background:{ACCENT}"
BUTTON_LINK = (
    f"display:inline-block;padding:12px 22px;font-size:16px;font-weight:600;"
    f"color:{ACCENT_TEXT};text-decoration:none;border-radius:10px"
)


@dataclass(frozen=True)
class Email:
    subject: str
    text: str
    html: str


@dataclass(frozen=True)
class Button:
    label: str
    url: str


def compose(
    app_name: str,
    app_url: str,
    *,
    subject: str,
    heading: str,
    paragraphs: Sequence[str],
    button: Button | None = None,
    footnote: str = "",
    code: str = "",  # shown large after the paragraphs: a one-time code
) -> Email:
    if button is not None and not button.url.startswith(("https://", "http://")):
        raise ValueError("an email's link must be http(s)")
    return Email(
        subject=subject,
        text=_text(heading, paragraphs, button, footnote, code),
        html=_html(app_name, app_url, heading, paragraphs, button, footnote, code),
    )


def _text(
    heading: str, paragraphs: Sequence[str], button: Button | None, footnote: str, code: str = ""
) -> str:
    parts = [heading, *paragraphs, *([code] if code else [])]
    if button is not None:
        parts.append(f"{button.label}: {button.url}")
    if footnote:
        parts.append(footnote)
    return "\n\n".join(parts)


def _html(
    app_name: str,
    app_url: str,
    heading: str,
    paragraphs: Sequence[str],
    button: Button | None,
    footnote: str,
    code: str = "",
) -> str:
    action = ""
    if button is not None:
        action = (
            '<table role="presentation" cellpadding="0" cellspacing="0" '
            'style="margin:8px 0 24px">'
            f'<tr><td style="{BUTTON_CELL}"><a href="{_attribute(button.url)}" '
            f'style="{BUTTON_LINK}">{escape(button.label)}</a></td></tr></table>'
        )
    return _layout().substitute(
        heading=escape(heading),
        app_name=escape(app_name),
        home=_attribute(app_url),
        image=_attribute(f"{app_url.rstrip('/')}/email/brain.jpg"),
        body="".join(f'<p style="{PARAGRAPH}">{_lines(p)}</p>' for p in paragraphs)
        + (f'<p style="{CODE}">{escape(code)}</p>' if code else ""),
        button=action,
        footnote=f'<p style="{FOOTNOTE}">{_lines(footnote)}</p>' if footnote else "",
        background=BACKGROUND,
        surface=SURFACE,
        text=TEXT,
        muted=MUTED,
        border=BORDER,
        accent=ACCENT,
        font=FONT,
        width=WIDTH,
    )


# Cognito's code emails (D89): what each is for, and how long its code lasts (Cognito's own
# limits: a day to confirm an email, an hour for a password reset, minutes for a sign-in).
CodeKind = Literal["sign_up", "new_email", "password", "sign_in"]
_CODE_EMAILS: dict[CodeKind, tuple[str, str, str, str]] = {
    "sign_up": (
        "Your {app} code",
        "Confirm your email",
        "Enter this code to finish creating your {app} account:",
        "The code lasts 24 hours. If you didn't sign up for {app}, you can ignore this email.",
    ),
    "new_email": (
        "Your {app} code",
        "Confirm your email",
        "Enter this code to confirm this email address for your {app} account:",
        "The code lasts 24 hours. If you didn't ask for this, you can ignore this email.",
    ),
    "password": (
        "Reset your {app} password",
        "Reset your password",
        "Enter this code to choose a new password for your {app} account:",
        "The code lasts an hour. If you didn't ask to reset it, you can ignore this email: "
        "your password hasn't changed.",
    ),
    "sign_in": (
        "Your {app} sign-in code",
        "Your sign-in code",
        "Enter this code to finish signing in to {app}:",
        "The code lasts a few minutes. If you didn't just try to sign in, change your password.",
    ),
}


def code_email(app_name: str, app_url: str, kind: CodeKind, code: str) -> Email:
    """A one-time code email in the app's design. `code` is Cognito's placeholder ({####}),
    which it fills in itself; KeyError for a kind there's no email for."""
    subject, heading, lead, footnote = (part.format(app=app_name) for part in _CODE_EMAILS[kind])
    return compose(
        app_name,
        app_url,
        subject=subject,
        heading=heading,
        paragraphs=[lead],
        code=code,
        footnote=footnote,
    )


@cache
def _layout() -> Template:
    return Template((Path(__file__).parent / "email_layout.html").read_text(encoding="utf-8"))


def _attribute(value: str) -> str:
    return escape(value, quote=True)


def _lines(text: str) -> str:
    return "<br>".join(escape(line) for line in text.split("\n"))
