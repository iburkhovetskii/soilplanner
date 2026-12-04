"""Постановка расчёта плана в очередь и просмотр статуса задания."""
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb

from app.auth.router import get_current_user, User
from app.jobs import db
from app.optimization.router import OptimizationRequest

router = APIRouter(prefix="/api", tags=["jobs"])
logger = logging.getLogger("soil_planner.jobs")


@router.post("/optimization/jobs", status_code=202)
def enqueue_solve(request: OptimizationRequest, _user: User = Depends(get_current_user)):
    """Создать задание (queued) и после COMMIT отправить job_id в RabbitMQ."""
    from app.jobs.tasks import solve_plan
    job_id = str(uuid.uuid4())
    run_id = request.run_id or job_id
    params = request.model_dump(mode="json")
    if request.hard_ratio > request.soft_ratio:
        raise HTTPException(422, "Жёсткий минимум не может превышать мягкую цель")
    if request.snapshot_id is not None:
        from app.erp.solver_inputs import validate_snapshot_params
        from app.erp.store import require_snapshot

        row = require_snapshot(request.snapshot_id)
        season = row["season"]
        if "planning_year" not in request.model_fields_set:
            params["planning_year"] = season
        if params["planning_year"] != season:
            raise HTTPException(422, f"Год планирования должен совпадать с сезоном снимка ({season})")
        try:
            validate_snapshot_params(row["snapshot"], request.crop_targets, request.field_overrides)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    with db.connect() as conn:
        # Столбец solve_jobs.snapshot_id вычисляется из params и ссылается на снимок.
        inserted = conn.execute(
            "INSERT INTO solve_jobs (job_id, run_id, params) VALUES (%s, %s, %s) "
            "ON CONFLICT (run_id) DO NOTHING",
            (job_id, run_id, Jsonb(params)),
        ).rowcount
        if not inserted:
            raise HTTPException(status_code=409, detail="Расчёт с таким run_id уже существует")
    try:
        solve_plan.apply_async(args=[job_id], task_id=job_id)
    except Exception as e:
        # Без outbox: публикация не удалась — помечаем задание, чтобы оно не висело в queued
        logger.exception("Не удалось поставить задание %s в очередь", job_id)
        with db.connect() as conn:
            conn.execute("UPDATE solve_jobs SET status = 'failed', error = %s, "
                         "finished_at = now() WHERE job_id = %s",
                         (f"Брокер недоступен: {type(e).__name__}", job_id))
        raise HTTPException(status_code=503, detail="Очередь расчётов недоступна")
    logger.info("event=enqueued job_id=%s", job_id)
    return {"job_id": job_id, "run_id": run_id, "status": "queued"}


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, _user: User = Depends(get_current_user)):
    with db.connect() as conn:
        job = conn.execute(
            """SELECT job_id, run_id, status, attempts, process_count, result, error,
                      worker_id, created_at, started_at, finished_at
               FROM solve_jobs WHERE job_id = %s""", (job_id,),
        ).fetchone()
    if job is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return job


def latest_done_result(snapshot_id: uuid.UUID | str | None = None, *, successful: bool = False) -> dict | None:
    """Результат последнего завершённого задания (для карты и /last-result)."""
    query = "SELECT result FROM solve_jobs WHERE status = 'done' AND NOT (params ? 'legacy_history_meta')"
    params = ()
    if successful:
        query += " AND history_meta IS NOT NULL"
    if snapshot_id is not None:
        query += " AND snapshot_id = %s"
        params = (snapshot_id,)
    with db.connect() as conn:
        row = conn.execute(query + " ORDER BY finished_at DESC, run_id LIMIT 1", params).fetchone()
    return row["result"] if row else None
