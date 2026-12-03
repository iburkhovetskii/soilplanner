-- Публичный ID расчёта отделён от ID сообщения в очереди.
ALTER TABLE solve_jobs ADD COLUMN IF NOT EXISTS run_id text;

-- Старый клиент мог несколько раз прислать один ID. Сохраняем такую ссылку
-- за последним успешным расчётом. Остальные строки доступны по UUID задания.
WITH old_jobs AS (
    SELECT job_id, NULLIF(params->>'run_id', '') AS requested_id,
           row_number() OVER (
               PARTITION BY NULLIF(params->>'run_id', '')
               ORDER BY (status = 'done' AND result @> '{"success":true}') DESC NULLS LAST,
                        finished_at DESC NULLS LAST, created_at DESC, job_id
           ) AS position
    FROM solve_jobs WHERE run_id IS NULL
)
UPDATE solve_jobs AS j
SET run_id = CASE
    WHEN o.position = 1 AND o.requested_id NOT IN ('.', '..') AND strpos(o.requested_id, '/') = 0
         AND octet_length(o.requested_id) <= 512
         AND NOT EXISTS (SELECT 1 FROM solve_jobs AS other
                         WHERE other.job_id::text = o.requested_id AND other.job_id <> j.job_id)
    THEN o.requested_id ELSE j.job_id::text END
FROM old_jobs AS o WHERE j.job_id = o.job_id;

ALTER TABLE solve_jobs ALTER COLUMN run_id SET DEFAULT gen_random_uuid()::text;
ALTER TABLE solve_jobs ALTER COLUMN run_id SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS solve_jobs_run_id_idx ON solve_jobs (run_id);

-- Краткая сводка хранится отдельно от тяжёлого JSON с полями.
-- Список истории читает только сводки. PostgreSQL обновляет их в той же
-- транзакции, в которой воркер сохраняет результат и отмечает сообщение.
CREATE OR REPLACE FUNCTION plan_history_summary(params jsonb, result jsonb)
RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_object(
        'planning_year', params->'planning_year',
        'farms', COALESCE((
            SELECT jsonb_agg(farm ORDER BY farm)
            FROM jsonb_each(CASE WHEN jsonb_typeof(result->'crop_targets') = 'object'
                                 THEN result->'crop_targets' ELSE '{}'::jsonb END) AS t(farm, targets)
            WHERE farm NOT IN ('', '_global') AND jsonb_typeof(targets) = 'object'
        ), '[]'::jsonb),
        'status', result->'result_info'->'status',
        'objective_value', result->'result_info'->'objective_value',
        'deficit_total_percent', result->'result_info'->'deficit_total_percent',
        'factor_score_area_avg', result->'result_info'->'factor_score_area_avg',
        'n_fields', CASE WHEN jsonb_typeof(result->'optimized_plan') = 'array'
                         THEN jsonb_array_length(result->'optimized_plan') ELSE 0 END,
        'hard_ratio', params->'hard_ratio',
        'soft_ratio', params->'soft_ratio',
        'weight_adjacency', params->'weight_adjacency'
    )
$$;

ALTER TABLE solve_jobs ADD COLUMN IF NOT EXISTS history_meta jsonb GENERATED ALWAYS AS (
    CASE WHEN status = 'done' AND result @> '{"success":true}'
         THEN COALESCE(params->'legacy_history_meta', plan_history_summary(params, result)) END
) STORED;
CREATE INDEX IF NOT EXISTS solve_jobs_history_idx ON solve_jobs (finished_at DESC, run_id)
    WHERE history_meta IS NOT NULL;
