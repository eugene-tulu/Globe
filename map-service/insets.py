from __future__ import annotations

import math
from typing import Any

import numpy as np
from matplotlib.patches import Rectangle
from shapely.geometry import box

from data import MapData
from drawing import (
    C_ACCENT,
    C_BG_INSET_LAND,
    C_BG_INSET_WATER,
    C_CONTEXT_EDGE,
    C_CONTEXT_FILL,
    C_GRID_INSET,
    C_GREY,
    C_OTHER_EDGE,
    C_OTHER_FILL,
    C_PARENT_EDGE,
    C_PARENT_FILL,
    C_SECONDARY_EDGE,
    C_SECONDARY_FILL,
    C_STUDY_EDGE,
    C_STUDY_FILL,
    C_TEXT,
    C_WATER,
    Layer,
    add_geom,
)
from geo_utils import (
    clean_text,
    fmt_degree,
    iter_polys,
    nice_1_2_5,
    nice_step,
    shift_geom,
    shift_lon_values,
    text_size_mm,
    text_width_mm,
)


class LabelPlacer:
    def __init__(self, width_mm: float, height_mm: float) -> None:
        self.w = width_mm
        self.h = height_mm
        self.boxes: list[tuple[float, float, float, float]] = []

    def reserve(self, cx: float, cy: float, width: float, height: float) -> None:
        self.boxes.append((cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0))

    def can_place(self, cx: float, cy: float, width: float, height: float, margin: float = 0.7) -> bool:
        x0, x1 = cx - width / 2.0, cx + width / 2.0
        y0, y1 = cy - height / 2.0, cy + height / 2.0
        if x0 < 0.8 or y0 < 0.8 or x1 > self.w - 0.8 or y1 > self.h - 0.8:
            return False
        for bx0, by0, bx1, by1 in self.boxes:
            if x0 < bx1 + margin and x1 > bx0 - margin and y0 < by1 + margin and y1 > by0 - margin:
                return False
        return True

    def place(self, cx: float, cy: float, width: float, height: float, margin: float = 0.7) -> bool:
        if not self.can_place(cx, cy, width, height, margin):
            return False
        self.reserve(cx, cy, width, height)
        return True


def _bounds_for_center(geom: Any) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = geom.bounds
    if maxx - minx > 180.0:
        polys = sorted(iter_polys(geom), key=lambda part: part.area, reverse=True)
        if polys:
            return polys[0].bounds
    return minx, miny, maxx, maxy


def fit_view(
    bounds: tuple[float, float, float, float],
    frame_w: float,
    frame_h: float,
    pad_frac: float = 0.10,
    min_pad: float = 0.02,
) -> tuple[tuple[float, float, float, float], tuple[float, float], float]:
    minx, miny, maxx, maxy = bounds
    width = max(maxx - minx, 1e-6)
    height = max(maxy - miny, 1e-6)
    pad_x = max(width * pad_frac, min_pad)
    pad_y = max(height * pad_frac, min_pad)
    cx = (minx + maxx) / 2.0
    cy = (miny + maxy) / 2.0
    cy_clamped = max(-82.0, min(82.0, cy))
    coslat = max(math.cos(math.radians(cy_clamped)), 0.14)
    aspect = 1.0 / coslat
    ratio = (frame_w / frame_h) * aspect
    span_h = max(height + 2.0 * pad_y, (width + 2.0 * pad_x) / ratio)
    span_w = span_h * ratio
    view = (cx - span_w / 2.0, cx + span_w / 2.0, cy - span_h / 2.0, cy + span_h / 2.0)
    return view, (cx, cy), coslat


def setup_inset_axes(ax: Any, view: tuple[float, float, float, float], facecolor: str) -> None:
    x0, x1, y0, y1 = view
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("auto")
    ax.set_facecolor(facecolor)
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_linewidth(0.8)
        spine.set_color(C_TEXT)


def _add_title(ax: Any, placer: LabelPlacer, text: str) -> None:
    shown = clean_text(text, 40)
    if len(shown) > 32:
        shown = shown[:31] + "…"
    ax.text(
        0.018,
        0.978,
        shown,
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=8,
        fontweight="bold",
        color=C_TEXT,
        zorder=60,
        bbox=dict(boxstyle="round,pad=0.24", fc="white", ec="none", alpha=0.92),
    )
    width_mm, height_mm = text_size_mm(shown, 8, bold=True)
    placer.reserve(0.018 * placer.w + width_mm / 2.0, placer.h - 0.022 * placer.h - height_mm / 2.0, width_mm, height_mm)


