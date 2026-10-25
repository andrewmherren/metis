import asyncio
import logging
import threading
import time
import traceback
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime

from fastapi import FastAPI, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import audit
from app.accounts import Unauthorized
from app.accounts.features import FeatureOff
from app.accounts.invites import AccountLocked, NotInvited
from app.accounts.two_step import TwoStepFailed
from app.accounts.usage import SpendLimitReached
from app.accounts.verification import VerificationFailed
from app.admin import NotAdmin
from app.analytics.activity import purge_old_activity, record_release
from app.api import account, activity, admin, client, internal, legal, wording
from app.api.deps import get_runtime, get_write_limit, startup_job_runner
from app.api.limits import Busy, FailureLimit, client_address
from app.api.routes import router
from app.audit.context import AuditContext, bind, use
from app.audit.retention import purge_expired, purge_idle_anonymous, purge_security_events
from app.config import ConfigError, get_settings
from app.db import database_is_reachable, session_factory
from app.errors import AppError, ErrorCode
from app.learning import (
    Conflict,
    InvalidInput,
    LimitReached,
    NotFound,
    resume_interrupted_generation,
)
from app.learning.jobs import Job, JobKind
from app.legal.agreements import AgreementNeeded, StaleVersion
from app.llm import LLMError, LLMRefusalError
from app.privacy.guard import PersonalInfoFound

logger = logging.getLogger(__name__)

# The app's own log lines (security events, purges, warnings) at INFO, beside uvicorn's.
# In production they go to CloudWatch, where alarms watch for admin changes (review S24).
_app_log = logging.getLogger("app")
if not _app_log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    _app_log.addHandler(_handler)
    _app_log.setLevel(logging.INFO)

PURGE_EVERY_SECONDS = 6 * 60 * 60
_BAD_TOKENS = FailureLimit(per_minute=10)  # rejected sign-in tokens per address (S21)


def _purge() -> None:
    settings, now = get_runtime().current(session_factory()), datetime.now(UTC)
    with session_factory()() as session:
        events = purge_expired(session, settings.audit_retention_days, now)
        security = purge_security_events(session, settings.security_retention_days, now)
        learners = purge_idle_anonymous(session, settings.anonymous_retention_days, now)
        days = purge_old_activity(session, settings.activity_retention_days, now)
    if events or security or learners or days:
        logger.info(
            "Purged %d audit events, %d security events, %d idle anonymous learners, "
            "%d days of activity",
            events,
            security,
            learners,
            days,
        )


def _record_release() -> None:
    """The first start of this build, for the engagement charts' release markers (D70)."""
    try:
        with session_factory()() as session:
            if record_release(session, get_settings().app_version, datetime.now(UTC)):
                logger.info("Release %s recorded", get_settings().app_version)
    except Exception:
        logger.exception("Recording the release failed")


def _resume_interrupted_generation(started: datetime) -> None:
    """Maps a previous run left half drawn (a deploy, a crash, a reload) are drawn again from
    the start, in the background (TECH_SPEC D31, D66)."""
    try:
        with session_factory()() as session:
            ids = resume_interrupted_generation(session, started)
        if not ids:
            return
        logger.info("Drawing %d interrupted map(s) again", len(ids))
        runner = startup_job_runner()
        for curriculum_id in ids:  # side by side, as when they were first asked for
            job = Job(JobKind.GENERATE_MAP, curriculum_id, None)
            threading.Thread(target=runner.run, args=(job,), daemon=True).start()
    except Exception:
        logger.exception("Resuming interrupted map generation failed")


