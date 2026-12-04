"""Формат обмена ERP v1. Модели также задают схемы ответов в OpenAPI."""
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def path_segment(value: str) -> str:
    if not value.strip() or value in {".", ".."} or "/" in value or "\\" in value or not value.isprintable():
        raise ValueError("ожидается непустой идентификатор без разделителей пути")
    return value


ExternalId = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(path_segment)]
Name = Annotated[str, Field(min_length=1, pattern=r"\S")]


class Farm(ContractModel):
    farm_id: ExternalId
    name: Name


class Revision(ContractModel):
    season: int
    version: ExternalId


class FarmListing(Farm):
    snapshots: list[Revision]

    @model_validator(mode="after")
    def check_revisions(self):
        unique(((s.season, s.version) for s in self.snapshots), "версия снимка на сезон")
        return self


# Геометрии GeoJSON в WGS84. Первое кольцо — внешний контур.
Longitude = Annotated[float, Field(ge=-180, le=180)]
Latitude = Annotated[float, Field(ge=-90, le=90)]


def closed_ring(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if points[0] != points[-1] or len(set(points)) < 3:
        raise ValueError("контур должен быть замкнут и содержать три разные вершины")
    return points


Ring = Annotated[list[tuple[Longitude, Latitude]], Field(min_length=4), AfterValidator(closed_ring)]
Rings = Annotated[list[Ring], Field(min_length=1)]


class Polygon(ContractModel):
    type: Literal["Polygon"]
    coordinates: Rings


class MultiPolygon(ContractModel):
    type: Literal["MultiPolygon"]
    coordinates: Annotated[list[Rings], Field(min_length=1)]


class CropSeason(ContractModel):
    season: int
    crop_id: Name
    tillage: str | None = None


class Treatment(ContractModel):
    season: int
    product: Name
    active_substances: Annotated[list[Name], Field(min_length=1)]


class FarmField(ContractModel):
    field_id: Name
    subdivision: str
    area_ha: Annotated[float, Field(gt=0)]
    land_type: str
    fertility_score: float | None = None
    geometry: Annotated[Polygon | MultiPolygon, Field(discriminator="type")]
    crop_history: list[CropSeason]
    treatments: list[Treatment]


class CropRule(ContractModel):
    crop_id: Name
    name: Name
    years_to_return: Annotated[int, Field(ge=0)]
    max_consecutive_years: Annotated[int, Field(ge=1)]


class Compatibility(ContractModel):
    predecessor_crop_id: Name
    successor_crop_id: Name
    score: Annotated[float, Field(ge=0, le=1)]


class SafeInterval(ContractModel):
    active_substance: Name
    crop_id: Name
    interval_days: Annotated[int, Field(ge=0)]


class AgroRules(ContractModel):
    version: ExternalId
    crops: Annotated[list[CropRule], Field(min_length=1)]
    predecessor_compatibility: list[Compatibility]
    safe_intervals: list[SafeInterval]


class FarmSnapshot(Revision):
    schema_version: Literal["1.0"]
    farm: Farm
    fields: Annotated[list[FarmField], Field(min_length=1)]
    crop_targets_ha: dict[str, Annotated[float, Field(ge=0)]]
    agro_rules: AgroRules

    @model_validator(mode="after")
    def check_references(self):
        rules = self.agro_rules
        crop_ids = unique((crop.crop_id for crop in rules.crops), "ID культуры")
        unique((crop.name for crop in rules.crops), "название культуры")
        unique((field.field_id for field in self.fields), "ID поля")
        used = set(self.crop_targets_ha)
        pairs = unique(((r.predecessor_crop_id, r.successor_crop_id) for r in rules.predecessor_compatibility),
                       "пара предшественник/культура")
        for predecessor, successor in pairs:
            used.update((predecessor, successor))
        unique(((r.active_substance.strip().lower(), r.crop_id) for r in rules.safe_intervals),
               "пара вещество/культура")
        used.update(r.crop_id for r in rules.safe_intervals)
        for field in self.fields:
            seasons = unique((h.season for h in field.crop_history), f"сезон истории {field.field_id}")
            if any(year > self.season for year in seasons) or any(t.season > self.season for t in field.treatments):
                raise ValueError(f"{field.field_id}: запись за будущий сезон")
            used.update(h.crop_id for h in field.crop_history)
        if not used.issubset(crop_ids):
            raise ValueError("неизвестный ID культуры в снимке")
        return self


def unique(values, label: str):
    seen = set()
    for value in values:
        if value in seen:
            raise ValueError(f"повторяется {label}: {value}")
        seen.add(value)
    return seen
