"""Further-learning resources for a lesson: practice ideas plus links (TECH_SPEC D23).

Where links come from is a per-curriculum choice, behind `LinkStrategy`:
- SearchLinks (default): the model suggests search terms and the app builds search links,
  so a link can never be broken or invented.
- ModelLinks: the model suggests specific URLs. More direct, but models sometimes invent
  URLs; anything that isn't a plain http(s) link falls back to a search link.
"""

from typing import Literal, Protocol
from urllib.parse import quote_plus, urlparse

from pydantic import BaseModel, Field

from app.domain import LinkSource

__all__ = ["LinkSource"]  # re-exported for callers of this module

SEARCH_URL = "https://duckduckgo.com/?q="


class SuggestedLink(BaseModel):
    title: str = Field(description="What the learner will find, in a few words")
    why: str = Field(description="One short sentence on why it's worth a look")
    search_query: str = Field(description="A web search that finds this (may use site:...)")
    url: str = Field(description="A specific URL if asked for; otherwise an empty string")


class ResourceSuggestions(BaseModel):
    practice_ideas: list[str] = Field(
        description="2-3 small, concrete things to try that reinforce the lesson"
    )
    links: list[SuggestedLink] = Field(description="2-4 places to read or watch more")


class Link(BaseModel):
    title: str
    why: str
    url: str
    kind: Literal["search", "direct"]


class LessonResources(BaseModel):
    source: LinkSource
    practice_ideas: list[str]
    links: list[Link]


class LinkStrategy(Protocol):
    asks_for_urls: bool

    def to_link(self, suggestion: SuggestedLink) -> Link: ...


def _search(suggestion: SuggestedLink) -> Link:
    return Link(
        title=suggestion.title,
        why=suggestion.why,
        url=SEARCH_URL + quote_plus(suggestion.search_query or suggestion.title),
        kind="search",
    )


class SearchLinks:
    asks_for_urls = False

    def to_link(self, suggestion: SuggestedLink) -> Link:
        return _search(suggestion)


class ModelLinks:
    asks_for_urls = True

    def to_link(self, suggestion: SuggestedLink) -> Link:
        parsed = urlparse(suggestion.url.strip())
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return Link(
                title=suggestion.title, why=suggestion.why, url=parsed.geturl(), kind="direct"
            )
        return _search(suggestion)


def link_strategy(source: LinkSource) -> LinkStrategy:
    return {"search": SearchLinks, "model": ModelLinks}[source]()