async def _purge_periodically() -> None:
    while True:
        with suppress(Exception):
            await run_in_threadpool(_purge)
        await asyncio.sleep(PURGE_EVERY_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()  # fail fast on bad configuration
    # How much is recorded is each learner's setting (D27); outside a learner's request, off.
    audit.configure(audit.DatabaseSink(session_factory()), audit.AuditLevel.OFF)
    resumer = asyncio.create_task(
        run_in_threadpool(_resume_interrupted_generation, datetime.now(UTC))
    )
    purger = asyncio.create_task(_purge_periodically())
    await run_in_threadpool(_record_release)
    yield
    purger.cancel()
    resumer.cancel()


_settings = get_settings()
# The interactive docs and schema are for development (the frontend's types are generated
# from them); in production they'd only map the API for attackers (review S3).
_dev = not _settings.is_prod
app = FastAPI(
    title=f"{_settings.app_name} API",
    lifespan=lifespan,
    docs_url="/docs" if _dev else None,
    redoc_url="/redoc" if _dev else None,
    openapi_url="/openapi.json" if _dev else None,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_settings.hosts or ["*"])
app.include_router(router)
app.include_router(client.router)
app.include_router(account.router)
app.include_router(admin.router)
app.include_router(internal.router)
app.include_router(legal.router)
app.include_router(activity.router)


# On every API response (review S3). The API only returns JSON, so its policy forbids
# everything; the web app's own Content-Security-Policy is set where it's served (CloudFront
# in Stage 2), since it must name the sign-in provider. HSTS only over HTTPS.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
}
_HSTS = "max-age=31536000; includeSubDomains"


@app.middleware("http")
async def audit_requests(request: Request, call_next):
    """Tag everything a request does with one id; record state-changing calls."""
    request_id = str(uuid.uuid4())
    started = time.perf_counter()
    writing = request.url.path.startswith("/api/") and request.method not in _READS
    if writing and _too_large(request):
        return _error(status.HTTP_413_CONTENT_TOO_LARGE, ErrorCode.TOO_LARGE)
    address = client_address(request)
    if writing and not get_write_limit().allow(address):
        return _error(status.HTTP_429_TOO_MANY_REQUESTS, ErrorCode.RATE_LIMITED)
    # Made-up tokens cost a key lookup and a security-log write each: past a few rejections
    # an address's token-carrying requests are refused for a while, reads included (S21).
    has_token = "authorization" in request.headers
    if has_token and not _BAD_TOKENS.allowed(address):
        return _error(status.HTTP_429_TOO_MANY_REQUESTS, ErrorCode.RATE_LIMITED)
    with bind(request_id=request_id) as ctx:
        # Kept on the request too: the 500 handler runs outside this block (review B2).
        request.state.audit = ctx
        response = await call_next(request)
        if has_token and response.status_code == status.HTTP_401_UNAUTHORIZED:
            _BAD_TOKENS.failed(address)
        if writing:
            audit.record(
                audit.Kind.REQUEST,
                f"{request.method} {request.url.path} → {response.status_code}",
                data={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                },
                duration_ms=round((time.perf_counter() - started) * 1000),
            )
    response.headers["X-Request-ID"] = request_id
    return response


# Registered after audit_requests, so it wraps it: its early 413 and 429 responses get the
# headers too (review S28).
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/docs") or request.url.path == "/openapi.json":
        return response  # the dev docs page needs its own scripts
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if get_settings().cookie_secure:
        response.headers.setdefault("Strict-Transport-Security", _HSTS)
    return response


_READS = frozenset({"GET", "HEAD", "OPTIONS"})
MAX_BODY_BYTES = 64 * 1024  # the longest answer is 4,000 characters (review S8)


def _too_large(request: Request) -> bool:
    """Bodies must say their length, and stay under the cap. (Browsers always send a
    Content-Length for these JSON requests; at deploy time the proxy enforces it too.)"""
    length = request.headers.get("content-length")
    if length is None:
        return request.headers.get("transfer-encoding", "").lower() == "chunked"
    return not length.isdigit() or int(length) > MAX_BODY_BYTES


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "database": "ok" if database_is_reachable() else "unreachable",
        # e2e tests refuse to run unless this is "fake"; production doesn't say (S28).
        **({} if get_settings().is_prod else {"llm": get_settings().llm_provider}),
    }


def _contact_email() -> str:
    """SUPPORT_EMAIL or ADMIN_EMAIL for error sentences; never fails (errors must still go out)."""
    try:
        return get_runtime().latest().contact_email
    except Exception:
        return ""


