# ICP Map — Globe Study Area Map Add-on

**Status:** working product brief behind the paid Study Area Map add-on (Dec 2026).
**Companion build:** the Globe web app (`src/`, paid flow) and `map-service/` (renderer), both in this repository.

---

## 1. The one-sentence ICP

**Deadline-bound spatial researchers and applied analysts who already have a boundary or study-area polygon and need a credible, journal-ready location map for a paper, thesis, proposal or report — without becoming a cartographer or fighting a GIS print layout.**

They are not buying “a map image”. They are buying **a defensible Figure 1, a finished job, and the absence of reviewer comments**.

---

## 2. Evidence base

| Source | What it tells us |
|---|---|
| Alvarez, Mollocana-Lara, Sinde-González & Teodoro (2025), *Study Area Map Generator: A Web-Based Shiny Application for Generating Country-Level Study Area Maps for Scientific Publications*, ISPRS IJGI 14(10):387, https://doi.org/10.3390/ijgi14100387 | 92 survey participants across 20 countries; demand is real and global. Explicitly names **subnational units, thematic overlays, multilingual interfaces and enhanced export options** as future work — our wedge. |
| The paper’s survey results | 56% Ecuador, 18% Spain, 6% Mexico, 5% Germany, 4% France; 65% aged 25–44; **53% basic + 18% intermediate GIS users**; over 90% use GIS occasionally/regularly; 71% rated the tool very/extremely useful; 91% would recommend it. The problem is mainstream, and most users are not GIS experts. |
| The paper’s reported limitations | Basic scale bar may not meet journal standards; inset centring imperfect for elongated/island countries; OSM basemap blurs when zoomed; simplified country files mismatch coastlines; free hosting limits; PNG only. These are our product requirements. |
| Globe GAUL API usage & existing free download | People arrive at Globe already looking for administrative boundaries (free GeoJSON/CSV). This is a warm audience at the exact moment they have a place and a spatial task. |
| GIS Stack Exchange / r/gis “how to make a study area map for a paper” threads | The recurring question is not “which projection is best?” — it is “teach me the whole recipe quickly” (frame, scale bar, north arrow, inset, legend). People want a finished layout, not a cartography lecture. |
| Adjacent tools: the free Study Area Map Generator (country/city only), AcadGIS-style open-source pipelines (code-first, setup), QGIS/ArcGIS (general-purpose, heavy), Datawrapper/Felt (design tools, wrong cartographic spec), BioRender-type scientific figure tools (recurring subscription) | Free alternatives anchor simple country maps at $0, so our paid offer must win where they are weak: **subnational boundaries, custom AOIs, projected scale, vector PDF, attribution, no install**. |
| Scientific-figure pricing (BioRender-style tools charge recurring monthly per-user plans) | Researchers already pay for publication-grade visuals monthly. A one-time, per-figure payment is an easier yes than another subscription. |

Survey caveat: the paper’s sample is Ecuador-heavy (56%) and user-base-limited; we use it for direction (skill mix, jobs, limitations), not as a global market-size estimate.

---

## 3. ICP map

### 3.1 Primary buyer — “The deadline-bound researcher”

| Dimension | Detail |
|---|---|
| Who | MSc/PhD students, postdocs, early-career and mid-career researchers; applied scientists in environmental science, ecology, agriculture, climate, public health, geography, urban planning, development economics, engineering. |
| Age / career | 22–44 mostly; thesis, first-author papers, grant proposals, revisions. |
| GIS skill | Uses QGIS/ArcGIS/R/Python occasionally; self-rates basic or intermediate (paper: 53% basic, 18% intermediate). Even GIS users do not want to do layout. |
| Geography | Global, often low-resource or non-Anglophone institutions; may work on a laptop without an ArcGIS licence. |
| Context | Writing a manuscript, thesis chapter, proposal or report. Figure 1 must show where the study area is. |
| What they already have | A study area (park, watershed, villages, district, county) and often a boundary file from Globe, a colleague, or a government/GAUL download. |
| Budget | Out-of-pocket or small grant; institutional purchase process is slow and avoided. Price-sensitive in absolute terms but time-poor. |
| B2B variant | Consultants, NGO/M&E analysts, think-tank and government analysts producing baseline reports, project proposals and policy briefs. Higher willingness to pay; more maps per document. |

### 3.2 Jobs to be done

**Functional job**
> “When I am preparing Figure 1 for my paper/thesis/report, I want a clean, accurate location map of my study area with the right projection, scale, insets and data sources, so I can submit it without teaching myself cartography or spending hours in QGIS.”

