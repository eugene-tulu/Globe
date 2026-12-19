# Globe Study Area Map Renderer

Internal rendering service for the paid **Study Area Map** add-on on Globe. It turns a selected GAUL boundary or a user-supplied study-area polygon into a publication-ready A4 landscape map (vector PDF + 300 dpi PNG), with automatic projection, scale, locator insets, legend, caption and data attribution.

It is called by the Globe Cloudflare Worker (`globe-web/src/worker.ts`) and is **not** meant to be called directly from the browser. Every `/render` request requires the shared `X-Map-Secret` header.

## What it returns

`POST /render` with `X-Map-Secret: <MAP_RENDER_SECRET>`

```json
{
  "boundary_id": "137:2:103660",
  "title": "Study area: Machakos Town",
  "annotations": [
    {"name": "Maruba Dam", "lat": -1.54129, "lon": 37.23242, "approximate": true}
  ]
}
```

or, for a custom AOI:

```json
{
  "aoi": {"type": "FeatureCollection", "features": []},
  "aoi_name": "People's Park",
  "title": "Study area: People's Park, Machakos Town",
  "annotations": []
}
```

Response: `{ filename_base, pdf_base64, png_base64, pdf_bytes, png_bytes, meta }` where `meta` carries the title, subtitle, suggested caption, area, scale, CRS, insets, source attribution and date.

`GET /health` returns `{"ok": true, "configured": <bool>}`.

## Rendering rules

- **Projection**: UTM zone from the AOI centroid (EPSG:326xx / 327xx) for areas within ~10.5° lon × 12.5° lat; Albers Equal Area for larger areas; polar stereographic near the poles.
- **Scale**: smallest standard scale (1:1,000 … 1:250,000,000) at which the projected AOI fits the 180 × 166 mm main frame with a 16% safety margin; stated as “Scale 1:N at A4” (or “Representative scale” for non-UTM projections).
- **Furniture**: nice-number scale bar and graticule; scale bar and north arrow choose the map corner with least overlap against the AOI.
- **Insets**: generated from the real parent geometry and siblings — ADM2 maps get country + parent-region insets; ADM1 maps get a country inset; ADM0 maps get a regional inset. All inset extents and labels are computed from data, never hard-coded.
- **Study area label**: placed inside the polygon away from point labels; point labels use collision-aware placement.
- **Sources**: footer is assembled from the GAUL API `/dataset` metadata (name, licence, attribution, disclaimer) plus the user AOI note.
- **Output**: PDF with embedded TrueType fonts (`pdf.fonttype=42`) and a 300 dpi PNG. A4 landscape, no tile basemaps (clean licensing, crisp at any zoom).

## Data sources

- Boundary geometries, names and dataset metadata: Globe GAUL API (`GAUL_API_URL`, default `http://127.0.0.1:8002`), FAO GAUL 2024, CC BY 4.0.
- `data/world_adm0.geojson`: a simplified world-country layer derived once from the same GAUL API (tolerance 0.1°, small features retained), used only for fast locator-neighbour context. It is not a separate data source.
- User-supplied study-area polygons and point labels are sent with each request and are never stored.

## Local development

```bash
cd map-service
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
GAUL_API_URL=https://209.38.197.161/gaul \
MAP_RENDER_SECRET=change-me \
uvicorn app:app --host 127.0.0.1 --port 8003
```

Run unit tests:

```bash
python3 -m pytest -q
```

Render a sample directly:

```bash
curl -s http://127.0.0.1:8003/render \
  -H 'content-type: application/json' \
  -H 'x-map-secret: change-me' \
  -d '{"boundary_id":"137:2:103660","title":"Study area: Machakos Town"}' > /tmp/map.json
python3 - <<'PY'
import base64, json
d = json.load(open('/tmp/map.json'))
open('/tmp/map.pdf', 'wb').write(base64.b64decode(d['pdf_base64']))
open('/tmp/map.png', 'wb').write(base64.b64decode(d['png_base64']))
print(d['meta'])
PY
```

## Deployment (server + nginx)

The service is designed to run beside the GAUL API on the same server. Copy the Globe repository to `/srv/globe` (or adjust the build path below).

1. Build and run the container, joining the GAUL API's Docker network:

```bash
docker build -t globe-map-service /srv/globe/map-service
docker run -d --name globe-map-service --restart unless-stopped \
  --network root_default \
  -p 127.0.0.1:8003:8000 \
  -e GAUL_API_URL=http://gaul-api:8000 \
  -e MAP_RENDER_SECRET='<long-random-secret>' \
  globe-map-service
```

If the GAUL container is not reachable by service name, use `http://root-gaul-api-1:8000` or `--network host` with `GAUL_API_URL=http://127.0.0.1:8002`.

2. Proxy `/map-api/` to it through nginx (the shared secret still protects `/render`):

```nginx
location /map-api/ {
    proxy_pass http://127.0.0.1:8003/;
    client_max_body_size 4m;
    proxy_read_timeout 120s;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

3. In the Globe Worker (`globe-web`), set secrets:

```bash
cd globe-web
wrangler secret put CREEM_API_KEY          # Creem API key
wrangler secret put CREEM_PRODUCT_MAP      # Creem product id for the one-time Study Area Map product
wrangler secret put MAP_TOKEN_SECRET       # long random string used to sign map passes
wrangler secret put MAP_RENDER_URL         # https://209.38.197.161/map-api
wrangler secret put MAP_RENDER_SECRET      # same value as MAP_RENDER_SECRET on the service
```

`MAP_PRICE_LABEL` lives in `wrangler.toml` `[vars]` (default `$19`). Keep it in sync with the Creem product price. For Creem test mode set `CREEM_TEST_MODE=1` (uses `test-api.creem.io`); `CREEM_API_BASE` can override the API base for a mock server.

4. Create a one-time Creem product (“Globe Study Area Map”) and copy its product id into `CREEM_PRODUCT_MAP`. Payment is verified server-side with `GET /v1/checkouts?checkout_id=…` before a signed map pass is issued; the pass is valid for 30 days and bound to the purchased boundary or custom-AOI mode.

5. Build and deploy the frontend/Worker (`pnpm build`; push to the connected Cloudflare Workers Builds repo). Free boundary downloads are unchanged and require none of these secrets.

## Product flow

1. User selects one boundary in the Globe builder (or switches the add-on to “My own polygon” and uploads a GeoJSON or zipped Shapefile).
2. `POST /__globe/map/checkout` creates a Creem checkout with metadata describing the map.
3. Creem returns the user to `/?map=return&checkout_id=…`; the Worker verifies payment and returns a signed map pass.
4. The Map Studio opens, auto-renders the map, and offers PDF/PNG downloads, a suggested caption, title editing, up to five labelled points (with an “approximate location” option) and regeneration for 30 days.
5. Paid passes are stored in `localStorage`; the boundary is matched against the pass so “Open my study area map” appears instead of charging again.