def inset_graticule(ax: Any, view: tuple[float, float, float, float], fontsize: float = 6.4) -> None:
    x0, x1, y0, y1 = view
    lon_step = nice_step(x1 - x0, 4)
    lat_step = nice_step(y1 - y0, 4)
    tick_len_x = (x1 - x0) * 0.015
    tick_len_y = (y1 - y0) * 0.02

    value = math.ceil((x0 - 1e-9) / lon_step) * lon_step
    for _ in range(14):
        if value > x1 + 1e-9:
            break
        ax.plot([value, value], [y0, y1], color=C_GRID_INSET, lw=0.3, ls=(0, (2, 2)), alpha=0.6, zorder=1.5)
        ax.plot([value, value], [y0, y0 + tick_len_y], color=C_TEXT, lw=0.65, zorder=30)
        ax.annotate(
            fmt_degree(value, "lon", lon_step),
            (value, y0),
            xytext=(0, -2.4),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=fontsize,
            color=C_TEXT,
            annotation_clip=False,
            zorder=35,
        )
        value += lon_step

    value = math.ceil((y0 - 1e-9) / lat_step) * lat_step
    for _ in range(14):
        if value > y1 + 1e-9:
            break
        ax.plot([x0, x1], [value, value], color=C_GRID_INSET, lw=0.3, ls=(0, (2, 2)), alpha=0.6, zorder=1.5)
        ax.plot([x0, x0 + tick_len_x], [value, value], color=C_TEXT, lw=0.65, zorder=30)
        ax.annotate(
            fmt_degree(value, "lat", lat_step),
            (x0, value),
            xytext=(-2.4, 0),
            textcoords="offset points",
            ha="right",
            va="center",
            rotation=90,
            fontsize=fontsize,
            color=C_TEXT,
            annotation_clip=False,
            zorder=35,
        )
        value += lat_step


def inset_scalebar(ax: Any, view: tuple[float, float, float, float], coslat: float, frame_w: float, fontsize: float = 6.4) -> None:
    x0, x1, y0, y1 = view
    width_km = (x1 - x0) * 111.32 * coslat
    target = 0.32 * width_km
    km = nice_1_2_5(target)
    if km <= 0:
        km = 1.0
    while km / (111.32 * coslat) > 0.42 * (x1 - x0) and km > 0.001:
        km /= 2.0
    bar_deg = km / (111.32 * coslat)
    margin_x = (x1 - x0) * 0.03
    margin_y = (y1 - y0) * 0.055
    bx1 = x1 - margin_x
    bx0 = bx1 - bar_deg
    by0 = y0 + margin_y
    bar_h = (y1 - y0) * 0.026
    box_h = (y1 - y0) * 0.12
    box_pad_x = (x1 - x0) * 0.022
    ax.add_patch(
        Rectangle(
            (bx0 - box_pad_x, by0 - (y1 - y0) * 0.02),
            bar_deg + 2.0 * box_pad_x,
            box_h,
            fc="white",
            ec="none",
            alpha=0.86,
            zorder=30,
        )
    )
    ax.add_patch(Rectangle((bx0, by0), bar_deg / 2.0, bar_h, fc="black", ec="black", lw=0.5, zorder=31))
    ax.add_patch(Rectangle((bx0 + bar_deg / 2.0, by0), bar_deg / 2.0, bar_h, fc="white", ec="black", lw=0.5, zorder=31))

    half_mm = (bar_deg / 2.0) / (x1 - x0) * frame_w
    full_text = f"{km:g} km"
    mid_text = f"{km / 2.0:g}"
    show_mid = (
        half_mm >= (text_width_mm(mid_text, fontsize) + text_width_mm(full_text, fontsize)) / 2.0 + 1.8
        and half_mm >= (text_width_mm("0", fontsize) + text_width_mm(mid_text, fontsize)) / 2.0 + 1.8
    )
    labels: list[tuple[float, str, str]] = [(bx0, "0", "left")]
    if show_mid:
        labels.append((bx0 + bar_deg / 2.0, mid_text, "center"))
    labels.append((bx1, full_text, "right"))
    for xpos, text, align in labels:
        ax.text(xpos, by0 + bar_h * 1.55, text, ha=align, va="bottom", fontsize=fontsize, zorder=32, color=C_TEXT)


