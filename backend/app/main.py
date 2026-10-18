import asyncio
import logging
import time
import traceback
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime

from fastapi import FastAPI, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app import audit
from app.accounts import Unauthorized
from app.accounts.usage import SpendLimitReached
from app.api import account, client
from app.api.deps import get_write_limit
from app.api.limits import Busy
from app.api.routes import router
from app.audit.context import AuditContext, bind, use
from app.audit.retention import purge_expired
from app.config import ConfigError, get_settings
from app.db import database_is_reachable, session_factory
from app.learning import Conflict, InvalidInput, LimitReached, NotFound, fail_stale_generation
from app.llm import LLMError, LLMRefusalError

logger = logging.getLogger(__name__)

PURGE_EVERY_SECONDS = 6 * 60 * 60


def _purge() -> None:
    with session_factory()() as session:
        removed = purge_expired(session, get_settings().audit_retention_days, datetime.now(UTC))
    if removed:
        logger.info("Purged %d expired audit events", removed)


def _fail_interrupted_generation() -> None:
    """Maps left "generating" by a previous run (a crash or a reload) are failed, not stuck
    (code review #5)."""
    with suppress(Exception), session_factory()() as session:
        if failed := fail_stale_generation(session, datetime.now(UTC)):
            logger.info("Marked %d interrupted map generation(s) as failed", failed)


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
    await run_in_threadpool(_fail_interrupted_generation)
    purger = asyncio.create_task(_purge_periodically())
    yield
    purger.cancel()


app = FastAPI(title=f"{get_settings().app_name} API", lifespan=lifespan)
app.include_router(router)
app.include_router(client.router)
app.include_router(account.router)


@app.middleware("http")
async def audit_requests(request: Request, call_next):
    """Tag everything a request does with one id; record state-changing calls."""
    request_id = str(uuid.uuid4())
    started = time.perf_counter()
    writing = request.url.path.startswith("/api/") and request.method not in _READS
    if writing and not get_write_limit().allow(_client_ip(request)):
        return _error(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please slow down.")
    with bind(request_id=request_id) as ctx:
        # Kept on the request too: the 500 handler runs outside this block (review B2).
        request.state.audit = ctx
        response = await call_next(request)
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


_READS = frozenset({"GET", "HEAD", "OPTIONS"})


def _client_ip(request: Request) -> str:
    # Direct connections in development. Behind a proxy (Stage 2) this must read the
    # proxy's forwarded address instead, or every learner shares one limit.
    return request.client.host if request.client else "unknown"


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "database": "ok" if database_is_reachable() else "unreachable",
        "llm": get_settings().llm_provider,  # e2e tests refuse to run unless this is "fake"
    }


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


def _audit_error(request: Request, exc: Exception, code: int) -> None:
    ctx = getattr(request.state, "audit", None) or AuditContext()
    with use(ctx):
        audit.record(
            audit.Kind.ERROR,
            f"{type(exc).__name__} on {request.method} {request.url.path} → {code}",
            data={"error": type(exc).__name__, "status": code},
            sensitive={"message": str(exc), "traceback": traceback.format_exc()},
        )


# Domain and LLM errors become clear HTTP responses; messages are written for the UI to show.
_ERRORS: list[tuple[type[Exception], int, str | None]] = [
    (NotFound, status.HTTP_404_NOT_FOUND, None),
    (Unauthorized, status.HTTP_401_UNAUTHORIZED, None),
    (LimitReached, status.HTTP_403_FORBIDDEN, None),
    (SpendLimitReached, status.HTTP_429_TOO_MANY_REQUESTS, None),
    (Busy, status.HTTP_429_TOO_MANY_REQUESTS, None),
    (Conflict, status.HTTP_409_CONFLICT, None),
    (InvalidInput, status.HTTP_422_UNPROCESSABLE_CONTENT, None),
    (ConfigError, status.HTTP_503_SERVICE_UNAVAILABLE, None),
    (LLMRefusalError, status.HTTP_502_BAD_GATEWAY, "The AI declined this request."),
    (LLMError, status.HTTP_502_BAD_GATEWAY, "The AI service failed. Please try again."),
]

for _exc_type, _code, _message in _ERRORS:

    def _handler(request: Request, exc: Exception, code=_code, message=_message) -> JSONResponse:
        if code >= 500:
            logger.warning("%s on %s: %s", type(exc).__name__, request.url.path, exc)
            _audit_error(request, exc, code)
        return _error(code, message or str(exc))

    app.add_exception_handler(_exc_type, _handler)


@app.exception_handler(Exception)
def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s", request.url.path)
    _audit_error(request, exc, status.HTTP_500_INTERNAL_SERVER_ERROR)
    return _error(status.HTTP_500_INTERNAL_SERVER_ERROR, "Something went wrong on our side.")
