from __future__ import annotations

import datetime as dt
from typing import Any

from compose import render_document
from data import build_map_data
from gaul import GaulClient


def generate_study_map(
    client: GaulClient,
    *,
    boundary_id: str | None = None,
    aoi: dict[str, Any] | None = None,
    aoi_name: str | None = None,
    title: str | None = None,
    annotations: Any = None,
    today: dt.date | None = None,
) -> dict[str, Any]:
    data = build_map_data(
        client,
        boundary_id=boundary_id,
        aoi=aoi,
        aoi_name=aoi_name,
        title=title,
        annotations=annotations,
    )
    return render_document(data, today=today)