def add_country_labels(
    ax: Any,
    placer: LabelPlacer,
    features: list[tuple[str, Any, str]],
    view: tuple[float, float, float, float],
    lon_c: float,
    skip_ids: set[str],
    fontsize: float = 6.2,
    color: str = C_GREY,
) -> None:
    x0, x1, y0, y1 = view
    view_box = box(x0, y0, x1, y1)
    view_area = max((x1 - x0) * (y1 - y0), 1e-9)
    for name, geom, fid in features:
        if fid in skip_ids:
            continue
        shifted = shift_geom(geom, lon_c)
        try:
            clipped = shifted.intersection(view_box)
        except Exception:
            continue
        if clipped.is_empty or clipped.area < 0.025 * view_area:
            continue
        point = clipped.representative_point()
        fx = (point.x - x0) / (x1 - x0)
        fy = (point.y - y0) / (y1 - y0)
        if not (0.06 < fx < 0.94 and 0.10 < fy < 0.90):
            continue
        text = name.upper()
        fs = fontsize if len(text) <= 12 else fontsize - 0.4 if len(text) <= 16 else fontsize - 0.8
        width_mm, height_mm = text_size_mm(text, fs)
        if placer.place(fx * placer.w, fy * placer.h, width_mm, height_mm):
            ax.text(
                point.x,
                point.y,
                text,
                ha="center",
                va="center",
                fontsize=fs,
                color=color,
                style="italic",
                zorder=25,
                clip_on=True,
            )


def place_callout(
    ax: Any,
    placer: LabelPlacer,
    star_xy: tuple[float, float],
    text: str,
    color: str,
    fontsize: float,
    candidates: list[tuple[float, float]],
    view: tuple[float, float, float, float],
) -> bool:
    x0, x1, y0, y1 = view
    sx, sy = star_xy
    fx = (sx - x0) / (x1 - x0)
    fy = (sy - y0) / (y1 - y0)
    width_mm, height_mm = text_size_mm(text, fontsize, bold=True)
    for dfx, dfy in candidates:
        tx_f = fx + dfx
        ty_f = fy + dfy
        cx_mm = tx_f * placer.w
        cy_mm = ty_f * placer.h
        if not placer.can_place(cx_mm, cy_mm, width_mm, height_mm):
            continue
        placer.reserve(cx_mm, cy_mm, width_mm, height_mm)
        tx = x0 + tx_f * (x1 - x0)
        ty = y0 + ty_f * (y1 - y0)
        ax.annotate(
            text,
            xy=(sx, sy),
            xytext=(tx, ty),
            textcoords="data",
            ha="center",
            va="center",
            fontsize=fontsize,
            fontweight="bold",
            color=color,
            zorder=45,
            linespacing=1.05,
            bbox=dict(boxstyle="round,pad=0.24", fc="white", ec="none", alpha=0.88),
            arrowprops=dict(arrowstyle="-", lw=0.6, color=color, shrinkA=0, shrinkB=3.5),
        )
        return True
    return False


def _place_region_label(
    ax: Any,
    placer: LabelPlacer,
    shifted_geom: Any,
    text: str,
    color: str,
    fontsize: float,
    view: tuple[float, float, float, float],
) -> bool:
    x0, x1, y0, y1 = view
    point = shifted_geom.representative_point()
    fx = (point.x - x0) / (x1 - x0)
    fy = (point.y - y0) / (y1 - y0)
    if not (0.06 < fx < 0.94 and 0.08 < fy < 0.90):
        return False
    width_mm, height_mm = text_size_mm(text, fontsize, bold=True)
    if not placer.place(fx * placer.w, fy * placer.h, width_mm, height_mm):
        return False
    ax.text(
        point.x,
        point.y,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        zorder=26,
        linespacing=1.0,
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.84),
    )
    return True


def _add_min_extent_box(
    ax: Any,
    view: tuple[float, float, float, float],
    bounds: tuple[float, float, float, float],
    color: str = C_ACCENT,
    lw: float = 1.0,
    zorder: float = 10,
) -> None:
    x0, x1, y0, y1 = view
    sx0, sy0, sx1, sy1 = bounds
    min_size_x = (x1 - x0) * 0.012
    min_size_y = (y1 - y0) * 0.012
    if (sx1 - sx0) < min_size_x:
        mid = (sx0 + sx1) / 2.0
        sx0, sx1 = mid - min_size_x / 2.0, mid + min_size_x / 2.0
    if (sy1 - sy0) < min_size_y:
        mid = (sy0 + sy1) / 2.0
        sy0, sy1 = mid - min_size_y / 2.0, mid + min_size_y / 2.0
    eps_x = (x1 - x0) * 0.004
    eps_y = (y1 - y0) * 0.004
    ax.add_patch(
        Rectangle(
            (sx0 - eps_x, sy0 - eps_y),
            (sx1 - sx0) + 2.0 * eps_x,
            (sy1 - sy0) + 2.0 * eps_y,
            fill=False,
            ec=color,
            lw=lw,
            zorder=zorder,
            clip_on=True,
        )
    )


