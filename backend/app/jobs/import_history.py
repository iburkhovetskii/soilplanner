"""Перенос архива backend/results в PostgreSQL: python -m app.jobs.import_history."""
import json
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from psycopg import DataError
from psycopg.types.json import Jsonb

from app.config import settings
from app.core.helpers import json_safe
from app.jobs import db


def import_file(path: Path) -> str:
    record = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(record, dict):
        raise ValueError("ожидается объект с meta и result")
    meta, result = record.get("meta"), record.get("result")
    if not isinstance(meta, dict) or not isinstance(result, dict):
        raise ValueError("отсутствуют meta или result")
    if result.get("success") is not True:
        raise ValueError("отсутствует успешный результат")
    run_id = meta.get("run_id")
    if not isinstance(run_id, str) or run_id in ("", ".", "..") or "/" in run_id or len(run_id.encode()) > 512:
        raise ValueError("некорректный run_id")
    if not isinstance(meta.get("planning_year"), int) or not isinstance(result.get("optimized_plan"), list):
        raise ValueError("отсутствует год или список назначений")
    farms = meta.get("farms", [])
    if not isinstance(farms, list) or not all(isinstance(farm, str) for farm in farms):
        raise ValueError("некорректный список хозяйств")
    if not isinstance(result.get("result_info"), dict):
        raise ValueError("некорректная сводка расчёта")
    stamp = datetime.fromisoformat(meta["created_at"])
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)

    params = {"planning_year": meta["planning_year"], "legacy_history_meta": json_safe(meta)}
    payload = Jsonb(json_safe(result))
    with db.connect() as conn:
        inserted = conn.execute(
            """INSERT INTO solve_jobs (job_id, run_id, params, status, result, created_at, finished_at)
               VALUES (%s, %s, %s, 'done', %s, %s, %s)
               ON CONFLICT (run_id) DO NOTHING""",
            (uuid.uuid4(), run_id, Jsonb(params), payload, stamp, stamp),
        ).rowcount
        if inserted:
            return "imported"
        row = conn.execute(
            """SELECT result = %s AND history_meta->'planning_year' = %s AS matches
               FROM solve_jobs WHERE run_id = %s""",
            (payload, Jsonb(meta["planning_year"]), run_id),
        ).fetchone()
        return "duplicate" if row and row["matches"] else "conflict"


def main() -> int:
    directory = settings.results_dir
    if not directory.is_dir():
        print(f"Каталог архива не найден: {directory}", file=sys.stderr)
        return 1
    db.migrate()
    counts = Counter()
    for path in sorted(directory.glob("*.json")):
        try:
            status = import_file(path)
        except (OSError, KeyError, TypeError, ValueError, DataError) as exc:
            print(f"{path.name}: {exc}", file=sys.stderr)
            status = "invalid"
        if status == "conflict":
            print(f"{path.name}: ID уже занят другим результатом", file=sys.stderr)
        counts[status] += 1
    print(f"Импортировано: {counts['imported']}, совпадений: {counts['duplicate']}, "
          f"конфликтов: {counts['conflict']}, ошибок: {counts['invalid']}")
    return int(bool(counts["conflict"] or counts["invalid"]))


if __name__ == "__main__":
    sys.exit(main())
