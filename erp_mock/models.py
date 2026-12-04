"""Формат обмена ERP v1. Модели также задают схемы ответов в OpenAPI."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Farm(BaseModel):
    farm_id: str
    name: str


class Revision(BaseModel):
    season: int
    version: str


class FarmListing(Farm):
    snapshots: list[Revision]


# Геометрии GeoJSON в WGS84. Первое кольцо — внешний контур.
Longitude = Annotated[float, Field(ge=-180, le=180)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Ring = Annotated[list[tuple[Longitude, Latitude]], Field(min_length=4)]
Rings = Annotated[list[Ring], Field(min_length=1)]


class Polygon(BaseModel):
    type: Literal["Polygon"]
    coordinates: Rings


class MultiPolygon(BaseModel):
    type: Literal["MultiPolygon"]
    coordinates: Annotated[list[Rings], Field(min_length=1)]


class CropSeason(BaseModel):
    season: int
    crop_id: str
    tillage: str | None = None


class Treatment(BaseModel):
    season: int
    product: str
    active_substances: Annotated[list[str], Field(min_length=1)]


class FarmField(BaseModel):
    field_id: str
    subdivision: str
    area_ha: Annotated[float, Field(gt=0)]
    land_type: str
    fertility_score: float | None = None
    geometry: Annotated[Polygon | MultiPolygon, Field(discriminator="type")]
    crop_history: list[CropSeason]
    treatments: list[Treatment]


class CropRule(BaseModel):
    crop_id: str
    name: str
    years_to_return: Annotated[int, Field(ge=0)]
    max_consecutive_years: Annotated[int, Field(ge=1)]


class Compatibility(BaseModel):
    predecessor_crop_id: str
    successor_crop_id: str
    score: Annotated[float, Field(ge=0, le=1)]


class SafeInterval(BaseModel):
    active_substance: str
    crop_id: str
    interval_days: Annotated[int, Field(ge=0)]


class AgroRules(BaseModel):
    version: str
    crops: list[CropRule]
    predecessor_compatibility: list[Compatibility]
    safe_intervals: list[SafeInterval]


class FarmSnapshot(Revision):
    schema_version: Literal["1.0"]
    farm: Farm
    fields: Annotated[list[FarmField], Field(min_length=1)]
    crop_targets_ha: dict[str, Annotated[float, Field(ge=0)]]
    agro_rules: AgroRules
