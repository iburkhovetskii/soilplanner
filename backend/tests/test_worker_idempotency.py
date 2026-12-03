"""Воркер расчёта: повторная доставка того же job_id не меняет результат.

Нужен PostgreSQL (DATABASE_URL); без него тесты пропускаются.
Задача вызывается синхронно (apply), брокер не нужен.
"""
import uuid

import pytest
from psycopg.types.json import Jsonb

from app.jobs import db, tasks
from app.core import run_store


@pytest.fixture
def job_id():
    try:
        db.migrate()
    except Exception as e:
        pytest.skip(f"PostgreSQL недоступен: {e}")
    jid = str(uuid.uuid4())
    with db.connect() as conn:
        conn.execute("INSERT INTO solve_jobs (job_id, params) VALUES (%s, %s)",
                     (jid, Jsonb({"planning_year": 2027})))
    yield jid
    with db.connect() as conn:
        conn.execute("DELETE FROM processed_messages WHERE message_id = %s", (jid,))
        conn.execute("DELETE FROM solve_jobs WHERE job_id = %s", (jid,))


def _job(jid):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM solve_jobs WHERE job_id = %s", (jid,)).fetchone()


@pytest.fixture
def fake_solve(monkeypatch):
    calls = []

    def solve(params):
        calls.append(params)
        return {"success": True, "call": len(calls)}

    monkeypatch.setattr(tasks, "solve", solve)
    return calls


def test_redelivery_keeps_single_effect(job_id, fake_solve):
    tasks.solve_plan.apply(args=[job_id], task_id=job_id)
    first = _job(job_id)
    tasks.solve_plan.apply(args=[job_id], task_id=job_id)   # повторная доставка
    second = _job(job_id)

    assert first["status"] == second["status"] == "done"
    assert second["attempts"] == 2
    assert second["process_count"] == 1
    assert second["result"] == first["result"] == {"success": True, "call": 1}
    assert len(fake_solve) == 1                             # повтор не пересчитывал
    saved = run_store.load_result(second["run_id"])
    assert saved["result"] == first["result"]
    assert saved["meta"]["planning_year"] == 2027
    assert sum(m["run_id"] == second["run_id"] for m in run_store.list_results()) == 1


def test_concurrent_commit_is_detected_as_duplicate(job_id, monkeypatch):
    """Другой воркер успел применить результат, пока этот считал."""
    def solve(params):
        with db.connect() as conn:
            conn.execute("INSERT INTO processed_messages (message_id, worker_id) "
                         "VALUES (%s, 'other')", (job_id,))
            conn.execute("UPDATE solve_jobs SET status = 'done', process_count = 1, "
                         "result = %s WHERE job_id = %s",
                         (Jsonb({"by": "other"}), job_id))
        return {"by": "this"}

    monkeypatch.setattr(tasks, "solve", solve)
    tasks.solve_plan.apply(args=[job_id], task_id=job_id)

    job = _job(job_id)
    assert job["process_count"] == 1
    assert job["result"] == {"by": "other"}


def test_solver_error_retries_then_fails(job_id, monkeypatch):
    def solve(params):
        raise ValueError("нет данных")

    monkeypatch.setattr(tasks, "solve", solve)
    tasks.solve_plan.apply(args=[job_id], task_id=job_id)

    job = _job(job_id)
    assert job["status"] == "failed"
    assert job["attempts"] == tasks.solve_plan.max_retries + 1
    assert job["process_count"] == 0
    assert "нет данных" in job["error"]
    assert job["finished_at"] is not None


def test_unknown_job_is_ignored(fake_solve):
    try:
        db.migrate()
    except Exception as e:
        pytest.skip(f"PostgreSQL недоступен: {e}")
    jid = str(uuid.uuid4())
    tasks.solve_plan.apply(args=[jid], task_id=jid)
    assert fake_solve == []
