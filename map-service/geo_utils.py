from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterator

import numpy as np
from matplotlib.textpath import TextPath
from pyproj import Geod
from shapely.geometry import Polygon, shape
from shapely.ops import transform as shapely_transform, unary_union
from shapely.validation import make_valid


class RenderError(ValueError):
    """A user-facing map request error."""


def clean_text(value: Any, limit: int = 120) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = re.sub(r"[\u0000-\u001f\u007f]+", " ", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:limit]


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "study-area"


def iter_polys(geom: Any) -> Iterator[Polygon]:
    if geom is None or geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif geom.geom_type in ("MultiPolygon", "GeometryCollection"):
        for part in geom.geoms:
            yield from iter_polys(part)


def as_polygonal(geom: Any) -> Any | None:
    polys: list[Polygon] = []
    for poly in iter_polys(geom):
        repaired = poly if poly.is_valid else make_valid(poly)
        for valid in iter_polys(repaired):
            if valid.area > 0:
                polys.append(valid)
    if not polys:
        return None
    return unary_union(polys)


def parse_geojson_geometry(obj: Any) -> Any | None:
    if not isinstance(obj, dict):
        raise RenderError("The study area must be a valid GeoJSON polygon.")
    kind = obj.get("type")
    if kind == "FeatureCollection":
        geoms = []
        for feature in obj.get("features") or []:
            geom = parse_geojson_geometry(feature)
            if geom is not None:
                geoms.append(geom)
        if not geoms:
            raise RenderError("The file contains no polygon features.")
        return unary_union(geoms)
    if kind == "Feature":
        geometry = obj.get("geometry")
        if geometry is None:
            return None
        try:
            geom = shape(geometry)
        except Exception as exc:
            raise RenderError("The study area geometry could not be read.") from exc
        return as_polygonal(geom)
    try:
        geom = shape(obj)
    except Exception as exc:
        raise RenderError("The study area geometry could not be read.") from exc
    return as_polygonal(geom)


def parse_aoi(obj: Any) -> Any:
    geom = parse_geojson_geometry(obj)
    if geom is None or geom.is_empty:
        raise RenderError("Upload a polygon for the study area (GeoJSON Polygon or MultiPolygon).")
    minx, miny, maxx, maxy = geom.bounds
    if not (-180.001 <= minx and maxx <= 180.001 and -90.001 <= miny and maxy <= 90.001):
        raise RenderError("The study area must be in WGS 84 longitude/latitude coordinates.")
    if (maxx - minx) < 1e-7 or (maxy - miny) < 1e-7:
        raise RenderError("The study area polygon is empty or too small.")
    return geom


def parse_feature_geometry(feature: dict[str, Any]) -> Any | None:
    geometry = feature.get("geometry")
    if not geometry:
        return None
    try:
        return as_polygonal(shape(geometry))
    except Exception:
        return None


def shift_lon_values(x: Any, lon0: float) -> np.ndarray:
    values = np.asarray(x, dtype=float)
    return ((values - lon0 + 180.0) % 360.0) - 180.0 + lon0


def shift_geom(geom: Any, lon0: float) -> Any:
    return shapely_transform(lambda x, y: (shift_lon_values(x, lon0), np.asarray(y, dtype=float)), geom)


def wrap_lon(lon: float) -> float:
    value = ((lon + 180.0) % 360.0) - 180.0
    if abs(value + 180.0) < 1e-9:
        return 180.0 if lon > 0 else -180.0
    return value


def geodesic_area_km2(geom: Any) -> float:
    try:
        geod = Geod(ellps="WGS84")
        area, _ = geod.geometry_area_perimeter(geom)
        return abs(float(area)) / 1_000_000.0
    except Exception:
        return abs(float(geom.area)) * 12_392.0


def fmt_area(km2: float) -> str:
    if km2 >= 1000:
        return f"{km2:,.0f} km²"
    if km2 >= 10:
        return f"{km2:,.1f} km²" if km2 < 100 else f"{km2:,.0f} km²"
    if km2 >= 1:
        return f"{km2:,.2f} km²"
    return f"{km2 * 100:,.0f} ha"


def nice_1_2_5(value: float) -> float:
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    base = value / (10.0 ** exponent)
    if base >= 5:
        mantissa = 5.0
    elif base >= 2:
        mantissa = 2.0
    elif base >= 1:
        mantissa = 1.0
    else:
        mantissa = 1.0
    return mantissa * (10.0 ** exponent)


def nice_step(span: float, target: int = 4) -> float:
    if span <= 0:
        return 1.0
    raw = span / max(1, target)
    exponent = math.floor(math.log10(raw))
    for mantissa in (1.0, 2.0, 2.5, 5.0, 10.0):
        step = mantissa * (10.0 ** exponent)
        if step >= raw * 0.85:
            return step
    return 10.0 * (10.0 ** exponent)


def decimals_for_step(step: float) -> int:
    decimals = 0
    scaled = float(step)
    while decimals < 6 and abs(scaled - round(scaled)) > 1e-9:
        scaled *= 10.0
        decimals += 1
    return decimals


def fmt_degree(value: float, axis: str, step: float) -> str:
    decimals = decimals_for_step(step)
    if axis == "lon":
        lon = wrap_lon(value)
        if abs(lon) < 1e-9 or abs(abs(lon) - 180.0) < 1e-9:
            return f"{abs(lon):.{decimals}f}°" if decimals else f"{abs(lon):.0f}°"
        hemi = "E" if lon > 0 else "W"
        return f"{abs(lon):.{decimals}f}°{hemi}"
    lat = max(-90.0, min(90.0, value))
    if abs(lat) < 1e-9:
        return "0°"
    hemi = "N" if lat > 0 else "S"
    return f"{abs(lat):.{decimals}f}°{hemi}"


def text_width_mm(text: str, fontsize: float, weight: str = "normal") -> float:
    if not text:
        return 0.0
    try:
        path = TextPath((0, 0), text, size=fontsize, prop={"family": "DejaVu Sans", "weight": weight})
        return float(path.get_extents().width) * 0.3528
    except Exception:
        return len(text) * fontsize * 0.55 * 0.3528


def fit_fontsize(
    text: str,
    max_mm: float,
    start: float = 15.0,
    minimum: float = 8.0,
    weight: str = "normal",
) -> float:
    size = start
    while size > minimum and text_width_mm(text, size, weight) > max_mm:
        size -= 0.25
    return size


def text_size_mm(text: str, fontsize: float, bold: bool = False, linespacing: float = 1.15) -> tuple[float, float]:
    lines = text.split("\n")
    width = max((text_width_mm(line, fontsize, "bold" if bold else "normal") for line in lines), default=0.0)
    height = len(lines) * fontsize * linespacing * 0.3528
    return width + 1.6, height + 1.4
