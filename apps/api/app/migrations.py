"""Tiny, idempotent schema upgrades for databases created by older versions.

`create_all` only creates missing tables; it never changes existing ones. The
deployed database (Neon) already has data, so the few changes the schema went
through are applied here, on every boot, and each one is a no-op once applied:

  1. credits.rate_type is gone: the product only works with TEA.
  2. The maximum term went from 14 to 150 days (5 commercial months).
  3. Grace is a plan of periods, not days: credits.grace_type / grace_days are
     replaced by credits.grace_periods, and each installment records its own
     grace_type (total, partial or none).

Amount columns are TEXT, so moving from 2 to 7 decimals needs no change: old
rows keep their 2-decimal values and new ones are written with 7.

On SQLite a column with a CHECK can't be altered in place; the local database is
disposable, so we only warn there and `scripts/seed.py` rebuilds it.
"""

import logging

from sqlalchemy import Engine, inspect, text

from app.core.config import settings

log = logging.getLogger("prestameami.migrations")

TERM_CHECK = "ck_credit_term_range"
GRACE_CHECK = "ck_credit_grace_periods"


def upgrade(engine: Engine) -> None:
    tables = inspect(engine).get_table_names()
    if "credits" not in tables:
        return
    _drop_rate_type(engine)
    _widen_term_check(engine)
    _grace_plan(engine)


def _columns(engine: Engine, table: str) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns(table)}


def _drop_rate_type(engine: Engine) -> None:
    if "rate_type" not in _columns(engine, "credits"):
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


def _grace_plan(engine: Engine) -> None:
    credit_cols = _columns(engine, "credits")
    has_installments = "installments" in inspect(engine).get_table_names()
    installment_cols = _columns(engine, "installments") if has_installments else set()
    changed = False

    with engine.begin() as conn:
        if "grace_periods" not in credit_cols:
            conn.execute(
                text("ALTER TABLE credits ADD COLUMN grace_periods INTEGER NOT NULL DEFAULT 0")
            )
            changed = True
        if has_installments and "grace_type" not in installment_cols:
            conn.execute(
                text(
                    "ALTER TABLE installments "
                    "ADD COLUMN grace_type VARCHAR(10) NOT NULL DEFAULT 'none'"
                )
            )
            changed = True

    old = credit_cols & {"grace_type", "grace_days"}
    if old and engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            for column in sorted(old):
                # Dropping the column also drops the CHECK that referenced it.
                conn.execute(text(f"ALTER TABLE credits DROP COLUMN {column}"))
            conn.execute(text(f"ALTER TABLE credits DROP CONSTRAINT IF EXISTS {GRACE_CHECK}"))
            conn.execute(
                text(
                    f"ALTER TABLE credits ADD CONSTRAINT {GRACE_CHECK} "
                    "CHECK (grace_periods >= 0 AND grace_periods < installments_count)"
                )
            )
        changed = True
    elif old:
        log.warning(
            "La base SQLite local tiene la gracia en dias. "
            "Reconstruyela con: uv run python scripts/seed.py"
        )

    if changed:
        log.info("Migracion: gracia por periodos (plan de gracia por cuota).")