**Emotional job**
> “I want Figure 1 to look like it was made by a cartographer, so I feel confident when a reviewer, supervisor or client sees it.”

**Social job**
> “I want to signal rigour and care — official data, correct scale, proper attribution — without having to defend the map in review.”

### 3.3 Trigger moments

1. First manuscript submission / thesis submission deadline.
2. Reviewer or supervisor says: *“Add a study area map”* or *“Where is the study area?”*.
3. Revision / camera-ready deadline.
4. Grant or project proposal due tomorrow.
5. They just downloaded a boundary from Globe and realise a GeoJSON is not a figure.
6. They need a map for a poster, presentation or report.
7. A co-author asks them to “make the map look better”.

### 3.4 Pains (in their words)

- “I know what I want it to look like, but QGIS print layout takes me hours.”
- “My map looks amateur compared to the other figures in the paper.”
- “Is this the right scale? Why does the scale bar look wrong?”
- “Which CRS should I use? Why is the polygon squashed?”
- “I can’t get the inset and extent box aligned.”
- “Will I get in trouble for using Google/OSM tiles in a publication?”
- “Do I have to cite the boundary source? Where do I put it?”
- “I don’t want another subscription for one figure.”
- “I don’t have ArcGIS on this laptop / my institution won’t buy it.”
- “The free country-level generator doesn’t go down to my district / my park.”
- “I have a shapefile from my field survey; I can’t draw my own study area in a boundary downloader.”

### 3.5 Gains they want

- Instant, obvious outcome: **Figure 1, ready for submission**.
- Accurate and defensible: UTM projection, stated scale, scale bar, north arrow, graticule, locator insets, sources/licence.
- Journal-compatible files: vector PDF with embedded fonts + 300 dpi PNG.
- Zero setup: browser, no install, no account, no code.
- Support for **their** study area: an admin boundary *or* their own polygon (park, watershed, sample site cluster).
- The small extras that remove anxiety: suggested figure caption, editable title, ability to regenerate after a co-author asks for a wording change.
- A price that feels trivial against the time saved.

### 3.6 Alternatives and their costs

| Alternative | Why they use it | Why it fails them |
|---|---|---|
| QGIS / ArcGIS Pro | Free/institutional, full control | Hours of layout work; projection/scale mistakes; not everyone has it; high cognitive load. |
| R / Python (ggplot/sf/geopandas, AcadGIS) | Reproducible, good defaults in skilled hands | Setup, packages, code; not a one-click figure for a non-coder. |
| Free Study Area Map Generator (Shiny) | Fast, purpose-built for “study area map” | Country/city only, no subnational ADM1/ADM2, no custom polygon, tile basemap, basic scale bar, PNG only. |
| Generic design tools (Datawrapper, Felt, map makers) | Pretty, fast | Not built for projected scale statements, locator hierarchy or journal attribution; manual work remains. |
| Hiring a cartographer/freelancer | High quality | $50–$300+ and days of turnaround; overkill for one figure. |
| Asking a GIS colleague/co-author | Free | Social debt, delays, inconsistent style, revision friction. |
| Doing it in PowerPoint / Canva | “Good enough”? | Unprofessional, inaccurate, no scale/CRS credibility. |

### 3.7 Objections (and what answers them)

| Objection | Our answer in the product |
|---|---|
| “Can I trust the boundaries?” | Globally recognised FAO GAUL 2024 (CC BY 4.0), exact GAUL id, full attribution + licence + disclaimer printed on the map. |
| “Is this accurate enough for a journal?” | True UTM projection, “Scale 1:N at A4”, scale bar, graticule, vector PDF with embedded fonts, 300 dpi PNG. |
| “Is it for my area or only whole countries?” | Works for ADM0/ADM1/ADM2 *and* your own GeoJSON/zipped Shapefile polygon. |
| “Will it look good?” | The actual renderer output is shown on the page as the offer (sample map + sample PDF). |
| “Will I have to pay again if my co-author asks for a title change?” | One payment, regenerate for 30 days; labels can be added in the studio. |
| “Do I need an account or another subscription?” | No account. One-time purchase. No subscription. Free boundary downloads remain free. |
| “What if payment works and the map fails?” | Payment is verified server-side; the studio opens with retry; paid passes are stored locally and mapped to the boundary. |

### 3.8 Willingness to pay & price anchor

