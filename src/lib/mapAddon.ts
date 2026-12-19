import shp from 'shpjs'
import type { BoundaryLevel } from '../types'

export type StudyMapMode = 'boundary' | 'aoi'

export interface MapAnnotation {
  name: string
  lat: number
  lon: number
  approximate: boolean
}

export interface MapConfig {
  enabled: boolean
  priceLabel: string
  currency: string
}

export interface StudyAreaBoundary {
  id: string
  name: string
  level: BoundaryLevel | -1
  country: string
  parentName?: string | null
  mode: StudyMapMode
}

export interface MapEntitlement {
  token: string
  boundary: StudyAreaBoundary
  expiresAt: number
}

export interface MapArtifactMeta {
  title: string
  subtitle: string
  caption: string
  study_area: {
    id: string
    name: string
    level: number
    mode: StudyMapMode
    country: string
    parent_name: string | null
  }
  area_km2: number
  area_label: string
  scale: number
  scale_label: string
  epsg: number | null
  crs: string
  projection: string
  insets: string[]
  page: string
  generated_at: string
  date_label: string
  sources: {
    name?: string | null
    provider?: string | null
    license?: string | null
    attribution?: string | null
  }
  filename_base: string
}

export interface MapArtifact {
  filename_base: string
  pdf_base64: string
  png_base64: string
  meta: MapArtifactMeta
}

export interface PendingMapRequest {
  mode: StudyMapMode
  boundary: StudyAreaBoundary
  title: string
  aoiName?: string
  aoi?: GeoJSON.FeatureCollection
  savedAt: number
}

export interface ParsedStudyArea {
  geojson: GeoJSON.FeatureCollection
  name: string
  featureCount: number
  vertexCount: number
  bbox: [number, number, number, number]
}

const ENTITLEMENTS_KEY = 'globe.map.entitlements.v1'
const PENDING_KEY = 'globe.map.pending.v1'
const PENDING_MAX_AGE_MS = 3 * 60 * 60 * 1000
const MAX_UPLOAD_BYTES = 8 * 1024 * 1024
const MAX_VERTICES = 120_000
const MAX_GEOJSON_CHARS = 1_800_000

async function mapRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new Error('The map service could not be reached. Check your connection and try again.')
  }
  const data = await response.json().catch(() => ({})) as Record<string, unknown>
  if (!response.ok) {
    const message = typeof data.error === 'string' ? data.error : 'Something went wrong. Please try again.'
    throw new Error(message)
  }
  return data as T
}

export async function getMapConfig(): Promise<MapConfig> {
  try {
    const response = await fetch('/__globe/map/config')
    if (!response.ok) throw new Error('config')
    const data = await response.json() as Partial<MapConfig>
    return {
      enabled: Boolean(data.enabled),
      priceLabel: typeof data.priceLabel === 'string' && data.priceLabel.trim() ? data.priceLabel.trim() : '$19',
      currency: typeof data.currency === 'string' ? data.currency : 'USD',
    }
  } catch {
    return { enabled: false, priceLabel: '$19', currency: 'USD' }
  }
}

export async function createMapCheckout(input:
  | { mode: 'boundary'; boundary: StudyAreaBoundary }
  | { mode: 'aoi'; aoiName: string }): Promise<{ checkoutUrl: string }> {
  const body = input.mode === 'boundary'
    ? {
        mode: 'boundary',
        boundaryId: input.boundary.id,
        name: input.boundary.name,
        country: input.boundary.country,
        parentName: input.boundary.parentName ?? '',
      }
    : { mode: 'aoi', aoiName: input.aoiName }
  return mapRequest('/__globe/map/checkout', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export async function claimMapPurchase(checkoutId: string): Promise<MapEntitlement> {
  return mapRequest('/__globe/map/claim', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ checkoutId }),
  })
}

