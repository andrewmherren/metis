"""Fixes from the AWS security review (docs/reviews/2026-10-18-aws-security-review.md)."""

import uuid
from datetime import timedelta

import jwt
import pytest
from jwt.algorithms import RSAAlgorithm

from app.accounts import OidcIdentityProvider, PlanLimits
from app.accounts.two_step import CognitoTwoStep, Enrollment, TwoStepFailed
from app.api.deps import get_runtime, get_settings, get_two_step
from app.api.limits import limit_key
from app.domain import LearnerKind
from app.errors import ErrorCode
from app.main import app
from app.models import AuditEventRow

from .identity import CLIENT, ISSUER, KEY, token
from .test_admin import admin  # noqa: F401 (fixture)
from .test_learning_flow import create

# --- S18: admin tools need two-step sign-in ---


class FakeTwoStep:
    available = True

    def __init__(self, enrolled: bool) -> None:
        self.is_enrolled = enrolled
        self.codes: list[str] = []

    def enrolled(self, learner_id, token):
        return self.is_enrolled

    def start(self, token, label, issuer):
        return Enrollment("SECRET", f"otpauth://totp/{issuer}:{label}?secret=SECRET")

    def confirm(self, learner_id, token, code):
        if code != "123456":
            raise TwoStepFailed(ErrorCode.MFA_CODE_WRONG)
        self.codes.append(code)
        self.is_enrolled = True


@pytest.fixture
def two_step():
    fake = FakeTwoStep(enrolled=False)
    app.dependency_overrides[get_two_step] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_two_step, None)


def test_admin_tools_need_an_authenticator_app(admin, two_step):  # noqa: F811
    refused = admin.get("/api/admin/settings")
    assert refused.status_code == 403 and refused.json()["code"] == "admin_needs_mfa"

    assert admin.get("/api/me/two-step").json() == {"available": True, "enrolled": False}
    started = admin.post("/api/me/two-step").json()
    assert started["secret"] == "SECRET" and started["uri"].startswith("otpauth://totp/")
    wrong = admin.post("/api/me/two-step/confirm", json={"code": "000000"})
    assert wrong.status_code == 400 and wrong.json()["code"] == "mfa_code_wrong"
    assert admin.post("/api/me/two-step/confirm", json={"code": "123456"}).status_code == 200

    assert admin.get("/api/admin/settings").status_code == 200


def test_cognito_two_step_asks_cognito_and_remembers_a_while():
    calls, now = [], [0.0]

    def call(operation, body):
        calls.append(operation)
        if operation == "GetUser":
            return {"UserMFASettingList": ["SOFTWARE_TOKEN_MFA"]}
        if operation == "AssociateSoftwareToken":
            return {"SecretCode": "ABC"}
        if operation == "VerifySoftwareToken":
            return {"Status": "SUCCESS" if body["UserCode"] == "123456" else "ERROR"}
        return {}

    cognito = CognitoTwoStep(call, clock=lambda: now[0])
    learner = uuid.uuid4()
    assert cognito.enrolled(learner, "t") and cognito.enrolled(learner, "t")
    assert calls.count("GetUser") == 1  # remembered
    now[0] += 3600
    cognito.enrolled(learner, "t")
    assert calls.count("GetUser") == 2

    assert cognito.start("t", "me@example.test", "Tutor").uri == (
        "otpauth://totp/Tutor:me%40example.test?secret=ABC&issuer=Tutor"
    )
    with pytest.raises(TwoStepFailed):
        cognito.confirm(learner, "t", "000000")
    cognito.confirm(learner, "t", "123456")
    assert calls[-1] == "SetUserMFAPreference"


# --- S18: the stored model key only goes where the infrastructure says ---


def test_the_model_host_is_not_a_dashboard_setting(admin):  # noqa: F811
    refused = admin.put(
        "/api/admin/settings", json={"changes": {"openai_base_url": "https://evil.test/v1"}}
    )
    assert refused.status_code == 422 and refused.json()["code"] == "bad_setting"


# --- S20: one actor can't use up everyone's budget ---


