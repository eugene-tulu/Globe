from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

import requests


class GaulError(RuntimeError):
    """Raised when the boundary API cannot satisfy a map request."""


@dataclass(frozen=True)
class AdminRef:
    id: str
    level: int
    name: str
    country: str
    country_code: str
    adm1_id: str | None = None
    adm1_name: str | None = None
    iso3: str | None = None


def _props(feature: dict[str, Any]) -> dict[str, Any]:
    return feature.get("properties") or {}


def feature_id(feature: dict[str, Any], fallback_level: int) -> str:
    raw = feature.get("id")
    if isinstance(raw, str) and raw.count(":") == 2:
        return raw
    props = _props(feature)
    if fallback_level == 2:
        return f"{props.get('gaul0_code')}:2:{props.get('gaul2_code')}"
    if fallback_level == 1:
        return f"{props.get('gaul0_code')}:1:{props.get('gaul1_code')}"
    return f"{props.get('gaul0_code')}:0:{props.get('gaul0_code')}"


def feature_name(feature: dict[str, Any], level: int) -> str:
    props = _props(feature)
    for key in (f"gaul{level}_name", "name", "disp_en"):
        value = props.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise GaulError("Boundary feature is missing a name.")


def ref_from_feature(feature: dict[str, Any], level: int) -> AdminRef:
    props = _props(feature)
    fid = feature_id(feature, level)
    parts = fid.split(":")
    country_code = parts[0]
    country = str(props.get("gaul0_name") or "").strip()
    if not country:
        raise GaulError("Boundary feature is missing its country name.")
    if level == 2:
        name = str(props.get("gaul2_name") or feature_name(feature, 2)).strip()
        adm1_code = props.get("gaul1_code")
        adm1_name = props.get("gaul1_name")
        return AdminRef(
            id=fid,
            level=2,
            name=name,
            country=country,
            country_code=country_code,
            adm1_id=f"{country_code}:1:{adm1_code}" if adm1_code is not None else None,
            adm1_name=str(adm1_name).strip() if adm1_name else None,
            iso3=props.get("iso3_code"),
        )
    if level == 1:
        return AdminRef(
            id=fid,
            level=1,
            name=str(props.get("gaul1_name") or feature_name(feature, 1)).strip(),
            country=country,
            country_code=country_code,
            adm1_id=fid,
            adm1_name=str(props.get("gaul1_name") or feature_name(feature, 1)).strip(),
            iso3=props.get("iso3_code"),
        )
    return AdminRef(
        id=fid,
        level=0,
        name=str(props.get("gaul0_name") or feature_name(feature, 0)).strip(),
        country=country,
        country_code=country_code,
        iso3=props.get("iso3_code"),
    )


class GaulClient:
    """Thin, cached client for the public FAO GAUL API used by Globe."""

    def __init__(self, base_url: str, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "GlobeStudyMap/1.0 (+https://globe.example)"})
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self._session.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise GaulError("The boundary service could not be reached.") from exc
        if not response.ok:
            raise GaulError(f"The boundary service returned {response.status_code}.")
        try:
            return response.json()
        except ValueError as exc:
            raise GaulError("The boundary service returned an unreadable response.") from exc

    def _cached(self, key: str, ttl: float, loader):
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]
        value = loader()
        with self._lock:
            if len(self._cache) >= 96:
                self._cache.clear()
            self._cache[key] = (now + ttl, value)
        return value

    def dataset(self) -> dict[str, Any]:
        return self._cached("dataset", 3600, lambda: self._get("/dataset"))

    def boundary(self, boundary_id: str, simplify: float | None = None, level: int | None = None) -> dict[str, Any]:
        parts = boundary_id.split(":")
        if len(parts) != 3:
            raise GaulError("Invalid boundary identifier.")
        lvl = int(parts[1]) if level is None else level

        def load() -> dict[str, Any]:
            params: dict[str, Any] = {"ids": boundary_id, "level": lvl, "format": "geojson"}
            if simplify is not None:
                params["simplify"] = simplify
            payload = self._get("/boundaries", params)
            features = payload.get("features") or []
            if not features:
                raise GaulError("The selected boundary could not be found.")
            return features[0]

        key = f"boundary:{boundary_id}:{simplify}:{lvl}"
        return self._cached(key, 3600, load)

    def country_boundaries_in_bbox(
        self,
        bbox: tuple[float, float, float, float],
        simplify: float = 0.02,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        minx, miny, maxx, maxy = bbox

        def load() -> list[dict[str, Any]]:
            params = {
                "level": 0,
                "bbox": f"{minx:.6f},{miny:.6f},{maxx:.6f},{maxy:.6f}",
                "format": "geojson",
                "simplify": simplify,
                "limit": limit,
            }
            payload = self._get("/boundaries", params)
            return payload.get("features") or []

        key = f"countries:{minx:.4f},{miny:.4f},{maxx:.4f},{maxy:.4f}:{simplify}"
        return self._cached(key, 3600, load)

    def units_of_country(
        self,
        country: str,
        level: int,
        admin1: str | None = None,
        simplify: float | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        def load() -> list[dict[str, Any]]:
            params: dict[str, Any] = {
                "country": country,
                "level": level,
                "format": "geojson",
                "limit": limit,
            }
            if admin1:
                params["admin1"] = admin1
            if simplify is not None:
                params["simplify"] = simplify
            payload = self._get("/boundaries", params)
            return payload.get("features") or []

        key = f"units:{country}:{level}:{admin1}:{simplify}:{limit}"
        return self._cached(key, 3600, load)

    def containing(self, lon: float, lat: float) -> dict[str, Any]:
        def load() -> dict[str, Any]:
            return self._get("/containing", {"lon": lon, "lat": lat, "format": "concise"})

        key = f"containing:{lon:.5f},{lat:.5f}"
        return self._cached(key, 3600, load)
