from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.jobs import db
from erp_contract import FarmSnapshot


SUMMARY = "snapshot_id, farm_id, farm_name, season, version, rules_version, imported_at"


def save(snapshot: FarmSnapshot) -> tuple[dict, bool]:
    data = snapshot.model_dump(mode="json")
    rules = Jsonb(data.pop("agro_rules"))
    edition = snapshot.agro_rules.version
    key = (snapshot.farm.farm_id, snapshot.season, snapshot.version)
    payload = Jsonb(data)
    with db.connect() as conn:
        wrote_rules = conn.execute(
            "INSERT INTO erp_rule_sets (version, rules) VALUES (%s, %s) ON CONFLICT (version) DO NOTHING",
            (edition, rules),
        ).rowcount
        if not wrote_rules and not conn.execute(
            "SELECT 1 FROM erp_rule_sets WHERE version = %s AND rules = %s", (edition, rules)
        ).fetchone():
            raise HTTPException(409, "Содержимое уже импортированной версии агроправил изменилось")

        created = conn.execute(
            "INSERT INTO erp_snapshots (data, rules_version) VALUES (%s, %s) "
            f"ON CONFLICT (farm_id, season, version) DO NOTHING RETURNING {SUMMARY}",
            (payload, edition),
        ).fetchone()
        if created:
            return created, True
        # Отдельный SELECT видит и строку, зафиксированную параллельным импортом.
        existing = conn.execute(
            f"SELECT {SUMMARY} FROM erp_snapshots WHERE farm_id = %s AND season = %s AND version = %s "
            "AND rules_version = %s AND data = %s", (*key, edition, payload),
        ).fetchone()
        if not existing:
            raise HTTPException(409, "Содержимое уже импортированной версии снимка изменилось")
        return existing, False


def list_snapshots(farm_id: str | None, season: int | None) -> list[dict]:
    query = f"SELECT {SUMMARY} FROM erp_snapshots WHERE true"
    params = []
    if farm_id is not None:
        query += " AND farm_id = %s"
        params.append(farm_id)
    if season is not None:
        query += " AND season = %s"
        params.append(season)
    with db.connect() as conn:
        return conn.execute(query + " ORDER BY imported_at DESC, snapshot_id", params).fetchall()


def get_snapshot(snapshot_id: UUID | str) -> dict | None:
    with db.connect() as conn:
        return conn.execute(
            f"SELECT {SUMMARY}, data || jsonb_build_object('agro_rules', "
            "(SELECT rules FROM erp_rule_sets WHERE version = s.rules_version)) AS snapshot "
            "FROM erp_snapshots s WHERE snapshot_id = %s", (snapshot_id,),
        ).fetchone()


def require_snapshot(snapshot_id: UUID | str) -> dict:
    row = get_snapshot(snapshot_id)
    if row is None:
        raise HTTPException(404, "Импортированный снимок не найден")
    return row
