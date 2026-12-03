"""История успешных планов. Сводки и назначения читаются из PostgreSQL."""
from datetime import datetime, timedelta, timezone

from app.jobs import db


_META = "history_meta || jsonb_build_object('run_id', run_id, 'created_at', finished_at)"


def list_results(within_hours: float | None = None) -> list[dict]:
    query = f"SELECT {_META} AS meta FROM solve_jobs WHERE history_meta IS NOT NULL"
    params = ()
    if within_hours is not None:
        query += " AND finished_at >= %s"
        params = (datetime.now(timezone.utc) - timedelta(hours=within_hours),)
    with db.connect() as conn:
        rows = conn.execute(query + " ORDER BY finished_at DESC, run_id", params).fetchall()
    return [row["meta"] for row in rows]


def load_result(run_id: str) -> dict | None:
    with db.connect() as conn:
        return conn.execute(
            f"SELECT {_META} AS meta, result FROM solve_jobs "
            "WHERE run_id = %s AND history_meta IS NOT NULL", (run_id,),
        ).fetchone()
