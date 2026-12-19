import { useEffect, useRef, useState } from 'react'
import { track } from '../lib/analytics'
import {
  base64ToBlob,
  downloadMapFile,
  parseStudyAreaFile,
  renderStudyMap,
} from '../lib/mapAddon'
import type { MapAnnotation, MapArtifact, MapEntitlement } from '../lib/mapAddon'

interface StudyMapStudioProps {
  entitlement: MapEntitlement
  initialTitle?: string
  initialAoi?: GeoJSON.FeatureCollection | null
  initialAoiName?: string
  autoGenerate?: boolean
  onClose: () => void
}

function contextLine(entitlement: MapEntitlement): string {
  const boundary = entitlement.boundary
  if (boundary.mode === 'aoi') return 'Custom study area polygon'
  const parts = [boundary.parentName, boundary.country].filter(
    (value, index, list): value is string => Boolean(value) && list.indexOf(value) === index,
  )
  return parts.join(', ') || 'Study area'
}

export function StudyMapStudio({
  entitlement,
  initialTitle = '',
  initialAoi = null,
  initialAoiName = '',
  autoGenerate = false,
  onClose,
}: StudyMapStudioProps) {
  const [title, setTitle] = useState(initialTitle)
  const [aoi, setAoi] = useState<GeoJSON.FeatureCollection | null>(initialAoi)
  const [aoiName, setAoiName] = useState(initialAoiName || entitlement.boundary.name || 'Study area')
  const [aoiBusy, setAoiBusy] = useState(false)
  const [aoiError, setAoiError] = useState<string | null>(null)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [artifact, setArtifact] = useState<MapArtifact | null>(null)
  const [pngUrl, setPngUrl] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [annotations, setAnnotations] = useState<MapAnnotation[]>([])
  const [labelName, setLabelName] = useState('')
  const [labelLat, setLabelLat] = useState('')
  const [labelLon, setLabelLon] = useState('')
  const [labelApprox, setLabelApprox] = useState(false)
  const [labelError, setLabelError] = useState<string | null>(null)
  const autoRan = useRef(false)

  const needsAoiUpload = entitlement.boundary.mode === 'aoi' && !aoi

  useEffect(() => {
    if (!artifact) {
      setPngUrl(null)
      return
    }
    const url = URL.createObjectURL(base64ToBlob(artifact.png_base64, 'image/png'))
    setPngUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [artifact])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  async function runGeneration(titleValue = title, aoiValue = aoi) {
    if (generating) return
    if (entitlement.boundary.mode === 'aoi' && !aoiValue) {
      setError('Upload your study area polygon first.')
      return
    }
    setGenerating(true)
    setError(null)
    setCopied(false)
    try {
      const result = await renderStudyMap(entitlement.token, {
        title: titleValue.trim(),
        aoi: entitlement.boundary.mode === 'aoi' ? aoiValue : undefined,
        aoiName,
        annotations,
      })
      setArtifact(result)
      if (!titleValue.trim()) setTitle(result.meta.title)
      if (entitlement.boundary.mode === 'aoi') setAoiName(result.meta.study_area.name)
      track('study_map_generated', {
        boundary: result.meta.study_area.name,
        parent: result.meta.study_area.parent_name,
        country: result.meta.study_area.country,
        level: result.meta.study_area.level >= 0 ? result.meta.study_area.level : undefined,
        source: entitlement.boundary.mode,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The map could not be generated. Please try again.')
    } finally {
      setGenerating(false)
    }
  }

  useEffect(() => {
    if (!autoGenerate || autoRan.current) return
    const canGenerate = entitlement.boundary.mode === 'boundary' || Boolean(initialAoi)
    if (!canGenerate) return
    autoRan.current = true
    void runGeneration(initialTitle, initialAoi)
    // Only run once when the studio opens after checkout.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function handleAoiFile(file: File | null | undefined) {
    if (!file) return
    setAoiBusy(true)
    setAoiError(null)
    try {
      const parsed = await parseStudyAreaFile(file)
      setAoi(parsed.geojson)
      const nextName = entitlement.boundary.name && entitlement.boundary.name !== 'Study area'
        ? entitlement.boundary.name
        : parsed.name
      setAoiName(nextName)
      if (!title.trim()) setTitle(`Study area: ${nextName}`)
    } catch (err) {
      setAoiError(err instanceof Error ? err.message : 'That study area file could not be read.')
    } finally {
      setAoiBusy(false)
    }
  }

  function handleDownload(kind: 'pdf' | 'png') {
    if (!artifact) return
    downloadMapFile(artifact, kind)
    track('study_map_downloaded', {
      boundary: artifact.meta.study_area.name,
      parent: artifact.meta.study_area.parent_name,
      country: artifact.meta.study_area.country,
      level: artifact.meta.study_area.level >= 0 ? artifact.meta.study_area.level : undefined,
      source: kind,
    })
  }

  async function copyCaption() {
    if (!artifact) return
    try {
      await navigator.clipboard.writeText(artifact.meta.caption)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2200)
    } catch {
      setError('The caption could not be copied automatically. Select it and copy manually.')
    }
  }

  function addAnnotation() {
    setLabelError(null)
    const name = labelName.trim()
    const lat = Number(labelLat)
    const lon = Number(labelLon)
    if (!name) {
      setLabelError('Give the place a name.')
      return
    }
    if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
      setLabelError('Latitude must be a number between -90 and 90.')
      return
    }
    if (!Number.isFinite(lon) || lon < -180 || lon > 180) {
      setLabelError('Longitude must be a number between -180 and 180.')
      return
    }
    if (annotations.length >= 5) {
      setLabelError('Add up to 5 labelled places.')
      return
    }
    setAnnotations((current) => [...current, { name: name.slice(0, 60), lat, lon, approximate: labelApprox }])
    setLabelName('')
    setLabelLat('')
    setLabelLon('')
    setLabelApprox(false)
  }

  function removeAnnotation(index: number) {
    setAnnotations((current) => current.filter((_, itemIndex) => itemIndex !== index))
  }

  const heading = artifact
    ? 'Your study area map is ready.'
    : generating
      ? 'Drawing your map…'
      : 'Your study area map'

  return (
    <div
      className="feedback-overlay study-map-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="map-studio-title"
      onClick={(event) => { if (event.target === event.currentTarget) onClose() }}
    >
      <div className="map-studio">
        <button type="button" className="feedback-close" onClick={onClose} aria-label="Close map studio">×</button>
        <header className="map-studio-header">
          <div className="card-kicker"><span>PAID</span> STUDY AREA MAP</div>
          <h3 id="map-studio-title">{heading}</h3>
          <p className="map-studio-sub">
            <strong>{entitlement.boundary.name}</strong>{' '}
            <span>· {contextLine(entitlement)}</span>
          </p>
        </header>

        <div className="map-studio-body">
          <div className="map-studio-stage">
            {artifact && artifact.meta ? (
              <div className="map-studio-sheet">
                {pngUrl && <img src={pngUrl} alt={`Study area map for ${artifact.meta.study_area.name}`} />}
                {generating && <div className="map-studio-redraw"><span className="spinner" /> Redrawing your map…</div>}
              </div>
            ) : generating ? (
              <div className="map-studio-placeholder is-loading">
                <span className="spinner" />
                <strong>Drawing your map…</strong>
                <p>Choosing the projection, fitting the scale, building locator insets and setting type. This usually takes 10–20 seconds.</p>
              </div>
            ) : (
              <div className="map-studio-placeholder">
                <strong>Your publication-ready map will appear here.</strong>
                <p>A4 landscape · vector PDF + 300 dpi PNG · locator insets included</p>
              </div>
            )}
          </div>

          <aside className="map-studio-panel">
            {needsAoiUpload && (
              <div className="map-studio-upload">
                <label className="field-label" htmlFor="studio-aoi-file">Upload your study area polygon</label>
                <label className={`aoi-drop ${aoiBusy ? 'is-busy' : ''}`}>
                  <input
                    id="studio-aoi-file"
                    type="file"
                    accept=".geojson,.json,.zip"
                    disabled={aoiBusy || generating}
                    onChange={(event) => {
                      const file = event.target.files?.[0]
                      void handleAoiFile(file)
                      event.currentTarget.value = ''
                    }}
                  />
                  <strong>{aoiBusy ? 'Reading polygon…' : 'Choose GeoJSON or zipped Shapefile'}</strong>
                  <span>Your polygon stayed on this device. Upload it once to finish this map.</span>
                </label>
                {aoiError && <p className="feedback-error">{aoiError}</p>}
              </div>
            )}

            {entitlement.boundary.mode === 'aoi' && aoi && (
              <div className="map-studio-aoi-note">
                <span>Study area polygon</span>
                <strong>{aoiName}</strong>
              </div>
            )}

            <div className="map-studio-field">
              <label className="field-label" htmlFor="map-title">Map title <span>optional</span></label>
              <input
                id="map-title"
                type="text"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder={`Study area: ${entitlement.boundary.name}`}
                maxLength={110}
                disabled={generating}
              />
            </div>

            <details className="map-studio-labels">
              <summary>Label places on the map <span>optional</span></summary>
              {annotations.length > 0 && (
                <div className="map-studio-label-chips">
                  {annotations.map((item, index) => (
                    <span key={`${item.name}-${index}`} className="map-studio-label-chip">
                      {item.name}{item.approximate ? ' (approx.)' : ''}
                      <button type="button" onClick={() => removeAnnotation(index)} aria-label={`Remove ${item.name}`}>×</button>
                    </span>
                  ))}
                </div>
              )}
              <div className="map-studio-label-form">
                <input
                  type="text"
                  value={labelName}
                  onChange={(event) => setLabelName(event.target.value)}
                  placeholder="Name (e.g. Maruba Dam)"
                  maxLength={60}
                  disabled={generating}
                  aria-label="Place name"
                />
                <div className="map-studio-coord-row">
                  <input
                    type="text"
                    inputMode="decimal"
                    value={labelLat}
                    onChange={(event) => setLabelLat(event.target.value)}
                    placeholder="Latitude"
                    disabled={generating}
                    aria-label="Latitude"
                  />
                  <input
                    type="text"
                    inputMode="decimal"
                    value={labelLon}
                    onChange={(event) => setLabelLon(event.target.value)}
                    placeholder="Longitude"
                    disabled={generating}
                    aria-label="Longitude"
                  />
                </div>
                <label className="map-studio-check">
                  <input
                    type="checkbox"
                    checked={labelApprox}
                    onChange={(event) => setLabelApprox(event.target.checked)}
                    disabled={generating}
                  />
                  Approximate location
                </label>
                {labelError && <p className="feedback-error">{labelError}</p>}
                <button type="button" className="map-studio-add-label" onClick={addAnnotation} disabled={generating}>Add label</button>
              </div>
            </details>

            {error && <div className="error-message">{error}</div>}

            <button
              type="button"
              className={`download-button map-studio-generate ${artifact ? 'is-secondary' : ''}`}
              onClick={() => void runGeneration()}
              disabled={generating || aoiBusy || needsAoiUpload}
            >
              {generating ? 'Drawing your map…' : artifact ? 'Regenerate map' : 'Generate my map'}
            </button>

            {artifact && artifact.meta && (
              <>
                <div className="map-studio-specs">
                  <span>{artifact.meta.page}</span>
                  <span>Scale {artifact.meta.scale_label}</span>
                  <span>{artifact.meta.crs}</span>
                  <span>Area {artifact.meta.area_label}</span>
                </div>
                <div className="map-studio-downloads">
                  <button type="button" className="download-button" onClick={() => handleDownload('pdf')}>
                    Download PDF <small>vector · fonts embedded</small>
                  </button>
                  <button type="button" className="download-button is-secondary" onClick={() => handleDownload('png')}>
                    Download PNG <small>300 dpi</small>
                  </button>
                </div>
                <div className="map-studio-caption">
                  <div className="map-studio-caption-head">
                    <span className="field-label">Suggested caption</span>
                    <button type="button" onClick={() => void copyCaption()}>{copied ? 'Copied' : 'Copy caption'}</button>
                  </div>
                  <p>{artifact.meta.caption}</p>
                </div>
              </>
            )}

            <p className="map-studio-note">
              One-time purchase · No subscription · Edit the title and regenerate for 30 days.
            </p>
          </aside>
        </div>
      </div>
    </div>
  )
}