- Reference price for writing/figures is **$0** (QGIS, the free Shiny app) — so we must not sell “a PNG”; we sell a finished, journal-grade deliverable where the free tools stop.
- Anchor against **time saved** (2–4 h of layout), a **freelancer** (many times the price), **article/colour figure charges**, and **monthly figure tools**.
- One-time price avoids subscription fatigue and the “I only need one map” objection.
- **Default: US$19 per map, one-time** (configurable via `MAP_PRICE_LABEL` + Creem product). Low enough for a PhD student to pay without approval, high enough to signal craft and be worth the support cost. Candidates to test later: $12 (student/sensitive markets) vs $29 (consultant/NGO). Do not race to $0 — the free boundary download is the generous free tier.

### 3.9 Where they are / language they use

- Search: “study area map”, “study site map”, “location map for paper”, “how to make a study area map in QGIS”, “study area map generator”, “publication-ready map”.
- Places: Google Scholar, ResearchGate, r/gis, GIS Stack Exchange, university seminars, Twitter/X academic GIS communities, WhatsApp/Telegram research groups, journal author guides.
- Words to use: **study area map, study site, Figure 1, publication-ready, journal, thesis, manuscript, reviewer, scale bar, inset, inset map, locator map, UTM, attribution, captions, vector PDF, 300 dpi**.
- Words to avoid: “geospatial pipeline”, “cartographic engine”, “templates and styling options”, “AI-generated maps”.

---

## 4. Funnel & moment of truth

1. **Arrive** searching for the place or “study area map”. The globe/builder lets them pick a place and download the boundary free.
2. **Moment of relevance**: they have selected a boundary and see the preview. The add-on sits directly beneath, framed around *the place they just chose* and *Figure 1*.
3. **Proof**: real sample map (Machakos Town) rendered as a paper sheet + sample PDF link. No fictional mockup.
4. **Commit**: choose “This boundary” or “My own polygon”, optionally type the title, click “Get my study area map — $19”.
5. **Payment**: Creem checkout, minimal fields, one-time. No account creation on Globe.
6. **Magic moment**: return → “Confirming your payment…” → studio opens and starts drawing automatically → map preview + PDF/PNG + caption.
7. **Retention/word of mouth**: the map itself carries “Generated by Globe” in the footer and a clean provenance line; they can reopen it for 30 days from the same browser.

---

## 5. Positioning & offer

**Category:** publication-ready study area map (a finished figure), not a GIS and not a template editor.
**Positioning statement:**
> For researchers and analysts who need Figure 1 for a paper, thesis or report, Globe turns the place you chose — or your own study-area polygon — into a cartographer-grade A4 study area map in about a minute. Correct projection and scale, locator insets, point labels, licensed data and attribution are handled for you; you download vector PDF and 300 dpi PNG. One map, one payment, no subscription, no software.

**Offer stack (what is included):**
- One study area map, A4 landscape, one fixed cartographic style.
- Study area = selected GAUL ADM0/ADM1/ADM2 **or** custom polygon (GeoJSON or zipped Shapefile, WGS 84).
- Auto UTM zone, standard scale, scale bar, north arrow, graticule, nested locator insets.
- Vector PDF with embedded fonts + 300 dpi PNG.
- Dynamic legend and data source/licence/disclaimer line.
- Editable title, suggested caption to paste into the manuscript.
- Up to five labelled point locations with an “approximate location” option.
- Regenerate as often as needed for 30 days.
- Free: browsing and downloading all boundary data stays free.

**Explicitly out of scope for v1 (to protect the “one obvious thing” experience):**
- No template gallery, colour themes, font pickers, layout drag-and-drop or basemap switcher.
- No general GIS editing, attribute tables, multi-page atlases, or arbitrary CRS.
- No account system, team seats or subscription.
- No tile basemaps (licensing risk and blur; vector boundaries are sharper and cleaner for journals).

---

## 6. Three lenses: how we applied Jobs, Sutherland and Do

