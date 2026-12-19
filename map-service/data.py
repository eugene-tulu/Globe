from __future__ import annotations

import json
import math
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shapely.geometry import box

from gaul import AdminRef, GaulClient, GaulError, feature_id, ref_from_feature
from geo_utils import (
    RenderError,
    as_polygonal,
    clean_text,
    parse_aoi,
    parse_feature_geometry,
)

_WORLD_LOCK = threading.Lock()
_WORLD_CACHE: list[tuple[str, Any, str]] | None = None


def _world_path() -> Path:
    override = os.environ.get("WORLD_CONTEXT_PATH", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parent / "data" / "world_adm0.geojson"


def _load_world() -> list[tuple[str, Any, str]]:
    global _WORLD_CACHE
    if _WORLD_CACHE is not None:
        return _WORLD_CACHE
    with _WORLD_LOCK:
        if _WORLD_CACHE is not None:
            return _WORLD_CACHE
        path = _world_path()
        units: list[tuple[str, Any, str]] = []
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                units = _named_units(payload.get("features") or [], 0)
            except Exception:
                units = []
        _WORLD_CACHE = units
        return units


def _filter_world(units: list[tuple[str, Any, str]], bbox: tuple[float, float, float, float]) -> list[tuple[str, Any, str]]:
    minx, miny, maxx, maxy = bbox
    selected: list[tuple[str, Any, str]] = []
    for name, geom, fid in units:
        gminx, gminy, gmaxx, gmaxy = geom.bounds
        if gmaxx >= minx and gminx <= maxx and gmaxy >= miny and gminy <= maxy:
            selected.append((name, geom, fid))
    return selected


@dataclass(frozen=True)
class MapAnnotation:
    name: str
    lon: float
    lat: float
    approximate: bool = False


def parse_annotations(raw: Any) -> list[MapAnnotation]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise RenderError("Map labels must be a list of points.")
    annotations: list[MapAnnotation] = []
    seen: set[tuple[str, float, float]] = set()
    for item in raw[:6]:
        if not isinstance(item, dict):
            continue
        name = clean_text(item.get("name"), 60)
        if not name:
            continue
        try:
            lon = float(item.get("lon"))
            lat = float(item.get("lat"))
        except (TypeError, ValueError) as exc:
            raise RenderError("Each map label needs a valid latitude and longitude.") from exc
        if not (math.isfinite(lon) and math.isfinite(lat) and -180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            raise RenderError("Map label coordinates must be WGS 84 longitude/latitude values.")
        key = (name, round(lon, 5), round(lat, 5))
        if key in seen:
            continue
        seen.add(key)
        annotations.append(MapAnnotation(name=name, lon=lon, lat=lat, approximate=bool(item.get("approximate"))))
    return annotations


@dataclass
class MapData:
    mode: str
    level: int
    selected_geom: Any
    selected_id: str
    selected_name: str
    country: str
    country_code: str
    country_id: str
    adm1_id: str | None
    adm1_name: str | None
    containing_id: str | None
    containing_name: str | None
    title: str
    subtitle: str
    caption: str
    countries: list[tuple[str, Any, str]]
    region_countries: list[tuple[str, Any, str]]
    adm1_all: list[tuple[str, Any, str]]
    adm2_siblings: list[tuple[str, Any, str]]
    country_geom: Any
    parent_adm1_geom: Any | None
    region_bounds: tuple[float, float, float, float] | None
    dataset: dict[str, Any]
    annotations: list[MapAnnotation] = field(default_factory=list)


def _feature_name(feature: dict[str, Any], level: int) -> str:
    props = feature.get("properties") or {}
    for key in (f"gaul{level}_name", "name", "disp_en"):
        value = props.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _named_units(features: list[dict[str, Any]], level: int) -> list[tuple[str, Any, str]]:
    units: list[tuple[str, Any, str]] = []
    seen: set[str] = set()
    for feature in features:
        geom = parse_feature_geometry(feature)
        if geom is None:
            continue
        fid = feature_id(feature, level)
        name = _feature_name(feature, level)
        if not name or fid in seen:
            continue
        seen.add(fid)
        units.append((name, geom, fid))
    return units


def _largest_bounds(geom: Any) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = geom.bounds
    if maxx - minx > 180:
        from geo_utils import iter_polys

        polys = sorted(iter_polys(geom), key=lambda part: part.area, reverse=True)
        if polys:
            return polys[0].bounds
    return minx, miny, maxx, maxy


def _context_bbox(geom: Any, frac: float, max_pad: float, floor: float = 0.35) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = _largest_bounds(geom)
    width = maxx - minx
    height = maxy - miny
    pad = min(max(width, height) * frac + floor, max_pad)
    return (
        max(-179.9, minx - pad),
        max(-89.5, miny - pad),
        min(179.9, maxx + pad),
        min(89.5, maxy + pad),
    )


def _region_bounds(geom: Any) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = _largest_bounds(geom)
    width = maxx - minx
    height = maxy - miny
    pad = min(max(width, height) * 0.55 + 0.5, 16.0)
    return (
        max(-179.9, minx - pad),
        max(-89.5, miny - pad),
        min(179.9, maxx + pad),
        min(89.5, maxy + pad),
    )


def _concise_entry(entry: Any) -> tuple[bool, dict[str, Any], str | None]:
    if not isinstance(entry, dict):
        return False, {}, None
    matched = bool(entry.get("matched_exactly"))
    feature = entry.get("feature") or {}
    if not isinstance(feature, dict):
        return matched, {}, None
    props = feature.get("properties")
    if not isinstance(props, dict):
        props = feature
    fid = feature.get("id") or props.get("id")
    return matched, props, fid if isinstance(fid, str) else None


def locate_chain(client: GaulClient, geom: Any) -> tuple[AdminRef | None, int]:
    from geo_utils import iter_polys

    candidates: list[tuple[float, float]] = []
    try:
        point = geom.representative_point()
        candidates.append((float(point.x), float(point.y)))
    except Exception:
        pass
    try:
        centroid = geom.centroid
        if geom.contains(centroid):
            candidates.append((float(centroid.x), float(centroid.y)))
    except Exception:
        pass
    polys = sorted(iter_polys(geom), key=lambda part: part.area, reverse=True)
    for poly in polys[:4]:
        try:
            point = poly.representative_point()
            candidates.append((float(point.x), float(point.y)))
        except Exception:
            continue

    seen: set[tuple[float, float]] = set()
    for lon, lat in candidates:
        key = (round(lon, 5), round(lat, 5))
        if key in seen:
            continue
        seen.add(key)
        try:
            payload = client.containing(lon, lat)
        except GaulError:
            continue
        boundaries = payload.get("boundaries") or {}
        l0 = boundaries.get("l0") or {}
        l1 = boundaries.get("l1") or {}
        l2 = boundaries.get("l2") or {}
        matched0, props0, id0 = _concise_entry(l0)
        if not matched0 or not props0:
            continue
        matched1, props1, id1 = _concise_entry(l1)
        matched2, props2, id2 = _concise_entry(l2)
        country_code = str(props0.get("gaul0_code"))
        try:
            if matched2 and props2:
                merged = dict(props2)
                if matched1 and props1:
                    merged.setdefault("gaul1_name", props1.get("gaul1_name"))
                    merged.setdefault("gaul1_code", props1.get("gaul1_code"))
                merged.setdefault("gaul0_name", props0.get("gaul0_name"))
                merged.setdefault("gaul0_code", props0.get("gaul0_code"))
                fid = id2 or f"{country_code}:2:{merged.get('gaul2_code')}"
                return ref_from_feature({"id": fid, "properties": merged}, 2), 2
            if matched1 and props1:
                merged = dict(props1)
                merged.setdefault("gaul0_name", props0.get("gaul0_name"))
                merged.setdefault("gaul0_code", props0.get("gaul0_code"))
                fid = id1 or f"{country_code}:1:{merged.get('gaul1_code')}"
                return ref_from_feature({"id": fid, "properties": merged}, 1), 1
            fid = id0 or f"{country_code}:0:{country_code}"
            return ref_from_feature({"id": fid, "properties": props0}, 0), 0
        except GaulError:
            continue
    return None, -1


def build_map_data(
    client: GaulClient,
    *,
    boundary_id: str | None = None,
    aoi: dict[str, Any] | None = None,
    aoi_name: str | None = None,
    title: str | None = None,
    annotations: Any = None,
) -> MapData:
    parsed_annotations = parse_annotations(annotations)
    if (boundary_id is None) == (aoi is None):
        raise RenderError("Provide either a boundary identifier or a study area polygon.")

    if aoi is not None:
        geom = parse_aoi(aoi)
        ref, level = locate_chain(client, geom)
        if ref is None or level < 0:
            raise RenderError("We could not locate this study area inside the boundary dataset.")
        mode = "aoi"
        selected_geom = geom
        selected_id = "aoi"
        selected_name = clean_text(aoi_name, 80) or "Study area"
        containing_id = ref.id if level == 2 else None
        containing_name = ref.name if level == 2 else None
    else:
        bid = clean_text(boundary_id, 40)
        if not re.match(r"^-?\d+:[012]:-?\d+$", bid):
            raise RenderError("Invalid boundary identifier.")
        level = int(bid.split(":")[1])
        selected_simplify = 0.002 if level == 0 else (0.001 if level == 1 else 0.0002)
        feature = client.boundary(bid, simplify=selected_simplify)
        geom = parse_feature_geometry(feature)
        if geom is None:
            raise RenderError("The selected boundary has no polygon geometry.")
        ref = ref_from_feature(feature, level)
        mode = "boundary"
        selected_geom = geom
        selected_id = ref.id
        selected_name = ref.name
        containing_id = ref.id if level == 2 else None
        containing_name = ref.name if level == 2 else None

    country = ref.country
    country_code = ref.country_code
    country_id = f"{country_code}:0:{country_code}"

    if level == 2:
        adm1_id = ref.adm1_id
        adm1_name = ref.adm1_name
    elif level == 1:
        adm1_id = ref.id
        adm1_name = ref.name
    else:
        adm1_id = None
        adm1_name = None

    dataset = client.dataset()

    if level == 0:
        country_geom = selected_geom
    else:
        country_feature = client.boundary(country_id, simplify=0.003)
        country_geom = parse_feature_geometry(country_feature)
        if country_geom is None:
            raise RenderError("The country outline could not be loaded.")

    world = _load_world()
    span = _largest_bounds(country_geom)
    country_simplify = 0.02 if (span[2] - span[0] < 80 and span[3] - span[1] < 60) else 0.05
    neighbour_bbox = _context_bbox(country_geom, 0.18, 10.0)
    if world:
        countries = _filter_world(world, neighbour_bbox)
    else:
        countries = _named_units(
            client.country_boundaries_in_bbox(neighbour_bbox, simplify=country_simplify, limit=300),
            0,
        )
    if not any(fid == country_id for _, _, fid in countries):
        countries.append((country, country_geom, country_id))

    region_countries: list[tuple[str, Any, str]] = []
    region_bounds: tuple[float, float, float, float] | None = None
    if level == 0:
        region_bounds = _region_bounds(country_geom)
        if world:
            region_countries = _filter_world(world, region_bounds)
        else:
            region_simplify = 0.02 if (region_bounds[2] - region_bounds[0] < 120 and region_bounds[3] - region_bounds[1] < 80) else 0.05
            region_countries = _named_units(
                client.country_boundaries_in_bbox(region_bounds, simplify=region_simplify, limit=300),
                0,
            )
        if not any(fid == country_id for _, _, fid in region_countries):
            region_countries.append((country, country_geom, country_id))

    adm1_all: list[tuple[str, Any, str]] = []
    adm2_siblings: list[tuple[str, Any, str]] = []
    parent_adm1_geom: Any | None = None

    if level >= 1:
        raw_adm1 = client.units_of_country(country, 1, simplify=0.002, limit=1000)
        adm1_all = _named_units(raw_adm1, 1)
        if adm1_id and not any(fid == adm1_id for _, _, fid in adm1_all):
            feature = client.boundary(adm1_id, simplify=0.001)
            geom = parse_feature_geometry(feature)
            if geom is not None:
                adm1_all.append((_feature_name(feature, 1) or adm1_name or "Region", geom, adm1_id))
        if level == 1:
            parent_adm1_geom = selected_geom
        else:
            matches = [geom for _, geom, fid in adm1_all if fid == adm1_id]
            parent_adm1_geom = matches[0] if matches else None
            if parent_adm1_geom is None and adm1_id:
                feature = client.boundary(adm1_id, simplify=0.001)
                parent_adm1_geom = parse_feature_geometry(feature)
            if parent_adm1_geom is None:
                raise RenderError("The parent region for this study area could not be loaded.")

    if level == 2:
        try:
            raw_adm2 = client.units_of_country(
                country,
                2,
                admin1=adm1_name,
                simplify=0.0008,
                limit=1000,
            )
        except GaulError:
            raw_adm2 = []
        adm2_siblings = _named_units(raw_adm2, 2)
        target_id = selected_id if mode == "boundary" else containing_id
        if target_id and not any(fid == target_id for _, _, fid in adm2_siblings):
            feature = client.boundary(target_id, simplify=0.0008)
            geom = parse_feature_geometry(feature)
            if geom is not None:
                name = _feature_name(feature, 2) or containing_name or selected_name
                adm2_siblings.append((name, geom, target_id))
        if not adm2_siblings:
            fallback_name = containing_name or selected_name
            fallback_id = target_id or "unknown"
            if mode == "aoi" and containing_id:
                feature = client.boundary(containing_id, simplify=0.0008)
                geom = parse_feature_geometry(feature)
            else:
                geom = selected_geom
            if geom is not None:
                adm2_siblings = [(fallback_name, geom, fallback_id)]

    title_clean = clean_text(title, 110)
    default_title = f"Study area: {selected_name}"
    full_title = title_clean or default_title

    if level == 2 and adm1_name:
        subtitle = f"{adm1_name}, {country}  |  Location and extent of the study area"
    elif level == 1:
        subtitle = f"{country}  |  Location and extent of the study area"
    else:
        subtitle = "National extent and regional location"

    if mode == "aoi":
        context = f" in {adm1_name}, {country}" if level == 2 and adm1_name else f" in {country}"
        caption = (
            f"Figure 1. Location of the study area ({selected_name}){context}. "
            "Study area boundary supplied by the author; administrative boundaries: FAO GAUL 2024 (CC BY 4.0)."
        )
    elif level == 0:
        caption = (
            f"Figure 1. {selected_name}: national extent and regional location. "
            "Administrative boundaries: FAO GAUL 2024 (CC BY 4.0)."
        )
    else:
        context = f" in {adm1_name}, {country}" if level == 2 and adm1_name else f" in {country}"
        caption = (
            f"Figure 1. Location of {selected_name}{context}. "
            "Administrative boundaries: FAO GAUL 2024 (CC BY 4.0)."
        )

    return MapData(
        mode=mode,
        level=level,
        selected_geom=selected_geom,
        selected_id=selected_id,
        selected_name=selected_name,
        country=country,
        country_code=country_code,
        country_id=country_id,
        adm1_id=adm1_id,
        adm1_name=adm1_name,
        containing_id=containing_id,
        containing_name=containing_name,
        title=full_title,
        subtitle=subtitle,
        caption=caption,
        countries=countries,
        region_countries=region_countries,
        adm1_all=adm1_all,
        adm2_siblings=adm2_siblings,
        country_geom=country_geom,
        parent_adm1_geom=parent_adm1_geom,
        region_bounds=region_bounds,
        dataset=dataset,
        annotations=parsed_annotations,
    )
