from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager as fm
from matplotlib.lines import Line2D
from matplotlib.patches import PathPatch, Polygon as MPoly, Rectangle
from matplotlib.path import Path
from pyproj import CRS, Transformer
from shapely.geometry import box
from shapely.ops import transform as shapely_transform

from data import MapData
from geo_utils import (
    fit_fontsize,
    fmt_area,
    fmt_degree,
    geodesic_area_km2,
    iter_polys,
    nice_1_2_5,
    nice_step,
    shift_geom,
    shift_lon_values,
    text_size_mm,
    text_width_mm,
)
from shapely.geometry import Point

# ---------------------------------------------------------------------------
# Page geometry (A4 landscape, millimetres)
# ---------------------------------------------------------------------------
PAGE_W, PAGE_H = 297.0, 210.0
MAIN_X, MAIN_Y, MAIN_W, MAIN_H = 10.0, 25.0, 180.0, 166.0
COL_X, COL_W = 196.0, 91.0
COL_GAP = 8.0
MAIN_BOTTOM = MAIN_Y + MAIN_H

AVAILABLE_FONTS = {font.name for font in fm.fontManager.ttflist}
FONT_FAMILY = "Liberation Sans" if "Liberation Sans" in AVAILABLE_FONTS else "DejaVu Sans"

plt.rcParams.update(
    {
        "font.family": FONT_FAMILY,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.unicode_minus": False,
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
    }
)

# ---------------------------------------------------------------------------
# Palette (print-friendly, colour-blind aware hierarchy)
# ---------------------------------------------------------------------------
C_OTHER_FILL = "#ECEAE3"
C_OTHER_EDGE = "#A9A69C"
C_CONTEXT_FILL = "#F4DDB0"
C_CONTEXT_EDGE = "#8A6A2F"
C_SECONDARY_FILL = "#F8EED6"
C_SECONDARY_EDGE = "#C9B27E"
C_PARENT_FILL = "#E9B25C"
C_PARENT_EDGE = "#8A5A10"
C_STUDY_FILL = "#5AAE61"
C_STUDY_ALPHA = 0.36
C_STUDY_EDGE = "#145A32"
C_ACCENT = "#C8102E"
C_WATER = "#2166AC"
C_TEXT = "#1A1A1A"
C_GREY = "#5E5B53"
C_GRID = "#8E8B82"
C_GRID_INSET = "#7C7970"
C_BG_MAIN = "#F7F5F0"
C_BG_INSET_WATER = "#DCE9F2"
C_BG_INSET_LAND = "#F7F5F0"

SCALE_STEPS = [
    1_000,
    2_000,
    2_500,
    5_000,
    10_000,
    12_500,
    25_000,
    50_000,
    100_000,
    200_000,
    250_000,
    500_000,
    1_000_000,
    2_000_000,
    2_500_000,
    5_000_000,
    10_000_000,
    20_000_000,
    25_000_000,
    50_000_000,
    100_000_000,
    200_000_000,
    250_000_000,
]


def axmm(fig: Any, x: float, y: float, w: float, h: float, **kwargs: Any) -> Any:
    return fig.add_axes([x / PAGE_W, 1.0 - (y + h) / PAGE_H, w / PAGE_W, h / PAGE_H], **kwargs)


def ftext(fig: Any, x: float, y: float, text: str, **kwargs: Any) -> Any:
    return fig.text(x / PAGE_W, 1.0 - y / PAGE_H, text, **kwargs)


# ---------------------------------------------------------------------------
# Layers and geometry drawing
# ---------------------------------------------------------------------------
@dataclass
class Layer:
    geom: Any = None
    fill: str | None = None
    edge: str | None = None
    lw: float = 0.0
    alpha: float | None = None
    zorder: float = 2.0
    ls: Any = "solid"


def _ring_ccw(xy: np.ndarray) -> bool:
    x = xy[:, 0]
    y = xy[:, 1]
    return float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1])) > 0.0


