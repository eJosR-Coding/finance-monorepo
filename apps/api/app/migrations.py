"""Tiny, idempotent schema upgrades for databases created by older versions.

`create_all` only creates missing tables; it never changes existing ones. The
deployed database (Neon) already has data, so the few changes the schema went
through are applied here, on every boot, and each one is a no-op once applied:

  1. credits.rate_type is gone: the product only works with TEA.
  2. The maximum term went from 14 to 150 days (5 commercial months).

On SQLite a CHECK can't be altered in place; the local database is disposable,
so we only warn there and `scripts/seed.py` rebuilds it.
"""

import logging

from sqlalchemy import Engine, inspect, text

from app.core.config import settings

log = logging.getLogger("prestameami.migrations")

TERM_CHECK = "ck_credit_term_range"


def upgrade(engine: Engine) -> None:
    if "credits" not in inspect(engine).get_table_names():
        return
    _drop_rate_type(engine)
    _widen_term_check(engine)


def _drop_rate_type(engine: Engine) -> None:
    columns = {c["name"] for c in inspect(engine).get_columns("credits")}
    if "rate_type" not in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE credits DROP COLUMN rate_type"))
    log.info("Migracion: se elimino credits.rate_type (solo TEA).")


def _widen_term_check(engine: Engine) -> None:
    wanted = f"BETWEEN {settings.min_term_days} AND {settings.max_term_days}"
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            current = conn.execute(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = :name AND conrelid = 'credits'::regclass"
                ),
                {"name": TERM_CHECK},
            ).scalar()
            expected_max = f"<= {settings.max_term_days})"
            if current is not None and expected_max in current:
                return
            conn.execute(text(f"ALTER TABLE credits DROP CONSTRAINT IF EXISTS {TERM_CHECK}"))
            conn.execute(
                text(f"ALTER TABLE credits ADD CONSTRAINT {TERM_CHECK} CHECK (term_days {wanted})")
            )
        log.info("Migracion: plazo maximo actualizado a %s dias.", settings.max_term_days)
    elif engine.dialect.name == "sqlite":
        with engine.connect() as conn:
            ddl = conn.execute(
                text("SELECT sql FROM sqlite_master WHERE type='table' AND name='credits'")
            ).scalar()
        if ddl and wanted not in ddl:
            log.warning(
                "La base SQLite local tiene el plazo maximo anterior. "
                "Reconstruyela con: uv run python scripts/seed.py"
            )
