import { metricsPage } from './metricsPage'

interface AnalyticsEngineDataset {
  writeDataPoint(data: { blobs?: string[]; doubles?: number[]; indexes?: string[] }): void
}

interface KVNamespaceLike {
  put(key: string, value: string): Promise<void>
}

interface AnalyticsSQLBinding {
  query<T>(request: { query: string; params?: Record<string, string | number> }): Promise<{ data: T[] }>
}

interface AssetFetcher {
  fetch(request: Request): Promise<Response>
}

interface Env {
  ANALYTICS_SQL: AnalyticsSQLBinding
  ASSETS: AssetFetcher
  FEEDBACK_KV?: KVNamespaceLike
  FEEDBACK_WEBHOOK_URL?: string
  AGENTMAIL_API_KEY?: string
  AGENTMAIL_INBOX_ID?: string
  FEEDBACK_EMAIL_TO?: string
  GLOBE_EVENTS: AnalyticsEngineDataset
  METRICS_PASSWORD?: string
  METRICS_USERNAME?: string
  CREEM_API_KEY?: string
  CREEM_API_BASE?: string
  CREEM_PRODUCT_MAP?: string
  CREEM_TEST_MODE?: string
  MAP_PRICE_LABEL?: string
  MAP_TOKEN_SECRET?: string
  MAP_RENDER_URL?: string
  MAP_RENDER_SECRET?: string
}

interface ExecutionContextLike {
  waitUntil(promise: Promise<unknown>): void
}

type EventName =
  | 'page_view'
  | 'globe_country_selected'
  | 'builder_country_selected'
  | 'builder_level_selected'
  | 'boundary_selected'
  | 'download_started'
  | 'boundary_downloaded'
  | 'study_map_checkout_started'
  | 'study_map_claimed'
  | 'study_map_generated'
  | 'study_map_downloaded'

interface TrackingPayload {
  boundary?: string
  country?: string
  event?: EventName
  format?: 'geojson' | 'csv'
  level?: number
  parent?: string
  scope?: 'entire_country' | 'specific_selection'
  selectionCount?: number
  source?: string
  visitorId?: string
}

interface CountRow { count?: number | string | null }
interface ActivityRow { day?: string; event?: string; count?: number | string | null }
interface CountryRow { country?: string; count?: number | string | null }
interface BoundaryRow { country?: string; level?: string; boundary?: string; parent?: string; count?: number | string | null }
interface SourceRow { source?: string; count?: number | string | null }

const dataset = 'events.analyticsEngine."globe_product_events"'
const eventNames = new Set<EventName>([
  'page_view',
  'globe_country_selected',
  'builder_country_selected',
  'builder_level_selected',
  'boundary_selected',
  'download_started',
  'boundary_downloaded',
  'study_map_checkout_started',
  'study_map_claimed',
  'study_map_generated',
  'study_map_downloaded',
])

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    headers: { 'cache-control': 'no-store', 'content-type': 'application/json; charset=utf-8' },
    status,
  })
}

function safeText(value: unknown, limit = 120, preserveNewlines = false): string {
  if (typeof value !== 'string') return ''
  const normalized = preserveNewlines ? value.replace(/\r\n?/g, '\n') : value
  const cleaned = preserveNewlines
    ? normalized.replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, '').trim()
    : normalized.replace(/[\u0000-\u001f\u007f]/g, '').trim()
  return cleaned.slice(0, limit)
}

function safeLevel(value: unknown): string {
  return value === 0 || value === 1 || value === 2 ? String(value) : ''
}

function safeCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? Math.max(0, Math.min(250, Math.trunc(value))) : 0
}

function fixedTimeEqual(left: string, right: string): boolean {
  const length = Math.max(left.length, right.length)
  let difference = left.length ^ right.length
  for (let index = 0; index < length; index += 1) {
    const leftCode = index < left.length ? left.charCodeAt(index) : 0
    const rightCode = index < right.length ? right.charCodeAt(index) : 0
    difference |= leftCode ^ rightCode
  }
  return difference === 0
}

function authorized(request: Request, env: Env): boolean {
  if (!env.METRICS_PASSWORD) return false
  const header = request.headers.get('authorization')
  if (!header?.startsWith('Basic ')) return false
  try {
    const credentials = atob(header.slice(6))
    return fixedTimeEqual(credentials, `${env.METRICS_USERNAME || 'globe'}:${env.METRICS_PASSWORD}`)
  } catch {
    return false
  }
}

