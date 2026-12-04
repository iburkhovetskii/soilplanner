from urllib.parse import quote

import httpx
from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from app.config import settings
from erp_contract import FarmListing, FarmSnapshot


def _read(path: str) -> bytes:
    url = f"{settings.erp_base_url.rstrip('/')}/api/v1/{path}"
    try:
        response = httpx.get(url, timeout=settings.erp_timeout_seconds, follow_redirects=False)
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "ERP не ответила вовремя") from exc
    except httpx.DecodingError as exc:
        raise HTTPException(502, "Не удалось декодировать ответ ERP") from exc
    except httpx.RequestError as exc:
        raise HTTPException(503, "ERP недоступна") from exc
    if response.status_code == 404:
        raise HTTPException(404, "ERP не нашла запрошенные данные")
    if response.status_code != 200:
        raise HTTPException(502, f"ERP вернула HTTP {response.status_code}")
    return response.content


def invalid_response(exc: ValidationError) -> HTTPException:
    error = exc.errors(include_input=False, include_context=False)[0]
    location = ".".join(map(str, error["loc"])) or "документ"
    return HTTPException(502, f"Некорректный ответ ERP ({location}): {error['msg']}")


def list_farms() -> list[FarmListing]:
    try:
        farms = TypeAdapter(list[FarmListing]).validate_json(_read("farms"), strict=True)
    except ValidationError as exc:
        raise invalid_response(exc) from exc
    if len({f.farm_id for f in farms}) != len(farms):
        raise HTTPException(502, "В каталоге ERP повторяется ID хозяйства")
    return farms


def fetch_snapshot(farm_id: str, season: int, version: str) -> FarmSnapshot:
    path = f"farms/{quote(farm_id, safe='')}/snapshots/{season}/{quote(version, safe='')}"
    try:
        snapshot = FarmSnapshot.model_validate_json(_read(path), strict=True)
    except ValidationError as exc:
        raise invalid_response(exc) from exc
    if (snapshot.farm.farm_id, snapshot.season, snapshot.version) != (farm_id, season, version):
        raise HTTPException(502, "Хозяйство, сезон или версия ответа ERP не совпадает с запросом")
    return snapshot
