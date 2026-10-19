"""Finding personal information in what a learner is about to send (TECH_SPEC D62).

Two layers, each behind the same small interface so either can be swapped on its own:
- **Layer 1, patterns** (`PatternScanner`): hard identifiers with a fixed shape. Emails,
  phone numbers, card numbers, US Social Security numbers, public IP addresses, IBANs,
  passwords and API keys. Free and instant; on for everyone.
- **Layer 2, a deep check** (`ComprehendScanner`): names, addresses and the identifiers no
  pattern catches, found by Amazon Comprehend. Paid per call; behind a feature flag (D56).

A scanner only reports what it found and where. What happens next (the learner chooses to
cancel, send without it, or send anyway) is `app.privacy.guard`'s job.

**Regular expressions and denial of service.** Python's `re` backtracks, so a pattern like
`(a+)+$` can take exponential time on a crafted string. Every pattern here follows three
rules, and tests/privacy time each one on adversarial input:
1. every quantifier is bounded (`{1,64}`, never `*`, `+` or `{n,}`), so the work at each
   starting position has a fixed ceiling;
2. no quantified group can match the same text two ways (no nested or overlapping
   repetition), and where a run can't need to give anything back it's possessive (`{1,64}+`);
3. a lookbehind stops a match starting in the middle of a run it could have started at the
   beginning of, so a long run is scanned once, not once per character.
Checks that need arithmetic (Luhn for cards, mod 97 for IBANs, which IP addresses are
public) run in Python on the few matches, never in the pattern. And no text over
`MAX_SCAN` characters is scanned past that point (requests are capped well below it).
"""

import ipaddress
import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

logger = logging.getLogger(__name__)

MAX_SCAN = 20_000  # characters; the API's text fields are capped at 8,000


class Kind(StrEnum):
    """What was found, in categories the learner can understand."""

    EMAIL = "email"
    PHONE = "phone"
    CARD = "card"  # a payment card number
    GOVERNMENT_ID = "government_id"  # SSN, passport, driver's licence and the like
    BANK_ACCOUNT = "bank_account"
    IP_ADDRESS = "ip_address"
    LOGIN = "login"  # a password, PIN or access key
    NAME = "name"
    ADDRESS = "address"


# How a removed item reads in the text that's sent instead.
PLACEHOLDERS: dict[Kind, str] = {
    Kind.EMAIL: "[email]",
    Kind.PHONE: "[phone number]",
    Kind.CARD: "[card number]",
    Kind.GOVERNMENT_ID: "[ID number]",
    Kind.BANK_ACCOUNT: "[bank account]",
    Kind.IP_ADDRESS: "[IP address]",
    Kind.LOGIN: "[password]",
    Kind.NAME: "[name]",
    Kind.ADDRESS: "[address]",
}


@dataclass(frozen=True, slots=True)
class Finding:
    kind: Kind
    start: int  # character offsets into the scanned text
    end: int

    def text_in(self, text: str) -> str:
        return text[self.start : self.end]


class Scanner(Protocol):
    """Finds personal information in text. Implementations never raise for bad input: a
    scanner that can't run (the service is down) logs it and finds nothing, since the check
    is a courtesy to the learner, not a security boundary."""

    def scan(self, text: str) -> list[Finding]: ...


class NoScanner:
    def scan(self, text: str) -> list[Finding]:
        return []


# --- layer 1: patterns ---


@dataclass(frozen=True, slots=True)
class Pattern:
    kind: Kind
    regex: re.Pattern[str]
    valid: Callable[[str], bool] = lambda _: True  # checked on each match, in Python