function authRequired(request: Request, env: Env): Response | null {
  if (!env.METRICS_PASSWORD) return new Response('Metrics access has not been configured.', { status: 404 })
  if (authorized(request, env)) return null
  return new Response('Authentication required.', {
    headers: { 'www-authenticate': 'Basic realm="Globe metrics", charset="UTF-8"' },
    status: 401,
  })
}

async function dailyVisitorHash(visitorId: string): Promise<string> {
  const day = new Date().toISOString().slice(0, 10)
  const source = new TextEncoder().encode(`${day}:${visitorId}`)
  const digest = await crypto.subtle.digest('SHA-256', source)
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

async function writeEvent(env: Env, payload: TrackingPayload): Promise<void> {
  if (!payload.event || !eventNames.has(payload.event) || !payload.visitorId || !/^[a-zA-Z0-9_-]{12,128}$/.test(payload.visitorId)) return

  const visitor = await dailyVisitorHash(payload.visitorId)
  env.GLOBE_EVENTS.writeDataPoint({
    blobs: [
      payload.event,
      safeText(payload.country),
      safeLevel(payload.level),
      payload.format === 'csv' || payload.format === 'geojson' ? payload.format : '',
      payload.scope === 'entire_country' || payload.scope === 'specific_selection' ? payload.scope : '',
      safeText(payload.boundary),
      safeText(payload.parent),
      safeText(payload.source),
    ],
    doubles: [safeCount(payload.selectionCount)],
    indexes: [visitor],
  })
}

async function receiveEvent(request: Request, env: Env, ctx: ExecutionContextLike): Promise<Response> {
  if (request.method !== 'POST') return new Response(null, { status: 405 })
  const origin = request.headers.get('origin')
  if (origin && origin !== new URL(request.url).origin) return new Response(null, { status: 403 })
  try {
    const payload = await request.json() as TrackingPayload
    ctx.waitUntil(writeEvent(env, payload))
  } catch {
    return new Response(null, { status: 400 })
  }
  return new Response(null, { status: 204 })
}

async function query<T>(env: Env, statement: string, params: Record<string, string | number>): Promise<T[]> {
  const result = await env.ANALYTICS_SQL.query<T>({ params, query: statement })
  return result.data ?? []
}

function numberValue(value: number | string | null | undefined): number {
  const number = Number(value ?? 0)
  return Number.isFinite(number) ? Math.round(number) : 0
}

function windowStart(days: number): string {
  return new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString()
}

function todayStart(): string {
  const date = new Date()
  date.setUTCHours(0, 0, 0, 0)
  return date.toISOString()
}

async function metricsSummary(request: Request, env: Env): Promise<Response> {
  const auth = authRequired(request, env)
  if (auth) return auth

  const requestedDays = Number(new URL(request.url).searchParams.get('days') ?? 30)
  const days = requestedDays === 7 || requestedDays === 90 ? requestedDays : 30
  const since = windowStart(days)
  const params = { since, today: todayStart() }

  try {
    const [views, uniqueToday, downloads, countries, selections, boundaries, sources, activity] = await Promise.all([
      query<CountRow>(env, `SELECT SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND blob1 = 'page_view'`, params),
      query<CountRow>(env, `SELECT COUNT(DISTINCT index1) AS count FROM ${dataset} WHERE timestamp >= $today AND blob1 = 'page_view'`, params),
      query<CountRow>(env, `SELECT SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND blob1 = 'download_started'`, params),
      query<CountryRow>(env, `SELECT blob2 AS country, SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND (blob1 = 'globe_country_selected' OR blob1 = 'builder_country_selected') AND blob2 != '' GROUP BY country ORDER BY count DESC LIMIT 8`, params),
      query<BoundaryRow>(env, `SELECT blob2 AS country, blob3 AS level, blob6 AS boundary, blob7 AS parent, SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND blob1 = 'boundary_selected' AND blob6 != '' GROUP BY country, level, boundary, parent ORDER BY count DESC LIMIT 8`, params),
      query<BoundaryRow>(env, `SELECT blob2 AS country, blob3 AS level, blob6 AS boundary, blob7 AS parent, SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND blob1 = 'boundary_downloaded' AND blob6 != '' GROUP BY country, level, boundary, parent ORDER BY count DESC LIMIT 8`, params),
      query<SourceRow>(env, `SELECT blob8 AS source, SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND blob1 = 'page_view' AND blob8 != '' GROUP BY source ORDER BY count DESC LIMIT 8`, params),
      query<ActivityRow>(env, `SELECT toDate(timestamp) AS day, blob1 AS event, SUM(_sample_interval) AS count FROM ${dataset} WHERE timestamp >= $since AND (blob1 = 'page_view' OR blob1 = 'download_started') GROUP BY day, event ORDER BY day ASC`, params),
    ])

    const pageViews = numberValue(views[0]?.count)
    const downloadCount = numberValue(downloads[0]?.count)
    const activityByDay = new Map<string, { day: string; downloads: number; views: number }>()
    for (const row of activity) {
      if (!row.day) continue
      const entry = activityByDay.get(row.day) ?? { day: row.day, downloads: 0, views: 0 }
      if (row.event === 'page_view') entry.views = numberValue(row.count)
      if (row.event === 'download_started') entry.downloads = numberValue(row.count)
      activityByDay.set(row.day, entry)
    }

    return json({
      activity: [...activityByDay.values()].slice(-14),
      days,
      sources: sources.map((row) => ({ count: numberValue(row.count), source: row.source })),
      summary: {
        downloadRate: pageViews ? Number(((downloadCount / pageViews) * 100).toFixed(1)) : 0,
        downloads: downloadCount,
        pageViews,
        uniqueToday: numberValue(uniqueToday[0]?.count),
      },
      topSelections: selections.map((row) => ({
        count: numberValue(row.count),
        label: [row.country, row.level ? `ADM ${row.level}` : '', row.parent, row.boundary].filter(Boolean).join(' · '),
      })),
      topBoundaries: boundaries.map((row) => ({
        count: numberValue(row.count),
        label: [row.country, row.level ? `ADM ${row.level}` : '', row.parent, row.boundary].filter(Boolean).join(' · '),
      })),
      topCountries: countries.map((row) => ({ count: numberValue(row.count), country: row.country })),
    })
  } catch (error) {
    console.error('Unable to query Globe metrics', error)
    return json({ error: 'Metrics data is temporarily unavailable.' }, 502)
  }
}


async function sendFeedbackEmail(env: Env, record: string, payload: { email: string; message: string; type: string }): Promise<boolean> {
  const apiKey = env.AGENTMAIL_API_KEY?.trim()
  const inboxId = env.AGENTMAIL_INBOX_ID?.trim()
  if (!apiKey || !inboxId) return false
  const to = env.FEEDBACK_EMAIL_TO?.trim() || inboxId
  try {
    const response = await fetch(
      `https://api.agentmail.to/v0/inboxes/${encodeURIComponent(inboxId)}/messages/send`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${apiKey}`,
          'Content-Type': 'application/json',
          'Idempotency-Key': `globe-feedback-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        },
        body: JSON.stringify({
          to,
          subject: `[Globe] ${payload.type === 'feature' ? 'Feature request' : 'Feedback'} from ${payload.email}`,
          text: `Type: ${payload.type}\nFrom: ${payload.email}\n\n${payload.message}\n\n---\n${record}`,
        }),
      },
    )
    return response.ok
  } catch (error) {
    console.error('AgentMail send failed', error)
    return false
  }
}

