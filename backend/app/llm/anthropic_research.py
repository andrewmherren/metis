"""Claude's server-side web search tool as a `Researcher` (TECH_SPEC D33).

Claude searches, reads the results and writes a brief whose text blocks carry citations:
each names the page and quotes the passage it relied on (`cited_text`). Those quotes are
what the lesson is written from, so every source returned was actually used.
"""

from typing import Any

import anthropic

from app.llm.client import LLMError, LLMRefusalError
from app.llm.research import Source

_MAX_TOKENS = 4000
_MAX_CONTINUATIONS = 2  # a long search can pause the turn; carry on at most this often


class AnthropicResearcher:
    def __init__(
        self,
        api_key: str | None = None,
        client: anthropic.Anthropic | None = None,
        max_searches: int = 3,
    ) -> None:
        self._client = client or anthropic.Anthropic(api_key=api_key)
        self._tools: Any = [
            {"type": "web_search_20250305", "name": "web_search", "max_uses": max_searches}
        ]

    def research(self, *, system: str, prompt: str, model: str) -> list[Source]:
        messages: list[Any] = [{"role": "user", "content": prompt}]
        blocks: list[Any] = []
        for _ in range(_MAX_CONTINUATIONS + 1):
            try:
                response = self._client.messages.create(
                    model=model,
                    max_tokens=_MAX_TOKENS,
                    system=system,
                    messages=messages,
                    tools=self._tools,
                )
            except anthropic.APIError as exc:
                raise LLMError(f"Claude web search failed: {exc}") from exc
            if response.stop_reason == "refusal":
                raise LLMRefusalError("Claude declined this search")
            blocks += response.content
            if response.stop_reason != "pause_turn":
                break
            messages = [messages[0], {"role": "assistant", "content": response.content}]
        return sources_from(blocks)


def sources_from(blocks: list[Any]) -> list[Source]:
    """Pages cited in the brief, with the passages quoted from each, most-cited first."""
    found: dict[str, tuple[str, list[str]]] = {}
    for block in blocks:
        if getattr(block, "type", None) != "text":
            continue
        for citation in getattr(block, "citations", None) or ():
            if getattr(citation, "type", None) != "web_search_result_location":
                continue
            url = citation.url
            title, excerpts = found.setdefault(url, (citation.title or url, []))
            quoted = (citation.cited_text or "").strip()
            if quoted and quoted not in excerpts:
                excerpts.append(quoted)
    ranked = sorted(found.items(), key=lambda item: -len(item[1][1]))
    return [Source(url, title, tuple(excerpts)) for url, (title, excerpts) in ranked]
