"""Feedback as one Markdown file, for working through it outside the dashboard (TECH_SPEC D47).

Production's database isn't reachable from a development machine, and the review CLI
(app.audit.review) only reads the local one. So an admin downloads this file from the
dashboard, saves it in the repository's git-ignored `feedback/` folder, and Claude reads it
the way it reads `review note`. Notes stay resolved or open in the dashboard; this is a copy.

What each note carries is what its sender chose to share (D29), and its timeline only what
their activity-log setting let the audit trail record (D27).
"""

import json
from datetime import UTC, datetime
from typing import Any

from app.admin.service import FeedbackNote, TimelineEvent

LONG = 4000  # characters kept of any one value; prompts and model output can be long


def feedback_markdown(
    app_name: str,
    notes: list[tuple[FeedbackNote, list[TimelineEvent]]],
    filters: str,
    now: datetime,
) -> str:
    lines = [
        f"# {app_name} feedback: {len(notes)} note{'s' if len(notes) != 1 else ''}",
        "",
        f"Exported {_when(now)} from the admin dashboard ({filters}). Each note's context is",
        "what its sender chose to share; timelines hold only what their activity-log setting",
        "allowed. Mark notes resolved in Admin > Feedback once they're dealt with.",
    ]
    for note, timeline in notes:
        lines += ["", "---", "", *_note(note, timeline)]
    return "\n".join(lines) + "\n"


def _note(note: FeedbackNote, timeline: list[TimelineEvent]) -> list[str]:
    sender = note.learner_email or ("an account" if note.learner_id else "no account")
    lines = [
        f"## Note {note.id}: {_when(note.created_at)}",
        "",
        f"- From: {sender}",
        f"- Page: `{note.page}`",
        f"- Context shared: {note.context_level}",
        f"- Status: {'resolved' if note.resolved else 'open'}",
        "",
        *("> " + line if line else ">" for line in note.text.splitlines() or [""]),
    ]
    if note.context:
        lines += ["", "### Context", "", "```json", _json(note.context), "```"]
    if note.context_level == "full":
        lines += ["", "### Before it (the 15 minutes leading up to the note)", ""]
        if not timeline:
            lines.append("Nothing recorded (the sender's activity log may be off).")
        for event in timeline:
            took = f" ({event.duration_ms} ms)" if event.duration_ms is not None else ""
            lines.append(f"- `{_clock(event.occurred_at)}` **{event.kind}** {event.summary}{took}")
            if event.data:
                lines += [
                    "",
                    "  ```json",
                    *("  " + line for line in _json(event.data).splitlines()),
                    "  ```",
                ]
    return lines


def _json(value: Any) -> str:
    return json.dumps(_shorten(value), indent=2, ensure_ascii=False, default=str)


def _shorten(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _shorten(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shorten(v) for v in value]
    if isinstance(value, str) and len(value) > LONG:
        return f"{value[:LONG]}… [{len(value)} characters in all]"
    return value


def _when(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _clock(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%H:%M:%S")