async function receiveFeedback(request: Request, env: Env): Promise<Response> {
  if (request.method !== 'POST') return new Response(null, { status: 405 })
  const origin = request.headers.get('origin')
  if (origin && origin !== new URL(request.url).origin) return new Response(null, { status: 403 })

  let payload: { email?: unknown; message?: unknown; type?: unknown } = {}
  try {
    payload = await request.json() as typeof payload
  } catch {
    return json({ error: 'Invalid JSON' }, 400)
  }

  const email = safeText(payload.email, 200)
  const message = safeText(payload.message, 2000, true)
  const type = payload.type === 'feature' ? 'feature' : 'feedback'
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return json({ error: 'Valid email required' }, 422)
  if (message.length < 3) return json({ error: 'Message required' }, 422)

  const record = JSON.stringify({ email, message, type, at: new Date().toISOString(), ua: safeText(request.headers.get('user-agent'), 200) })

  let stored = false
  if (await sendFeedbackEmail(env, record, { email, message, type })) stored = true
  if (env.FEEDBACK_KV) {
    try {
      await env.FEEDBACK_KV.put(`feedback:${Date.now()}:${Math.random().toString(36).slice(2, 8)}`, record)
      stored = true
    } catch (error) {
      console.error('KV put failed', error)
    }
  }

  if (env.FEEDBACK_WEBHOOK_URL) {
    try {
      await fetch(env.FEEDBACK_WEBHOOK_URL, { body: record, headers: { 'content-type': 'application/json' }, method: 'POST' })
      stored = true
    } catch (error) {
      console.error('Webhook failed', error)
    }
  }

  if (!stored) return json({ error: 'Feedback storage not configured' }, 501)
  return new Response(null, { status: 204 })
}