def test_anonymous_learners_share_a_budget_accounts_keep_working():
    limits = PlanLimits(anonymous_budget_usd=5.0)
    anonymous = limits.may_call_model(LearnerKind.ANONYMOUS, "free", 0.0, 6.0, 5.0)
    assert not anonymous.allowed and anonymous.code is ErrorCode.ANONYMOUS_BUDGET_REACHED
    assert limits.may_call_model(LearnerKind.ACCOUNT, "free", 0.0, 6.0, 5.0).allowed


def test_new_anonymous_learners_per_address_are_capped(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "new_learners_per_address_per_day", 2)
    get_runtime.cache_clear()
    for _ in range(2):
        create(client)
        client.cookies.clear()  # a new visitor each time, from the same address
    refused = client.post("/api/curricula", json={"topic": "one more"})
    assert refused.status_code == 403 and refused.json()["code"] == "too_many_new_learners"


def test_an_ipv6_connection_counts_as_its_64():
    assert limit_key("2001:db8:1:2:aaaa::1") == limit_key("2001:db8:1:2:ffff::9")
    assert limit_key("2001:db8:1:3::1") != limit_key("2001:db8:1:2::1")
    assert limit_key("198.51.100.7") == "198.51.100.7"


# --- S21: made-up tokens don't make every request fetch the provider's keys ---


class CountingJwks:
    def __init__(self) -> None:
        self.fetches = 0

    def get_jwk_set(self, refresh=False):
        self.fetches += 1
        return jwt.PyJWKSet.from_dict(
            {
                "keys": [
                    {
                        **RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True),
                        "kid": "real",
                        "use": "sig",
                        "alg": "RS256",
                    }
                ]
            }
        )


def test_unknown_signing_keys_are_looked_up_once_in_a_while():
    now = [0.0]
    provider = OidcIdentityProvider(ISSUER, CLIENT, "azp", "http://unused", clock=lambda: now[0])
    jwks = CountingJwks()
    provider._jwks = jwks  # type: ignore[assignment]  (no network in tests)

    assert provider.verify(_signed("real")).subject == "user-1"
    for _ in range(5):
        with pytest.raises(Exception, match="unknown signing key"):
            provider.verify(_signed("made-up"))
    assert jwks.fetches == 1  # one read; the made-up ones didn't trigger more
    now[0] += 600
    with pytest.raises(Exception, match="unknown signing key"):
        provider.verify(_signed("made-up"))
    assert jwks.fetches == 2


def _signed(kid: str) -> str:
    claims = jwt.decode(token(), options={"verify_signature": False})
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": kid})


# --- S26: a note's timeline shows only its sender's events ---


def test_a_note_without_a_map_shows_only_its_senders_events(admin, session, clock):  # noqa: F811
    admin.post("/api/feedback", json={"text": "odd", "page": "/", "context_level": "full"})
    [note] = admin.get("/api/admin/feedback").json()
    when = clock.now - timedelta(minutes=1)
    session.add_all(
        [
            AuditEventRow(
                occurred_at=when, kind="request", summary="mine", learner_id=note["learner_id"]
            ),
            AuditEventRow(
                occurred_at=when, kind="request", summary="theirs", learner_id=uuid.uuid4()
            ),
        ]
    )
    session.flush()
    timeline = admin.get(f"/api/admin/feedback/{note['id']}/timeline").json()
    assert [e["summary"] for e in timeline] == ["mine"]


# --- S28 ---


def test_early_refusals_carry_the_security_headers(client):
    huge = client.post("/api/curricula", json={"topic": "x" * (70 * 1024)})
    assert huge.status_code == 413 and huge.headers["X-Content-Type-Options"] == "nosniff"


def test_production_health_doesnt_name_the_model_provider(client, monkeypatch):
    assert "llm" in client.get("/api/health").json()
    monkeypatch.setattr(get_settings(), "environment", "prod")
    assert "llm" not in client.get("/api/health").json()


def test_the_anonymous_cookie_is_host_only_over_https():
    from app.accounts import cookie_name

    assert cookie_name(secure=True) == "__Host-learner" and cookie_name(secure=False) == "learner"
