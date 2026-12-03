import json
import uuid

import psycopg
import pytest

from app.core import run_store
from app.jobs import db
from app.jobs.import_history import import_file


def test_archived_plan_preserves_identity_on_reimport(tmp_path):
    try:
        db.migrate()
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL недоступен: {exc}")

    run_id = uuid.uuid4().hex
    meta = {"run_id": run_id, "planning_year": 2026, "farms": ["Демо"],
            "created_at": "2020-05-01T10:00:00+00:00", "n_fields": 1}
    result = {"success": True, "result_info": {"status": "OPTIMAL"},
              "optimized_plan": [{"field_id": "DEMO-01", "culture_unified": "Горох"}]}
    path = tmp_path / "old.json"
    try:
        path.write_text(json.dumps({"meta": meta, "result": result}), encoding="utf-8")
        assert import_file(path) == "imported"
        assert import_file(path) == "duplicate"
        assert run_store.load_result(run_id) == {"meta": meta, "result": result}
        assert all(m["run_id"] != run_id for m in run_store.list_results(within_hours=1))

        other = {**result, "optimized_plan": []}
        path.write_text(json.dumps({"meta": meta, "result": other}), encoding="utf-8")
        assert import_file(path) == "conflict"
        assert run_store.load_result(run_id)["result"] == result
    finally:
        with db.connect() as conn:
            conn.execute("DELETE FROM solve_jobs WHERE run_id = %s", (run_id,))