export async function renderStudyMap(
  token: string,
  options: { title?: string; aoi?: GeoJSON.FeatureCollection | null; aoiName?: string; annotations?: MapAnnotation[] },
): Promise<MapArtifact> {
  const body: Record<string, unknown> = { token, title: options.title ?? '' }
  if (options.aoi) {
    body.aoi = options.aoi
    body.aoiName = options.aoiName ?? ''
  }
  if (options.annotations?.length) {
    body.annotations = options.annotations
  }
  return mapRequest('/__globe/map/render', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function loadEntitlements(): MapEntitlement[] {
  try {
    const raw = window.localStorage.getItem(ENTITLEMENTS_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return []
    const now = Date.now() / 1000
    return parsed
      .filter((item): item is MapEntitlement => {
        if (!item || typeof item !== 'object') return false
        const entry = item as Partial<MapEntitlement>
        return typeof entry.token === 'string'
          && typeof entry.expiresAt === 'number'
          && entry.expiresAt > now + 5
          && Boolean(entry.boundary)
      })
      .sort((left, right) => right.expiresAt - left.expiresAt)
  } catch {
    return []
  }
}

function writeEntitlements(entitlements: MapEntitlement[]): void {
  try {
    window.localStorage.setItem(ENTITLEMENTS_KEY, JSON.stringify(entitlements.slice(0, 10)))
  } catch {
    // A private browser may refuse storage; the in-memory studio still works.
  }
}

export function saveEntitlement(entitlement: MapEntitlement): MapEntitlement[] {
  const next = [entitlement, ...loadEntitlements().filter((item) => item.token !== entitlement.token)]
  writeEntitlements(next)
  return next
}

export function findEntitlementForBoundary(entitlements: MapEntitlement[], boundaryId: string): MapEntitlement | null {
  return entitlements.find((item) => item.boundary.mode === 'boundary' && item.boundary.id === boundaryId) ?? null
}

export function savePendingMapRequest(request: PendingMapRequest): void {
  try {
    window.sessionStorage.setItem(PENDING_KEY, JSON.stringify(request))
  } catch {
    if (request.aoi) {
      try {
        window.sessionStorage.setItem(PENDING_KEY, JSON.stringify({ ...request, aoi: undefined }))
      } catch {
        // The studio can still ask for the polygon again after payment.
      }
    }
  }
}

export function loadPendingMapRequest(): PendingMapRequest | null {
  try {
    const raw = window.sessionStorage.getItem(PENDING_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as PendingMapRequest
    if (!parsed || typeof parsed.savedAt !== 'number' || Date.now() - parsed.savedAt > PENDING_MAX_AGE_MS) return null
    return parsed
  } catch {
    return null
  }
}

export function clearPendingMapRequest(): void {
  try {
    window.sessionStorage.removeItem(PENDING_KEY)
  } catch {
    // Ignore storage failures.
  }
}

function isPolygonGeometry(geometry: GeoJSON.Geometry | null | undefined): geometry is GeoJSON.Polygon | GeoJSON.MultiPolygon {
  return Boolean(geometry && (geometry.type === 'Polygon' || geometry.type === 'MultiPolygon'))
}

function countVertices(geometry: GeoJSON.Polygon | GeoJSON.MultiPolygon): number {
  if (geometry.type === 'Polygon') {
    return geometry.coordinates.reduce((total, ring) => total + ring.length, 0)
  }
  return geometry.coordinates.reduce(
    (total, polygon) => total + polygon.reduce((ringTotal, ring) => ringTotal + ring.length, 0),
    0,
  )
}

function walkCoordinates(value: unknown, visit: (lon: number, lat: number) => void): void {
  if (!Array.isArray(value)) return
  if (value.length >= 2 && typeof value[0] === 'number' && typeof value[1] === 'number') {
    visit(value[0], value[1])
    return
  }
  for (const item of value) walkCoordinates(item, visit)
}

function geometryBounds(geometry: GeoJSON.Polygon | GeoJSON.MultiPolygon): [number, number, number, number] | null {
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  walkCoordinates(geometry.coordinates, (lon, lat) => {
    if (lon < minX) minX = lon
    if (lon > maxX) maxX = lon
    if (lat < minY) minY = lat
    if (lat > maxY) maxY = lat
  })
  if (![minX, minY, maxX, maxY].every(Number.isFinite)) return null
  return [minX, minY, maxX, maxY]
}

function featureName(properties: GeoJSON.GeoJsonProperties): string {
  if (!properties || typeof properties !== 'object') return ''
  const record = properties as Record<string, unknown>
  for (const key of ['name', 'NAME', 'Name', 'study_area', 'STUDY_AREA', 'label']) {
    const value = record[key]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return ''
}

export async function parseStudyAreaFile(file: File): Promise<ParsedStudyArea> {
  const lower = file.name.toLowerCase()
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new Error('That file is too large. Upload a polygon under 8 MB.')
  }

  let raw: unknown
  if (lower.endsWith('.zip')) {
    try {
      raw = await shp(await file.arrayBuffer())
    } catch {
      throw new Error('That zipped shapefile could not be read. Put the .shp, .shx, .dbf and .prj files in one zip and try again.')
    }
  } else if (lower.endsWith('.geojson') || lower.endsWith('.json')) {
    const text = await file.text()
    if (text.length > 6_000_000) throw new Error('That GeoJSON file is too large. Simplify the polygon first.')
    try {
      raw = JSON.parse(text)
    } catch {
      throw new Error('That file is not valid JSON.')
    }
  } else {
    throw new Error('Upload a GeoJSON (.geojson) or a zipped Shapefile (.zip).')
  }

  const candidates = (Array.isArray(raw) ? raw : [raw]) as Array<Record<string, unknown>>
  const features: GeoJSON.Feature[] = []
  for (const item of candidates) {
    if (!item || typeof item !== 'object') continue
    if (item.type === 'FeatureCollection' && Array.isArray(item.features)) {
      features.push(...(item.features as GeoJSON.Feature[]))
    } else if (item.type === 'Feature') {
      features.push(item as unknown as GeoJSON.Feature)
    } else if (item.type === 'Polygon' || item.type === 'MultiPolygon') {
      features.push({ type: 'Feature', properties: {}, geometry: item as unknown as GeoJSON.Geometry })
    }
  }

  const polygons = features.filter((feature) => isPolygonGeometry(feature.geometry))
  if (!polygons.length) {
    throw new Error('No polygon found. Upload a Polygon or MultiPolygon study area.')
  }

  let vertices = 0
  let bounds: [number, number, number, number] = [Infinity, Infinity, -Infinity, -Infinity]
  for (const feature of polygons) {
    const geometry = feature.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon
    vertices += countVertices(geometry)
    const featureBounds = geometryBounds(geometry)
    if (!featureBounds) throw new Error('The polygon coordinates could not be read.')
    bounds = [
      Math.min(bounds[0], featureBounds[0]),
      Math.min(bounds[1], featureBounds[1]),
      Math.max(bounds[2], featureBounds[2]),
      Math.max(bounds[3], featureBounds[3]),
    ]
  }

  if (bounds[0] < -180.01 || bounds[1] < -90.01 || bounds[2] > 180.01 || bounds[3] > 90.01) {
    throw new Error('Coordinates must be WGS 84 longitude/latitude (EPSG:4326). Reproject the layer in QGIS or ArcGIS and upload it again.')
  }
  if (bounds[2] - bounds[0] < 1e-7 || bounds[3] - bounds[1] < 1e-7) {
    throw new Error('The study area polygon is empty or too small.')
  }
  if (vertices > MAX_VERTICES) {
    throw new Error('That polygon has too many vertices for a study area map. Simplify it first and upload it again.')
  }

  const cleanFeatures: GeoJSON.Feature[] = polygons.map((feature) => ({
    type: 'Feature',
    properties: {},
    geometry: feature.geometry as GeoJSON.Geometry,
  }))
  const geojson: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: cleanFeatures }
  if (JSON.stringify(geojson).length > MAX_GEOJSON_CHARS) {
    throw new Error('That polygon is too detailed for upload. Simplify the geometry and try again.')
  }

  const suggestedName = (
    featureName(polygons[0].properties)
    || file.name
      .replace(/\.[^.]+$/, '')
      .replace(/[_-]+/g, ' ')
      .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
      .replace(/\s+/g, ' ')
      .trim()
    || 'Study area'
  ).slice(0, 80)

  return {
    geojson,
    name: suggestedName,
    featureCount: polygons.length,
    vertexCount: vertices,
    bbox: bounds,
  }
}

export function base64ToBlob(base64: string, type: string): Blob {
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index)
  }
  return new Blob([bytes], { type })
}

export function downloadMapFile(artifact: MapArtifact, kind: 'pdf' | 'png'): void {
  const type = kind === 'pdf' ? 'application/pdf' : 'image/png'
  const blob = base64ToBlob(kind === 'pdf' ? artifact.pdf_base64 : artifact.png_base64, type)
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${artifact.filename_base}.${kind}`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
