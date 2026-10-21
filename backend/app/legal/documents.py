"""The documents people agree to or can read: terms, privacy policy and the rest (TECH_SPEC D67).

Each is one Markdown file in `texts/`, and git keeps its history. A short header says:
- `version`: the date of the text as it stands; bump it on any change.
- `agree_from`: the version from which an earlier agreement no longer counts. Bump it only
  for a material change, which everyone it applies to must then agree to again. A typo fix
  bumps `version` alone.

Agreements record the version and a hash of the text, so the exact words someone agreed to
can always be found in git, even after later edits.

The registry below says, for each document, whether it needs agreeing to and whom it applies
to. Adding one (a children's privacy notice for guardians, say) is a file and an entry; when
it's for people the app doesn't serve yet, it stays inactive until it does.
"""

import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from app.config import Settings

TEXTS = Path(__file__).parent / "texts"
OPERATOR = "Liminal Spark LLC"  # a Tennessee limited liability company


class Audience(StrEnum):
    """Whom a document applies to. Everyone, for now: adults in the US (the terms)."""

    EVERYONE = "everyone"
    GUARDIANS = "guardians"  # a parent agreeing for a child's account: not yet offered


@dataclass(frozen=True, slots=True)
class Entry:
    kind: str  # its id in URLs and agreements
    file: str
    requires_agreement: bool  # agreed to explicitly; otherwise part of one that is, by reference
    audience: Audience = Audience.EVERYONE
    active: bool = True  # shown and required; inactive drafts wait for their audience


REGISTRY: tuple[Entry, ...] = (
    Entry("terms", "terms.md", requires_agreement=True),
    Entry("privacy", "privacy.md", requires_agreement=True),
    Entry("acceptable-use", "acceptable-use.md", requires_agreement=False),  # in the terms
    Entry("storage", "storage.md", requires_agreement=False),  # cookies and the like
    Entry("subprocessors", "subprocessors.md", requires_agreement=False),
    Entry(
        "children",
        "children.md",
        requires_agreement=True,
        audience=Audience.GUARDIANS,
        active=False,  # until accounts for children exist
    ),
)


@dataclass(frozen=True, slots=True)
class Document:
    kind: str
    title: str
    version: str
    agree_from: str
    requires_agreement: bool
    audience: Audience
    active: bool
    text: str  # Markdown, with {{placeholders}} still in it
    digest: str  # sha256 of the file, recorded with each agreement

    def accepts(self, agreed_version: str) -> bool:
        """An agreement to this version still counts (versions are ISO dates, which sort)."""
        return agreed_version >= self.agree_from

    def rendered(self, settings: Settings) -> str:
        """The text with the app's own details filled in."""
        return render(self.text, settings)


_HEADER = re.compile(r"\A---\n(?P<header>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


def parse(kind: str, raw: str, entry: Entry) -> Document:
    match = _HEADER.match(raw.replace("\r\n", "\n"))
    if match is None:
        raise ValueError(f"{kind}: missing its --- header ---")
    fields = dict(line.split(":", 1) for line in match.group("header").splitlines() if ":" in line)
    header = {k.strip(): v.strip() for k, v in fields.items()}
    for name in ("title", "version", "agree_from"):
        if not header.get(name):
            raise ValueError(f"{kind}: the header needs {name}")
    if header["agree_from"] > header["version"]:
        raise ValueError(f"{kind}: agree_from is after version")
    return Document(
        kind=kind,
        title=header["title"],
        version=header["version"],
        agree_from=header["agree_from"],
        requires_agreement=entry.requires_agreement,
        audience=entry.audience,
        active=entry.active,
        text=match.group("body").strip() + "\n",
        digest=hashlib.sha256(raw.encode()).hexdigest(),
    )


@lru_cache
def documents() -> tuple[Document, ...]:
    """Every document, read once (they change only with a deploy)."""
    return tuple(parse(e.kind, (TEXTS / e.file).read_text("utf-8"), e) for e in REGISTRY)


def document(kind: str) -> Document | None:
    return next((d for d in documents() if d.kind == kind), None)


def to_agree(audience: Audience = Audience.EVERYONE) -> tuple[Document, ...]:
    """The documents someone in this audience must have agreed to."""
    return tuple(
        d for d in documents() if d.active and d.requires_agreement and d.audience is audience
    )


_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def render(text: str, settings: Settings) -> str:
    values = {
        "app_name": settings.app_name,
        # Whom the terms are with: the company that builds and pays for the app. Changing it
        # is a material change to the terms (a new version and agree_from).
        "operator": OPERATOR,
        "privacy_email": settings.privacy_email,
        "legal_email": settings.legal_email,
        "governing_law": settings.governing_law,
    }
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)