def _digits(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


def _luhn(text: str) -> bool:
    digits = _digits(text)
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _phone(text: str) -> bool:
    """9 to 15 digits; without a country code, ending in a group of four (so "100 200 300"
    in a math answer isn't a phone number)."""
    last = re.split(r"[ .-]", text)[-1]
    return 9 <= len(_digits(text)) <= 15 and (text.startswith("+") or len(last) == 4)


def _iban(text: str) -> bool:
    compact = text.replace(" ", "")
    if not 15 <= len(compact) <= 34:
        return False
    moved = compact[4:] + compact[:4]
    return int("".join(str(int(ch, 36)) for ch in moved)) % 97 == 1


def _secret_like(match: str) -> bool:
    """The value after "password is" or "password:" has a digit or symbol in it."""
    value = re.split(r"[\s:=]", match)[-1].rstrip(".!?)'\"")
    return any(not ch.isalpha() for ch in value)


def _public_ip(text: str) -> bool:
    try:
        return ipaddress.ip_address(text).is_global  # not 10.x, 192.168.x, 127.x, ...
    except ValueError:
        return False


PATTERNS: tuple[Pattern, ...] = (
    Pattern(
        Kind.EMAIL,
        re.compile(
            r"(?<![\w.%+-])[\w.%+-]{1,64}+@(?:[A-Za-z0-9-]{1,63}+\.){1,8}[A-Za-z]{2,24}+(?![\w-])"
        ),
    ),
    # A number laid out like one: a + country code, or separators between groups. A bare
    # run of digits isn't flagged: in a tutor it's far more often an answer.
    Pattern(
        Kind.PHONE,
        re.compile(
            r"(?<![\w+.-])(?:\+\d{1,3}+[ .-]?+)?(?:\(\d{2,5}+\)[ .-]?+|\d{2,5}+[ .-])"
            r"\d{2,4}+[ .-]\d{3,4}+(?![\w-]|\.\d)"
        ),
        _phone,
    ),
    Pattern(Kind.CARD, re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])"), _luhn),
    Pattern(  # US Social Security number, dashed; never issued: 000, 666, 9xx, 00, 0000
        Kind.GOVERNMENT_ID,
        re.compile(r"(?<![\d-])(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])"),
    ),
    Pattern(
        Kind.BANK_ACCOUNT,
        re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}(?![A-Z0-9])"),
        _iban,
    ),
    Pattern(
        Kind.IP_ADDRESS,
        re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
        _public_ip,
    ),
    Pattern(  # "password: hunter2"; not "the password is required" (no digit or symbol)
        Kind.LOGIN,
        re.compile(
            r"(?i)(?<!\w)(?:password|passwd|passcode)(?: is|:|=)[ \t]{0,3}+"
            r"(?P<secret>[^\s,;]{3,63}[^\s,;.!?)'\"])"  # a sentence's last stop isn't in it
        ),
        _secret_like,
    ),
    Pattern(  # "my PIN is 1234"
        Kind.LOGIN,
        re.compile(r"(?i)(?<!\w)pin(?: is|:|=)[ \t]{0,3}+(?P<secret>\d{4,8}+)(?!\d)"),
    ),
    Pattern(  # API keys with a recognizable prefix: AWS, Anthropic, OpenAI, GitHub
        Kind.LOGIN,
        re.compile(
            r"(?<![\w-])(?:AKIA[0-9A-Z]{16}|sk-[\w-]{20,200}+|gh[pousr]_\w{30,255}+)(?![\w-])"
        ),
    ),
)


class PatternScanner:
    """Layer 1: fixed-shape identifiers, by regular expression (see the module docstring)."""

    def __init__(self, patterns: Sequence[Pattern] = PATTERNS) -> None:
        self._patterns = patterns

    def scan(self, text: str) -> list[Finding]:
        text = text[:MAX_SCAN]
        return without_overlaps(
            # A pattern with a "secret" group marks only that part ("password: [password]").
            Finding(p.kind, *m.span("secret" if "secret" in p.regex.groupindex else 0))
            for p in self._patterns
            for m in p.regex.finditer(text)
            if p.valid(m.group())
        )


# --- layer 2: Amazon Comprehend ---

