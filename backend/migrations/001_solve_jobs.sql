-- Задания фонового расчёта плана и журнал обработанных сообщений брокера.
-- Миграции идемпотентны (IF NOT EXISTS): применяются при старте API и воркера.

CREATE TABLE IF NOT EXISTS solve_jobs (
    job_id        uuid PRIMARY KEY,                -- = Celery task_id = AMQP message_id
    params        jsonb NOT NULL,                  -- входные данные плана (OptimizationRequest)
    status        text NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued', 'running', 'done', 'failed')),
    attempts      int NOT NULL DEFAULT 0,          -- сколько раз воркер получил сообщение
    process_count int NOT NULL DEFAULT 0,          -- сколько раз результат реально применён
    result        jsonb,
    error         text,
    worker_id     text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    started_at    timestamptz,
    finished_at   timestamptz
);

CREATE INDEX IF NOT EXISTS solve_jobs_done_idx
    ON solve_jobs (finished_at DESC) WHERE status = 'done';

CREATE TABLE IF NOT EXISTS processed_messages (
    message_id   uuid PRIMARY KEY REFERENCES solve_jobs (job_id),
    processed_at timestamptz NOT NULL DEFAULT now(),
    worker_id    text
);
