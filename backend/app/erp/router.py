from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from psycopg import DataError

from app.auth.router import get_current_user
from app.erp import client, store
from erp_contract import ExternalId, FarmListing, FarmSnapshot, Revision

router = APIRouter(prefix="/api/erp", tags=["erp"], dependencies=[Depends(get_current_user)])


class ImportRequest(Revision):
    farm_id: ExternalId


class SnapshotSummary(BaseModel):
    snapshot_id: UUID
    farm_id: str
    farm_name: str
    season: int
    version: str
    rules_version: str
    imported_at: datetime


class SavedSnapshot(SnapshotSummary):
    snapshot: FarmSnapshot


@router.get("/farms", summary="Каталог хозяйств и версий из ERP")
def farms() -> list[FarmListing]:
    return client.list_farms()


@router.post("/snapshots/import", status_code=201, summary="Импортировать версию снимка",
             responses={200: {"model": SnapshotSummary, "description": "Снимок уже импортирован"},
                        409: {"description": "Источник изменил опубликованную версию"}})
def import_snapshot(request: ImportRequest, response: Response) -> SnapshotSummary:
    snapshot = client.fetch_snapshot(request.farm_id, request.season, request.version)
    try:
        summary, created = store.save(snapshot)
    except DataError as exc:
        raise HTTPException(502, "Данные ERP невозможно сохранить в PostgreSQL") from exc
    response.status_code = 201 if created else 200
    return SnapshotSummary(**summary)


@router.get("/snapshots", summary="Список импортированных снимков из PostgreSQL")
def snapshots(farm_id: ExternalId | None = None, season: int | None = None) -> list[SnapshotSummary]:
    return [SnapshotSummary(**row) for row in store.list_snapshots(farm_id, season)]


@router.get("/snapshots/{snapshot_id}", summary="Сохранённый снимок с его редакцией правил")
def saved_snapshot(snapshot_id: UUID) -> SavedSnapshot:
    row = store.get_snapshot(snapshot_id)
    if row is None:
        raise HTTPException(404, "Импортированный снимок не найден")
    return SavedSnapshot(**row)