// ---------------------------------------------------------------------------
// Study Area Map add-on: one-time Creem checkout, signed map pass, renderer proxy
// ---------------------------------------------------------------------------
const MAP_PRODUCT = 'globe_study_area_map'
const MAP_TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60

interface MapTokenPayload {
  v: 1
  typ: 'globe_map'
  mode: 'boundary' | 'aoi'
  bid: string
  lvl: number
  nm: string
  ctry: string
  par: string
  sid: string
  iat: number
  exp: number
}

function base64UrlEncode(bytes: Uint8Array): string {
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '')
}

function base64UrlDecode(value: string): Uint8Array<ArrayBuffer> {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((value.length + 3) % 4)
  const binary = atob(padded)
  const bytes = new Uint8Array(new ArrayBuffer(binary.length))
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}

function utf8ToBase64Url(value: string): string {
  return base64UrlEncode(new TextEncoder().encode(value))
}

function base64UrlToUtf8(value: string): string {
  return new TextDecoder().decode(base64UrlDecode(value))
}

async function hmacKey(secret: string): Promise<CryptoKey> {
  return crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { hash: 'SHA-256', name: 'HMAC' }, false, ['sign', 'verify'])
}

async function signMapToken(payload: MapTokenPayload, secret: string): Promise<string> {
  const body = utf8ToBase64Url(JSON.stringify(payload))
  const signature = await crypto.subtle.sign('HMAC', await hmacKey(secret), new TextEncoder().encode(body))
  return `${body}.${base64UrlEncode(new Uint8Array(signature))}`
}

async function verifyMapToken(token: unknown, secret: string): Promise<MapTokenPayload | null> {
  if (typeof token !== 'string' || token.length > 4096) return null
  const [body, signature] = token.split('.')
  if (!body || !signature) return null
  try {
    const valid = await crypto.subtle.verify('HMAC', await hmacKey(secret), base64UrlDecode(signature), new TextEncoder().encode(body))
    if (!valid) return null
    const payload = JSON.parse(base64UrlToUtf8(body)) as MapTokenPayload
    if (!payload || payload.v !== 1 || payload.typ !== 'globe_map') return null
    if (!Number.isFinite(payload.exp) || payload.exp * 1000 < Date.now()) return null
    if (payload.mode !== 'boundary' && payload.mode !== 'aoi') return null
    if (typeof payload.bid !== 'string' || payload.bid.length < 1 || payload.bid.length > 40) return null
    return payload
  } catch {
    return null
  }
}

function mapAddonEnabled(env: Env): boolean {
  return Boolean(
    (env.CREEM_API_KEY ?? '').trim()
    && (env.CREEM_PRODUCT_MAP ?? '').trim()
    && (env.MAP_TOKEN_SECRET ?? '').trim()
    && (env.MAP_RENDER_URL ?? '').trim()
    && (env.MAP_RENDER_SECRET ?? '').trim(),
  )
}

function sameOriginRequest(request: Request): boolean {
  const origin = request.headers.get('origin')
  return !origin || origin === new URL(request.url).origin
}

function creemApiBase(env: Env): string {
  const override = (env.CREEM_API_BASE ?? '').trim()
  if (override) return override.replace(/\/$/, '')
  return (env.CREEM_TEST_MODE ?? '').trim() === '1' ? 'https://test-api.creem.io' : 'https://api.creem.io'
}

async function creemRequest(env: Env, path: string, init: RequestInit = {}): Promise<{ ok: boolean; status: number; data: Record<string, unknown> | null }> {
  const headers: Record<string, string> = {
    'x-api-key': (env.CREEM_API_KEY ?? '').trim(),
    ...(init.body ? { 'content-type': 'application/json' } : {}),
  }
  if (init.headers) Object.assign(headers, init.headers)
  const response = await fetch(`${creemApiBase(env)}${path}`, { ...init, headers })
  const text = await response.text()
  let data: Record<string, unknown> | null = null
  try {
    const parsed = text ? JSON.parse(text) : null
    data = parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed as Record<string, unknown> : null
  } catch {
    data = null
  }
  return { ok: response.ok, status: response.status, data }
}

