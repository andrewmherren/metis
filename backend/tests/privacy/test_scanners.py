"""Finding personal information (TECH_SPEC D62): the patterns, their cost on hostile input,
the deep check's mapping, and redaction."""

import re
import time

import pytest

from app.privacy.scanners import (
    MAX_SCAN,
    PATTERNS,
    ComprehendScanner,
    Finding,
    Kind,
    PatternScanner,
    redact,
    without_overlaps,
)

scanner = PatternScanner()


def kinds(text: str) -> list[str]:
    return [f.kind.value for f in scanner.scan(text)]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("write to john.doe@example.com.", ["email"]),
        ("call 555-123-4567.", ["phone"]),
        ("(555) 123-4567", ["phone"]),
        ("+44 20 7946 0958", ["phone"]),
        ("card 4111 1111 1111 1111", ["card"]),
        ("4111-1111-1111-1111", ["card"]),
        ("my ssn is 123-45-6789", ["government_id"]),
        ("GB82 WEST 1234 5698 7654 32", ["bank_account"]),
        ("from 8.8.8.8", ["ip_address"]),
        ("password: hunter2", ["login"]),
        ("my password is Summer2024!", ["login"]),
        ("my PIN is 1234", ["login"]),
        ("key sk-ant-api03-abcdefghijklmnopqrstuv", ["login"]),
        ("AKIAABCDEFGHIJKLMNOP", ["login"]),
        ("mail a@b.co then call +1 555 123 4567", ["email", "phone"]),
    ],
)
def test_it_finds_identifiers_with_a_fixed_shape(text, found):
    assert kinds(text) == found


@pytest.mark.parametrize(
    "text",
    [
        "2024-10-19",  # a date
        "100 200 300",  # numbers in an answer
        "3.14159 and 2.71828",
        "1234567890123456",  # a long number that fails the Luhn check
        "4111111111111112",
        "192.168.1.1 and 10.0.0.2",  # private addresses
        "the password is required.",  # a lesson about passwords
        "the pin is grounded",
        "Newton's second law: F = m * a",
        "GB00WEST12345698765432",  # fails the IBAN check
        "email me@",
    ],
)
def test_it_leaves_ordinary_answers_alone(text):
    assert kinds(text) == []


def test_the_specific_kind_wins_where_two_overlap():
    # A Social Security number looks like a phone number too; an IBAN holds digit runs.
    assert kinds("123-45-6789") == ["government_id"]
    assert kinds("000-12-3456") == ["phone"]  # never issued as one, so it's only a phone
    found = [Finding(Kind.PHONE, 0, 10), Finding(Kind.CARD, 2, 18), Finding(Kind.EMAIL, 20, 30)]
    assert without_overlaps(found) == [Finding(Kind.CARD, 2, 18), Finding(Kind.EMAIL, 20, 30)]


def test_redacting_keeps_the_rest_of_the_text():
    text = "I'm at jo@example.com, password: hunter2. Call 555-123-4567."
    assert redact(text, scanner.scan(text)) == (
        "I'm at [email], password: [password]. Call [phone number]."
    )


# --- regular-expression denial of service (the rules in the module docstring) ---


def _unbounded(pattern: str) -> list[str]:
    """The repeats in a pattern with no upper bound (*, +, {n,}). re._parser is private,
    but it's the parser re itself uses, so it sees the pattern exactly as matching does."""
    from re import _constants as c  # type: ignore[attr-defined]
    from re import _parser  # type: ignore[attr-defined]

    found: list[str] = []

    def walk(items) -> None:
        for op, av in items:
            if op in (c.MAX_REPEAT, c.MIN_REPEAT, c.POSSESSIVE_REPEAT):
                low, high, sub = av
                if high == c.MAXREPEAT:
                    found.append(f"{op} {low},")
                walk(sub)
            elif op in (c.SUBPATTERN, c.ATOMIC_GROUP):
                walk(av[-1])
            elif op in (c.ASSERT, c.ASSERT_NOT):
                walk(av[1])
            elif op is c.BRANCH:
                for branch in av[1]:
                    walk(branch)

    walk(_parser.parse(pattern))
    return found