def geom_to_path(geom: Any, tf: Any | None = None) -> Path | None:
    verts: list[list[float]] = []
    codes: list[int] = []
    for poly in iter_polys(geom):
        rings = [(poly.exterior, True)] + [(ring, False) for ring in poly.interiors]
        for ring, is_exterior in rings:
            xy = np.asarray(ring.coords, dtype=float)
            if len(xy) < 4:
                continue
            if tf is not None:
                xs, ys = tf(xy[:, 0], xy[:, 1])
                xy = np.column_stack([np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)])
            if not np.all(np.isfinite(xy)):
                continue
            if _ring_ccw(xy) != is_exterior:
                xy = xy[::-1]
            count = len(xy)
            verts.extend(xy.tolist())
            codes.extend([Path.MOVETO] + [Path.LINETO] * (count - 2) + [Path.CLOSEPOLY])
    if not verts:
        return None
    return Path(np.asarray(verts, dtype=float), codes)


def add_geom(ax: Any, geom: Any, tf: Any | None, layer: Layer) -> None:
    path = geom_to_path(geom, tf)
    if path is None:
        return
    patch = PathPatch(
        path,
        facecolor=layer.fill if layer.fill else "none",
        edgecolor=layer.edge if layer.edge else "none",
        linewidth=layer.lw,
        linestyle=layer.ls,
        joinstyle="round",
        capstyle="round",
        zorder=layer.zorder,
    )
    if layer.alpha is not None:
        patch.set_alpha(layer.alpha)
    ax.add_patch(patch)


# ---------------------------------------------------------------------------
# Projection selection
# ---------------------------------------------------------------------------
def utm_zone(lon: float, lat: float) -> int:
    lon = ((lon + 180.0) % 360.0) - 180.0
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    if 56.0 <= lat < 64.0 and 3.0 <= lon < 12.0:
        zone = 32
    if 72.0 <= lat <= 84.0:
        if 0.0 <= lon < 9.0:
            zone = 31
        elif 9.0 <= lon < 21.0:
            zone = 33
        elif 21.0 <= lon < 33.0:
            zone = 35
        elif 33.0 <= lon < 42.0:
            zone = 37
    return max(1, min(60, zone))


@dataclass
class Projection:
    crs: Any
    name: str
    short: str
    kind: str
    epsg: int | None
    lon0: float
    transformer: Any
    inverse: Any

    def tf(self, x: Any, y: Any) -> tuple[np.ndarray, np.ndarray]:
        xs = shift_lon_values(x, self.lon0)
        X, Y = self.transformer.transform(xs, np.asarray(y, dtype=float))
        return np.asarray(X, dtype=float), np.asarray(Y, dtype=float)

    def tf_raw(self, lon_shifted: Any, y: Any) -> tuple[np.ndarray, np.ndarray]:
        X, Y = self.transformer.transform(np.asarray(lon_shifted, dtype=float), np.asarray(y, dtype=float))
        return np.asarray(X, dtype=float), np.asarray(Y, dtype=float)

    def inv_lonlat(self, X: Any, Y: Any) -> tuple[np.ndarray, np.ndarray]:
        lon, lat = self.inverse.transform(np.asarray(X, dtype=float), np.asarray(Y, dtype=float))
        return np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)


