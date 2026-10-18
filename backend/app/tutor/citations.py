"""Citations in lessons and replies: numbered markers like [2] that point at real sources.

The model is shown numbered sources and cites them inline. Code then makes the numbers
honest (TECH_SPEC D33): a marker pointing at no source is removed, a source nobody cited
is dropped, and newly cited sources are numbered after the lesson's existing ones, in the
order they're first cited. So the Sources list holds exactly what the text relies on.
"""

import re
from collections.abc import Sequence

from app.llm.research import Source

_MARKER = re.compile(r"(\s?)\[(\d+)\]")
MAX_EXCERPTS = 3  # passages per source shown to the model
MAX_EXCERPT_CHARS = 400


def numbered(sources: Sequence[Source]) -> str:
    """Sources as the model sees them: number, title, address and quoted passages."""
    blocks = []
    for n, source in enumerate(sources, 1):
        quotes = "\n".join(
            f"- {excerpt[:MAX_EXCERPT_CHARS]}" for excerpt in source.excerpts[:MAX_EXCERPTS]
        )
        # Passages come from web pages: fenced like learner text (review S5).
        page = f"{source.title} ({source.url})\n{quotes}".replace("<", "‹")
        blocks.append(f"[{n}] <untrusted>\n{page}\n</untrusted>")
    return "\n".join(blocks)


def unseen(existing: Sequence[Source], found: Sequence[Source]) -> list[Source]:
    """Found sources that aren't already in the lesson's list."""
    known = {source.url for source in existing}
    return [source for source in found if source.url not in known]


def cite(
    texts: Sequence[str], existing: Sequence[Source], candidates: Sequence[Source]
) -> tuple[list[str], list[Source]]:
    """Make the markers in `texts` honest; returns the texts and the sources list after.

    The model saw `existing` numbered 1..k, then `candidates` numbered k+1 onwards.
    Existing sources keep their numbers (earlier messages cite them); a cited candidate is
    added to the list and renumbered to follow on; anything else is removed.
    """
    k = len(existing)
    added: list[Source] = []
    renumbered: dict[int, int] = {}

    def keep(match: re.Match[str]) -> str:
        space, n = match.group(1), int(match.group(2))
        if 1 <= n <= k:
            return match.group(0)
        index = n - k - 1
        if not 0 <= index < len(candidates):
            return ""  # cites nothing: drop it, and the space before it
        if n not in renumbered:
            added.append(candidates[index])
            renumbered[n] = k + len(added)
        return f"{space}[{renumbered[n]}]"

    return [_MARKER.sub(keep, text) for text in texts], [*existing, *added]
