import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest

from app.erp import client as upstream
from app.jobs import db


SNAPSHOTS = "/api/erp/snapshots"
DEMO = Path(__file__).resolve().parents[2] / "erp_mock" / "data" / "v1.json"


@pytest.fixture
def snapshot():
    try:
        db.migrate()
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL недоступен: {exc}")

    data = json.loads(DEMO.read_text(encoding="utf-8"))
    farm_id = f"test-{uuid4().hex}"
    data["farm"]["farm_id"] = farm_id
    data["agro_rules"]["version"] = farm_id
    try:
        yield data
    finally:
        with db.connect() as conn:
            conn.execute("DELETE FROM erp_snapshots WHERE farm_id = %s", (farm_id,))
            conn.execute("DELETE FROM erp_rule_sets WHERE version IN (%s, %s)", (farm_id, farm_id + "-2"))


def publish(monkeypatch, data):
    monkeypatch.setattr(upstream.httpx, "get", lambda *a, **kw: httpx.Response(200, json=data))


def do_import(client, auth, data, **overrides):
    key = {"farm_id": data["farm"]["farm_id"], "season": data["season"], "version": data["version"]}
    return client.post(SNAPSHOTS + "/import", headers=auth, json={**key, **overrides})


def test_concurrent_imports_share_one_snapshot(client, auth, snapshot, monkeypatch):
    publish(monkeypatch, snapshot)
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: do_import(client, auth, snapshot), range(4)))
    assert sorted(r.status_code for r in responses) == [200, 200, 200, 201]
    saved = responses[0].json()
    assert all(r.json() == saved for r in responses)

    new = deepcopy(snapshot)
    new["version"] = "v2"
    new["fields"][0]["area_ha"] += 1
    publish(monkeypatch, new)
    second = do_import(client, auth, new)
    assert second.status_code == 201
    query = {"farm_id": saved["farm_id"], "season": saved["season"]}
    assert client.get(SNAPSHOTS, params=query, headers=auth).json() == [second.json(), saved]
    for row, original in ((saved, snapshot), (second.json(), new)):
        stored = client.get(f"{SNAPSHOTS}/{row['snapshot_id']}", headers=auth).json()
        assert stored["snapshot"] == original


def test_mutated_revision_rolls_back_even_new_rules(client, auth, snapshot, monkeypatch):
    publish(monkeypatch, snapshot)
    first = do_import(client, auth, snapshot)
    assert first.status_code == 201
    changed = deepcopy(snapshot)
    changed["agro_rules"]["crops"][0]["years_to_return"] += 1
    publish(monkeypatch, changed)
    assert do_import(client, auth, changed).status_code == 409
    changed["agro_rules"]["version"] += "-2"
    assert do_import(client, auth, changed).status_code == 409
    with db.connect() as conn:
        assert conn.execute("SELECT 1 FROM erp_rule_sets WHERE version = %s",
                            (changed["agro_rules"]["version"],)).fetchone() is None
    stored = client.get(f"{SNAPSHOTS}/{first.json()['snapshot_id']}", headers=auth).json()
    assert stored["snapshot"] == snapshot


def test_invalid_or_unavailable_erp_keeps_previous_import(client, auth, snapshot, monkeypatch):
    publish(monkeypatch, snapshot)
    first = do_import(client, auth, snapshot)
    assert first.status_code == 201
    assert do_import(client, auth, snapshot, version="unknown").status_code == 502
    invalid = deepcopy(snapshot)
    invalid["fields"][0]["crop_history"][0]["crop_id"] = "unknown"
    publish(monkeypatch, invalid)
    assert do_import(client, auth, snapshot).status_code == 502
    for error, expected in ((httpx.ConnectError, 503), (httpx.ReadTimeout, 504)):
        def offline(*args, **kwargs):
            raise error("ERP unavailable")
        monkeypatch.setattr(upstream.httpx, "get", offline)
        assert do_import(client, auth, snapshot).status_code == expected

    rows = client.get(SNAPSHOTS, params={"farm_id": snapshot["farm"]["farm_id"]}, headers=auth)
    assert rows.json() == [first.json()]
    stored = client.get(f"{SNAPSHOTS}/{first.json()['snapshot_id']}", headers=auth).json()
    assert stored["snapshot"] == snapshot


def test_erp_routes_require_login(client):
    for path in ("/api/erp/farms", SNAPSHOTS, f"{SNAPSHOTS}/{uuid4()}"):
        assert client.get(path).status_code == 401
    assert client.post(SNAPSHOTS + "/import", json={}).status_code == 401


def test_catalog_rejects_duplicate_revisions(client, auth, monkeypatch):
    revision = {"season": 2026, "version": "v1"}
    publish(monkeypatch, [{"farm_id": "demo", "name": "test farming", "snapshots": [revision, revision]}])
    assert client.get("/api/erp/farms", headers=auth).status_code == 502
