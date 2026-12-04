-- Старые и файловые задания имеют NULL. Внешний ключ фиксирует версию,
-- указанную в параметрах задания, на всё время жизни расчёта.
ALTER TABLE solve_jobs ADD COLUMN IF NOT EXISTS snapshot_id uuid
    GENERATED ALWAYS AS ((params ->> 'snapshot_id')::uuid) STORED
    REFERENCES erp_snapshots (snapshot_id);