@pytest.mark.parametrize("pattern", PATTERNS, ids=lambda p: p.kind.value)
def test_every_repeat_is_bounded(pattern):
    assert _unbounded(pattern.regex.pattern) == []


def test_the_bound_check_catches_an_unbounded_repeat():
    assert _unbounded(r"(a+)+$") and _unbounded(r"x{2,}") and not _unbounded(r"x{2,5}")


# Strings built to make a backtracking pattern retry at every position: long runs of each
# pattern's own characters with the one thing it needs to finish missing or misplaced.
HOSTILE = [
    "a" * 8000,
    "a." * 4000,
    "a@" + "b." * 3999,
    "a@" + ("b" * 63 + ".") * 120,
    "@" * 8000,
    "1" * 8000,
    "1 " * 4000,
    "1-" * 4000,
    "1." * 4000,
    "+1 " * 2666,
    "(55) " * 1600,
    "GB82" + " A1" * 2665,
    "password: " * 800,
    "password is a1" * 571,
    "sk-" + "a-" * 3998,
    re.sub(r"\s", "", "4111 " * 1600),
]


@pytest.mark.parametrize("text", HOSTILE, ids=range(len(HOSTILE)))
def test_hostile_input_scans_in_linear_time(text):
    started = time.perf_counter()
    scanner.scan(text)
    assert time.perf_counter() - started < 0.25  # about 2 ms each on the dev machine


def test_text_past_the_cap_isnt_scanned():
    assert kinds("x" * MAX_SCAN + " jo@example.com") == []


# --- layer 2: Amazon Comprehend ---


class FakeComprehend:
    def __init__(self, entities=None, fails=False):
        self.entities, self.fails, self.calls = entities or [], fails, []

    def detect_pii_entities(self, Text, LanguageCode):  # noqa: N803 (boto3's names)
        self.calls.append((Text, LanguageCode))
        if self.fails:
            raise TimeoutError
        return {"Entities": self.entities}


def entity(kind, start, end, score=0.99):
    return {"Type": kind, "BeginOffset": start, "EndOffset": end, "Score": score}


def test_comprehend_finds_are_mapped_to_our_kinds():
    client = FakeComprehend(
        [
            entity("NAME", 0, 4),
            entity("UK_NATIONAL_INSURANCE_NUMBER", 10, 19),
            entity("DATE_TIME", 20, 24),  # too common in lessons to warn about
            entity("ADDRESS", 30, 40, score=0.5),  # not sure enough
        ]
    )
    assert ComprehendScanner(client).scan("x" * 50) == [
        Finding(Kind.NAME, 0, 4),
        Finding(Kind.GOVERNMENT_ID, 10, 19),
    ]
    assert client.calls == [("x" * 50, "en")]


def test_comprehend_failing_lets_the_text_through():
    assert ComprehendScanner(FakeComprehend(fails=True)).scan("Jo Smith") == []


def test_blank_text_isnt_sent_to_comprehend():
    client = FakeComprehend()
    assert ComprehendScanner(client).scan("   ") == []
    assert client.calls == []


# --- building the scanners from settings ---


def test_the_deep_check_gets_its_region_from_settings(monkeypatch):
    from app.config import get_settings
    from app.privacy.guard import build_scanners

    monkeypatch.delenv("AWS_PROFILE", raising=False)  # a developer's profile isn't in here

    settings = get_settings().model_copy(
        update={"personal_info_deep_check": "comprehend", "aws_region": "eu-west-1"}
    )
    deep = build_scanners(settings).deep
    assert isinstance(deep, ComprehendScanner)
    assert deep._client.meta.region_name == "eu-west-1"


def test_a_deep_check_that_cant_start_never_stops_a_message():
    # No region: boto3 can't build the client. Sending must still work, without layer 2.
    from app.config import get_settings
    from app.privacy.guard import build_scanners
    from app.privacy.scanners import NoScanner

    settings = get_settings().model_copy(
        update={"personal_info_deep_check": "comprehend", "aws_region": ""}
    )
    scanners = build_scanners(settings)
    assert isinstance(scanners.deep, NoScanner)
    assert isinstance(scanners.basic, PatternScanner)