def _error(
    status_code: int, code: ErrorCode, params: dict | None = None, **extra: object
) -> JSONResponse:
    """The learner-facing sentence for a code, plus the code for clients to act on."""
    # With the security headers itself: the 500 handler runs outside every middleware.
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": wording.error(
                code, {"contact": wording.contact(_contact_email()), **(params or {})}
            ),
            "code": code.value,
            **extra,
        },
        headers=_SECURITY_HEADERS,
    )


def _audit_error(request: Request, exc: Exception, code: int) -> None:
    ctx = getattr(request.state, "audit", None) or AuditContext()
    with use(ctx):
        audit.record(
            audit.Kind.ERROR,
            f"{type(exc).__name__} on {request.method} {request.url.path} → {code}",
            data={
                "error": type(exc).__name__,
                "status": code,
                "method": request.method,
                "path": request.url.path,
            },
            sensitive={"message": str(exc), "traceback": traceback.format_exc()},
        )


# Domain errors carry their own code; the status comes from their class.
_APP_ERRORS: list[tuple[type[AppError], int]] = [
    (NotFound, status.HTTP_404_NOT_FOUND),
    (Unauthorized, status.HTTP_401_UNAUTHORIZED),
    (VerificationFailed, status.HTTP_400_BAD_REQUEST),
    (TwoStepFailed, status.HTTP_400_BAD_REQUEST),
    (LimitReached, status.HTTP_403_FORBIDDEN),
    (NotInvited, status.HTTP_403_FORBIDDEN),
    (FeatureOff, status.HTTP_403_FORBIDDEN),
    (AccountLocked, status.HTTP_403_FORBIDDEN),
    (AgreementNeeded, status.HTTP_403_FORBIDDEN),
    (StaleVersion, status.HTTP_409_CONFLICT),
    (NotAdmin, status.HTTP_403_FORBIDDEN),
    (SpendLimitReached, status.HTTP_429_TOO_MANY_REQUESTS),
    (Busy, status.HTTP_429_TOO_MANY_REQUESTS),
    (Conflict, status.HTTP_409_CONFLICT),
    (InvalidInput, status.HTTP_422_UNPROCESSABLE_CONTENT),
]

for _exc_type, _status in _APP_ERRORS:

    def _app_error(request: Request, exc: Exception, code=_status) -> JSONResponse:
        assert isinstance(exc, AppError)
        return _error(code, exc.code, exc.params)

    app.add_exception_handler(_exc_type, _app_error)


@app.exception_handler(PersonalInfoFound)
def _personal_info(request: Request, exc: Exception) -> JSONResponse:
    """What was found and the text without it, for the browser to ask the learner (D62).
    The text is the learner's own, going back to them; it's never logged."""
    assert isinstance(exc, PersonalInfoFound)
    return _error(status.HTTP_409_CONFLICT, exc.code, found=exc.found)


# Service errors: a fixed code each. Their text (provider errors, setting names) only goes
# to the log and the audit trail, never to the browser (review S6).
_SERVICE_ERRORS: list[tuple[type[Exception], int, ErrorCode]] = [
    (ConfigError, status.HTTP_503_SERVICE_UNAVAILABLE, ErrorCode.MISCONFIGURED),
    (LLMRefusalError, status.HTTP_502_BAD_GATEWAY, ErrorCode.AI_DECLINED),
    (LLMError, status.HTTP_502_BAD_GATEWAY, ErrorCode.AI_FAILED),
]

for _exc_type, _status, _code in _SERVICE_ERRORS:

    def _service_error(request: Request, exc: Exception, http=_status, code=_code) -> JSONResponse:
        logger.warning("%s on %s: %s", type(exc).__name__, request.url.path, exc)
        _audit_error(request, exc, http)
        return _error(http, code)

    app.add_exception_handler(_exc_type, _service_error)


@app.exception_handler(Exception)
def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s", request.url.path)
    _audit_error(request, exc, status.HTTP_500_INTERNAL_SERVER_ERROR)
    return _error(status.HTTP_500_INTERNAL_SERVER_ERROR, ErrorCode.INTERNAL)
