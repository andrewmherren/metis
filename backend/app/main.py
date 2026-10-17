from fastapi import FastAPI

from app.config import get_settings
from app.db import database_is_reachable

app = FastAPI(title=f"{get_settings().app_name} API")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "database": "ok" if database_is_reachable() else "unreachable",
    }
