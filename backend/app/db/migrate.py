"""Idempotent SQL migration runner for PostgreSQL / Supabase."""

from pathlib import Path

import psycopg

from app.core.config import Settings, get_settings
from app.core.exceptions import ConfigurationError

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def apply_migrations(settings: Settings | None = None) -> list[str]:
    """Apply pending .sql migration files in lexical order and return applied filenames."""
    resolved = settings or get_settings()
    if not resolved.DATABASE_URL or not resolved.DATABASE_URL.get_secret_value().strip():
        raise ConfigurationError("DATABASE_URL is not configured.")

    dsn = resolved.DATABASE_URL.get_secret_value().strip()
    applied: list[str] = []

    with psycopg.connect(dsn, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute("SELECT filename FROM schema_migrations")
            already_applied = {row[0] for row in cur.fetchall()}

            for sql_file in sorted(_MIGRATIONS_DIR.glob("*.sql")):
                if sql_file.name in already_applied:
                    continue
                sql = sql_file.read_text(encoding="utf-8")
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (sql_file.name,),
                )
                applied.append(sql_file.name)
        conn.commit()

    return applied


if __name__ == "__main__":
    newly_applied = apply_migrations()
    print("APPLIED_MIGRATIONS:", newly_applied)
