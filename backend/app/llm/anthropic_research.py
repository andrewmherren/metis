"""Claude's server-side web search tool as a `Researcher` (TECH_SPEC D33).

Claude searches, reads the results and writes a brief whose text blocks carry citations:
each names the page and quotes the passage it relied on (`cited_text`). Those quotes are
what the lesson is written from, so every source returned was actually used.
"""

from typing import Any

import anthropic

from app.llm.anthropic_client import DEFAULT_RETRIES, usage_of
from app.llm.client import LLMError, LLMRefusalError, Usage, UsageCallback
from app.llm.research import Source
from app.urls import safe_url

_MAX_TOKENS = 4000
_MAX_CONTINUATIONS = 2  # a long search can pause the turn; carry on at most this often


class AnthropicResearcher:
    def __init__(
        self,
        api_key: str | None = None,
        client: anthropic.Anthropic | None = None,
        max_searches: int = 3,
        timeout: float = 180.0,  # searching and reading takes longer than one reply (S2)
        max_retries: int = DEFAULT_RETRIES,
    ) -> None:
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout, max_retries=max_retries
        )
        self._tools: Any = [
            {"type": "web_search_20250305", "name": "web_search", "max_uses": max_searches}
        ]

    def research(
        self, *, system: str, prompt: str, model: str, on_usage: UsageCallback | None = None
    ) -> list[Source]:
        messages: list[Any] = [{"role": "user", "content": prompt}]
        blocks: list[Any] = []
        used = Usage()
        try:
            for _ in range(_MAX_CONTINUATIONS + 1):
                response = self._call(model, system, messages)
                used += usage_of(response.usage)
                if response.stop_reason == "refusal":
                    raise LLMRefusalError("Claude declined this search")
                blocks += response.content
                if response.stop_reason != "pause_turn":
                    break
                messages = [messages[0], {"role": "assistant", "content": response.content}]
        finally:
            if on_usage is not None:
                on_usage(used)
        return sources_from(blocks)

    def _call(self, model: str, system: str, messages: list[Any]) -> Any:
        try:
            return self._client.messages.create(
                model=model,
                max_tokens=_MAX_TOKENS,
                system=system,
                messages=messages,
                tools=self._tools,
            )
        except anthropic.APIError as exc:
            raise LLMError(f"Claude web search failed: {exc}") from exc


def sources_from(blocks: list[Any]) -> list[Source]:
    """Pages cited in the brief, with the passages quoted from each, most-cited first."""
    found: dict[str, tuple[str, list[str]]] = {}
    for block in blocks:
        if getattr(block, "type", None) != "text":
            continue
        for citation in getattr(block, "citations", None) or ():
            if getattr(citation, "type", None) != "web_search_result_location":
                continue
            url = safe_url(citation.url or "")
            if url is None:  # not a plain web page: never shown as a link (review S15)
                continue
            title, excerpts = found.setdefault(url, (citation.title or url, []))
            quoted = (citation.cited_text or "").strip()
            if quoted and quoted not in excerpts:
                excerpts.append(quoted)
    ranked = sorted(found.items(), key=lambda item: -len(item[1][1]))
    return [Source(url, title, tuple(excerpts)) for url, (title, excerpts) in ranked]