def choose_projection(geom: Any) -> Projection:
    minx, miny, maxx, maxy = geom.bounds
    lon0 = (minx + maxx) / 2.0 if (maxx - minx) <= 180.0 else float(geom.representative_point().x)
    shifted = shift_geom(geom, lon0)
    bminx, bminy, bmaxx, bmaxy = shifted.bounds
    lon_span = bmaxx - bminx
    lat_span = bmaxy - bminy
    cx = (bminx + bmaxx) / 2.0
    cy = (bminy + bmaxy) / 2.0
    lon_center = ((cx + 180.0) % 360.0) - 180.0

    epsg: int | None = None
    if cy <= -80.0:
        crs = CRS.from_epsg(3031)
        kind = "polar"
        name = "WGS 84 / Antarctic Polar Stereographic (EPSG:3031)"
        short = "Polar stereographic"
        epsg = 3031
    elif cy >= 80.0:
        crs = CRS.from_epsg(3413)
        kind = "polar"
        name = "WGS 84 / NSIDC Sea Ice Polar Stereographic North (EPSG:3413)"
        short = "Polar stereographic"
        epsg = 3413
    elif lon_span <= 10.5 and lat_span <= 12.5 and abs(cy) < 80.0:
        zone = utm_zone(cx, cy)
        epsg = (32600 if cy >= 0 else 32700) + zone
        crs = CRS.from_epsg(epsg)
        kind = "utm"
        hemisphere = "N" if cy >= 0 else "S"
        name = f"WGS 84 / UTM zone {zone}{hemisphere} (EPSG:{epsg})"
        short = f"UTM {zone}{hemisphere}"
    else:
        lat1 = bminy + lat_span / 6.0
        lat2 = bmaxy - lat_span / 6.0
        if abs(lat2 - lat1) < 0.02:
            lat1, lat2 = cy - 1.0, cy + 1.0
        lat1 = max(-89.0, min(89.0, lat1))
        lat2 = max(-89.0, min(89.0, lat2))
        proj4 = (
            f"+proj=aea +lat_1={lat1:.6f} +lat_2={lat2:.6f} +lat_0={cy:.6f} "
            f"+lon_0={cx:.6f} +datum=WGS84 +units=m +no_defs"
        )
        crs = CRS.from_proj4(proj4)
        kind = "aea"
        name = f"Albers Equal Area (WGS 84; standard parallels {lat1:.2f}°, {lat2:.2f}°)"
        short = "Albers equal-area"

    transformer = Transformer.from_crs(4326, crs, always_xy=True)
    inverse = Transformer.from_crs(crs, 4326, always_xy=True)
    return Projection(
        crs=crs,
        name=name,
        short=short,
        kind=kind,
        epsg=epsg,
        lon0=lon0,
        transformer=transformer,
        inverse=inverse,
    )


def choose_standard_scale(width_m: float, height_m: float) -> int:
    usable_w = MAIN_W * 0.84
    usable_h = MAIN_H * 0.84
    required = max(width_m * 1000.0 / usable_w, height_m * 1000.0 / usable_h)
    for step in SCALE_STEPS:
        if step >= required:
            return step
    exponent = 10.0 ** math.floor(math.log10(max(required, 1.0)))
    for mantissa in (1.0, 2.0, 2.5, 5.0, 10.0):
        candidate = int(mantissa * exponent)
        if candidate >= required:
            return candidate
    return int(round(required))


# ---------------------------------------------------------------------------
# Main map
# ---------------------------------------------------------------------------
def _crossing_x_at_y(X: np.ndarray, Y: np.ndarray, target: float) -> float | None:
    for index in range(len(X) - 1):
        y0, y1 = Y[index], Y[index + 1]
        if (y0 - target) * (y1 - target) <= 0.0 and abs(y1 - y0) > 1e-12:
            t = (target - y0) / (y1 - y0)
            if -1e-9 <= t <= 1.0 + 1e-9:
                return float(X[index] + t * (X[index + 1] - X[index]))
    return None


def _crossing_y_at_x(X: np.ndarray, Y: np.ndarray, target: float) -> float | None:
    for index in range(len(X) - 1):
        x0, x1 = X[index], X[index + 1]
        if (x0 - target) * (x1 - target) <= 0.0 and abs(x1 - x0) > 1e-12:
            t = (target - x0) / (x1 - x0)
            if -1e-9 <= t <= 1.0 + 1e-9:
                return float(Y[index] + t * (Y[index + 1] - Y[index]))
    return None


