import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.config import ConfigError, get_settings
from app.db import database_is_reachable
from app.learning import Conflict, InvalidInput, NotFound
from app.llm import LLMError, LLMRefusalError

logger = logging.getLogger(__name__)

app = FastAPI(title=f"{get_settings().app_name} API")
app.include_router(router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "database": "ok" if database_is_reachable() else "unreachable",
    }


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


# Domain and LLM errors become clear HTTP responses; messages are written for the UI to show.
_ERRORS: list[tuple[type[Exception], int, str | None]] = [
    (NotFound, status.HTTP_404_NOT_FOUND, None),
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
        return _error(code, message or str(exc))

    app.add_exception_handler(_exc_type, _handler)
