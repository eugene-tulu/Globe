import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { BoundaryMap } from './components/BoundaryMap'
import { StudyMapStudio } from './components/StudyMapStudio'
import { track, trackDownload, trackPageView } from './lib/analytics'
import { downloadCollection, getBoundaries, getBoundaryIndex, getCountries, getDataset, getDownloadFilename } from './lib/api'
import {
  claimMapPurchase,
  clearPendingMapRequest,
  createMapCheckout,
  findEntitlementForBoundary,
  getMapConfig,
  loadEntitlements,
  loadPendingMapRequest,
  parseStudyAreaFile,
  saveEntitlement,
  savePendingMapRequest,
} from './lib/mapAddon'
import type {
  MapConfig,
  MapEntitlement,
  StudyAreaBoundary,
  StudyMapMode,
} from './lib/mapAddon'
import type {
  BoundaryCollection,
  BoundaryFeature,
  BoundaryIndexItem,
  BoundaryLevel,
  Country,
  ExportFormat,
  Resolution,
  SelectionMode,
} from './types'

const GlobeCanvas = lazy(() => import('./components/GlobeCanvas').then(({ GlobeCanvas: component }) => ({ default: component })))

const levelLabels: Record<BoundaryLevel, { short: string; title: string }> = {
  0: { short: 'ADM 0', title: 'Countries' },
  1: { short: 'ADM 1', title: 'Regions / states' },
  2: { short: 'ADM 2', title: 'Districts / counties' },
}

type SelectedBoundary = Pick<BoundaryIndexItem, 'id' | 'name' | 'parent_name'>

function formatNumber(value: number): string {
  return new Intl.NumberFormat('en-US').format(value)
}

function numberProperty(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return Math.trunc(value)
  if (typeof value === 'string' && value.trim() && Number.isFinite(Number(value))) return Math.trunc(Number(value))
  return null
}