def draw_main_graticule(ax: Any, proj: Projection, xlim: tuple[float, float], ylim: tuple[float, float], mm: float) -> None:
    xs = [xlim[0], xlim[1], (xlim[0] + xlim[1]) / 2.0]
    ys = [ylim[0], ylim[1], (ylim[0] + ylim[1]) / 2.0]
    gx, gy = np.meshgrid(xs, ys)
    lon_corners, lat_corners = proj.inv_lonlat(gx.ravel(), gy.ravel())
    lon_min, lon_max = float(np.min(lon_corners)), float(np.max(lon_corners))
    lat_min, lat_max = float(np.min(lat_corners)), float(np.max(lat_corners))
    lat_min = max(-89.5, lat_min)
    lat_max = min(89.5, lat_max)
    lon_span = lon_max - lon_min
    lat_span = lat_max - lat_min
    lon_step = nice_step(lon_span, 4)
    lat_step = nice_step(lat_span, 4)

    lat_from = max(-89.5, lat_min - 0.25 * lat_span - 0.05)
    lat_to = min(89.5, lat_max + 0.25 * lat_span + 0.05)
    lon_from = lon_min - 0.25 * lon_span - 0.05
    lon_to = lon_max + 0.25 * lon_span + 0.05

    lon_values: list[float] = []
    current = math.ceil((lon_min - 1e-9) / lon_step) * lon_step
    while current <= lon_max + 1e-9 and len(lon_values) < 12:
        lon_values.append(current)
        current += lon_step
    for value in lon_values:
        lats = np.linspace(lat_from, lat_to, 140)
        X, Y = proj.tf_raw(np.full_like(lats, value), lats)
        if not (np.all(np.isfinite(X)) and np.all(np.isfinite(Y))):
            continue
        ax.plot(X, Y, color=C_GRID, lw=0.35, ls=(0, (5, 3)), zorder=1.2, alpha=0.85, clip_on=True)
        xc = _crossing_x_at_y(X, Y, ylim[0])
        if xc is None:
            continue
        if not (xlim[0] + 0.025 * (xlim[1] - xlim[0]) < xc < xlim[1] - 0.025 * (xlim[1] - xlim[0])):
            continue
        ax.plot([xc, xc], [ylim[0], ylim[0] + 2.4 * mm], color=C_TEXT, lw=0.7, zorder=22, clip_on=True)
        ax.annotate(
            fmt_degree(value, "lon", lon_step),
            (xc, ylim[0]),
            xytext=(0, -3.8),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=7,
            color=C_TEXT,
            annotation_clip=False,
            zorder=25,
        )

    lat_values: list[float] = []
    current = math.ceil((lat_min - 1e-9) / lat_step) * lat_step
    while current <= lat_max + 1e-9 and len(lat_values) < 12:
        lat_values.append(current)
        current += lat_step
    for value in lat_values:
        lons = np.linspace(lon_from, lon_to, 150)
        X, Y = proj.tf_raw(lons, np.full_like(lons, value))
        if not (np.all(np.isfinite(X)) and np.all(np.isfinite(Y))):
            continue
        ax.plot(X, Y, color=C_GRID, lw=0.35, ls=(0, (5, 3)), zorder=1.2, alpha=0.85, clip_on=True)
        yc = _crossing_y_at_x(X, Y, xlim[0])
        if yc is None:
            continue
        if not (ylim[0] + 0.03 * (ylim[1] - ylim[0]) < yc < ylim[1] - 0.03 * (ylim[1] - ylim[0])):
            continue
        ax.plot([xlim[0], xlim[0] + 2.4 * mm], [yc, yc], color=C_TEXT, lw=0.7, zorder=22, clip_on=True)
        ax.annotate(
            fmt_degree(value, "lat", lat_step),
            (xlim[0], yc),
            xytext=(-3.8, 0),
            textcoords="offset points",
            ha="right",
            va="center",
            rotation=90,
            fontsize=7,
            color=C_TEXT,
            annotation_clip=False,
            zorder=25,
        )


