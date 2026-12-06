"""Errors the web app hit in someone's browser (TECH_SPEC D87): cleaned up before they're kept.

The browser sends what broke; nothing here may carry what the learner typed. Pages keep only
their path (a query or fragment can hold anything), stacks lose their URLs' queries, and the
browser is reduced to its name and major version. The Privacy Policy says what's kept (D85).
"""

import re
from urllib.parse import urlsplit

from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter

MESSAGE_CHARS = 500
STACK_CHARS = 4000
PER_MINUTE = 10  # per address: a crash loop shouldn't flood the log (or the alarm)

_QUERY = re.compile(r"\?[^\s:)]*")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_UNSAFE = re.compile(r"[^A-Za-z0-9/._-]")
_BROWSERS = (  # most specific first: Edge and Opera say Chrome too, Chrome says Safari
    ("Edge", re.compile(r"Edg/(\d+)")),
    ("Opera", re.compile(r"OPR/(\d+)")),
    ("Firefox", re.compile(r"Firefox/(\d+)")),
    ("Chrome", re.compile(r"Chrome/(\d+)")),
    ("Safari", re.compile(r"Version/(\d+)[\d.]* .*Safari/")),
)


def page_path(page: str) -> str:
    """The path alone: no host, query or fragment."""
    return urlsplit(page).path[:300] or "/"


def log_safe(text: str) -> str:
    """A browser-supplied value as it may appear in the API log: nothing but letters, digits
    and `/._-`, and ids as `<id>`. The log's alarms match fixed phrases with spaces in them
    (terraform/app/monitoring.tf), so a report can't forge one."""
    return _UUID.sub("<id>", _UNSAFE.sub("_", text))


def clean_stack(stack: str) -> str:
    """The stack without its URLs' queries, cut to a size."""
    return _QUERY.sub("", stack)[:STACK_CHARS]


def browser(user_agent: str) -> str:
    """'Chrome 156', 'Safari 26', or 'other'."""
    for name, pattern in _BROWSERS:
        if match := pattern.search(user_agent):
            return f"{name} {match.group(1)}"
    return "other"


class ReportLimit:
    """Reports per address per minute; past it they're dropped, not refused (the browser
    doesn't retry, and a crash loop shouldn't fill the log)."""

    def __init__(self, per_minute: int = PER_MINUTE) -> None:
        self._item = RateLimitItemPerMinute(per_minute)
        self._limiter = MovingWindowRateLimiter(MemoryStorage())

    def allow(self, address: str) -> bool:
        return self._limiter.hit(self._item, "client-errors", address)
