from __future__ import annotations

import base64
import datetime as dt
import io
import unicodedata
from typing import Any

from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from data import MapData
from drawing import (
    C_ACCENT,
    C_CONTEXT_EDGE,
    C_CONTEXT_FILL,
    C_GREY,
    C_OTHER_EDGE,
    C_OTHER_FILL,
    C_PARENT_EDGE,
    C_STUDY_EDGE,
    C_STUDY_FILL,
    C_TEXT,
    C_WATER,
    COL_GAP,
    COL_W,
    COL_X,
    MAIN_BOTTOM,
    MAIN_Y,
    PAGE_H,
    PAGE_W,
    axmm,
    draw_main_map,
    ftext,
)
from geo_utils import fit_fontsize, fmt_area, slugify, text_width_mm
from insets import draw_inset_adm1, draw_inset_country, draw_inset_region


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _truncate_to_width(text: str, max_mm: float, fontsize: float, weight: str = "normal") -> str:
    if text_width_mm(text, fontsize, weight) <= max_mm:
        return text
    trimmed = text
    while len(trimmed) > 4 and text_width_mm(trimmed + "…", fontsize, weight) > max_mm:
        trimmed = trimmed[:-1]
    return trimmed.rstrip() + "…"


def _legend_rows(data: MapData) -> list[tuple[str, str]]:
    if data.mode == "aoi":
        rows: list[tuple[str, str]] = [("study", f"{data.selected_name} study area boundary")]
    else:
        rows = [("study", f"Study area: {data.selected_name}")]
    rows.append(("star", "Study area location (insets)"))
    for annotation in data.annotations:
        if annotation.approximate:
            rows.append(("tri", f"{annotation.name} (approx. location)"))
        else:
            rows.append(("dot", annotation.name))
    if data.level == 2:
        context_label = f"Sub-units of {data.adm1_name}" if data.mode == "aoi" else f"Other sub-units in {data.adm1_name}"
        rows.append(("context", context_label))
        rows.append(("other", "Other regions"))
    elif data.level == 1:
        rows.append(("context", f"Other regions in {data.country}"))
        rows.append(("other", "Neighbouring countries"))
    else:
        rows.append(("other", "Neighbouring countries"))
    rows.append(("line", "Administrative boundary"))
    return rows


def draw_legend(fig: Any, data: MapData, x: float, y: float, w: float, h: float) -> None:
    ax = axmm(fig, x, y, w, h)
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), w, h, fc="white", ec=C_TEXT, lw=0.8))
    ax.text(3.2, 4.4, "Legend", fontsize=8.5, fontweight="bold", va="center", color=C_TEXT)
    rows = _legend_rows(data)
    top = 10.6
    spacing = min(5.0, max(2.9, (h - top - 1.3) / max(1, len(rows))))
    sx = 3.2
    sw = 7.2
    sh = 3.1
    for index, (kind, label) in enumerate(rows):
        yy = top + index * spacing
        if kind == "study":
            ax.add_patch(Rectangle((sx, yy - sh / 2), sw, sh, fc=C_STUDY_FILL, ec="none", alpha=0.42))
            ax.add_patch(Rectangle((sx, yy - sh / 2), sw, sh, fc="none", ec=C_STUDY_EDGE, lw=1.25))
        elif kind == "context":
            ax.add_patch(Rectangle((sx, yy - sh / 2), sw, sh, fc=C_CONTEXT_FILL, ec=C_CONTEXT_EDGE, lw=0.7))
        elif kind == "other":
            ax.add_patch(Rectangle((sx, yy - sh / 2), sw, sh, fc=C_OTHER_FILL, ec=C_OTHER_EDGE, lw=0.7))
        elif kind == "star":
            ax.plot(sx + sw / 2.0, yy, marker="*", ms=9.5, mfc=C_ACCENT, mec="white", mew=0.55, ls="none")
        elif kind == "dot":
            ax.plot(sx + sw / 2.0, yy, marker="o", ms=4.2, mfc=C_TEXT, mec="white", mew=0.5, ls="none")
        elif kind == "tri":
            ax.plot(sx + sw / 2.0, yy, marker="^", ms=6.2, mfc=C_WATER, mec="white", mew=0.5, ls="none")
        elif kind == "line":
            ax.plot([sx, sx + sw], [yy, yy], color=C_PARENT_EDGE, lw=1.0)
        shown = _truncate_to_width(label, w - 15.0, 7.2)
        ax.text(13.8, yy, shown, fontsize=7.2, va="center", color=C_TEXT)


