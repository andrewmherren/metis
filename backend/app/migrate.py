"""Bring the schema up to date before the server starts: `python -m app.migrate`.

The production container runs this on every start (TECH_SPEC D41). A Postgres advisory lock
makes it one process at a time, so two servers starting together can't race to run the same
migration; the second waits, then finds nothing left to do. The lock is the connection's, so
it's released even if the process dies.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.config import get_settings

LOCK_ID = 74_100_001  # any number; only this tool takes it


def main() -> None:
    engine = create_engine(get_settings().database_url, poolclass=NullPool)
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
        connection.commit()
        try:
            config = Config("alembic.ini")
            config.attributes["connection"] = connection  # migrations/env.py uses it
            command.upgrade(config, "head")
            connection.commit()
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
            connection.commit()


if __name__ == "__main__":
    main()