def _main_layers(data: MapData) -> list[Layer]:
    layers: list[Layer] = []
    if data.level == 0:
        for _, geom, cid in data.countries:
            if cid == data.country_id:
                continue
            layers.append(Layer(geom, C_OTHER_FILL, C_OTHER_EDGE, 0.4, zorder=2))
    else:
        for _, geom, cid in data.countries:
            if cid == data.country_id:
                continue
            layers.append(Layer(geom, C_OTHER_FILL, C_OTHER_EDGE, 0.35, zorder=1.5))
        if data.level == 1:
            for _, geom, fid in data.adm1_all:
                if fid == data.selected_id:
                    continue
                layers.append(Layer(geom, C_CONTEXT_FILL, C_CONTEXT_EDGE, 0.5, zorder=3))
        else:
            for _, geom, fid in data.adm1_all:
                if fid == data.adm1_id:
                    continue
                layers.append(Layer(geom, C_OTHER_FILL, C_OTHER_EDGE, 0.35, zorder=2))
            for _, geom, fid in data.adm2_siblings:
                if data.mode == "boundary" and fid == data.selected_id:
                    continue
                layers.append(Layer(geom, C_CONTEXT_FILL, C_CONTEXT_EDGE, 0.55, zorder=3))
            if data.parent_adm1_geom is not None:
                layers.append(Layer(data.parent_adm1_geom, None, C_PARENT_EDGE, 1.0, zorder=4))
    layers.append(Layer(data.selected_geom, C_STUDY_FILL, None, 0.0, alpha=C_STUDY_ALPHA, zorder=5))
    layers.append(Layer(data.selected_geom, None, C_STUDY_EDGE, 1.8, zorder=6))
    return layers


def _bbox_overlap_area(projected: Any, rect: tuple[float, float, float, float]) -> float:
    try:
        return float(projected.intersection(box(*rect)).area)
    except Exception:
        return 0.0


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def _draw_scalebar_and_north(
    ax: Any,
    proj: Projection,
    scale: int,
    mm: float,
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    projected_selected: Any,
) -> None:
    bar_m = nice_1_2_5(0.30 * MAIN_W * mm)
    if bar_m / mm > 0.42 * MAIN_W:
        bar_m = nice_1_2_5(0.42 * MAIN_W * mm)
    bar_mm = bar_m / mm
    box_w_mm = max(bar_mm + 13.0, 38.0)
    box_h_mm = 17.2
    margin_mm = 4.0

    def corner_rect(corner: str, w_mm: float, h_mm: float) -> tuple[float, float, float, float]:
        if corner == "br":
            x1 = xlim[1] - margin_mm * mm
            y0 = ylim[0] + margin_mm * mm
        elif corner == "bl":
            x1 = xlim[0] + (margin_mm + w_mm) * mm
            y0 = ylim[0] + margin_mm * mm
        elif corner == "tr":
            x1 = xlim[1] - margin_mm * mm
            y0 = ylim[1] - (margin_mm + h_mm) * mm
        else:
            x1 = xlim[0] + (margin_mm + w_mm) * mm
            y0 = ylim[1] - (margin_mm + h_mm) * mm
        return (x1 - w_mm * mm, y0, x1, y0 + h_mm * mm)

    scale_corners = ["br", "bl", "tr", "tl"]
    scale_choice = min(
        scale_corners,
        key=lambda c: (_bbox_overlap_area(projected_selected, corner_rect(c, box_w_mm, box_h_mm)), scale_corners.index(c)),
    )
    srect = corner_rect(scale_choice, box_w_mm, box_h_mm)
    ax.add_patch(Rectangle((srect[0], srect[1]), srect[2] - srect[0], srect[3] - srect[1], fc="white", ec="none", alpha=0.88, zorder=40))

    left = srect[0] + 4.0 * mm
    bottom = srect[1]
    scale_caption = (
        f"Scale 1:{scale:,} at A4" if proj.kind == "utm" else f"Representative scale 1:{scale:,} at A4"
    )
    ax.text(left, bottom + box_h_mm * mm - 3.0 * mm, scale_caption, fontsize=7.4, ha="left", va="top", color=C_TEXT, zorder=42)
    y_bar = bottom + 3.0 * mm
    bar_h = 1.5 * mm
    half = bar_m / 2.0
    ax.add_patch(Rectangle((left, y_bar), half, bar_h, fc="black", ec="black", lw=0.6, zorder=42))
    ax.add_patch(Rectangle((left + half, y_bar), half, bar_h, fc="white", ec="black", lw=0.6, zorder=42))
    if bar_m >= 1000.0:
        full_label = f"{bar_m / 1000.0:g} km"
        half_label = f"{bar_m / 2000.0:g}"
    else:
        full_label = f"{bar_m:g} m"
        half_label = f"{bar_m / 2.0:g}"
    for xpos, label in ((left, "0"), (left + half, half_label), (left + bar_m, full_label)):
        ax.text(xpos, y_bar + bar_h + 1.1 * mm, label, fontsize=7.2, ha="center", va="bottom", zorder=42, color=C_TEXT)

    north_w_mm = 12.0
    north_h_mm = 19.5
    north_order = ["tr", "tl", "br", "bl"]

    def north_score(corner: str) -> tuple[float, int]:
        rect = corner_rect(corner, north_w_mm, north_h_mm)
        score = _bbox_overlap_area(projected_selected, rect)
        if _rects_overlap(rect, srect, pad=1.0 * mm):
            score += 1e15
        return (score, north_order.index(corner))

    north_choice = min(north_order, key=north_score)
    nrect = corner_rect(north_choice, north_w_mm, north_h_mm)
    ax.add_patch(Rectangle((nrect[0], nrect[1]), nrect[2] - nrect[0], nrect[3] - nrect[1], fc="white", ec="none", alpha=0.86, zorder=40))
    nx = (nrect[0] + nrect[2]) / 2.0
    ny = nrect[1] + 4.0 * mm
    length = 13.0 * mm
    width = 3.8 * mm
    ax.add_patch(MPoly([(nx, ny + length), (nx - width, ny), (nx, ny + length * 0.28)], fc="black", ec="black", lw=0.7, zorder=43))
    ax.add_patch(MPoly([(nx, ny + length), (nx + width, ny), (nx, ny + length * 0.28)], fc="white", ec="black", lw=0.7, zorder=43))
    ax.text(nx, ny + length + 1.1 * mm, "N", ha="center", va="bottom", fontsize=11, fontweight="bold", zorder=43, color=C_TEXT)