function mapConfigHandler(env: Env): Response {
  return json({
    enabled: mapAddonEnabled(env),
    priceLabel: (env.MAP_PRICE_LABEL ?? '').trim() || '$19',
    currency: 'USD',
  })
}

async function mapCheckoutHandler(request: Request, env: Env): Promise<Response> {
  if (request.method !== 'POST') return new Response(null, { status: 405 })
  if (!sameOriginRequest(request)) return new Response(null, { status: 403 })
  if (!mapAddonEnabled(env)) return json({ error: 'Payments are not configured yet.' }, 503)

  let body: Record<string, unknown>
  try {
    body = await request.json() as Record<string, unknown>
  } catch {
    return json({ error: 'Invalid request.' }, 400)
  }

  const mode = body.mode === 'aoi' ? 'aoi' : body.mode === 'boundary' ? 'boundary' : null
  if (!mode) return json({ error: 'Choose a study area to map.' }, 422)

  let boundaryId = ''
  let boundaryName = ''
  let boundaryLevel = -1
  let country = ''
  let parentName = ''
  if (mode === 'boundary') {
    boundaryId = safeText(body.boundaryId, 40)
    boundaryName = safeText(body.name, 100)
    country = safeText(body.country, 80)
    parentName = safeText(body.parentName, 80)
    if (!/^-?\d+:[012]:-?\d+$/.test(boundaryId)) return json({ error: 'Select a valid boundary to map.' }, 422)
    if (!boundaryName) return json({ error: 'The boundary name is missing.' }, 422)
    boundaryLevel = Number(boundaryId.split(':')[1])
  } else {
    boundaryId = 'custom'
    boundaryName = safeText(body.aoiName, 80) || 'Study area'
  }

  const origin = new URL(request.url).origin
  const randomHex = crypto.randomUUID().replace(/-/g, '').slice(0, 16)
  const requestId = `globe-map-${mode}-${boundaryId.replace(/:/g, '-')}-${randomHex}`
  const metadata: Record<string, string> = {
    product: MAP_PRODUCT,
    mode,
    boundary_id: boundaryId,
    boundary_name: boundaryName,
    boundary_level: String(boundaryLevel),
  }
  if (country) metadata.country = country
  if (parentName) metadata.parent_name = parentName

  try {
    const result = await creemRequest(env, '/v1/checkouts', {
      method: 'POST',
      body: JSON.stringify({
        product_id: (env.CREEM_PRODUCT_MAP ?? '').trim(),
        request_id: requestId,
        success_url: `${origin}/?map=return`,
        metadata,
      }),
    })
    const checkoutUrl = result.data && typeof result.data.checkout_url === 'string' ? result.data.checkout_url : ''
    if (!result.ok || !checkoutUrl) {
      console.error('Creem checkout failed', result.status, String(result.data?.message ?? result.data?.error ?? ''))
      return json({ error: 'Checkout is temporarily unavailable. Please try again in a moment.' }, 502)
    }
    return json({ checkoutUrl, checkoutId: typeof result.data?.id === 'string' ? result.data.id : null })
  } catch (error) {
    console.error('Creem checkout request failed', error)
    return json({ error: 'Checkout is temporarily unavailable. Please try again in a moment.' }, 502)
  }
}

function readMetadata(value: unknown): Record<string, unknown> {
  if (value && typeof value === 'object' && !Array.isArray(value)) return value as Record<string, unknown>
  if (typeof value === 'string') {
    try {
      const parsed = JSON.parse(value)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed as Record<string, unknown>
    } catch {
      return {}
    }
  }
  return {}
}

