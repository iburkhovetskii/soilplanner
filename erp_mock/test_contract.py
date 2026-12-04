"""HTTP-контракт учебной ERP, включая повторное чтение снимка по его версии."""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from erp_mock.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as http:
        yield http


def snapshot(client, version):
    response = client.get(f"/api/v1/farms/demo-farm/snapshots/2026/{version}")
    assert response.status_code == 200
    return response.json()


def test_catalog_points_to_complete_snapshots(client):
    response = client.get("/api/v1/farms")
    assert response.status_code == 200
    farm = next(farm for farm in response.json() if farm["farm_id"] == "demo-farm")
    assert farm["name"] == "Учебное хозяйство"
    versions = {entry["version"] for entry in farm["snapshots"] if entry["season"] == 2026}
    assert {"v1", "v2"} <= versions

    for version in versions:
        data = snapshot(client, version)
        assert data["farm"] == {"farm_id": farm["farm_id"], "name": farm["name"]}
        assert (data["schema_version"], data["season"], data["version"]) == ("1.0", 2026, version)
        assert data["agro_rules"]["version"]


def test_new_version_adds_one_treatment_and_preserves_old_snapshot(client):
    original = snapshot(client, "v1")
    updated = snapshot(client, "v2")
    assert snapshot(client, "v1") == original
    assert original["crop_targets_ha"] == {"DEMO-WHEAT": 160, "DEMO-PEAS": 80}

    expected = deepcopy(original)
    expected["version"] = "v2"
    fields = {field["field_id"]: field for field in expected["fields"]}
    assert set(fields) == {f"DEMO-{n:02}" for n in range(1, 7)}
    assert all(field["area_ha"] == 40 for field in fields.values())
    assert {field_id for field_id, field in fields.items() if field["treatments"]} == {"DEMO-01", "DEMO-02"}
    geometry = fields["DEMO-01"]["geometry"]
    assert geometry["type"] == "Polygon"
    assert [37.5, 54.3] in geometry["coordinates"][0]
    pea_history = {
        (field_id, row["season"])
        for field_id, field in fields.items()
        for row in field["crop_history"]
        if row["crop_id"] == "DEMO-PEAS"
    }
    assert pea_history == {("DEMO-03", 2025), ("DEMO-06", 2025), ("DEMO-04", 2026), ("DEMO-05", 2026)}

    treatment, = fields["DEMO-01"]["treatments"]
    assert treatment["season"] == 2025
    substance, = treatment["active_substances"]
    assert any(
        rule["active_substance"] == substance and rule["crop_id"] == "DEMO-PEAS" and rule["interval_days"] == 1095
        for rule in expected["agro_rules"]["safe_intervals"]
    )
    fields["DEMO-03"]["treatments"].append(treatment)
    assert updated == expected


@pytest.mark.parametrize("farm,season,version", [
    ("unknown-farm", 2026, "v1"),
    ("demo-farm", 2025, "v1"),
    ("demo-farm", 2026, "unknown-version"),
])
def test_unknown_snapshot_returns_404(client, farm, season, version):
    response = client.get(f"/api/v1/farms/{farm}/snapshots/{season}/{version}")
    assert response.status_code == 404
