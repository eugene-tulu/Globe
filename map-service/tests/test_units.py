from __future__ import annotations

import pathlib
import sys

import pytest
from shapely.geometry import box

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from data import parse_annotations  # noqa: E402
from drawing import choose_projection, choose_standard_scale  # noqa: E402
from geo_utils import (  # noqa: E402
    RenderError,
    fmt_degree,
    geodesic_area_km2,
    nice_step,
    parse_aoi,
    slugify,
)


def test_nice_step_rounds_to_round_intervals():
    assert nice_step(0.45, 4) == 0.1
    assert nice_step(8.0, 4) == 2.0
    assert nice_step(2.0, 4) == 0.5


def test_degree_formatting_uses_hemispheres():
    assert fmt_degree(37.225, "lon", 0.005) == "37.225°E"
    assert fmt_degree(-73.98, "lon", 0.5) == "74.0°W"
    assert fmt_degree(-1.5, "lat", 0.5) == "1.5°S"
    assert fmt_degree(48.1, "lat", 0.5) == "48.1°N"
    assert fmt_degree(0.0, "lat", 1.0) == "0°"


def test_parse_aoi_unions_features_and_rejects_bad_input():
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [[[37.25, -1.52], [37.26, -1.52], [37.26, -1.51], [37.25, -1.51], [37.25, -1.52]]]}},
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [[[37.26, -1.52], [37.27, -1.52], [37.27, -1.51], [37.26, -1.51], [37.26, -1.52]]]}},
        ],
    }
    geom = parse_aoi(geojson)
    assert geom.geom_type == "Polygon"
    assert geom.area == pytest.approx(0.0002, abs=1e-6)

    with pytest.raises(RenderError):
        parse_aoi({"type": "Point", "coordinates": [37.2, -1.5]})
    with pytest.raises(RenderError):
        parse_aoi({"type": "Polygon", "coordinates": [[[370, -1.5], [371, -1.5], [371, -1.4], [370, -1.4], [370, -1.5]]]})


def test_projection_choice():
    kenya = choose_projection(box(37.2, -1.6, 37.4, -1.4))
    assert kenya.kind == "utm" and kenya.epsg == 32737
    bayern = choose_projection(box(9.5, 47.3, 13.8, 50.5))
    assert bayern.kind == "utm" and bayern.epsg == 32632
    brazil = choose_projection(box(-74.0, -33.0, -34.0, 5.0))
    assert brazil.kind == "aea"


def test_standard_scale_fills_frame_without_overflow():
    scale = choose_standard_scale(2000.0, 1500.0)
    mm = scale / 1000.0
    assert 2000.0 / mm <= 180.0 * 0.84 + 1e-6
    assert 1500.0 / mm <= 166.0 * 0.84 + 1e-6
    # One step smaller would overflow at least one dimension.
    previous = 12500
    assert 2000.0 / (previous / 1000.0) > 180.0 * 0.84 or 1500.0 / (previous / 1000.0) > 166.0 * 0.84


def test_geodesic_area_and_slug():
    area = geodesic_area_km2(box(37.0, -1.0, 38.0, 0.0))
    assert 12_000 < area < 12_600
    assert slugify("People's Park (sample)") == "people-s-park-sample"


def test_annotations_are_validated():
    parsed = parse_annotations([
        {"name": "  Maruba Dam ", "lat": -1.54129, "lon": 37.23242, "approximate": True},
        {"name": "Maruba Dam", "lat": -1.54129, "lon": 37.23242, "approximate": True},
        {"name": "", "lat": 0, "lon": 0},
    ])
    assert len(parsed) == 1
    assert parsed[0].name == "Maruba Dam" and parsed[0].approximate is True
    with pytest.raises(RenderError):
        parse_annotations([{"name": "Bad", "lat": 95, "lon": 37}])
    with pytest.raises(RenderError):
        parse_annotations("not a list")
