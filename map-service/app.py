from __future__ import annotations

import hmac
import logging
import os
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from gaul import GaulClient, GaulError
from geo_utils import RenderError
from renderer import generate_study_map

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("globe-map")

GAUL_API_URL = os.environ.get("GAUL_API_URL", "http://127.0.0.1:8002")
client = GaulClient(GAUL_API_URL)

app = FastAPI(title="Globe Study Area Map Renderer", docs_url=None, redoc_url=None, openapi_url=None)


class RenderPayload(BaseModel):
    boundary_id: str | None = None
    aoi: dict[str, Any] | None = None
    aoi_name: str | None = None
    title: str | None = None
    annotations: list[dict[str, Any]] | None = None


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "configured": bool(os.environ.get("MAP_RENDER_SECRET", "").strip())}


@app.post("/render")
def render(payload: RenderPayload, request: Request) -> JSONResponse:
    secret = os.environ.get("MAP_RENDER_SECRET", "").strip()
    if not secret:
        return JSONResponse({"error": "Map rendering is not configured."}, status_code=503)
    provided = request.headers.get("x-map-secret", "")
    if not hmac.compare_digest(provided, secret):
        return JSONResponse({"error": "Unauthorized."}, status_code=401)
    if (payload.boundary_id is None) == (payload.aoi is None):
        return JSONResponse({"error": "Provide either a boundary id or a study area polygon."}, status_code=422)
    try:
        result = generate_study_map(
            client,
            boundary_id=payload.boundary_id,
            aoi=payload.aoi,
            aoi_name=payload.aoi_name,
            title=payload.title,
            annotations=payload.annotations,
        )
        return JSONResponse(result)
    except RenderError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    except GaulError as exc:
        logger.warning("Boundary service error: %s", exc)
        return JSONResponse({"error": "The boundary service is temporarily unavailable."}, status_code=502)
    except Exception:
        logger.exception("Map rendering failed")
        return JSONResponse({"error": "The map could not be generated. Please try again."}, status_code=500)


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