class MainLabelPlacer:
    def __init__(self, width_mm: float, height_mm: float) -> None:
        self.w = width_mm
        self.h = height_mm
        self.boxes: list[tuple[float, float, float, float]] = []

    def reserve_box(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.boxes.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))

    def can_place_box(self, x0: float, y0: float, x1: float, y1: float, margin: float = 0.8) -> bool:
        if x0 < 1.2 or y0 < 1.2 or x1 > self.w - 1.2 or y1 > self.h - 1.2:
            return False
        for a0, b0, a1, b1 in self.boxes:
            if x0 < a1 + margin and x1 > a0 - margin and y0 < b1 + margin and y1 > b0 - margin:
                return False
        return True


def _wrap_label(name: str, max_chars: int) -> str:
    if len(name) <= max_chars:
        return name
    words = name.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if len(trial) <= max_chars:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines[:3])


def _choose_label_anchor(
    polygon: Any,
    default_point: Any,
    annotation_positions: list[tuple[float, float, Any]],
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    mm: float,
    block_w_mm: float,
    name_h_mm: float,
    area_h_mm: float,
) -> Any:
    minx, miny, maxx, maxy = polygon.bounds
    half_w = block_w_mm / 2.0 + 2.5
    need_top = name_h_mm / 2.0 + 2.5
    need_bottom = name_h_mm / 2.0 + 4.0 + area_h_mm + 2.5
    x_lo = max(minx, xlim[0] + half_w * mm)
    x_hi = min(maxx, xlim[1] - half_w * mm)
    y_lo = max(miny, ylim[0] + need_bottom * mm)
    y_hi = min(maxy, ylim[1] - need_top * mm)
    if x_lo >= x_hi or y_lo >= y_hi:
        x_lo = max(minx, xlim[0] + 2.0 * mm)
        x_hi = min(maxx, xlim[1] - 2.0 * mm)
        y_lo = max(miny, ylim[0] + 2.0 * mm)
        y_hi = min(maxy, ylim[1] - 2.0 * mm)
    if x_lo >= x_hi or y_lo >= y_hi:
        return default_point

    annotation_points = [Point(item[0], item[1]) for item in annotation_positions]
    best = default_point
    best_score = -1e18
    for gx in np.linspace(x_lo, x_hi, 9):
        for gy in np.linspace(y_lo, y_hi, 9):
            candidate = Point(float(gx), float(gy))
            if not polygon.contains(candidate):
                continue
            if annotation_points:
                nearest_mm = min(candidate.distance(point) for point in annotation_points) / mm
                near_score = min(nearest_mm, 60.0)
            else:
                near_score = 0.0
            boundary_mm = polygon.boundary.distance(candidate) / mm
            score = near_score + min(boundary_mm, 8.0) * 0.4 - (candidate.distance(default_point) / mm) * 0.03
            if score > best_score:
                best_score = score
                best = candidate
    return best