function textProperty(properties: Record<string, unknown>, keys: string[]): string | null {
  for (const key of keys) {
    const value = properties[key]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return null
}

function selectionFromFeature(feature: BoundaryFeature, level: BoundaryLevel): SelectedBoundary | null {
  const properties = feature.properties
  const countryCode = numberProperty(properties.gaul0_code)
  const codeKey = level === 0 ? 'gaul0_code' : level === 1 ? 'gaul1_code' : 'gaul2_code'
  const code = numberProperty(properties[codeKey])
  const name = textProperty(
    properties,
    level === 1 ? ['gaul1_name', 'name'] : ['gaul2_name', 'name'],
  )
  const parentName = level === 2 ? textProperty(properties, ['gaul1_name']) : textProperty(properties, ['gaul0_name'])
  const id = countryCode !== null && code !== null
    ? `${countryCode}:${level}:${code}`
    : typeof feature.id === 'string' || typeof feature.id === 'number'
      ? String(feature.id)
      : null

  return id && name ? { id, name, parent_name: parentName } : null
}

function App() {
  const [countries, setCountries] = useState<Country[]>([])
  const [selectedCountry, setSelectedCountry] = useState('Kenya')
  const [globeSelectedCountry, setGlobeSelectedCountry] = useState<string | null>(null)
  const [hasGlobeSelection, setHasGlobeSelection] = useState(false)
  const [level, setLevel] = useState<BoundaryLevel>(1)
  const [selectionMode, setSelectionMode] = useState<SelectionMode>('all')
  const [resolution, setResolution] = useState<Resolution>('web')
  const [format, setFormat] = useState<ExportFormat>('geojson')
  const [wholeCollection, setWholeCollection] = useState<BoundaryCollection | null>(null)
  const [pickerCollection, setPickerCollection] = useState<BoundaryCollection | null>(null)
  const [selectedCollection, setSelectedCollection] = useState<BoundaryCollection | null>(null)
  const [pickerItems, setPickerItems] = useState<BoundaryIndexItem[]>([])
  const [pickerTotal, setPickerTotal] = useState(0)
  const [pickerSearch, setPickerSearch] = useState('')
  const [parentOptions, setParentOptions] = useState<BoundaryIndexItem[]>([])
  const [parentId, setParentId] = useState<string | null>(null)
  const [selectedBoundaries, setSelectedBoundaries] = useState<SelectedBoundary[]>([])
  const [datasetName, setDatasetName] = useState('FAO GAUL 2024')
  const [loadingCountries, setLoadingCountries] = useState(true)
  const [loadingWhole, setLoadingWhole] = useState(false)
  const [loadingPicker, setLoadingPicker] = useState(false)
  const [loadingSelection, setLoadingSelection] = useState(false)
  const [loadingIndex, setLoadingIndex] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [downloaded, setDownloaded] = useState(false)
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const [feedbackEmail, setFeedbackEmail] = useState('')
  const [feedbackType, setFeedbackType] = useState<'feedback' | 'feature'>('feedback')
  const [feedbackMessage, setFeedbackMessage] = useState('')
  const [feedbackStatus, setFeedbackStatus] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')
  const [feedbackError, setFeedbackError] = useState<string | null>(null)
  const [mapConfig, setMapConfig] = useState<MapConfig>({ enabled: false, priceLabel: '$19', currency: 'USD' })
  const [mapMode, setMapMode] = useState<StudyMapMode>('boundary')
  const [mapTitle, setMapTitle] = useState('')
  const [mapAoi, setMapAoi] = useState<{ geojson: GeoJSON.FeatureCollection; name: string; featureCount: number; vertexCount: number } | null>(null)
  const [mapAoiBusy, setMapAoiBusy] = useState(false)
  const [mapAoiError, setMapAoiError] = useState<string | null>(null)
  const [mapCheckoutBusy, setMapCheckoutBusy] = useState(false)
  const [mapError, setMapError] = useState<string | null>(null)
  const [mapEntitlements, setMapEntitlements] = useState<MapEntitlement[]>(() => loadEntitlements())
  const [mapStudio, setMapStudio] = useState<{
    entitlement: MapEntitlement
    title?: string
    aoi?: GeoJSON.FeatureCollection | null
    aoiName?: string
    autoGenerate?: boolean
  } | null>(null)
  const [mapReturn, setMapReturn] = useState<{ state: 'idle' | 'verifying' | 'error'; message?: string; checkoutId?: string }>({ state: 'idle' })
  const mapReturnHandled = useRef(false)

  const specificSelection = selectionMode === 'specific' && level > 0
  const selectedBoundaryIds = useMemo(() => selectedBoundaries.map((boundary) => boundary.id), [selectedBoundaries])
  const previewCollection = specificSelection ? pickerCollection : wholeCollection
  const downloadTarget = specificSelection ? selectedCollection : wholeCollection
  const loadingBoundaries = loadingWhole || loadingPicker || loadingSelection
  const downloadFilename = useMemo(
    () => getDownloadFilename(selectedCountry, level, format, specificSelection ? selectedBoundaries : []),
    [format, level, selectedBoundaries, selectedCountry, specificSelection],
  )
  const submitFeedback = async (event: React.FormEvent) => {
    event.preventDefault()
    setFeedbackStatus('sending')
    setFeedbackError(null)
    try {
      const response = await fetch('/__globe/feedback', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ email: feedbackEmail, message: feedbackMessage, type: feedbackType }),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error((body as { error?: string }).error || 'Could not send feedback')
      }
      setFeedbackStatus('sent')
      setFeedbackEmail('')
      setFeedbackMessage('')
    } catch (err) {
      setFeedbackStatus('error')
      setFeedbackError(err instanceof Error ? err.message : 'Could not send feedback')
    }
  }

  useEffect(() => {
    trackPageView()
  }, [])

  const claimAndOpenMap = async (checkoutId: string) => {
    setMapReturn({ state: 'verifying', checkoutId })
    try {
      const entitlement = await claimMapPurchase(checkoutId)
      const pending = loadPendingMapRequest()
      let merged = entitlement
      let studioTitle = ''
      let studioAoi: GeoJSON.FeatureCollection | null = null
      let studioAoiName = entitlement.boundary.name
      if (pending && pending.mode === entitlement.boundary.mode) {
        studioTitle = pending.title || ''
        studioAoiName = pending.aoiName || pending.boundary.name || studioAoiName
        if (entitlement.boundary.mode === 'aoi') studioAoi = pending.aoi ?? null
        if (entitlement.boundary.name === 'Study area' && pending.boundary?.name) {
          merged = {
            ...entitlement,
            boundary: {
              ...entitlement.boundary,
              name: pending.boundary.name,
              country: entitlement.boundary.country || pending.boundary.country,
              parentName: entitlement.boundary.parentName || pending.boundary.parentName,
            },
          }
        }
      }
      const saved = saveEntitlement(merged)
      setMapEntitlements(saved)
      clearPendingMapRequest()
      track('study_map_claimed', {
        boundary: merged.boundary.name,
        parent: merged.boundary.parentName,
        country: merged.boundary.country,
        level: merged.boundary.level >= 0 ? merged.boundary.level : undefined,
        source: merged.boundary.mode,
      })
      setMapReturn({ state: 'idle' })
      setMapStudio({
        entitlement: merged,
        title: studioTitle,
        aoi: studioAoi,
        aoiName: studioAoiName,
        autoGenerate: merged.boundary.mode === 'boundary' || Boolean(studioAoi),
      })
    } catch (err) {
      setMapReturn({
        state: 'error',
        checkoutId,
        message: err instanceof Error ? err.message : 'We could not verify your payment yet.',
      })
    }
  }

  useEffect(() => {
    let active = true
    getMapConfig().then((config) => { if (active) setMapConfig(config) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (mapReturnHandled.current) return
    const params = new URLSearchParams(window.location.search)
    if (params.get('map') !== 'return') return
    mapReturnHandled.current = true
    const checkoutId = params.get('checkout_id') || ''
    window.history.replaceState({}, '', `${window.location.pathname}${window.location.hash}`)
    if (!checkoutId) {
      setMapReturn({
        state: 'error',
        message: 'We could not find the payment reference. If you were charged, use the link in your receipt or contact us.',
      })
      return
    }
    void claimAndOpenMap(checkoutId)
    // Run once on return from Creem checkout.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([getCountries(), getDataset()])
      .then(([countryList, dataset]) => {
        if (!active) return
        setCountries(countryList)
        setDatasetName(dataset.name.replace('Global Administrative Unit Layers (GAUL) ', 'FAO GAUL '))
      })
      .catch(() => {
        if (active) setError('The catalog could not be reached. Check the API connection and try again.')
      })
      .finally(() => { if (active) setLoadingCountries(false) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (specificSelection) {
      setWholeCollection(null)
      return
    }

    let active = true
    setLoadingWhole(true)
    setError(null)
    setDownloaded(false)
    getBoundaries(selectedCountry, level, resolution)
      .then((result) => { if (active) setWholeCollection(result) })
      .catch(() => { if (active) setError('That boundary set could not be loaded. Try another place or resolution.') })
      .finally(() => { if (active) setLoadingWhole(false) })
    return () => { active = false }
  }, [selectedCountry, level, resolution, specificSelection])

  useEffect(() => {
    if (!specificSelection) {
      setPickerCollection(null)
      return
    }

    let active = true
    setLoadingPicker(true)
    setError(null)
    getBoundaries(selectedCountry, level, 'web')
      .then((result) => { if (active) setPickerCollection(result) })
      .catch(() => { if (active) setError('The map picker could not be loaded. You can still search the list below.') })
      .finally(() => { if (active) setLoadingPicker(false) })
    return () => { active = false }
  }, [selectedCountry, level, specificSelection])

  useEffect(() => {
    if (!specificSelection || !selectedBoundaryIds.length) {
      setSelectedCollection(null)
      setLoadingSelection(false)
      return
    }

    let active = true
    setLoadingSelection(true)
    setDownloaded(false)
    getBoundaries(selectedCountry, level, resolution, selectedBoundaryIds)
      .then((result) => { if (active) setSelectedCollection(result) })
      .catch(() => { if (active) setError('That selected boundary set could not be loaded. Try changing the selection.') })
      .finally(() => { if (active) setLoadingSelection(false) })
    return () => { active = false }
  }, [selectedCountry, level, resolution, selectedBoundaryIds, specificSelection])

  useEffect(() => {
    if (!specificSelection) {
      setPickerItems([])
      setPickerTotal(0)
      setLoadingIndex(false)
      return
    }

    let active = true
    const timer = window.setTimeout(() => {
      setLoadingIndex(true)
      getBoundaryIndex(selectedCountry, level as 1 | 2, {
        parentId,
        query: pickerSearch,
      })
        .then((result) => {
          if (!active) return
          setPickerItems(result.items)
          setPickerTotal(result.total)
        })
        .catch(() => {
          if (active) setError('The searchable boundary index could not be loaded. Try again shortly.')
        })
        .finally(() => { if (active) setLoadingIndex(false) })
    }, 180)

    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [selectedCountry, level, parentId, pickerSearch, specificSelection])

  useEffect(() => {
    if (!specificSelection || level !== 2) {
      setParentOptions([])
      setParentId(null)
      return
    }

    let active = true
    getBoundaryIndex(selectedCountry, 1, { limit: 500 })
      .then((result) => { if (active) setParentOptions(result.items) })
      .catch(() => { if (active) setError('The region filter could not be loaded. You can still search all districts.') })
    return () => { active = false }
  }, [selectedCountry, level, specificSelection])

  const selectedCountryCode = useMemo(
    () => countries.find((country) => country.name === selectedCountry)?.code,
    [countries, selectedCountry],
  )

  const selectedMapBoundary: StudyAreaBoundary | null = useMemo(() => {
    if (level === 0) {
      if (!selectedCountry || selectedCountryCode === undefined) return null
      return {
        id: `${selectedCountryCode}:0:${selectedCountryCode}`,
        name: selectedCountry,
        level: 0,
        country: selectedCountry,
        parentName: null,
        mode: 'boundary',
      }
    }
    if (specificSelection && selectedBoundaries.length === 1) {
      const boundary = selectedBoundaries[0]
      return {
        id: boundary.id,
        name: boundary.name,
        level,
        country: selectedCountry,
        parentName: boundary.parent_name ?? (level === 1 ? selectedCountry : null),
        mode: 'boundary',
      }
    }
    return null
  }, [level, selectedBoundaries, selectedCountry, selectedCountryCode, specificSelection])

  const selectedMapEntitlement = selectedMapBoundary
    ? findEntitlementForBoundary(mapEntitlements, selectedMapBoundary.id)
    : null
  const recentMapEntitlement = mapEntitlements[0] ?? null

  const handleMapAoiFile = async (file: File | null | undefined) => {
    if (!file) return
    setMapAoiBusy(true)
    setMapAoiError(null)
    try {
      const parsed = await parseStudyAreaFile(file)
      setMapAoi({
        geojson: parsed.geojson,
        name: parsed.name,
        featureCount: parsed.featureCount,
        vertexCount: parsed.vertexCount,
      })
      setMapError(null)
    } catch (err) {
      setMapAoiError(err instanceof Error ? err.message : 'That study area file could not be read.')
    } finally {
      setMapAoiBusy(false)
    }
  }

  const startMapCheckout = async () => {
    setMapError(null)
    if (!mapConfig.enabled) {
      setMapError('Study map checkout is not configured yet.')
      return
    }
    if (mapMode === 'boundary') {
      if (!selectedMapBoundary) {
        setMapError('Select one place in the builder first, then create its map.')
        return
      }
      savePendingMapRequest({
        mode: 'boundary',
        boundary: selectedMapBoundary,
        title: mapTitle.trim(),
        savedAt: Date.now(),
      })
      setMapCheckoutBusy(true)
      try {
        const { checkoutUrl } = await createMapCheckout({ mode: 'boundary', boundary: selectedMapBoundary })
        track('study_map_checkout_started', {
          boundary: selectedMapBoundary.name,
          parent: selectedMapBoundary.parentName,
          country: selectedMapBoundary.country,
          level: selectedMapBoundary.level >= 0 ? selectedMapBoundary.level : undefined,
          source: 'boundary',
        })
        window.location.assign(checkoutUrl)
      } catch (err) {
        setMapCheckoutBusy(false)
        setMapError(err instanceof Error ? err.message : 'Checkout is temporarily unavailable. Please try again.')
      }
      return
    }
    if (!mapAoi) {
      setMapAoiError('Upload a study area polygon (GeoJSON or zipped Shapefile) first.')
      return
    }
    const aoiName = mapAoi.name.trim() || 'Study area'
    const customBoundary: StudyAreaBoundary = {
      id: 'custom',
      name: aoiName,
      level: -1,
      country: '',
      parentName: null,
      mode: 'aoi',
    }
    savePendingMapRequest({
      mode: 'aoi',
      boundary: customBoundary,
      title: mapTitle.trim(),
      aoiName,
      aoi: mapAoi.geojson,
      savedAt: Date.now(),
    })
    setMapCheckoutBusy(true)
    try {
      const { checkoutUrl } = await createMapCheckout({ mode: 'aoi', aoiName })
      track('study_map_checkout_started', {
        boundary: aoiName,
        source: 'aoi',
      })
      window.location.assign(checkoutUrl)
    } catch (err) {
      setMapCheckoutBusy(false)
      setMapError(err instanceof Error ? err.message : 'Checkout is temporarily unavailable. Please try again.')
    }
  }

  const openMapStudioFromEntitlement = (entitlement: MapEntitlement) => {
    setMapStudio({
      entitlement,
      title: '',
      aoi: null,
      aoiName: entitlement.boundary.name,
      autoGenerate: entitlement.boundary.mode === 'boundary',
    })
  }

  const toggleBoundary = (boundary: SelectedBoundary) => {
    setDownloaded(false)
    const alreadySelected = selectedBoundaries.some((item) => item.id === boundary.id)
    if (!alreadySelected) {
      track('boundary_selected', {
        boundary: boundary.name,
        country: selectedCountry,
        level,
        parent: boundary.parent_name,
        scope: 'specific_selection',
        selectionCount: selectedBoundaries.length + 1,
      })
    }
    setSelectedBoundaries((current) => {
      const exists = current.some((item) => item.id === boundary.id)
      if (exists) return current.filter((item) => item.id !== boundary.id)
      return [...current, boundary].sort((left, right) => left.name.localeCompare(right.name))
    })
  }

  const toggleBoundaryFromMap = (feature: BoundaryFeature) => {
    const boundary = selectionFromFeature(feature, level)
    if (boundary) toggleBoundary(boundary)
  }

  const resetBoundarySelection = () => {
    setSelectedBoundaries([])
    setParentId(null)
    setPickerSearch('')
    setDownloaded(false)
  }

  const download = () => {
    if (!downloadTarget) return
    downloadCollection(downloadTarget, selectedCountry, level, format, specificSelection ? selectedBoundaries : [])
    trackDownload(
      {
        country: selectedCountry,
        format,
        level,
        scope: specificSelection ? 'specific_selection' : 'entire_country',
      },
      specificSelection ? selectedBoundaries.length : downloadTarget.total,
      specificSelection ? selectedBoundaries : [],
    )
    setDownloaded(true)
  }

  const scrollToBuilder = () => document.getElementById('builder')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  const selectCountryFromGlobe = (country: string) => {
    track('globe_country_selected', { country })
    setSelectedCountry(country)
    setGlobeSelectedCountry(country)
    setHasGlobeSelection(true)
    setSelectionMode('all')
    resetBoundarySelection()
  }

  const changeCountry = (country: string) => {
    track('builder_country_selected', { country })
    setSelectedCountry(country)
    setGlobeSelectedCountry(null)
    setSelectionMode('all')
    resetBoundarySelection()
  }

  const changeLevel = (nextLevel: BoundaryLevel) => {
    track('builder_level_selected', { level: nextLevel })
    setLevel(nextLevel)
    setSelectionMode('all')
    resetBoundarySelection()
  }

  const changeSelectionMode = (nextMode: SelectionMode) => {
    setSelectionMode(nextMode)
    resetBoundarySelection()
  }

  const downloadLabel = loadingBoundaries
    ? 'Loading layer…'
    : downloaded
      ? 'Downloaded ✓'
      : specificSelection && !selectedBoundaryIds.length
        ? `Choose ${levelLabels[level].title.toLowerCase()}`
        : `Download ${format.toUpperCase()} ↗`

  return (
    <div className="app-shell">
      <div className="ambient ambient-one" />
      <div className="ambient ambient-two" />
      <header className="topbar">
        <a className="brand" href="#top" aria-label="Globe home">
          <span className="brand-mark"><span /><span /><span /></span>
          <span>GLOBE<span className="brand-sub">/ STUDIO</span></span>
        </a>
        <nav className="nav-links" aria-label="Main navigation">
          <a href="#builder">Builder</a>
          <a href="#study-map">Study map</a>
          <a href="#how-it-works">How it works</a>
          <a href="https://209.38.197.161/gaul/docs" target="_blank" rel="noreferrer">API docs ↗</a>
        </nav>
        <button className="nav-cta" onClick={scrollToBuilder}>Try it free <span>↗</span></button>
      </header>

      <main id="top">
        <section className="hero hero-explore section-wrap" aria-label="Explore administrative boundaries">
          <div className="hero-visual">
            <Suspense fallback={<div className="globe-canvas space-globe-loading" aria-label="Globe visualization" role="img" />}>
              <GlobeCanvas
                countries={countries}
                selectedCountry={globeSelectedCountry}
                showAmbientHighlights={!hasGlobeSelection}
                onCountrySelect={selectCountryFromGlobe}
              />
            </Suspense>
          </div>
        </section>

        <section id="builder" className="builder-section section-wrap">
          <div className="section-heading">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" /> THE BOUNDARY BUILDER</div>
              <h2>Start with a place.<br /><span>Leave with a dataset.</span></h2>
            </div>
            <p className="section-note">Preview a full layer, or choose the exact regions and districts you need before downloading.</p>
          </div>
          <div className="builder-grid">
            <aside className="control-card">
              <div className="card-kicker"><span>01</span> DEFINE YOUR LAYER</div>
              <label className="field-label" htmlFor="country">Place</label>
              <div className="select-wrap">
                <select id="country" value={selectedCountry} onChange={(event) => changeCountry(event.target.value)} disabled={loadingCountries}>
                  {loadingCountries && <option>Loading countries…</option>}
                  {countries.map((country) => <option key={country.code} value={country.name}>{country.name}</option>)}
                </select>
                <span className="select-chevron">⌄</span>
              </div>
              <div className="field-meta">GAUL code {selectedCountryCode ?? '—'} <span>·</span> {datasetName}</div>

              <label className="field-label">Administrative level</label>
              <div className="level-grid">
                {([0, 1, 2] as BoundaryLevel[]).map((item) => (
                  <button key={item} className={`level-button ${level === item ? 'is-active' : ''}`} onClick={() => changeLevel(item)}>
                    <span>{levelLabels[item].short}</span><small>{levelLabels[item].title}</small>
                  </button>
                ))}
              </div>

              {level > 0 && (
                <section className="selection-control" aria-label="Boundary coverage">
                  <label className="field-label">Coverage</label>
                  <div className="selection-mode" role="group" aria-label="Choose boundary coverage">
                    <button type="button" className={selectionMode === 'all' ? 'is-active' : ''} onClick={() => changeSelectionMode('all')}>Entire country</button>
                    <button type="button" className={selectionMode === 'specific' ? 'is-active' : ''} onClick={() => changeSelectionMode('specific')}>Choose places</button>
                  </div>

                  {specificSelection && (
                    <div className="boundary-picker">
                      {level === 2 && (
                        <div className="picker-parent">
                          <label className="field-label" htmlFor="parent-boundary">Limit to a region <span>optional</span></label>
                          <div className="select-wrap compact">
                            <select id="parent-boundary" value={parentId ?? ''} onChange={(event) => setParentId(event.target.value || null)}>
                              <option value="">All regions</option>
                              {parentOptions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                            </select>
                            <span className="select-chevron">⌄</span>
                          </div>
                        </div>
                      )}
                      <label className="field-label" htmlFor="boundary-search">Find a {levelLabels[level].title.toLowerCase().replace(' / ', ' or ')}</label>
                      <input id="boundary-search" className="boundary-search" value={pickerSearch} onChange={(event) => setPickerSearch(event.target.value)} placeholder={`Search ${levelLabels[level].title.toLowerCase()}…`} />
                      <div className="picker-summary" aria-live="polite">
                        <span>{loadingIndex ? 'Searching…' : `${formatNumber(pickerTotal)} available`}</span>
                        <span>{selectedBoundaryIds.length} chosen</span>
                      </div>
                      <div className="picker-list">
                        {pickerItems.map((item) => {
                          const selected = selectedBoundaryIds.includes(item.id)
                          return (
                            <button key={item.id} type="button" className={`picker-item ${selected ? 'is-selected' : ''}`} aria-label={`${selected ? 'Remove' : 'Select'} ${item.name}`} aria-pressed={selected} onClick={() => toggleBoundary(item)}>
                              <span className="picker-check">{selected ? '✓' : ''}</span>
                              <span className="picker-item-copy"><strong>{item.name}</strong>{item.parent_name && <small>{item.parent_name}</small>}</span>
                            </button>
                          )
                        })}
                        {!loadingIndex && !pickerItems.length && <p className="picker-empty">No matching boundaries. Try another search.</p>}
                      </div>
                      {selectedBoundaries.length > 0 && (
                        <div className="selection-basket">
                          <div className="selection-basket-header"><strong>{selectedBoundaries.length} selected</strong><button type="button" onClick={resetBoundarySelection}>Clear</button></div>
                          <ul className="selection-basket-list">
                            {selectedBoundaries.slice(0, 5).map((item) => <li key={item.id} className="selection-chip"><span>{item.name}</span><button type="button" aria-label={`Remove ${item.name}`} onClick={() => toggleBoundary(item)}>×</button></li>)}
                            {selectedBoundaries.length > 5 && <li className="selection-more">+{selectedBoundaries.length - 5} more</li>}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </section>
              )}

              <div className="control-row">
                <div>
                  <label className="field-label" htmlFor="format">Format</label>
                  <div className="select-wrap compact"><select id="format" value={format} onChange={(event) => setFormat(event.target.value as ExportFormat)}><option value="geojson">GeoJSON</option><option value="csv">CSV attributes</option></select><span className="select-chevron">⌄</span></div>
                </div>
                <div>
                  <label className="field-label" htmlFor="resolution">Resolution</label>
                  <div className="select-wrap compact"><select id="resolution" value={resolution} onChange={(event) => setResolution(event.target.value as Resolution)}><option value="web">Web ready</option><option value="balanced">Balanced</option><option value="full">Full detail</option></select><span className="select-chevron">⌄</span></div>
                </div>
              </div>

              {error && <div className="error-message">{error}</div>}
              <button className="download-button" onClick={download} disabled={!downloadTarget || loadingBoundaries || (specificSelection && !selectedBoundaryIds.length)}>
                {downloadLabel}
              </button>
              <p className="export-filename">Saves as <code>{downloadFilename}</code></p>
              <p className="license-note">{specificSelection ? `${selectedBoundaryIds.length || 'No'} selected · ` : ''}Free preview · attribution included · GAUL 2024 terms apply</p>
            </aside>

            <section className="preview-card">
              <div className="preview-header">
                <div><div className="card-kicker"><span>02</span> PREVIEW YOUR DATA</div><h3>{selectedCountry} <span>/ {levelLabels[level].short}</span></h3></div>
                <div className="preview-status"><span className={`status-dot ${loadingBoundaries ? 'is-loading' : ''}`} /> {loadingBoundaries ? 'Fetching geometry' : specificSelection ? 'Pick exact boundaries' : 'Live from API'}</div>
              </div>
              <div className="map-frame">
                {previewCollection ? <BoundaryMap collection={previewCollection} level={level} selectionEnabled={specificSelection} selectedIds={selectedBoundaryIds} onToggleBoundary={specificSelection ? toggleBoundaryFromMap : undefined} /> : <div className="map-loading"><span className="spinner" />Waiting for the boundary layer</div>}
              </div>
              <div className="preview-footer">
                <div><span className="footer-label">{specificSelection ? 'SELECTED FOR DOWNLOAD' : 'FEATURES IN VIEW'}</span><strong>{specificSelection ? formatNumber(selectedBoundaryIds.length) : wholeCollection ? formatNumber(wholeCollection.total) : '—'}</strong></div>
                <div><span className="footer-label">GEOMETRY</span><strong>{specificSelection && selectedCollection ? `${formatNumber(selectedCollection.total)} exact` : resolution === 'web' ? 'Simplified' : resolution === 'balanced' ? 'Balanced' : 'Full detail'}</strong></div>
                <div><span className="footer-label">SOURCE</span><strong>FAO GAUL ↗</strong></div>
              </div>
            </section>
          </div>

          <section id="study-map" className="study-map-section" aria-labelledby="study-map-title">
            <div className="study-map-grid">
              <div className="study-map-showcase">
                <div className="card-kicker"><span>03</span> STUDY AREA MAP · PAID ADD-ON</div>
                <h2 id="study-map-title">Figure 1, <span>ready for submission.</span></h2>
                <p className="study-map-lead">
                  Turn the place you already chose into a publication-ready study area map. Projection, scale bar,
                  locator insets and source attribution are handled for you — one A4 sheet your reviewers will trust.
                </p>
                <div className="study-map-sample">
                  <div className="study-map-sheet">
                    <img
                      src="/samples/study-area-map-sample.png"
                      alt="Sample study area map of Machakos Town, Kenya with locator insets, legend and scale bar"
                      loading="lazy"
                    />
                  </div>
                  <div className="study-map-sample-caption">
                    <div>
                      <span>ACTUAL OUTPUT</span>
                      <strong>Machakos Town, Kenya</strong>
                    </div>
                    <a href="/samples/study-area-map-sample.pdf" target="_blank" rel="noreferrer">View sample PDF ↗</a>
                  </div>
                </div>
              </div>

              <div className="study-map-offer">
                <div className="study-map-offer-head">
                  <span className="study-map-offer-label">ONE MAP · ONE PAYMENT</span>
                  <div className="study-map-price"><strong>{mapConfig.priceLabel}</strong><span>one-time</span></div>
                </div>
                <ul className="study-map-includes">
                  <li>Vector PDF + 300 dpi PNG, A4 landscape</li>
                  <li>Correct UTM projection, scale bar, north arrow &amp; graticule</li>
                  <li>Automatic locator insets from the official parent boundaries</li>
                  <li>Source &amp; licence line, plus a caption you can paste into the paper</li>
                  <li>Edit the title and regenerate for 30 days</li>
                </ul>

                <div className="study-map-choice" role="group" aria-label="Study area type">
                  <button type="button" className={mapMode === 'boundary' ? 'is-active' : ''} onClick={() => { setMapMode('boundary'); setMapError(null) }}>
                    This boundary
                  </button>
                  <button type="button" className={mapMode === 'aoi' ? 'is-active' : ''} onClick={() => { setMapMode('aoi'); setMapError(null); setMapAoiError(null) }}>
                    My own polygon
                  </button>
                </div>

                {mapMode === 'boundary' ? (
                  selectedMapBoundary ? (
                    <div className="study-map-selected">
                      <span>SELECTED BOUNDARY</span>
                      <strong>{selectedMapBoundary.name}</strong>
                      <small>
                        {[selectedMapBoundary.parentName, selectedMapBoundary.country]
                          .filter((value, index, list): value is string => Boolean(value) && list.indexOf(value) === index)
                          .join(', ')}
                      </small>
                    </div>
                  ) : (
                    <div className="study-map-selected is-empty">
                      <span>NO SINGLE BOUNDARY SELECTED</span>
                      <strong>{level === 0 ? 'Pick a country to map' : 'Choose one place in the builder'}</strong>
                      <small>{level === 0 ? 'The whole country will be the study area.' : 'Switch coverage to “Choose places” and select exactly one region or district.'}</small>
                    </div>
                  )
                ) : (
                  <div className="study-map-aoi">
                    {mapAoi ? (
                      <div className="study-map-aoi-card">
                        <div>
                          <span>STUDY AREA NAME</span>
                          <input
                            className="study-map-aoi-name-input"
                            value={mapAoi.name}
                            onChange={(event) => setMapAoi((current) => current ? { ...current, name: event.target.value } : current)}
                            placeholder="Name your study area"
                            maxLength={80}
                            disabled={mapCheckoutBusy}
                            aria-label="Study area name"
                          />
                          <small>{mapAoi.featureCount} polygon{mapAoi.featureCount === 1 ? '' : 's'} · {formatNumber(mapAoi.vertexCount)} vertices</small>
                        </div>
                        <label className="study-map-aoi-replace">
                          Replace
                          <input
                            type="file"
                            accept=".geojson,.json,.zip"
                            disabled={mapAoiBusy || mapCheckoutBusy}
                            onChange={(event) => {
                              const file = event.target.files?.[0]
                              void handleMapAoiFile(file)
                              event.currentTarget.value = ''
                            }}
                          />
                        </label>
                      </div>
                    ) : (
                      <label className={`aoi-drop ${mapAoiBusy ? 'is-busy' : ''}`}>
                        <input
                          type="file"
                          accept=".geojson,.json,.zip"
                          disabled={mapAoiBusy || mapCheckoutBusy}
                          onChange={(event) => {
                            const file = event.target.files?.[0]
                            void handleMapAoiFile(file)
                            event.currentTarget.value = ''
                          }}
                        />
                        <strong>{mapAoiBusy ? 'Reading polygon…' : 'Drop your study area polygon'}</strong>
                        <span>GeoJSON or zipped Shapefile (.shp, .shx, .dbf, .prj) in WGS 84. A park, watershed, village cluster — anything with a boundary.</span>
                      </label>
                    )}
                    {mapAoiError && <p className="feedback-error">{mapAoiError}</p>}
                  </div>
                )}

                <div className="study-map-title">
                  <label className="field-label" htmlFor="study-map-title-input">Map title <span>optional</span></label>
                  <input
                    id="study-map-title-input"
                    type="text"
                    value={mapTitle}
                    onChange={(event) => setMapTitle(event.target.value)}
                    placeholder={`Study area: ${mapMode === 'aoi' ? (mapAoi?.name || 'My study area') : (selectedMapBoundary?.name || '…')}`}
                    maxLength={110}
                    disabled={mapCheckoutBusy}
                  />
                </div>

                {mapError && <div className="error-message">{mapError}</div>}

                {mapMode === 'boundary' && selectedMapEntitlement ? (
                  <button type="button" className="download-button study-map-cta" onClick={() => openMapStudioFromEntitlement(selectedMapEntitlement)}>
                    Open my study area map
                  </button>
                ) : (
                  <button
                    type="button"
                    className="download-button study-map-cta"
                    onClick={() => void startMapCheckout()}
                    disabled={
                      mapCheckoutBusy
                      || !mapConfig.enabled
                      || (mapMode === 'boundary' ? !selectedMapBoundary : (!mapAoi || mapAoiBusy))
                    }
                  >
                    {mapCheckoutBusy
                      ? 'Opening secure checkout…'
                      : !mapConfig.enabled
                        ? 'Study map checkout coming soon'
                        : `Get my study area map — ${mapConfig.priceLabel}`}
                  </button>
                )}
                <p className="study-map-assurance">
                  Secure checkout by Creem · Instant download · No subscription · Boundary downloads stay free.
                </p>
                {recentMapEntitlement && (!selectedMapEntitlement || recentMapEntitlement.token !== selectedMapEntitlement.token) && (
                  <button type="button" className="study-map-recent" onClick={() => openMapStudioFromEntitlement(recentMapEntitlement)}>
                    Open your recent map: {recentMapEntitlement.boundary.name} ↗
                  </button>
                )}
              </div>
            </div>
          </section>
        </section>

        <section id="how-it-works" className="workflow-section section-wrap">
          <div className="workflow-intro"><div className="eyebrow"><span className="eyebrow-line" /> BUILT FOR THE LAST MILE</div><h2>Good data is only useful<br /><span>when it gets out of the way.</span></h2></div>
          <div className="workflow-cards">
            <article><span className="workflow-number">01</span><h3>Choose</h3><p>Search the world by country and administrative level. Pick an entire layer or the exact regions you need.</p></article>
            <article><span className="workflow-number">02</span><h3>Shape</h3><p>Control resolution and format without opening a desktop GIS or writing a conversion script.</p></article>
            <article><span className="workflow-number">03</span><h3>Ship</h3><p>Download a clean, attributed file free. Need Figure 1? Turn the same boundary into a publication-ready study area map.</p></article>
          </div>
        </section>
      </main>

      <footer className="footer section-wrap"><div className="brand"><span className="brand-mark"><span /><span /><span /></span><span>GLOBE<span className="brand-sub">/ STUDIO</span></span></div><p>Administrative boundaries, made legible.</p><div className="footer-actions"><button type="button" className="footer-link" onClick={() => { setFeedbackOpen(true); setFeedbackStatus('idle'); setFeedbackError(null) }}>Feedback / feature request</button></div><span className="footer-right">TRIGIS · {new Date().getFullYear()}</span></footer>

      {feedbackOpen && (
        <div className="feedback-overlay" role="dialog" aria-modal="true" aria-label="Feedback and feature requests" onClick={(e) => { if (e.target === e.currentTarget) setFeedbackOpen(false) }}>
          <div className="feedback-modal">
            <button type="button" className="feedback-close" onClick={() => setFeedbackOpen(false)} aria-label="Close">×</button>
            <h3>Feedback &amp; feature requests</h3>
            <p className="feedback-note">Tell us what you need. We read every message and reply by email.</p>
            {feedbackStatus === 'sent' ? (
              <div className="feedback-success-block">
                <p className="feedback-success">Thanks! Your message was sent.</p>
                <button type="button" className="nav-cta" onClick={() => setFeedbackOpen(false)}>Close</button>
              </div>
            ) : (
              <form onSubmit={submitFeedback} className="feedback-form">
                <label className="field-label" htmlFor="feedback-type">Type</label>
                <select id="feedback-type" value={feedbackType} onChange={(e) => setFeedbackType(e.target.value as 'feedback' | 'feature')}>
                  <option value="feedback">Feedback</option>
                  <option value="feature">Feature request</option>
                </select>
                <label className="field-label" htmlFor="feedback-email">Email</label>
                <input id="feedback-email" type="email" required value={feedbackEmail} onChange={(e) => setFeedbackEmail(e.target.value)} placeholder="you@example.com" />
                <label className="field-label" htmlFor="feedback-message">Message</label>
                <textarea id="feedback-message" required rows={4} value={feedbackMessage} onChange={(e) => setFeedbackMessage(e.target.value)} placeholder="What would make Globe more useful?" />
                {feedbackError && <p className="feedback-error">{feedbackError}</p>}
                <button type="submit" className="nav-cta" disabled={feedbackStatus === 'sending'}>{feedbackStatus === 'sending' ? 'Sending…' : 'Send'}</button>
              </form>
            )}
          </div>
        </div>
      )}

      {mapReturn.state === 'verifying' && (
        <div className="feedback-overlay map-return-overlay" role="dialog" aria-modal="true" aria-label="Confirming your payment">
          <div className="map-return-card">
            <span className="spinner" />
            <h3>Confirming your payment…</h3>
            <p>Hang tight — we’re checking your payment and opening your map studio. Don’t close this tab.</p>
          </div>
        </div>
      )}

      {mapReturn.state === 'error' && (
        <div className="feedback-overlay map-return-overlay" role="dialog" aria-modal="true" aria-label="Payment confirmation">
          <div className="feedback-modal map-return-card is-error">
            <button type="button" className="feedback-close" onClick={() => setMapReturn({ state: 'idle' })} aria-label="Close">×</button>
            <h3>We couldn’t confirm your payment yet.</h3>
            <p className="feedback-note">{mapReturn.message || 'If you were charged, your payment is safe. Try again in a moment.'}</p>
            <div className="map-return-actions">
              {mapReturn.checkoutId && (
                <button type="button" className="nav-cta" onClick={() => { void claimAndOpenMap(mapReturn.checkoutId as string) }}>
                  Try again
                </button>
              )}
              <button type="button" className="study-map-recent" onClick={() => setMapReturn({ state: 'idle' })}>Close</button>
            </div>
            <p className="map-return-help">Still stuck? Send us a note with “Feedback / feature request” in the footer and include your receipt email — we’ll sort it out.</p>
          </div>
        </div>
      )}

      {mapStudio && (
        <StudyMapStudio
          entitlement={mapStudio.entitlement}
          initialTitle={mapStudio.title}
          initialAoi={mapStudio.aoi ?? null}
          initialAoiName={mapStudio.aoiName}
          autoGenerate={mapStudio.autoGenerate}
          onClose={() => setMapStudio(null)}
        />
      )}
    </div>
  )
}

export default App