def draw_details(fig: Any, data: MapData, main: dict[str, Any], date_label: str, x: float, y: float, w: float, h: float) -> None:
    ax = axmm(fig, x, y, w, h)
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), w, h, fc="white", ec=C_TEXT, lw=0.8))
    ax.text(3.2, 4.4, "Map details", fontsize=8.5, fontweight="bold", va="center", color=C_TEXT)
    projection = main["projection"]
    scale = main["scale"]
    area_km2 = main["area_km2"]
    scale_prefix = "1:" if projection.kind == "utm" else "≈ 1:"
    rows = [
        ("Study area", data.selected_name),
        ("Area", f"≈ {fmt_area(area_km2)}"),
        ("Main map", f"{scale_prefix}{scale:,} at A4 · {projection.short}"),
        ("Insets", "WGS 84 · latitude-corrected"),
    ]
    label_w = 22.0
    value_w = w - 27.5
    for index, (label, value) in enumerate(rows):
        yy = 10.9 + index * 5.1
        ax.text(3.2, yy, label.upper(), fontsize=5.9, va="center", color="#6E6B63", fontweight="bold")
        shown = _truncate_to_width(value, value_w, 7.1)
        ax.text(label_w, yy, shown, fontsize=7.1, va="center", color=C_TEXT)


def draw_header_footer(fig: Any, data: MapData, projection: Any, scale: int, date_label: str) -> None:
    title_size = fit_fontsize(data.title, 274.0, start=15.0, minimum=10.5, weight="bold")
    ftext(fig, 10, 11.5, data.title, fontsize=title_size, fontweight="bold", color=C_TEXT, va="baseline")
    subtitle_size = fit_fontsize(data.subtitle, 274.0, start=9.0, minimum=7.2)
    ftext(fig, 10, 17.5, data.subtitle, fontsize=subtitle_size, color=C_GREY, va="baseline")
    fig.add_artist(Line2D([10.0 / PAGE_W, 287.0 / PAGE_W], [1.0 - 20.5 / PAGE_H] * 2, transform=fig.transFigure, color=C_TEXT, lw=0.8))
    fig.add_artist(Line2D([10.0 / PAGE_W, 287.0 / PAGE_W], [1.0 - 196.6 / PAGE_H] * 2, transform=fig.transFigure, color="#B5B2A8", lw=0.5))

    if projection.kind == "utm":
        line1 = (
            f"Coordinate reference system: {projection.name} for the main map, scale 1:{scale:,} at A4; "
            "insets in WGS 84 geographic coordinates with latitude-corrected aspect; graticules in decimal degrees."
        )
    else:
        line1 = (
            f"Coordinate reference system: {projection.name} for the main map (representative scale 1:{scale:,} at A4; "
            "scale varies across the map); insets in WGS 84 geographic coordinates with latitude-corrected aspect."
        )
    attribution = " ".join(str(data.dataset.get("attribution") or "Data source: FAO GAUL 2024.").split())
    license_text = " ".join(str(data.dataset.get("license") or "CC BY 4.0").split())
    if data.mode == "aoi":
        area_part = (
            f"Study area: {data.selected_name} (AOI supplied by the author; "
            "administrative context derived from its representative location)."
        )
    else:
        area_part = f"Study area: {data.selected_name} (GAUL id {data.selected_id})."
    if data.annotations:
        count = len(data.annotations)
        area_part += f" Author-supplied point labels: {count}."
    line2 = f"Sources: Administrative boundaries — {attribution} License: {license_text}. {area_part}"
    disclaimer = " ".join(str(data.dataset.get("disclaimer") or "GAUL is not an authoritative representation of boundaries.").split())
    line3 = f"Generated by Globe on {date_label}. {disclaimer}"

    for index, line in enumerate((line1, line2, line3)):
        size = fit_fontsize(line, 277.0, start=6.5, minimum=5.2)
        ftext(fig, 10, 200.4 + index * 3.4, line, fontsize=size, color=C_GREY, va="baseline")


