-- Одна настроенная ERP. У разных снимков может быть общая редакция правил.
CREATE TABLE IF NOT EXISTS erp_rule_sets (
    version text PRIMARY KEY,
    rules jsonb NOT NULL CHECK (rules->>'version' = version)
);

CREATE TABLE IF NOT EXISTS erp_snapshots (
    snapshot_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    imported_at timestamptz NOT NULL DEFAULT now(),
    rules_version text NOT NULL REFERENCES erp_rule_sets (version),
    -- Полный документ без agro_rules, доступных по внешнему ключу.
    data jsonb NOT NULL,
    farm_id text GENERATED ALWAYS AS (data #>> '{farm,farm_id}') STORED NOT NULL,
    farm_name text GENERATED ALWAYS AS (data #>> '{farm,name}') STORED NOT NULL,
    season integer GENERATED ALWAYS AS ((data->>'season')::integer) STORED NOT NULL,
    version text GENERATED ALWAYS AS (data->>'version') STORED NOT NULL,
    UNIQUE (farm_id, season, version)
);

CREATE OR REPLACE FUNCTION prevent_erp_revision_update() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Импортированная версия неизменяема. Опубликуйте новую версию.';
END;
$$;

CREATE OR REPLACE TRIGGER immutable_erp_rules BEFORE UPDATE ON erp_rule_sets
FOR EACH ROW EXECUTE FUNCTION prevent_erp_revision_update();
CREATE OR REPLACE TRIGGER immutable_erp_snapshot BEFORE UPDATE ON erp_snapshots
FOR EACH ROW EXECUTE FUNCTION prevent_erp_revision_update();