# Comprehend's entity types (DetectPiiEntities), in our categories. Types left out are too
# common in lessons to be worth a warning: dates, ages, URLs.
COMPREHEND_KINDS: dict[str, Kind] = {
    "NAME": Kind.NAME,
    "ADDRESS": Kind.ADDRESS,
    "EMAIL": Kind.EMAIL,
    "PHONE": Kind.PHONE,
    "CREDIT_DEBIT_NUMBER": Kind.CARD,
    "CREDIT_DEBIT_CVV": Kind.CARD,
    "CREDIT_DEBIT_EXPIRY": Kind.CARD,
    "SSN": Kind.GOVERNMENT_ID,
    "PASSPORT_NUMBER": Kind.GOVERNMENT_ID,
    "DRIVER_ID": Kind.GOVERNMENT_ID,
    "IN_AADHAAR": Kind.GOVERNMENT_ID,
    "IN_PERMANENT_ACCOUNT_NUMBER": Kind.GOVERNMENT_ID,
    "IN_NREGA": Kind.GOVERNMENT_ID,
    "IN_VOTER_NUMBER": Kind.GOVERNMENT_ID,
    "UK_NATIONAL_INSURANCE_NUMBER": Kind.GOVERNMENT_ID,
    "UK_NATIONAL_HEALTH_SERVICE_NUMBER": Kind.GOVERNMENT_ID,
    "UK_UNIQUE_TAXPAYER_REFERENCE_NUMBER": Kind.GOVERNMENT_ID,
    "CA_SOCIAL_INSURANCE_NUMBER": Kind.GOVERNMENT_ID,
    "CA_HEALTH_NUMBER": Kind.GOVERNMENT_ID,
    "INTERNATIONAL_BANK_ACCOUNT_NUMBER": Kind.BANK_ACCOUNT,
    "BANK_ACCOUNT_NUMBER": Kind.BANK_ACCOUNT,
    "BANK_ROUTING": Kind.BANK_ACCOUNT,
    "SWIFT_CODE": Kind.BANK_ACCOUNT,
    "IP_ADDRESS": Kind.IP_ADDRESS,
    "PASSWORD": Kind.LOGIN,
    "PIN": Kind.LOGIN,
    "AWS_ACCESS_KEY": Kind.LOGIN,
    "AWS_SECRET_KEY": Kind.LOGIN,
}
MIN_SCORE = 0.8  # Comprehend's confidence; below it the warning is more noise than help


class ComprehendScanner:
    """Layer 2: Amazon Comprehend's PII detection (English). One call per check, priced per
    100 characters with a 300-character minimum; the text stays in our AWS account's region.
    Fails open: if Comprehend can't be reached, the message goes without the deep check."""

    def __init__(self, client: Any, min_score: float = MIN_SCORE) -> None:
        self._client, self._min_score = client, min_score

    def scan(self, text: str) -> list[Finding]:
        text = text[:MAX_SCAN]
        if not text.strip():
            return []
        try:
            entities = self._client.detect_pii_entities(Text=text, LanguageCode="en")["Entities"]
        except Exception as exc:  # noqa: BLE001 (any failure: go without the deep check)
            logger.warning("deep personal-info check failed: %s", type(exc).__name__)
            return []
        return [
            Finding(COMPREHEND_KINDS[e["Type"]], e["BeginOffset"], e["EndOffset"])
            for e in entities
            if e.get("Type") in COMPREHEND_KINDS and e.get("Score", 0) >= self._min_score
        ]


def comprehend_scanner(region: str) -> ComprehendScanner:
    """The region is passed explicitly: boto3 reads AWS_DEFAULT_REGION, not AWS_REGION."""
    import boto3  # only on AWS; credentials come from the task role
    from botocore.config import Config

    config = Config(connect_timeout=2, read_timeout=3, retries={"max_attempts": 1})
    return ComprehendScanner(boto3.client("comprehend", region_name=region, config=config))


# Where two findings overlap, the more specific kind wins: "123-45-6789" also looks like a
# phone number, and an IBAN holds runs of digits that do too.
PRIORITY: tuple[Kind, ...] = (
    Kind.CARD,
    Kind.GOVERNMENT_ID,
    Kind.BANK_ACCOUNT,
    Kind.LOGIN,
    Kind.EMAIL,
    Kind.IP_ADDRESS,
    Kind.PHONE,
    Kind.ADDRESS,
    Kind.NAME,
)


def without_overlaps(findings: Iterable[Finding]) -> list[Finding]:
    """No two overlapping, in text order: the more specific kind wins, then the longer."""
    kept: list[Finding] = []
    for f in sorted(findings, key=lambda f: (PRIORITY.index(f.kind), f.start - f.end)):
        if all(f.end <= k.start or f.start >= k.end for k in kept):
            kept.append(f)
    return sorted(kept, key=lambda f: f.start)


def redact(text: str, findings: Iterable[Finding]) -> str:
    """The text with each finding replaced by its placeholder, e.g. "[email]"."""
    parts, at = [], 0
    for f in without_overlaps(findings):
        parts += [text[at : f.start], PLACEHOLDERS[f.kind]]
        at = f.end
    parts.append(text[at:])
    return "".join(parts)