| Lens | Principle | What we actually built |
|---|---|---|
| **Steve Jobs** | Start with the customer experience and work back to the technology. | Job = Figure 1. Flow is one choice (boundary or polygon) → pay → auto-render. No layout controls. |
| | Say no to 1,000 things. | One canonical cartographic style; no template/theme/font options; no account; no subscription. |
| | Show, don’t tell. | The add-on shows the real rendered Machakos Town map as a paper sheet and links the actual PDF. The studio preview is the product. |
| | It just works / magic moment. | After payment the map starts drawing automatically; title and point labels are optional after the fact; downloads are one click. |
| | Make the invisible visible. | Renderer chooses projection and scale; the map states EPSG, “Scale 1:12,500 at A4”, and prints full attribution. Progress copy names the craft (“choosing the projection, fitting the scale, building locator insets”). |
| **Rory Sutherland** | Reframe the purchase. | Not “a PDF”, but “Figure 1, ready for submission” — confidence, status, and avoiding a reviewer comment. |
| | Mental accounting / trivial price. | “One map · one payment”, $19, no subscription; compared with hours in QGIS or a freelancer invoice. |
| | Costly signals & disproportionate details. | Sources/licence line, scale statement, embedded fonts, authentic sample, precise specs in the studio (A4, scale, CRS, area). Premium paper-on-dark presentation. |
| | Doorman fallacy — don’t just sell the obvious. | The actual value is the finished, defensible figure and the saved afternoon, not the pixels. |
| | Opposite of a good idea can be good. | Free boundary downloads stay genuinely free and unpestered. No subscription for a once-a-paper need. No bloat of options. |
| **Chris Do** | Sell the transformation, not the deliverable. | Headline: “Figure 1, ready for submission.” Copy speaks about the paper, reviewers and the user’s credibility, not our engine. |
| | Customer is the hero. | Copy uses the researcher’s language (“your manuscript, thesis or report”; “the place you already chose”), “Get my study area map”. |
| | Value-based pricing & clear packaging. | Single visible price, one-time, with a concrete value stack and what’s included. Price is configurable, not buried. |
| | Design as communication. | Strong hierarchy, real artifact, one warm CTA against the dark field, restrained typography, product-quality studio panel with obvious Download PDF primary. |
| | Make the offer specific. | “Vector PDF + 300 dpi PNG, A4 landscape”, “Correct UTM projection…”, “Locator insets from official parent boundaries”, “Caption you can paste”. |

---

## 7. What shipped in code (ICP → build mapping)

| ICP need | Implementation |
|---|---|
| My place, not just countries | Globe builder selection → Worker → GAUL boundary id; ADM0/1/2 all supported with automatic hierarchy. |
| My own study area | “My own polygon” mode; GeoJSON or zipped Shapefile upload (shpjs), client validation (WGS 84, polygon only, size/vertex caps), editable study-area name. |
| Journal-grade figure | `map-service/`: Matplotlib/Shapely/pyproj, auto UTM/Albers/polar projection, standard-scale selection, per-corner collision scoring for scale bar and north arrow, projection-aware graticule, vector PDF (Type 42 fonts) + 300 dpi PNG. |
| Locator insets | Generated from parent ADM1/ADM0 geometries and siblings, fitted extents, round graticules, inset scale bars, callout labels, extent box. |
| Trust & attribution | Footer assembled from GAUL API `/dataset` (attribution, licence, disclaimer), plus for AOIs “supplied by the author” note and point-label count. |
| Caption help | `meta.caption` returned and shown with Copy button. |
| Map labels | Studio “Label places on the map” form (up to 5); approximate toggle → blue triangle + “(approx. location)” + legend row; collision-aware main-map label placement; markers in inset B. |
| Co-author edits | Title input + Regenerate map within 30-day pass; paid pass cached locally. |
| Free stays free | No change to boundary builder/download endpoints; add-on is isolated under `/__globe/map/*`. |
| Paid add-on plumbing | Creem one-time checkout → server-side verification of checkout status/product → HMAC-signed 30-day pass → Worker validates pass and proxies to secret-protected renderer (streaming response). |
| Premium feel | Sample-output showcase, offer card, auto-generating studio, success/verification and payment-error recovery states, responsive CSS. |
| Measurement | New analytics events: `study_map_checkout_started`, `study_map_claimed`, `study_map_generated`, `study_map_downloaded` with boundary, parent, country, level and mode/file in `source`. |

---

## 8. Open questions / next experiments

1. **Price test**: $19 vs $12 vs $29; watch checkout→claim→download conversion (not just clicks).
2. **Willingness to pay for custom AOI vs admin boundary** — if custom AOI dominates, consider a $29 “custom study area” tier or keep single price for simplicity.
3. **Shapefile uploads** vs GeoJSON: track file types to validate the shpjs investment.
4. **Student segment**: observe conversions; if price is the blocker, try a launch/education price rather than discounts everywhere.
5. **Caption style**: journals differ on “Figure 1.” vs unnumbered captions; test variants and possibly let users edit the caption before copying.
6. **Multi-language**: paper names multilingual interfaces as future work; monitor non-English traffic before localising.
7. **Trust content**: add a short “How we make it journal-ready” / FAQ block if pre-purchase objections show up in feedback.
8. **Subscription/credits**: only if analytics show repeat map buyers; default remains one-time per map.