def render_document(data: MapData, today: dt.date | None = None) -> dict[str, Any]:
    day = today or dt.date.today()
    date_label = f"{day.day} {day.strftime('%B')} {day.year}"
    date_iso = day.isoformat()

    fig = plt_figure()
    main = draw_main_map(fig, data)
    projection = main["projection"]
    scale = main["scale"]
    area_km2 = main["area_km2"]

    if data.level == 0:
        inset_specs = ["region"]
    elif data.level == 1:
        inset_specs = ["country"]
    else:
        inset_specs = ["country", "adm1"]
    inset_count = len(inset_specs)

    if inset_count == 2:
        slots = [(MAIN_Y, 55.0), (MAIN_Y + 55.0 + COL_GAP, 55.0)]
        legend_y = MAIN_BOTTOM - 40.0
        legend_h = 40.0
        details_y = None
        details_h = 0.0
    else:
        slots = [(MAIN_Y, 68.0)]
        legend_y = MAIN_Y + 68.0 + COL_GAP
        legend_h = 52.0
        details_y = legend_y + legend_h + COL_GAP
        details_h = MAIN_BOTTOM - details_y

    for kind, (slot_y, slot_h) in zip(inset_specs, slots):
        ax = axmm(fig, COL_X, slot_y, COL_W, slot_h)
        if kind == "country":
            draw_inset_country(ax, data, COL_W, slot_h)
        elif kind == "adm1":
            draw_inset_adm1(ax, data, COL_W, slot_h)
        else:
            draw_inset_region(ax, data, COL_W, slot_h)

    draw_legend(fig, data, COL_X, legend_y, COL_W, legend_h)
    if details_y is not None:
        draw_details(fig, data, main, date_label, COL_X, details_y, COL_W, details_h)

    draw_header_footer(fig, data, projection, scale, date_label)

    png_buffer = io.BytesIO()
    fig.savefig(png_buffer, format="png", dpi=300, facecolor="white")
    pdf_buffer = io.BytesIO()
    fig.savefig(
        pdf_buffer,
        format="pdf",
        facecolor="white",
        metadata={
            "Title": _ascii(data.title),
            "Author": "Globe",
            "Subject": _ascii(data.subtitle),
            "Creator": "Globe Study Area Map",
            "Keywords": "study area map, FAO GAUL 2024, Globe",
        },
    )
    plt_close(fig)

    filename_base = f"globe-study-area-map-{slugify(data.selected_name)}"
    result_meta = {
        "title": data.title,
        "subtitle": data.subtitle,
        "caption": data.caption,
        "study_area": {
            "id": data.selected_id,
            "name": data.selected_name,
            "level": data.level,
            "mode": data.mode,
            "country": data.country,
            "parent_name": data.adm1_name if data.level >= 2 else (data.country if data.level == 1 else None),
        },
        "area_km2": round(area_km2, 1),
        "area_label": fmt_area(area_km2),
        "scale": scale,
        "scale_label": f"1:{scale:,} at A4" if projection.kind == "utm" else f"representative 1:{scale:,} at A4",
        "epsg": projection.epsg,
        "crs": projection.name,
        "projection": projection.short,
        "insets": inset_specs,
        "page": "A4 landscape",
        "generated_at": date_iso,
        "date_label": date_label,
        "sources": {
            "name": data.dataset.get("name"),
            "provider": data.dataset.get("provider"),
            "license": data.dataset.get("license"),
            "attribution": data.dataset.get("attribution"),
        },
        "filename_base": filename_base,
    }
    return {
        "filename_base": filename_base,
        "pdf_base64": base64.b64encode(pdf_buffer.getvalue()).decode("ascii"),
        "png_base64": base64.b64encode(png_buffer.getvalue()).decode("ascii"),
        "pdf_bytes": len(pdf_buffer.getvalue()),
        "png_bytes": len(png_buffer.getvalue()),
        "meta": result_meta,
    }


def plt_figure() -> Any:
    import matplotlib.pyplot as plt

    return plt.figure(figsize=(PAGE_W / 25.4, PAGE_H / 25.4), dpi=100)


def plt_close(fig: Any) -> None:
    import matplotlib.pyplot as plt

    plt.close(fig)
