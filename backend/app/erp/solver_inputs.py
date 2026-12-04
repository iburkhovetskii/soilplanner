"""Данные расчётного ядра из сохранённого снимка ERP.

Снимок приводится к тем же структурам, что возвращают файловые загрузчики
(get_all_data и load_field_geometries). Решатель и валидатор работают с ними
так же, как с файловой выгрузкой.
"""
from math import isfinite

import pandas as pd

from app.core.constants import NON_TARGET_CATEGORIES


def _crop_names(snapshot: dict) -> dict[str, str]:
    return {crop["crop_id"]: crop["name"] for crop in snapshot["agro_rules"]["crops"]}


def solver_inputs(snapshot: dict) -> tuple[pd.DataFrame, dict, dict, dict]:
    """(df_sev, safe_intervals, return_rules, compat_matrix) в формате get_all_data()."""
    rules = snapshot["agro_rules"]
    names = _crop_names(snapshot)
    return_rules = {
        crop["name"]: {"years_to_return": crop["years_to_return"],
                       "max_consecutive": crop["max_consecutive_years"]}
        for crop in rules["crops"]
    }
    compat_matrix: dict = {}
    for pair in rules["predecessor_compatibility"]:
        successor = compat_matrix.setdefault(names[pair["successor_crop_id"]], {})
        successor[names[pair["predecessor_crop_id"]]] = pair["score"]
    # Как и файловый загрузчик, переводим дни в годы: ядро сравнивает разницу сезонов.
    safe_intervals = {
        (rule["active_substance"].strip().lower(), names[rule["crop_id"]]): rule["interval_days"] / 365
        for rule in rules["safe_intervals"]
    }

    rows = []
    for field in snapshot["fields"]:
        crops = {entry["season"]: names[entry["crop_id"]] for entry in field["crop_history"]}
        substances: dict[int, list[str]] = {}
        for treatment in field["treatments"]:
            substances.setdefault(treatment["season"], []).extend(treatment["active_substances"])
        # Строка за сезон снимка есть у каждого поля: по ней ядро определяет
        # состав полей и их площадь.
        for season in sorted({snapshot["season"], *crops, *substances}):
            rows.append({
                "year": season,
                "farm": snapshot["farm"]["name"],
                "field_id": field["field_id"],
                "subdivision": field["subdivision"],
                "area_ha": field["area_ha"],
                "culture_unified": crops.get(season),
                "active_substance": ";".join(substances.get(season, [])) or None,
            })
    return pd.DataFrame(rows), safe_intervals, return_rules, compat_matrix


def field_geometries(snapshot: dict) -> dict[str, list]:
    """Внешние контуры полей в формате load_field_geometries()."""
    result = {}
    for field in snapshot["fields"]:
        geometry = field["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        result[field["field_id"]] = [[tuple(point) for point in polygon[0]] for polygon in polygons]
    return result


def snapshot_targets(snapshot: dict) -> dict:
    """Целевые площади снимка в формате {хозяйство: {культура: га}}."""
    names = _crop_names(snapshot)
    return {snapshot["farm"]["name"]: {names[crop_id]: ha for crop_id, ha in snapshot["crop_targets_ha"].items()}}


def validate_snapshot_params(snapshot: dict, targets: dict | None, overrides: dict | None) -> None:
    if targets is not None:
        farm = snapshot["farm"]["name"]
        if any(isinstance(value, dict) for value in targets.values()):
            if set(targets) != {farm} or not isinstance(targets.get(farm), dict):
                raise ValueError("Цели должны относиться к хозяйству выбранного снимка")
            targets = targets[farm]
        names = set(_crop_names(snapshot).values())
        for name, area in targets.items():
            if name not in names:
                raise ValueError(f"Культура отсутствует в выбранном снимке: {name}")
            if type(area) not in (int, float) or not 0 <= area <= 1e9 or not isfinite(area):
                raise ValueError(f"Некорректная площадь для культуры: {name}")
    fields = {field["field_id"] for field in snapshot["fields"]}
    for field_id, category in (overrides or {}).items():
        if field_id not in fields or category not in NON_TARGET_CATEGORIES:
            raise ValueError(f"Некорректное исключение для поля: {field_id}")