def _draw_main_annotations(
    ax: Any,
    data: MapData,
    projection: Projection,
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    placer: MainLabelPlacer,
    positions: list[tuple[float, float, Any]],
) -> None:
    xspan = xlim[1] - xlim[0]
    yspan = ylim[1] - ylim[0]
    in_frame: list[tuple[float, float, Any]] = []
    for x, y, annotation in positions:
        if not (xlim[0] <= x <= xlim[1] and ylim[0] <= y <= ylim[1]):
            continue
        in_frame.append((x, y, annotation))
        mx = (x - xlim[0]) / xspan * placer.w
        my = (y - ylim[0]) / yspan * placer.h
        placer.reserve_box(mx - 1.4, my - 1.4, mx + 1.4, my + 1.4)
        color = C_WATER if annotation.approximate else C_TEXT
        marker = "^" if annotation.approximate else "o"
        size = 8.0 if annotation.approximate else 5.2
        ax.plot(x, y, marker=marker, ms=size, mfc=color, mec="white", mew=0.7, ls="none", zorder=35)

    candidates = [
        (9, 0, "left"),
        (-9, 0, "right"),
        (0, 10, "center"),
        (0, -13, "center"),
        (9, 9, "left"),
        (-9, 9, "right"),
        (9, -11, "left"),
        (-9, -11, "right"),
        (0, 20, "center"),
        (0, -22, "center"),
        (15, 16, "left"),
        (-15, 16, "right"),
        (15, -18, "left"),
        (-15, -18, "right"),
    ]
    for x, y, annotation in in_frame:
        color = C_WATER if annotation.approximate else C_TEXT
        text = f"{annotation.name}\n(approx. location)" if annotation.approximate else annotation.name
        mx = (x - xlim[0]) / xspan * placer.w
        my = (y - ylim[0]) / yspan * placer.h
        width_mm, height_mm = text_size_mm(text, 7.6)
        chosen: tuple[float, float, str] | None = None
        for dx, dy, align in candidates:
            anchor_x = mx + dx * 0.3528
            anchor_y = my + dy * 0.3528
            if align == "left":
                x0, x1 = anchor_x, anchor_x + width_mm
            elif align == "right":
                x0, x1 = anchor_x - width_mm, anchor_x
            else:
                x0, x1 = anchor_x - width_mm / 2.0, anchor_x + width_mm / 2.0
            y0, y1 = anchor_y - height_mm / 2.0, anchor_y + height_mm / 2.0
            if placer.can_place_box(x0, y0, x1, y1):
                placer.reserve_box(x0, y0, x1, y1)
                chosen = (dx, dy, align)
                break
        if chosen is None:
            chosen = (9, 0, "left")
        dx, dy, align = chosen
        ax.annotate(
            text,
            (x, y),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=align,
            va="center",
            fontsize=7.6,
            color=color,
            zorder=36,
            linespacing=1.05,
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="none", alpha=0.84),
        )