async function mapClaimHandler(request: Request, env: Env): Promise<Response> {
  if (request.method !== 'POST') return new Response(null, { status: 405 })
  if (!sameOriginRequest(request)) return new Response(null, { status: 403 })
  if (!mapAddonEnabled(env)) return json({ error: 'Payments are not configured yet.' }, 503)

  let body: Record<string, unknown>
  try {
    body = await request.json() as Record<string, unknown>
  } catch {
    return json({ error: 'Invalid request.' }, 400)
  }
  const checkoutId = safeText(body.checkoutId, 128)
  if (!/^[A-Za-z0-9_-]{6,128}$/.test(checkoutId)) return json({ error: 'The payment reference is missing.' }, 422)

  try {
    const result = await creemRequest(env, `/v1/checkouts?checkout_id=${encodeURIComponent(checkoutId)}`, { method: 'GET' })
    if (!result.ok || !result.data) {
      return json({ error: 'We could not verify that payment yet. If you were charged, wait a moment and try again.' }, 402)
    }
    const checkout = result.data
    const order = checkout.order && typeof checkout.order === 'object' ? checkout.order as Record<string, unknown> : {}
    const status = String(checkout.status ?? '').toLowerCase()
    const orderStatus = String(order.status ?? '').toLowerCase()
    if (status !== 'completed' && status !== 'paid' && orderStatus !== 'paid') {
      return json({ error: 'This payment has not completed yet. If you were just charged, wait a moment and try again.' }, 402)
    }

    const meta = readMetadata(checkout.metadata ?? order.metadata)
    const productValue = checkout.product
    const productId = typeof productValue === 'string'
      ? productValue
      : productValue && typeof productValue === 'object' && typeof (productValue as Record<string, unknown>).id === 'string'
        ? String((productValue as Record<string, unknown>).id)
        : typeof checkout.product_id === 'string'
          ? checkout.product_id
          : ''
    const expectedProduct = (env.CREEM_PRODUCT_MAP ?? '').trim()
    if (productId) {
      if (productId !== expectedProduct) return json({ error: 'This payment is not for a study area map.' }, 402)
    } else if (safeText(meta.product, 60) !== MAP_PRODUCT) {
      return json({ error: 'This payment is not for a study area map.' }, 402)
    }

    const requestId = safeText(checkout.request_id, 140)
    const requestMatch = /^globe-map-(boundary|aoi)-([0-9]+-[0-2]-[0-9]+|custom)-[0-9a-f]{8,32}$/.exec(requestId)
    let mode: 'boundary' | 'aoi' = meta.mode === 'aoi' || meta.boundary_id === 'custom' ? 'aoi' : 'boundary'
    if (!meta.mode && !meta.boundary_id && requestMatch) mode = requestMatch[1] === 'aoi' ? 'aoi' : 'boundary'
    let boundaryId = safeText(meta.boundary_id, 40)
    if (!boundaryId && requestMatch) boundaryId = requestMatch[1] === 'aoi' ? 'custom' : requestMatch[2].replace(/-/g, ':')
    if (mode === 'aoi') boundaryId = 'custom'
    if (mode === 'boundary' && !/^-?\d+:[012]:-?\d+$/.test(boundaryId)) {
      return json({ error: 'Payment verified, but the map details are missing. Please contact us with your receipt.' }, 422)
    }
    const level = mode === 'aoi' ? -1 : Number(boundaryId.split(':')[1])
    const name = safeText(meta.boundary_name, 100) || 'Study area'
    const country = safeText(meta.country, 80)
    const parentName = safeText(meta.parent_name, 80)
    const now = Math.floor(Date.now() / 1000)
    const payload: MapTokenPayload = {
      v: 1,
      typ: 'globe_map',
      mode,
      bid: boundaryId,
      lvl: Number.isFinite(level) ? level : -1,
      nm: name,
      ctry: country,
      par: parentName,
      sid: checkoutId,
      iat: now,
      exp: now + MAP_TOKEN_TTL_SECONDS,
    }
    const token = await signMapToken(payload, (env.MAP_TOKEN_SECRET ?? '').trim())
    return json({
      token,
      boundary: { id: boundaryId, name, level: payload.lvl, country, parentName, mode },
      expiresAt: payload.exp,
    })
  } catch (error) {
    console.error('Creem verification failed', error)
    return json({ error: 'We could not verify that payment yet. If you were charged, wait a moment and try again.' }, 502)
  }
}