def draw_inset_country(ax: Any, data: MapData, frame_w: float, frame_h: float) -> None:
    b = _bounds_for_center(data.country_geom)
    lon_c = (b[0] + b[2]) / 2.0
    scountry = shift_geom(data.country_geom, lon_c)
    view, _, coslat = fit_view(scountry.bounds, frame_w, frame_h, pad_frac=0.09, min_pad=0.05)
    setup_inset_axes(ax, view, C_BG_INSET_WATER)
    placer = LabelPlacer(frame_w, frame_h)
    _add_title(ax, placer, f"Location in {data.country}")

    for _, geom, cid in data.countries:
        if cid == data.country_id:
            continue
        add_geom(ax, shift_geom(geom, lon_c), None, Layer(fill=C_OTHER_FILL, edge=C_OTHER_EDGE, lw=0.25, zorder=2))
    for _, geom, _fid in data.adm1_all:
        add_geom(ax, shift_geom(geom, lon_c), None, Layer(fill=C_SECONDARY_FILL, edge=C_SECONDARY_EDGE, lw=0.25, zorder=3))

    highlight_geom = data.selected_geom if data.level == 1 else data.parent_adm1_geom
    if highlight_geom is not None:
        add_geom(ax, shift_geom(highlight_geom, lon_c), None, Layer(fill=C_PARENT_FILL, edge=C_PARENT_EDGE, lw=0.55, zorder=5))
    add_geom(ax, scountry, None, Layer(edge=C_TEXT, lw=0.9, zorder=6))

    sgeom = shift_geom(data.selected_geom, lon_c)
    _add_min_extent_box(ax, view, sgeom.bounds, C_ACCENT, 1.05, 10)
    star = sgeom.representative_point()
    ax.plot(star.x, star.y, marker="*", ms=8.5, mfc=C_ACCENT, mec="white", mew=0.6, ls="none", zorder=42)
    callout_text = data.selected_name if len(data.selected_name) <= 22 else "Study area"
    place_callout(
        ax,
        placer,
        (star.x, star.y),
        callout_text,
        C_ACCENT,
        6.7,
        [(0.25, 0.16), (-0.25, 0.16), (0.25, -0.18), (-0.25, -0.18), (0.02, 0.26), (0.02, -0.27), (0.34, 0.0), (-0.34, 0.0)],
        view,
    )
    if data.level == 2 and data.parent_adm1_geom is not None and data.adm1_name:
        _place_region_label(ax, placer, shift_geom(data.parent_adm1_geom, lon_c), data.adm1_name.upper(), "#7A5A1E", 6.9, view)
    add_country_labels(ax, placer, data.countries, view, lon_c, {data.country_id}, fontsize=6.0)
    inset_graticule(ax, view, 6.3)
    inset_scalebar(ax, view, coslat, frame_w, 6.3)


