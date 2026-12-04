"""История успешных планов. Сводки и назначения читаются из PostgreSQL."""
from datetime import datetime, timedelta, timezone

from app.jobs import db


# У планов по снимку ERP в сводке есть ID и версия снимка, у файловых их нет.
_META = """history_meta || jsonb_build_object('run_id', run_id, 'created_at', finished_at)
    || jsonb_strip_nulls(jsonb_build_object('snapshot_id', snapshot_id, 'snapshot_version', s.version,
        'farm_id', s.farm_id, 'rules_version', s.rules_version))"""
_FROM = "FROM solve_jobs LEFT JOIN erp_snapshots s USING (snapshot_id)"


def list_results(within_hours: float | None = None) -> list[dict]:
    query = f"SELECT {_META} AS meta {_FROM} WHERE history_meta IS NOT NULL"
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
            f"SELECT {_META} AS meta, result {_FROM} "
            "WHERE run_id = %s AND history_meta IS NOT NULL", (run_id,),
        ).fetchone()
