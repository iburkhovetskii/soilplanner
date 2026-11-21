"""Задача расчёта плана. Через брокер приходит только job_id; данные плана
воркер читает из БД и туда же пишет результат.

Идемпотентность: результат применяется в одной транзакции со вставкой
message_id в processed_messages. Повторная доставка (сбой между COMMIT и ACK)
упирается в конфликт ключа и результат не меняет.
"""
import logging
import os
import socket
import time

from psycopg.types.json import Jsonb

from app.config import settings
from app.jobs import db
from app.jobs.celery_app import celery_app

logger = logging.getLogger("soil_planner.worker")
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


def _log(event: str, job_id: str, **fields) -> None:
    extra = " ".join(f"{k}={v}" for k, v in fields.items())
    logger.info("event=%s job_id=%s worker_id=%s %s", event, job_id, WORKER_ID, extra)


def _crash_if(fault: str, job_id: str) -> None:
    if settings.fault == fault:
        _log("crash_injected", job_id, fault=fault)
        logging.shutdown()
        os._exit(1)


def solve(params: dict) -> dict:
    """Расчётное ядро: данные плана → раскладка (без HTTP и БД)."""
    from app.core.helpers import json_safe
    from app.optimization.router import _run_solver
    if settings.solve_delay_sec:
        time.sleep(settings.solve_delay_sec)
    return json_safe(_run_solver(params))


@celery_app.task(bind=True, name="solve_plan", max_retries=3)
def solve_plan(self, job_id: str) -> None:
    redelivered = bool((self.request.delivery_info or {}).get("redelivered"))
    _log("received", job_id, redelivered=redelivered, retry=self.request.retries)

    # Короткая транзакция: отметить попытку
    with db.connect() as conn:
        job = conn.execute(
            """UPDATE solve_jobs
               SET attempts = attempts + 1, worker_id = %(w)s,
                   status = CASE WHEN status = 'done' THEN status ELSE 'running' END,
                   started_at = CASE WHEN status = 'done' THEN started_at ELSE now() END
               WHERE job_id = %(id)s
               RETURNING params, attempts, status,
                   EXISTS (SELECT 1 FROM processed_messages WHERE message_id = %(id)s) AS processed""",
            {"id": job_id, "w": WORKER_ID},
        ).fetchone()
    if job is None:
        _log("failed", job_id, error="job_not_found")
        return
    attempt = job["attempts"]
    if job["processed"]:
        # Уже применено (сбой после COMMIT до ACK): не пересчитываем
        _log("duplicate", job_id, redelivered=redelivered, attempt=attempt)
        return
    _log("started", job_id, redelivered=redelivered, attempt=attempt)
    _crash_if("crash_before_commit", job_id)

    try:
        result = solve(job["params"])
    except Exception as e:
        final = self.request.retries >= self.max_retries
        with db.connect() as conn:
            conn.execute(
                """UPDATE solve_jobs SET status = %s, error = %s,
                       finished_at = CASE WHEN %s THEN now() END
                   WHERE job_id = %s""",
                ("failed" if final else "queued", f"{type(e).__name__}: {e}", final, job_id),
            )
        _log("failed", job_id, attempt=attempt, final=final, error=type(e).__name__)
        logger.exception("Расчёт %s завершился ошибкой", job_id)
        if final:
            return
        raise self.retry(exc=e, countdown=5)

    # Одна транзакция: отметка сообщения + результат
    with db.connect() as conn:
        inserted = conn.execute(
            """INSERT INTO processed_messages (message_id, worker_id) VALUES (%s, %s)
               ON CONFLICT DO NOTHING""",
            (job_id, WORKER_ID),
        ).rowcount
        if not inserted:
            conn.rollback()
            _log("duplicate", job_id, redelivered=redelivered, attempt=attempt)
            return
        conn.execute(
            """UPDATE solve_jobs SET status = 'done', result = %s, error = NULL,
                   process_count = process_count + 1, finished_at = now()
               WHERE job_id = %s""",
            (Jsonb(result), job_id),
        )
    _log("committed", job_id, redelivered=redelivered, attempt=attempt,
         success=result.get("success"))
    _save_to_run_store(result, job["params"])
    _crash_if("crash_after_commit", job_id)


def _save_to_run_store(result: dict, params: dict) -> None:
    """Копия на диск для списка «недавних результатов» (источник истины — БД)."""
    try:
        from app.optimization.router import OptimizationRequest, _persist_result
        _persist_result(result, OptimizationRequest(**params))
    except Exception:
        logger.exception("Не удалось сохранить результат в run_store")
