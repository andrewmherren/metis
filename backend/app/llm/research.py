"""Finding real sources on the web, for citations (TECH_SPEC D33).

A `Researcher` searches and returns only what it read: each `Source` is a page plus the
passages actually quoted from it. The lesson is then written from those passages and cites
them by number, so a citation always points at a page the tutor really used, never a link
the model remembered. Like `StructuredLLM`, it's an interface: Claude's web search tool
today (anthropic_research.py), others later.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from app.llm.client import UsageCallback


@dataclass(frozen=True)
class Source:
    url: str
    title: str
    excerpts: tuple[str, ...]  # passages quoted from the page, which the lesson draws on

    def to_json(self) -> dict[str, Any]:
        return {"url": self.url, "title": self.title, "excerpts": list(self.excerpts)}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Source":
        return cls(data["url"], data["title"], tuple(data.get("excerpts", ())))


class Researcher(Protocol):
    def research(
        self, *, system: str, prompt: str, model: str, on_usage: UsageCallback | None = None
    ) -> list[Source]:
        """Search the web as the prompt asks; return the sources quoted, most used first."""
        ...


class NoResearch:
    """Citations off (CITATIONS=false), or a provider without web search."""

    def research(
        self, *, system: str, prompt: str, model: str, on_usage: UsageCallback | None = None
    ) -> list[Source]:
        return []