async function mapRenderHandler(request: Request, env: Env): Promise<Response> {
  if (request.method !== 'POST') return new Response(null, { status: 405 })
  if (!sameOriginRequest(request)) return new Response(null, { status: 403 })
  if (!mapAddonEnabled(env)) return json({ error: 'Payments are not configured yet.' }, 503)

  let body: Record<string, unknown>
  try {
    body = await request.json() as Record<string, unknown>
  } catch {
    return json({ error: 'Invalid request.' }, 400)
  }
  const payload = await verifyMapToken(body.token, (env.MAP_TOKEN_SECRET ?? '').trim())
  if (!payload) return json({ error: 'This map pass is invalid or has expired. Please reopen your map from this browser.' }, 401)

  const upstreamPayload: Record<string, unknown> = { title: safeText(body.title, 110) }
  if (Array.isArray(body.annotations)) {
    const annotations: Array<{ name: string; lon: number; lat: number; approximate: boolean }> = []
    for (const item of body.annotations.slice(0, 6)) {
      if (!item || typeof item !== 'object' || Array.isArray(item)) continue
      const record = item as Record<string, unknown>
      const name = safeText(record.name, 60)
      const lon = typeof record.lon === 'number' ? record.lon : Number(record.lon)
      const lat = typeof record.lat === 'number' ? record.lat : Number(record.lat)
      if (!name || !Number.isFinite(lon) || !Number.isFinite(lat) || lon < -180 || lon > 180 || lat < -90 || lat > 90) {
        return json({ error: 'Each map label needs a name and a valid longitude and latitude.' }, 422)
      }
      annotations.push({ name, lon, lat, approximate: record.approximate === true })
    }
    if (annotations.length) upstreamPayload.annotations = annotations
  }
  if (payload.mode === 'aoi') {
    const aoi = body.aoi
    if (!aoi || typeof aoi !== 'object' || Array.isArray(aoi)) {
      return json({ error: 'Upload your study area polygon to generate this map.' }, 422)
    }
    let serialized = ''
    try {
      serialized = JSON.stringify(aoi)
    } catch {
      return json({ error: 'That study area polygon could not be read.' }, 422)
    }
    if (serialized.length > 2_500_000) {
      return json({ error: 'That study area polygon is too large. Simplify it and try again.' }, 413)
    }
    upstreamPayload.aoi = aoi
    upstreamPayload.aoi_name = payload.nm || safeText(body.aoiName, 80) || 'Study area'
  } else {
    upstreamPayload.boundary_id = payload.bid
  }

  const renderBase = (env.MAP_RENDER_URL ?? '').trim().replace(/\/$/, '')
  let upstream: Response
  try {
    upstream = await fetch(`${renderBase}/render`, {
      method: 'POST',
      headers: {
        'content-type': 'application/json',
        'x-map-secret': (env.MAP_RENDER_SECRET ?? '').trim(),
      },
      body: JSON.stringify(upstreamPayload),
    })
  } catch (error) {
    console.error('Map renderer unavailable', error)
    return json({ error: 'The map service is temporarily unavailable. Please try again in a moment.' }, 502)
  }

  if (upstream.ok) {
    return new Response(upstream.body, {
      status: 200,
      headers: {
        'cache-control': 'no-store',
        'content-type': 'application/json; charset=utf-8',
        'x-content-type-options': 'nosniff',
      },
    })
  }

  const errorText = await upstream.text()
  let upstreamError: Record<string, unknown> | null = null
  try {
    const parsed = errorText ? JSON.parse(errorText) : null
    upstreamError = parsed && typeof parsed === 'object' ? parsed as Record<string, unknown> : null
  } catch {
    upstreamError = null
  }
  const message = upstreamError && typeof upstreamError.error === 'string'
    ? upstreamError.error
    : 'The map could not be generated. Please try again.'
  console.error('Map renderer failed', upstream.status, message)
  return json({ error: message }, upstream.status === 422 || upstream.status === 413 ? 422 : 502)
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContextLike): Promise<Response> {
    const url = new URL(request.url)
    if (url.pathname === '/__globe/events') return receiveEvent(request, env, ctx)
    if (url.pathname === '/__globe/feedback') return receiveFeedback(request, env)
    if (url.pathname === '/__globe/map/config') return mapConfigHandler(env)
    if (url.pathname === '/__globe/map/checkout') return mapCheckoutHandler(request, env)
    if (url.pathname === '/__globe/map/claim') return mapClaimHandler(request, env)
    if (url.pathname === '/__globe/map/render') return mapRenderHandler(request, env)
    if (url.pathname === '/__globe/metrics/summary') return metricsSummary(request, env)
    if (url.pathname === '/metrics' || url.pathname === '/metrics/') {
      const auth = authRequired(request, env)
      return auth ?? new Response(metricsPage(), { headers: { 'content-type': 'text/html; charset=utf-8' } })
    }
    return env.ASSETS.fetch(request)
  },
}