def draw_main_map(fig: Any, data: MapData) -> dict[str, Any]:
    projection = choose_projection(data.selected_geom)
    area_km2 = geodesic_area_km2(data.selected_geom)
    selected_projected = shapely_transform(projection.tf, data.selected_geom)
    minx, miny, maxx, maxy = selected_projected.bounds
    scale = choose_standard_scale(maxx - minx, maxy - miny)
    mm = scale / 1000.0
    xlim = ((minx + maxx) / 2.0 - MAIN_W * mm / 2.0, (minx + maxx) / 2.0 + MAIN_W * mm / 2.0)
    ylim = ((miny + maxy) / 2.0 - MAIN_H * mm / 2.0, (miny + maxy) / 2.0 + MAIN_H * mm / 2.0)

    ax = axmm(fig, MAIN_X, MAIN_Y, MAIN_W, MAIN_H)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("auto")
    ax.set_facecolor(C_BG_MAIN)
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_linewidth(1.0)
        spine.set_color(C_TEXT)

    draw_main_graticule(ax, projection, xlim, ylim, mm)
    for layer in _main_layers(data):
        add_geom(ax, layer.geom, projection.tf, layer)

    annotation_positions: list[tuple[float, float, Any]] = []
    for annotation in data.annotations:
        try:
            X, Y = projection.tf(np.asarray([annotation.lon]), np.asarray([annotation.lat]))
        except Exception:
            continue
        if np.isfinite(X[0]) and np.isfinite(Y[0]):
            annotation_positions.append((float(X[0]), float(Y[0]), annotation))

    point = selected_projected.representative_point()
    display_name = data.selected_name
    label_text = _wrap_label(display_name, 30)
    fs = 11.5 if len(display_name) <= 24 else 10.0
    nlines = label_text.count("\n") + 1
    name_w, name_h = text_size_mm(label_text, fs, bold=True)
    area_text = f"Study area ≈ {fmt_area(area_km2)}"
    area_w, area_h = text_size_mm(area_text, 8.0)
    anchor = _choose_label_anchor(
        selected_projected,
        point,
        annotation_positions,
        xlim,
        ylim,
        mm,
        max(name_w, area_w),
        name_h,
        area_h,
    )
    anchor_mm_x = (anchor.x - xlim[0]) / (xlim[1] - xlim[0]) * MAIN_W
    anchor_mm_y = (anchor.y - ylim[0]) / (ylim[1] - ylim[0]) * MAIN_H
    placer = MainLabelPlacer(MAIN_W, MAIN_H)
    placer.reserve_box(anchor_mm_x - name_w / 2.0, anchor_mm_y - name_h / 2.0, anchor_mm_x + name_w / 2.0, anchor_mm_y + name_h / 2.0)
    dy_pt = -((fs * 1.2 * nlines) + 4.0)
    area_top_mm = anchor_mm_y + dy_pt * 0.3528
    placer.reserve_box(anchor_mm_x - area_w / 2.0, area_top_mm - area_h, anchor_mm_x + area_w / 2.0, area_top_mm)

    ax.annotate(
        label_text,
        (anchor.x, anchor.y),
        xytext=(0, 0),
        textcoords="offset points",
        ha="center",
        va="center",
        fontsize=fs,
        fontweight="bold",
        color=C_STUDY_EDGE,
        zorder=30,
        linespacing=1.05,
        bbox=dict(boxstyle="round,pad=0.28", fc="white", ec="none", alpha=0.80),
    )
    ax.annotate(
        area_text,
        (anchor.x, anchor.y),
        xytext=(0, dy_pt),
        textcoords="offset points",
        ha="center",
        va="top",
        fontsize=8.0,
        color=C_STUDY_EDGE,
        zorder=30,
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="none", alpha=0.76),
    )

    _draw_main_annotations(ax, data, projection, xlim, ylim, placer, annotation_positions)
    _draw_scalebar_and_north(ax, projection, scale, mm, xlim, ylim, selected_projected)
    return {
        "ax": ax,
        "projection": projection,
        "scale": scale,
        "area_km2": area_km2,
        "selected_projected": selected_projected,
        "xlim": xlim,
        "ylim": ylim,
        "mm": mm,
    }
