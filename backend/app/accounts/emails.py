"""What the app's emails say and how they look (TECH_SPEC D74): one design for all of them.

Each email has a plain-text version and an HTML one in the app's colors, with the start
page's brain at the top (served from the site, frontend/public/email/brain.jpg, so the email
stays small; mail apps that hide images until asked still show everything that matters) and
the link as a button. The layout is `email_layout.html`. Everything that isn't the app's own
markup is escaped, since a course's title or an inviter's email comes from people.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path
from string import Template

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
) -> Email:
    if button is not None and not button.url.startswith(("https://", "http://")):
        raise ValueError("an email's link must be http(s)")
    return Email(
        subject=subject,
        text=_text(heading, paragraphs, button, footnote),
        html=_html(app_name, app_url, heading, paragraphs, button, footnote),
    )


def _text(heading: str, paragraphs: Sequence[str], button: Button | None, footnote: str) -> str:
    parts = [heading, *paragraphs]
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
        body="".join(f'<p style="{PARAGRAPH}">{_lines(p)}</p>' for p in paragraphs),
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


@cache
def _layout() -> Template:
    return Template((Path(__file__).parent / "email_layout.html").read_text(encoding="utf-8"))


def _attribute(value: str) -> str:
    return escape(value, quote=True)


def _lines(text: str) -> str:
    return "<br>".join(escape(line) for line in text.split("\n"))
