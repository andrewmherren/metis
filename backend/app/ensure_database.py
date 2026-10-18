"""Create the configured database if it doesn't exist yet (review B6).

The e2e stack keeps its own database (`app_e2e`) on the same Postgres server, so test runs
never touch development data. Postgres only creates the first database on a fresh volume,
so the e2e backend runs this before migrating:

    python -m app.ensure_database
"""

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from app.config import get_settings


def main() -> None:
    url = make_url(get_settings().database_url)
    name = url.database
    if not name:
        raise SystemExit("DATABASE_URL names no database")
    server = url.set(drivername="postgresql", database="postgres")
    conninfo = server.render_as_string(hide_password=False)
    with psycopg.connect(conninfo, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
        if not exists:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            print(f"Created database {name}")


if __name__ == "__main__":
    main()
