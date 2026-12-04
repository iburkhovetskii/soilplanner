"""Расчёт по импортированному снимку ERP: задание, воркер, история, карта и PNG.

Проверки идут через HTTP API и синхронный вызов задачи воркера (брокер не нужен).
Нужен PostgreSQL (DATABASE_URL); без него тесты пропускаются.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

import app.core.data_loader as data_loader
import app.export.plot as plot
from app.config import settings
from app.core import run_store
from app.erp import store
from app.jobs import db, tasks
from app.jobs.import_history import import_file
from erp_contract import FarmSnapshot
from synthetic import FARM_B, PEA

REPO = Path(__file__).resolve().parents[2]
ERP_DATA = REPO / "erp_mock" / "data"
T02 = json.loads((REPO / "demo" / "requests" / "T-02.json").read_text(encoding="utf-8"))
JOBS = "/api/optimization/jobs"
MAP = "/api/optimization/plan-geojson"
IMAGE = "/api/export/plan-image"
PEAS = "Горох"
TREATED = {"DEMO-01", "DEMO-02"}  # обработка 2025 года запрещает горох в 2026


def erp_document(name: str) -> dict:
    return json.loads((ERP_DATA / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def farm():
    """Уникальное хозяйство для теста. Снимки, задания и их результаты удаляются."""
    try:
        db.migrate()
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL недоступен: {exc}")
    farm_id = f"test-{uuid4().hex}"
    try:
        yield farm_id
    finally:
        with db.connect() as conn:
            jobs = ("SELECT job_id FROM solve_jobs WHERE run_id LIKE %(run)s OR snapshot_id IN "
                    "(SELECT snapshot_id FROM erp_snapshots WHERE farm_id = %(farm)s)")
            keys = {"run": farm_id + "%", "farm": farm_id}
            conn.execute(f"DELETE FROM processed_messages WHERE message_id IN ({jobs})", keys)
            conn.execute(f"DELETE FROM solve_jobs WHERE job_id IN ({jobs})", keys)
            conn.execute("DELETE FROM erp_snapshots WHERE farm_id = %s", (farm_id,))
            conn.execute("DELETE FROM erp_rule_sets WHERE version = %s", (farm_id,))


@pytest.fixture
def queue(monkeypatch):
    """Сообщения, отправленные в брокер. Задачу запускает run_worker."""
    sent = []
    monkeypatch.setattr(tasks.solve_plan, "apply_async", lambda args, task_id: sent.append(task_id))
    return sent


def save(farm_id: str, data: dict) -> str:
    data = deepcopy(data)
    data["farm"]["farm_id"] = farm_id
    data["agro_rules"]["version"] = farm_id
    saved, _ = store.save(FarmSnapshot.model_validate(data))
    return str(saved["snapshot_id"])


def enqueue(client, auth, **body) -> dict:
    response = client.post(JOBS, headers=auth, json=body)
    assert response.status_code == 202, response.text
    return response.json()


def run_worker(client, auth, job_id: str) -> dict:
    tasks.solve_plan.apply(args=[job_id], task_id=job_id)
    response = client.get(f"/api/jobs/{job_id}", headers=auth)
    assert response.status_code == 200
    return response.json()


def t02(snapshot_id: str, run_id: str) -> dict:
    """Программа T-02 (горох 160 га, пшеница 80 га, минимум 90%) для снимка."""
    return {**T02, "snapshot_id": snapshot_id, "run_id": run_id}


def contours(data: dict) -> dict:
    """Контуры полей снимка (у тестовых полей нет внутренних колец)."""
    return {f["field_id"]: f["geometry"] for f in data["fields"]}


def file_catalog(monkeypatch, geometries: dict) -> None:
    """Подменить контуры файловой выгрузки (fields_catalog.parquet)."""
    monkeypatch.setattr(data_loader, "load_field_geometries", lambda: geometries)
    monkeypatch.setattr(plot, "load_field_geometries", lambda: geometries)


def square(x: float) -> list:
    return [[(x, 0.0), (x, 1.0), (x + 1.0, 1.0), (x, 0.0)]]


def test_same_goals_optimal_on_v1_and_clean_infeasible_on_v2(client, auth, farm, queue):
    v1 = save(farm, erp_document("v1"))
    first = enqueue(client, auth, **t02(v1, f"{farm}-v1"))
    # v2 импортирован до того, как воркер взял задание по v1.
    v2 = save(farm, erp_document("v2"))
    second = enqueue(client, auth, **t02(v2, f"{farm}-v2"))
    assert queue == [first["job_id"], second["job_id"]]

    job = run_worker(client, auth, first["job_id"])
    result = job["result"]
    assert job["status"] == "done" and result["success"] is True
    assert result["result_info"]["status"] == "OPTIMAL"
    assert result["validation"] == {"is_valid": True, "errors": []}
    assert (result["snapshot_id"], result["snapshot_version"]) == (v1, "v1")
    # Файловый каталог в тестах пуст: рёбра соседства дают только контуры снимка.
    assert result["result_info"]["adjacency_total_edges"] > 0
    plan = {row["field_id"]: row for row in result["optimized_plan"]}
    fields = {f["field_id"]: f["area_ha"] for f in erp_document("v1")["fields"]}
    assert {fid: row["area_ha"] for fid, row in plan.items()} == fields
    assert sum(row["area_ha"] for row in plan.values() if row["culture_unified"] == PEAS) == 160
    assert not any(plan[fid]["culture_unified"] == PEAS for fid in TREATED)

    job = run_worker(client, auth, second["job_id"])
    assert (job["status"], job["attempts"], job["error"]) == ("done", 1, None)
    assert job["result"]["success"] is False
    assert job["result"]["result_info"]["status"] == "INFEASIBLE"
    assert (job["result"]["snapshot_id"], job["result"]["snapshot_version"]) == (v2, "v2")

    history = client.get("/api/optimization/results", headers=auth, params={"scope": "all"}).json()
    mine = [m for m in history if m["run_id"].startswith(farm)]
    assert [(m["run_id"], m["snapshot_id"], m["snapshot_version"]) for m in mine] == [
        (first["run_id"], v1, "v1"),
    ]


def test_old_plan_keeps_its_fields_and_contours_after_next_version(client, auth, farm, queue, monkeypatch):
    original = erp_document("v1")
    original["fields"][0]["geometry"]["coordinates"].append(
        [[37.502, 54.302], [37.503, 54.302], [37.503, 54.303], [37.502, 54.302]]
    )
    v1 = save(farm, original)
    done = run_worker(client, auth, enqueue(client, auth, **t02(v1, f"{farm}-old"))["job_id"])
    assert done["result"]["success"] is True

    # Следующая версия: одного поля нет, контур другого сдвинут.
    changed = deepcopy(original)
    changed["version"] = "v2"
    removed = changed["fields"].pop()["field_id"]
    for point in changed["fields"][0]["geometry"]["coordinates"][0]:
        point[0] += 0.1
    v2 = save(farm, changed)
    # В файловой выгрузке те же ID полей с другими контурами.
    file_catalog(monkeypatch, {fid: square(10.0) for fid in contours(original)})

    saved = client.get(f"/api/optimization/results/{done['run_id']}", headers=auth).json()
    assert saved["result"] == done["result"]
    assert (saved["meta"]["snapshot_id"], saved["meta"]["snapshot_version"]) == (v1, "v1")

    plan_map = client.get(MAP, headers=auth, params={"source": "plan", "run_id": done["run_id"]}).json()
    shown = {f["properties"]["field_id"]: f["geometry"] for f in plan_map["features"]}
    assert removed in shown
    assert shown == contours(original)
    fact = client.get(MAP, headers=auth, params={"source": "history", "snapshot_id": v1}).json()
    assert fact["planning_year"] == 2026
    assert fact["snapshot_version"] == "v1"
    assert {f["properties"]["field_id"]: f["geometry"] for f in fact["features"]} == shown
    cultures = {f["properties"]["field_id"]: f["properties"]["culture"] for f in plan_map["features"]}
    assert cultures == {r["field_id"]: r["culture_unified"] for r in done["result"]["optimized_plan"]}

    def image(**extra) -> bytes:
        response = client.post(IMAGE, headers=auth, json={"optimized_plan": done["result"]["optimized_plan"], **extra})
        assert response.status_code == 200, response.text
        return response.content

    assert image(snapshot_id=v1) == image(snapshot_id=v1)
    assert image(snapshot_id=v1) != image(snapshot_id=v2)
    assert image(snapshot_id=v1) != image()
    assert client.post(IMAGE, headers=auth, json={"optimized_plan": done["result"]["optimized_plan"],
                                                 "snapshot_id": str(uuid4())}).status_code == 404


def test_invalid_snapshot_requests_are_rejected_before_queue(client, auth, farm, queue):
    data = erp_document("v1")
    data["season"] = 2027
    for field in data["fields"]:
        for entry in field["crop_history"] + field["treatments"]:
            entry["season"] += 1
    snapshot_id = save(farm, data)

    for body, status in [
        ({"snapshot_id": str(uuid4())}, 404),
        ({"snapshot_id": "not-a-uuid"}, 422),
        ({"snapshot_id": snapshot_id, "planning_year": 2026}, 422),
        ({"snapshot_id": snapshot_id, "crop_targets": {"Неизвестная культура": 120}}, 422),
        ({"snapshot_id": snapshot_id, "field_overrides": {"unknown": "Пар"}}, 422),
    ]:
        response = client.post(JOBS, headers=auth, json={**body, "run_id": f"{farm}-bad"})
        assert response.status_code == status, (body, response.text)
    assert queue == []
    with db.connect() as conn:
        assert conn.execute("SELECT 1 FROM solve_jobs WHERE run_id = %s", (f"{farm}-bad",)).fetchone() is None

    # Без года задание берёт сезон снимка, без целей — цели из снимка.
    job = run_worker(client, auth, enqueue(client, auth, snapshot_id=snapshot_id, run_id=f"{farm}-default")["job_id"])
    assert job["result"]["success"] is True
    saved = client.get(f"/api/optimization/results/{job['run_id']}", headers=auth).json()
    assert saved["meta"]["planning_year"] == 2027
    assert {r["culture"]: r["target"] for r in job["result"]["comparison"]} == {
        "Яр.пшеница мягкая": 160, PEAS: 80,
    }


def test_new_fractional_fields_and_exact_erp_crop_names(client, auth, farm, queue):
    data = erp_document("v1")
    data["fields"] = data["fields"][:2]
    for field in data["fields"]:
        field["area_ha"] = 0.6
        field["crop_history"] = []
    # Правило для «Горох» не распространяется на другой ID с похожим названием.
    data["agro_rules"]["crops"].append({
        "crop_id": "NEW", "name": "Горох полевой", "years_to_return": 0, "max_consecutive_years": 1,
    })
    snapshot_id = save(farm, data)
    submitted = enqueue(client, auth, snapshot_id=snapshot_id, run_id=f"{farm}-new",
                        crop_targets={"Горох полевой": 1.2}, hard_ratio=1)
    job = run_worker(client, auth, submitted["job_id"])
    result = job["result"]
    assert result["success"] is True
    assert result["validation"] == {"is_valid": True, "errors": []}
    assert {row["field_id"]: row["culture_unified"] for row in result["optimized_plan"]} == {
        "DEMO-01": "Горох полевой", "DEMO-02": "Горох полевой",
    }
    assert result["comparison"][0]["actual"] == pytest.approx(1.2)


def test_redelivered_snapshot_job_is_applied_once(client, auth, farm, queue):
    v1 = save(farm, erp_document("v1"))
    job_id = enqueue(client, auth, **t02(v1, f"{farm}-twice"))["job_id"]
    first = run_worker(client, auth, job_id)
    second = run_worker(client, auth, job_id)  # повторная доставка того же сообщения

    assert second["status"] == "done"
    assert (second["attempts"], second["process_count"]) == (2, 1)
    assert second["result"] == first["result"]
    assert sum(m["run_id"] == first["run_id"] for m in run_store.list_results()) == 1


def test_file_based_plan_and_legacy_record_still_open(client, auth, farm, queue, monkeypatch, tmp_path):
    catalog = {fid: square(i) for i, fid in enumerate(("B-01", "B-02", "B-03", "B-04"))}
    file_catalog(monkeypatch, catalog)
    job = run_worker(client, auth, enqueue(
        client, auth, run_id=f"{farm}-file", planning_year=2027, weight_factor_score=0,
        crop_targets={FARM_B: {PEA: 50}},
    )["job_id"])
    assert job["result"]["success"] is True
    assert "snapshot_id" not in job["result"]
    saved = client.get(f"/api/optimization/results/{job['run_id']}", headers=auth).json()
    assert "snapshot_id" not in saved["meta"]
    plan_map = client.get(MAP, headers=auth, params={"source": "plan", "run_id": job["run_id"]}).json()
    assert {f["properties"]["field_id"]: f["geometry"]["coordinates"] for f in plan_map["features"]} == {
        fid: [[list(point) for point in rings[0]]] for fid, rings in catalog.items()
    }

    legacy = {"meta": {"run_id": f"{farm}-legacy", "planning_year": 2026, "farms": ["test farming"],
                       "created_at": "2025-05-01T10:00:00+00:00"},
              "result": {"success": True, "result_info": {"status": "OPTIMAL"},
                         "optimized_plan": [{"field_id": "B-01", "culture_unified": PEA}]}}
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(legacy), encoding="utf-8")
    assert import_file(path) == "imported"
    assert client.get(f"/api/optimization/results/{farm}-legacy", headers=auth).json() == legacy
    plan_map = client.get(MAP, headers=auth, params={"source": "plan", "run_id": f"{farm}-legacy"}).json()
    assert [f["properties"]["field_id"] for f in plan_map["features"]] == ["B-01"]


@pytest.fixture
def step4_database(monkeypatch):
    """Отдельная БД со схемой и данными шагов 2–4 (миграции 001–003)."""
    try:
        admin = psycopg.connect(settings.database_url, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL недоступен: {exc}")
    name = f"soil_step4_{uuid4().hex[:12]}"
    with admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    monkeypatch.setattr(settings, "database_url", make_conninfo(settings.database_url, dbname=name))
    try:
        with db.connect() as conn:
            for path in sorted(db.MIGRATIONS_DIR.glob("00[123]_*.sql")):
                conn.execute(path.read_text(encoding="utf-8"))
        yield
    finally:
        monkeypatch.undo()
        with psycopg.connect(settings.database_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


def test_migration_keeps_step4_history_and_links_new_jobs(client, auth, step4_database, queue, tmp_path):
    result = {"success": True, "result_info": {"status": "OPTIMAL"}, "crop_targets": {"test farming": {PEAS: 40}},
              "optimized_plan": [{"field_id": "DEMO-04", "culture_unified": PEAS, "area_ha": 40}]}
    with db.connect() as conn:
        conn.execute("""INSERT INTO solve_jobs (job_id, run_id, params, status, result, finished_at)
                        VALUES (%s, 'step4-file', %s, 'done', %s, now())""",
                     (uuid4(), Jsonb({"planning_year": 2026, "hard_ratio": 0.9}), Jsonb(result)))
        conn.execute("INSERT INTO solve_jobs (job_id, params) VALUES (%s, %s)", (uuid4(), Jsonb({"planning_year": 2026})))
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"meta": {"run_id": "step2-legacy", "planning_year": 2026, "farms": [],
                                           "created_at": "2025-01-01T00:00:00+00:00"},
                                  "result": {**result, "crop_targets": {}}}), encoding="utf-8")
    assert import_file(legacy) == "imported"
    snapshot_id = save("step3-farm", erp_document("v1"))
    with db.connect() as conn:
        before = conn.execute("SELECT run_id, history_meta FROM solve_jobs "
                              "WHERE history_meta IS NOT NULL").fetchall()
    assert {row["run_id"] for row in before} == {"step4-file", "step2-legacy"}

    # API и воркер применяют миграции одновременно при старте.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: db.migrate(), range(2)))

    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM solve_jobs WHERE snapshot_id IS NOT NULL").fetchone()["n"] == 0
    def summary(meta: dict) -> dict:
        return {key: value for key, value in meta.items() if key != "created_at"}

    # Сводки прежних расчётов не изменились, ключей снимка у них нет.
    assert sorted(map(summary, run_store.list_results()), key=lambda m: m["run_id"]) == sorted(
        (summary({**row["history_meta"], "run_id": row["run_id"]}) for row in before), key=lambda m: m["run_id"])
    assert client.get("/api/optimization/results/step4-file", headers=auth).json()["result"] == result

    job = enqueue(client, auth, snapshot_id=snapshot_id, run_id="step5-snapshot")
    with db.connect() as conn:
        row = conn.execute("SELECT snapshot_id FROM solve_jobs WHERE job_id = %s", (job["job_id"],)).fetchone()
        assert str(row["snapshot_id"]) == snapshot_id
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.connect() as conn:
        conn.execute("INSERT INTO solve_jobs (job_id, params) VALUES (%s, %s)",
                     (uuid4(), Jsonb({"planning_year": 2026, "snapshot_id": str(uuid4())})))
