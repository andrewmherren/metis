"""One check for every link the app shows (review S15).

Links come from places we don't control (web search results, the model's suggestions), and
React doesn't block `javascript:` URLs in href. Only absolute http(s) addresses with a host
are shown; anything else is dropped (or becomes a search link, for resources).
"""

from urllib.parse import urlparse


def safe_url(url: str) -> str | None:
    """The URL if it's a plain web address, else None."""
    parsed = urlparse(url.strip())
    if parsed.scheme in ("http", "https") and parsed.netloc and not parsed.username:
        return parsed.geturl()
    return None
