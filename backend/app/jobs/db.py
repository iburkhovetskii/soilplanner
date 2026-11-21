"""Подключение к PostgreSQL и применение SQL-миграций (без ORM)."""
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.config import settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def connect() -> psycopg.Connection:
    """Соединение; `with connect() as conn:` — одна транзакция (COMMIT на выходе)."""
    return psycopg.connect(settings.database_url, row_factory=dict_row)


def migrate() -> None:
    """Применить migrations/*.sql по порядку. API и воркер стартуют параллельно,
    поэтому сериализуем advisory-локом."""
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('soil_planner_migrate'))")
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
