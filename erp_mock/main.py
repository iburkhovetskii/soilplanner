from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from backend.erp_contract import FarmListing, FarmSnapshot, Revision


class Utf8JSONResponse(JSONResponse):
    # Windows PowerShell 5 использует эту кодировку для названий хозяйств и культур.
    media_type = "application/json; charset=utf-8"


app = FastAPI(title="Тестовая ERP растениеводства", version="1.0", default_response_class=Utf8JSONResponse)


def load_snapshots() -> dict[tuple[str, int, str], FarmSnapshot]:
    snapshots = {}
    for path in sorted(Path(__file__).with_name("data").glob("*.json")):
        snapshot = FarmSnapshot.model_validate_json(path.read_bytes())
        key = (snapshot.farm.farm_id, snapshot.season, snapshot.version)
        if key in snapshots:
            raise ValueError(f"{path.name}: повторная версия снимка {key}")
        snapshots[key] = snapshot
    if not snapshots:
        raise ValueError("Каталог тестовых снимков пуст")
    return snapshots


snapshots = load_snapshots()


@app.get("/api/v1/farms", summary="Список хозяйств и доступных версий")
def list_farms() -> list[FarmListing]:
    farms: dict[str, FarmListing] = {}
    for (farm_id, season, version), snapshot in snapshots.items():
        if farm_id not in farms:
            farms[farm_id] = FarmListing(**snapshot.farm.model_dump(), snapshots=[])
        farms[farm_id].snapshots.append(Revision(season=season, version=version))
    return list(farms.values())


@app.get(
    "/api/v1/farms/{farm_id}/snapshots/{season}/{version}",
    summary="Полный снимок хозяйства указанной версии",
    responses={404: {"description": "Сочетание хозяйства, сезона и версии отсутствует"}},
)
def get_snapshot(farm_id: str, season: int, version: str) -> FarmSnapshot:
    snapshot = snapshots.get((farm_id, season, version))
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Снимок хозяйства не найден")
    return snapshot