def draw_inset_adm1(ax: Any, data: MapData, frame_w: float, frame_h: float) -> None:
    if data.parent_adm1_geom is None:
        return
    b = _bounds_for_center(data.parent_adm1_geom)
    lon_c = (b[0] + b[2]) / 2.0
    sparent = shift_geom(data.parent_adm1_geom, lon_c)
    view, _, coslat = fit_view(sparent.bounds, frame_w, frame_h, pad_frac=0.11, min_pad=0.02)
    setup_inset_axes(ax, view, C_BG_INSET_LAND)
    placer = LabelPlacer(frame_w, frame_h)
    _add_title(ax, placer, f"Location in {data.adm1_name}")

    for _, geom, fid in data.adm1_all:
        if fid == data.adm1_id:
            continue
        add_geom(ax, shift_geom(geom, lon_c), None, Layer(fill=C_OTHER_FILL, edge=C_OTHER_EDGE, lw=0.3, zorder=2))
    for _, geom, _fid in data.adm2_siblings:
        add_geom(ax, shift_geom(geom, lon_c), None, Layer(fill=C_SECONDARY_FILL, edge=C_SECONDARY_EDGE, lw=0.35, zorder=3))

    if data.mode == "aoi" and data.containing_id:
        match = [geom for _, geom, fid in data.adm2_siblings if fid == data.containing_id]
        if match:
            add_geom(ax, shift_geom(match[0], lon_c), None, Layer(fill=C_PARENT_FILL, edge=C_PARENT_EDGE, lw=0.55, zorder=5))
    elif data.mode == "boundary":
        match = [geom for _, geom, fid in data.adm2_siblings if fid == data.selected_id]
        if match:
            add_geom(
                ax,
                shift_geom(match[0], lon_c),
                None,
                Layer(fill=C_STUDY_FILL, edge=C_STUDY_EDGE, lw=0.8, alpha=0.55, zorder=5),
            )
    add_geom(ax, sparent, None, Layer(edge=C_PARENT_EDGE, lw=1.0, zorder=6))

    sgeom = shift_geom(data.selected_geom, lon_c)
    if data.mode == "aoi":
        _add_min_extent_box(ax, view, sgeom.bounds, C_ACCENT, 1.0, 10)
    x0, x1, y0, y1 = view
    for annotation in data.annotations:
        ax0 = float(shift_lon_values(annotation.lon, lon_c))
        if x0 <= ax0 <= x1 and y0 <= annotation.lat <= y1:
            if annotation.approximate:
                ax.plot(ax0, annotation.lat, marker="^", ms=4.6, mfc=C_WATER, mec="white", mew=0.5, ls="none", zorder=41)
            else:
                ax.plot(ax0, annotation.lat, marker="o", ms=2.8, mfc=C_TEXT, mec="white", mew=0.4, ls="none", zorder=41)
    star = sgeom.representative_point()
    ax.plot(star.x, star.y, marker="*", ms=10.0, mfc=C_ACCENT, mec="white", mew=0.6, ls="none", zorder=42)
    label_name = data.selected_name if len(data.selected_name) <= 22 else "Study area"
    place_callout(
        ax,
        placer,
        (star.x, star.y),
        f"{label_name}\n(study area)",
        C_ACCENT,
        6.9,
        [(0.22, 0.18), (-0.22, 0.18), (0.22, -0.20), (-0.22, -0.20), (0.03, 0.30), (0.03, -0.31), (0.34, 0.0), (-0.34, 0.0)],
        view,
    )
    if data.adm1_name:
        _place_region_label(ax, placer, sparent, data.adm1_name.upper(), "#7A5A1E", 7.1, view)
    inset_graticule(ax, view, 6.3)
    inset_scalebar(ax, view, coslat, frame_w, 6.3)


def draw_inset_region(ax: Any, data: MapData, frame_w: float, frame_h: float) -> None:
    b = _bounds_for_center(data.country_geom)
    lon_c = (b[0] + b[2]) / 2.0
    scountry = shift_geom(data.country_geom, lon_c)
    cb = scountry.bounds
    width = cb[2] - cb[0]
    height = cb[3] - cb[1]
    pad = min(max(width, height) * 0.55 + 0.5, 16.0)
    region_box = (cb[0] - pad, cb[1] - pad, cb[2] + pad, cb[3] + pad)
    view, _, coslat = fit_view(region_box, frame_w, frame_h, pad_frac=0.01, min_pad=0.05)
    setup_inset_axes(ax, view, C_BG_INSET_WATER)
    placer = LabelPlacer(frame_w, frame_h)
    _add_title(ax, placer, "Location in the region")

    for _, geom, cid in data.region_countries:
        if cid == data.country_id:
            continue
        add_geom(ax, shift_geom(geom, lon_c), None, Layer(fill=C_OTHER_FILL, edge=C_OTHER_EDGE, lw=0.25, zorder=2))
    add_geom(ax, scountry, None, Layer(fill=C_PARENT_FILL, edge=C_PARENT_EDGE, lw=0.7, zorder=5))
    star = scountry.representative_point()
    ax.plot(star.x, star.y, marker="*", ms=7.5, mfc=C_ACCENT, mec="white", mew=0.5, ls="none", zorder=42)
    place_callout(
        ax,
        placer,
        (star.x, star.y),
        data.country,
        "#7A5A1E",
        6.8,
        [(0.25, 0.16), (-0.25, 0.16), (0.25, -0.18), (-0.25, -0.18), (0.02, 0.26), (0.02, -0.27), (0.34, 0.0), (-0.34, 0.0)],
        view,
    )
    add_country_labels(ax, placer, data.region_countries, view, lon_c, {data.country_id}, fontsize=6.0)
    inset_graticule(ax, view, 6.3)
    inset_scalebar(ax, view, coslat, frame_w, 6.3)
