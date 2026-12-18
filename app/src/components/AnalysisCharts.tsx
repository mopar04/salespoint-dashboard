// SVG chart primitives for the retailer analysis view.
//
// Layout budget rule (from the review formatting standards): every chart with
// a label, a bar, a value and a chip pre-allocates FIXED pixel columns —
// [label] -> [plot] -> [value gutter] -> [chip]. The plot area is capped short
// of the value/chip columns so bar length can never push text into an
// overlap or outside the viewBox.
//
// Text is written with literal Unicode characters (·, —, ▲, ▼). Named HTML
// entities are deliberately avoided: React escapes '&', so an entity written
// into a string would render as literal text instead of the symbol.

import { useEffect, useRef, useState, type ReactNode } from 'react'

export const fmtUsd = (n: number | null | undefined): string => {
  if (n === null || n === undefined) return '—'
  const abs = Math.abs(n)
  if (abs >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`
  if (abs >= 1_000) return `$${(n / 1_000).toFixed(abs >= 100_000 ? 0 : 1)}K`
  return `$${Math.round(n).toLocaleString()}`
}

export const fmtNum = (n: number | null | undefined): string =>
  n === null || n === undefined ? '—' : Math.round(n).toLocaleString()

export const fmtPct = (n: number | null | undefined, digits = 1): string =>
  n === null || n === undefined ? '—' : `${n.toFixed(digits)}%`

/** Signed delta with a direction arrow. Null renders as an em dash — a
 *  missing comparison is shown as missing, never as 0%. */
export function Delta({ pct, suffix }: { pct: number | null | undefined; suffix?: string }) {
  if (pct === null || pct === undefined) return <span className="an-d-flat">—</span>
  const cls = pct > 0.05 ? 'an-d-up' : pct < -0.05 ? 'an-d-dn' : 'an-d-flat'
  const arrow = pct > 0.05 ? '▲' : pct < -0.05 ? '▼' : '▬'
  return <span className={cls}>{arrow} {Math.abs(pct).toFixed(1)}%{suffix ? ` ${suffix}` : ''}</span>
}

export function Kpi({ label, value, sub, hero }: {
  label: string; value: ReactNode; sub?: ReactNode; hero?: boolean
}) {
  return (
    <div className={`an-kpi${hero ? ' hero' : ''}`}>
      <div className="an-k-l">{label}</div>
      <div className="an-k-v">{value}</div>
      {sub ? <div className="an-k-s">{sub}</div> : null}
    </div>
  )
}

export function Panel({ title, takeaway, caveat, children }: {
  title: string; takeaway?: ReactNode; caveat?: ReactNode; children: ReactNode
}) {
  return (
    <div className="an-card">
      <h3 className="an-h3">{title}</h3>
      {children}
      {takeaway ? <p className="an-takeaway">{takeaway}</p> : null}
      {caveat ? <p className="an-caveat">{caveat}</p> : null}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Horizontal bars with reserved value + chip columns
// ---------------------------------------------------------------------------

export interface BarDatum {
  label: string
  value: number
  chip?: string
  chipTone?: 'good' | 'warn' | 'crit' | 'neutral'
  color?: string
}

export function BarChart({ data, format, labelWidth = 168, chipWidth = 0, height = 22 }: {
  data: BarDatum[]
  format: (n: number) => string
  labelWidth?: number
  chipWidth?: number
  height?: number
}) {
  if (!data.length) return <div className="an-empty">No qualifying rows.</div>

  // Fixed column budget — plot never encroaches on the value or chip columns.
  const W = 720
  const VALUE_W = 78
  const GAP = 10
  const plotX = labelWidth + GAP
  const plotW = Math.max(60, W - labelWidth - GAP - VALUE_W - (chipWidth ? chipWidth + GAP : 0))
  const max = Math.max(...data.map((d) => Math.abs(d.value)), 1)
  const H = data.length * height + 6

  const toneColor = (t?: string) =>
    t === 'good' ? 'var(--an-good)' : t === 'warn' ? 'var(--an-warn)'
      : t === 'crit' ? 'var(--an-crit)' : 'var(--an-muted)'

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} role="img" style={{ overflow: 'visible' }}>
      {data.map((d, i) => {
        const y = i * height
        const w = Math.max(1, (Math.abs(d.value) / max) * plotW)
        return (
          <g key={`${d.label}-${i}`}>
            <text x={labelWidth} y={y + height / 2} textAnchor="end" dominantBaseline="central"
              fontSize="11.5" fill="var(--an-ink2)">
              {d.label.length > 26 ? `${d.label.slice(0, 25)}…` : d.label}
            </text>
            <rect x={plotX} y={y + 4} width={plotW} height={height - 10} fill="var(--an-wash)" rx="3" />
            <rect x={plotX} y={y + 4} width={w} height={height - 10}
              fill={d.color ?? 'var(--an-s1)'} rx="3" />
            <text x={plotX + plotW + GAP} y={y + height / 2} dominantBaseline="central"
              fontSize="11.5" fill="var(--an-ink)" fontWeight="600"
              style={{ fontVariantNumeric: 'tabular-nums' }}>
              {format(d.value)}
            </text>
            {d.chip && chipWidth ? (
              <text x={plotX + plotW + GAP + VALUE_W} y={y + height / 2} dominantBaseline="central"
                fontSize="11" fill={toneColor(d.chipTone)} fontWeight="600">
                {d.chip}
              </text>
            ) : null}
          </g>
        )
      })}
    </svg>
  )
}

// ---------------------------------------------------------------------------
// Monthly trend
// ---------------------------------------------------------------------------

export interface TrendSeries { key: string; label: string; color: string; values: (number | null)[] }

export function TrendChart({ months, series, partialIdx = [], format }: {
  months: string[]
  series: TrendSeries[]
  partialIdx?: number[]
  format: (n: number) => string
}) {
  if (!months.length) return <div className="an-empty">No monthly data.</div>
  const W = 720, H = 190, padL = 52, padR = 12, padT = 12, padB = 30
  const plotW = W - padL - padR, plotH = H - padT - padB
  const all = series.flatMap((s) => s.values.filter((v): v is number => v !== null))
  const max = Math.max(...all, 1)
  const x = (i: number) => padL + (months.length === 1 ? plotW / 2 : (i / (months.length - 1)) * plotW)
  const y = (v: number) => padT + plotH - (v / max) * plotH
  const ticks = [0, 0.5, 1].map((f) => max * f)
  const labelEvery = Math.ceil(months.length / 8)

  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} role="img">
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="var(--an-grid)" strokeWidth="1" />
            <text x={padL - 7} y={y(t)} textAnchor="end" dominantBaseline="central"
              fontSize="10" fill="var(--an-muted)">{format(t)}</text>
          </g>
        ))}
        {/* Partial months are shown but shaded, never silently dropped. */}
        {partialIdx.map((i) => (
          <rect key={i} x={x(i) - plotW / months.length / 2} y={padT}
            width={plotW / months.length} height={plotH} fill="var(--an-wash)" />
        ))}
        {series.map((s) => {
          const pts = s.values
            .map((v, i) => (v === null ? null : `${x(i)},${y(v)}`))
            .filter(Boolean).join(' ')
          return <polyline key={s.key} points={pts} fill="none" stroke={s.color}
            strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        })}
        {months.map((m, i) => (i % labelEvery === 0 ? (
          <text key={m} x={x(i)} y={H - 9} textAnchor="middle" fontSize="9.5" fill="var(--an-muted)">
            {m.split(' ')[0].slice(0, 3)} {m.split(' ')[1]?.slice(2)}
          </text>
        ) : null))}
      </svg>
      <div className="an-legend">
        {series.map((s) => (
          <span key={s.key}>
            <i className="an-swatch" style={{ background: s.color }} />{s.label}
          </span>
        ))}
        {partialIdx.length ? (
          <span><i className="an-swatch" style={{ background: 'var(--an-wash)' }} />Partial month (excluded from totals)</span>
        ) : null}
      </div>
    </>
  )
}

// ---------------------------------------------------------------------------
// Inventory segmentation
// ---------------------------------------------------------------------------

const BUCKET_COLOR: Record<string, string> = {
  Lean: 'var(--an-s1)',
  Healthy: 'var(--an-good)',
  Watch: 'var(--an-warn)',
  Excess: 'var(--an-serious)',
  Stagnant: 'var(--an-crit)',
}

export function SegmentBar({ buckets }: {
  buckets: { bucket: string; models: number; units: number; unitSharePct: number }[]
}) {
  const shown = buckets.filter((b) => b.units > 0)
  if (!shown.length) return <div className="an-empty">No on-hand inventory recorded.</div>
  const total = shown.reduce((a, b) => a + b.units, 0)
  let acc = 0
  const W = 720, H = 40
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} role="img">
        {shown.map((b) => {
          const w = (b.units / total) * W
          const x = acc
          acc += w
          return (
            <g key={b.bucket}>
              <rect x={x} y={0} width={Math.max(1, w - 1.5)} height={26} rx="3"
                fill={BUCKET_COLOR[b.bucket] ?? 'var(--an-muted)'} />
              {w > 46 ? (
                <text x={x + w / 2} y={13} textAnchor="middle" dominantBaseline="central"
                  fontSize="11" fill="#fff" fontWeight="640">{b.unitSharePct.toFixed(0)}%</text>
              ) : null}
            </g>
          )
        })}
      </svg>
      <div className="an-legend">
        {shown.map((b) => (
          <span key={b.bucket}>
            <i className="an-swatch" style={{ background: BUCKET_COLOR[b.bucket] ?? 'var(--an-muted)' }} />
            {b.bucket} · {fmtNum(b.units)} units · {b.models} models
          </span>
        ))}
      </div>
    </>
  )
}

// ---------------------------------------------------------------------------
// Seasonality heatmap
// ---------------------------------------------------------------------------

export function Heatmap({ rows }: {
  rows: { month: string; years: number; avgSellThroughUnits: number; singleYearDriven: boolean }[]
}) {
  if (!rows.length) return <div className="an-empty">Not enough history for a seasonal view.</div>
  const max = Math.max(...rows.map((r) => r.avgSellThroughUnits), 1)
  const ramp = ['--an-seq0', '--an-seq1', '--an-seq2', '--an-seq3', '--an-seq4', '--an-seq5', '--an-seq6']
  const W = 720, cell = W / rows.length, H = 78
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} role="img">
        {rows.map((r, i) => {
          const f = r.avgSellThroughUnits / max
          const step = r.avgSellThroughUnits === 0 ? -1 : Math.min(ramp.length - 1, Math.floor(f * ramp.length))
          const fill = step < 0 ? 'var(--an-seq-empty)' : `var(${ramp[step]})`
          return (
            <g key={r.month}>
              <rect x={i * cell + 1} y={0} width={cell - 2} height={44} rx="3" fill={fill} />
              <text x={i * cell + cell / 2} y={22} textAnchor="middle" dominantBaseline="central"
                fontSize="10.5" fontWeight="640" fill={f > 0.55 ? '#fff' : 'var(--an-ink)'}>
                {Math.round(r.avgSellThroughUnits)}
              </text>
              <text x={i * cell + cell / 2} y={57} textAnchor="middle" fontSize="10" fill="var(--an-muted)">
                {r.month.slice(0, 3)}
              </text>
              {r.singleYearDriven ? (
                <text x={i * cell + cell / 2} y={70} textAnchor="middle" fontSize="10"
                  fill="var(--an-warn-ink)">!</text>
              ) : null}
            </g>
          )
        })}
      </svg>
      {rows.some((r) => r.singleYearDriven) ? (
        <p className="an-caveat">
          ! marks a month whose average is carried by one outlying year — treat it as a single
          event rather than a repeating seasonal pattern.
        </p>
      ) : null}
    </>
  )
}

// ---------------------------------------------------------------------------
// Demand vs cover quadrant — two layers
// ---------------------------------------------------------------------------
//
// x = trailing-12-month sell-through (demand), y = months of supply (cover),
// bubble area = units on hand.
//
// Layer 1 shows FAMILIES (Tarmac, Levo, Rockhopper…), because buying
// conversations happen at that level: "restock Tarmac, but not these three
// sub-models." Clicking a family drills into its sub-models; clicking empty
// plot returns. Bubbles cross-fade and scale between layers rather than
// hard-cutting, so a drill-down reads as zooming in.
//
// The axis stops at twelve months on BOTH layers. Twelve is the financial
// line — stock held over a year ties up capital — so it doubles as the risk
// threshold. Anything above it is summarised in a clickable band that sits
// where those items would plot, keeping the 0-12 range readable instead of
// letting one 100-month outlier compress it into a sliver.
//
// Family cover comes from SUMMED units (total on-hand / total sell-through),
// never an average of the sub-models' ratios — see analysis.py for why.

export interface QuadPoint {
  model: string
  category: string
  ttmSellThroughUnits: number
  onHandUnits: number
  estMonthsOfSupply: number | null
  bucket: string | null
  /** Units on hand x implied value per unit. Null where nothing has sold,
   *  so there is no basis for a unit value. Absent on older packs. */
  capitalTiedUp?: number | null
  impliedUnitValue?: number | null
}

export interface QuadFamily {
  family: string
  ttmSellThroughUnits: number
  onHandUnits: number
  estMonthsOfSupply: number | null
  bucket: string | null
  modelCount: number
  stockedModelCount: number
  highRiskModels: number
  highRiskUnits: number
  capitalTiedUp?: number | null
  impliedUnitValue?: number | null
}

const COVER_CAP = 12
const RISK_THRESHOLD = 12

interface Node {
  key: string
  label: string
  demand: number
  units: number
  cover: number | null
  bucket: string | null
  sub?: string
  risk?: number
  drillable: boolean
  /** Capital tied up, when the pack provides it. Bubble area uses this in
   *  preference to raw units — see the note on `r()` below. */
  capital?: number | null
  unitValue?: number | null
}

/** Split nodes into plotted, over-a-year, and no-sales.
 *
 *  Letting the axis stretch to the true maximum was tried and rejected: a
 *  single 100-month model compresses the whole 0-12 range, which is where
 *  every actionable decision lives. Items with no recorded sales are held
 *  out regardless — their cover is undefined, not infinite.
 */
function splitNodes(nodes: Node[]) {
  const stocked = nodes.filter((n) => n.units > 0)
  const plotted: Node[] = []
  const overYear: Node[] = []
  const noSales: Node[] = []
  for (const n of stocked) {
    if (n.demand === 0 || n.cover === null) noSales.push(n)
    else if ((n.cover ?? 0) > RISK_THRESHOLD) overYear.push(n)
    else plotted.push(n)
  }
  const bySize = (a: Node, b: Node) => b.units - a.units
  overYear.sort(bySize)
  noSales.sort(bySize)
  return { plotted, overYear, noSales, offPlot: [...overYear, ...noSales].sort(bySize) }
}

export function QuadrantChart({ points, families, byFamily, coverThreshold = 6 }: {
  points: QuadPoint[]
  families?: QuadFamily[]
  byFamily?: Record<string, QuadPoint[]>
  coverThreshold?: number
}) {
  const [active, setActive] = useState<{ n: Node; x: number; y: number } | null>(null)
  const [pinned, setPinned] = useState<string | null>(null)
  // Family expanded inline for its sub-model breakdown. Separate from
  // `drill` so you can read the detail without leaving the family view.
  const [expanded, setExpanded] = useState<string | null>(null)
  const [showRisk, setShowRisk] = useState(false)
  const [drill, setDrill] = useState<string | null>(null)
  const [layerKey, setLayerKey] = useState<string>('__root__')
  const [fading, setFading] = useState(false)

  const twoLayer = Boolean(families && families.length && byFamily)

  const toNodes = (): Node[] => {
    if (twoLayer && !drill) {
      return (families ?? []).map((f) => ({
        key: `fam:${f.family}`,
        label: f.family,
        demand: f.ttmSellThroughUnits,
        units: f.onHandUnits,
        cover: f.estMonthsOfSupply,
        bucket: f.bucket,
        sub: `${f.stockedModelCount} of ${f.modelCount} models stocked`,
        risk: f.highRiskModels,
        drillable: true,
        capital: f.capitalTiedUp ?? null,
        unitValue: f.impliedUnitValue ?? null,
      }))
    }
    const src = twoLayer && drill ? (byFamily?.[drill] ?? []) : points
    return src.map((p) => ({
      key: `mod:${p.model}`,
      label: p.model,
      demand: p.ttmSellThroughUnits,
      units: p.onHandUnits,
      cover: p.estMonthsOfSupply,
      bucket: p.bucket,
      sub: p.category,
      drillable: false,
      capital: p.capitalTiedUp ?? null,
      unitValue: p.impliedUnitValue ?? null,
    }))
  }

  const nodes = toNodes()
  const { plotted, overYear, noSales, offPlot } = splitNodes(nodes)
  const offPlotUnits = offPlot.reduce((a, n) => a + n.units, 0)

  const changeLayer = (next: string | null) => {
    if (fading) return
    setActive(null)
    setPinned(null)
    setExpanded(null)
    setFading(true)
    window.setTimeout(() => {
      setDrill(next)
      setLayerKey(next ?? '__root__')
      setFading(false)
    }, 190)
  }

  if (!plotted.length && !offPlot.length) {
    return <div className="an-empty">No on-hand inventory to plot.</div>
  }

  const W = 720, H = 320
  const padL = 62, padR = 18, padT = 16, padB = 46
  // Fixed band above the plot for everything over a year — positioned where
  // those items would fall, so "further up is worse" still holds.
  const bandH = 50
  const plotW = W - padL - padR
  const plotH = H - padT - padB - bandH
  const bandY = padT
  const plotY = padT + bandH

  const maxDemand = Math.max(...plotted.map((n) => n.demand), 1)
  // Bubble area is CAPITAL TIED UP, not units on hand.
  //
  // Units were tried first and were actively misleading: a unit is not a
  // unit. Measured on live data a Levo R carries ~$38,700 of value against a
  // Sirrus X at ~$770, and in equipment a Roval wheelset holds 1.2% of units
  // but 18% of the money while cages hold 9.8% of units and 2.1% of the
  // money. Sizing by units drew the cheapest inventory largest and pointed
  // attention at precisely the wrong stock.
  //
  // Falls back to units when a pack predates the capital figure, or where
  // nothing has sold so no unit value can be implied. Mixing the two scales
  // would be meaningless, so the fallback is all-or-nothing per chart.
  const hasCapital = plotted.some((n) => (n.capital ?? 0) > 0)
  const weight = (n: Node) => (hasCapital ? (n.capital ?? 0) : n.units)
  const maxWeight = Math.max(...plotted.map(weight), 1)

  const x = (v: number) => padL + (v / maxDemand) * plotW
  const y = (v: number) => plotY + plotH - (Math.min(v, COVER_CAP) / COVER_CAP) * plotH
  // Square root so AREA is proportional to the value, not radius — a bubble
  // twice the radius reads as four times the quantity, which is the whole
  // reason radius must not scale linearly.
  const r = (n: Node) => 4 + Math.sqrt(weight(n) / maxWeight) * 14

  const yThresh = y(coverThreshold)
  const xMid = padL + plotW * 0.4

  const tone = (n: Node) => {
    const m = n.cover ?? 0
    if (m > coverThreshold) return 'var(--an-warn)'
    return 'var(--an-good)'
  }

  // Quick-find list: every item on this layer, so a known model can be found
  // without hunting across bubbles. Off-plot items are included and marked,
  // since those are often exactly what someone is looking for.
  const finder = [...plotted, ...offPlot].sort((a, b) => a.label.localeCompare(b.label))
  const showTip = active

  return (
    <div className="an-quad-wrap">
      {twoLayer ? (
        <div className="an-quad-crumbs">
          <button className={`an-crumb${drill ? '' : ' current'}`}
            onClick={() => drill && changeLayer(null)} disabled={!drill}>
            All families
          </button>
          {drill ? (
            <>
              <span className="an-crumb-sep">›</span>
              <span className="an-crumb current">{drill}</span>
              <span className="an-crumb-hint">click empty space to go back</span>
            </>
          ) : (
            <span className="an-crumb-hint">click a bubble to see its models</span>
          )}
        </div>
      ) : null}

      <svg className="an-quad" viewBox={`0 0 ${W} ${H}`} role="img"
        onMouseLeave={() => { if (!pinned) setActive(null) }}
        onClick={() => {
          if (pinned) { setPinned(null); setActive(null); return }
          if (twoLayer && drill) changeLayer(null)
        }}>
        {/* Over-a-year band — the entire strip is the button. */}
        <g className={`an-band${offPlot.length ? ' active' : ''}`}
          onClick={(e) => { e.stopPropagation(); if (offPlot.length) setShowRisk(true) }}>
          <rect x={padL} y={bandY} width={plotW} height={bandH - 8} rx="6"
            fill={offPlot.length ? 'rgba(208,59,59,.10)' : 'rgba(11,11,11,.022)'}
            stroke={offPlot.length ? 'rgba(208,59,59,.42)' : 'var(--an-border)'}
            strokeWidth="1" strokeDasharray="4 3" />
          {offPlot.length ? (
            <>
              <circle cx={padL + 14} cy={bandY + 14} r="3.5" fill="var(--an-crit)" />
              <text x={padL + 24} y={bandY + 15} dominantBaseline="central" fontSize="10.5"
                fontWeight="750" fill="var(--an-crit-ink)" letterSpacing=".04em">
                OVER 12 MONTHS COVER · {fmtNum(offPlotUnits)} UNITS
              </text>
              <text x={padL + 24} y={bandY + 30} dominantBaseline="central" fontSize="10.5"
                fill="var(--an-ink2)">
                {overYear.length ? `${overYear.length} over a year` : ''}
                {overYear.length && noSales.length ? ' · ' : ''}
                {noSales.length ? `${noSales.length} with no recorded sales` : ''}
              </text>
              <text x={padL + plotW - 12} y={bandY + 22} textAnchor="end" dominantBaseline="central"
                fontSize="10.5" fontWeight="700" fill="var(--an-crit-ink)">
                View detail →
              </text>
            </>
          ) : (
            <text x={padL + plotW / 2} y={bandY + 21} textAnchor="middle" dominantBaseline="central"
              fontSize="10.5" fill="var(--an-muted)">
              Nothing carrying more than 12 months of cover
            </text>
          )}
        </g>

        <rect x={padL} y={plotY} width={xMid - padL} height={yThresh - plotY} fill="rgba(250,178,25,.05)" />
        <rect x={xMid} y={plotY} width={padL + plotW - xMid} height={yThresh - plotY} fill="rgba(250,178,25,.04)" />
        <rect x={padL} y={yThresh} width={xMid - padL} height={plotY + plotH - yThresh} fill="rgba(11,11,11,.02)" />
        <rect x={xMid} y={yThresh} width={padL + plotW - xMid} height={plotY + plotH - yThresh} fill="rgba(12,163,12,.05)" />

        <text className="an-quad-label" x={padL + 7} y={plotY + 12} fill="var(--an-warn-ink)">Slow · heavy cover</text>
        <text className="an-quad-label" x={padL + plotW - 7} y={plotY + 12} textAnchor="end" fill="var(--an-warn-ink)">High volume · heavy cover</text>
        <text className="an-quad-label" x={padL + 7} y={plotY + plotH - 7} fill="var(--an-muted)">Low volume · lean</text>
        <text className="an-quad-label" x={padL + plotW - 7} y={plotY + plotH - 7} textAnchor="end" fill="var(--an-good-ink)">Core movers · healthy</text>

        <line x1={padL} x2={padL + plotW} y1={yThresh} y2={yThresh} stroke="var(--an-axis)" strokeDasharray="5 4" />
        <line x1={xMid} x2={xMid} y1={plotY} y2={plotY + plotH} stroke="var(--an-axis)" strokeDasharray="5 4" />
        <line x1={padL} x2={padL + plotW} y1={plotY + plotH} y2={plotY + plotH} stroke="var(--an-axis)" />
        <line x1={padL} x2={padL} y1={plotY} y2={plotY + plotH} stroke="var(--an-axis)" />

        {[0, 3, 6, 9, 12].map((v, i) => (
          <g key={v}>
            <line x1={padL} x2={padL + plotW} y1={y(v)} y2={y(v)}
              stroke="var(--an-grid)" strokeWidth="1" opacity={i === 0 ? 0 : 0.4} />
            <text x={padL - 8} y={y(v)} textAnchor="end" dominantBaseline="central"
              fontSize="10" fill="var(--an-muted)">{v} mo</text>
          </g>
        ))}
        <text x={padL - 8} y={bandY + (bandH - 8) / 2} textAnchor="end" dominantBaseline="central"
          fontSize="10" fontWeight="640" fill="var(--an-crit-ink)">12+ mo</text>

        {[0, 0.5, 1].map((f) => (
          <text key={f} x={padL + plotW * f} y={plotY + plotH + 15} textAnchor="middle"
            fontSize="10" fill="var(--an-muted)">{fmtNum(maxDemand * f)}</text>
        ))}
        <text x={padL + plotW / 2} y={H - 10} textAnchor="middle" fontSize="10.5" fill="var(--an-ink2)">
          Trailing-12-month sell-through units  →
        </text>
        <text x={13} y={plotY + plotH / 2} textAnchor="middle" fontSize="10.5" fill="var(--an-ink2)"
          transform={`rotate(-90 13 ${plotY + plotH / 2})`}>
          Months of supply  →
        </text>

        <g key={layerKey} className={`an-bubbles${fading ? ' leaving' : ''}`}>
          {plotted.map((n, i) => {
            const cx = x(n.demand)
            const cy = y(n.cover ?? 0)
            const rad = r(n)
            const isPinned = pinned === n.key
            return (
              <circle key={n.key} cx={cx} cy={cy} r={rad}
                className={`an-bubble${n.drillable ? ' drillable' : ''}${isPinned ? ' pinned' : ''}`}
                style={{ animationDelay: `${Math.min(i * 14, 260)}ms` }}
                fill={tone(n)} fillOpacity={isPinned ? 0.75 : 0.45}
                stroke={tone(n)} strokeWidth={isPinned ? 2.4 : 1.3}
                onMouseEnter={() => { if (!pinned) setActive({ n, x: cx, y: cy }) }}
                onClick={(e) => {
                  e.stopPropagation()
                  if (n.drillable) changeLayer(n.label)
                  else { setPinned(n.key); setActive({ n, x: cx, y: cy }) }
                }} />
            )
          })}
        </g>
      </svg>

      {showTip ? (
        <div className="an-quad-tip" style={{
          left: `${Math.min(74, (showTip.x / W) * 100)}%`,
          top: `${Math.max(2, (showTip.y / H) * 100 - 6)}%`,
        }}>
          <div className="t-name">{showTip.n.label}</div>
          <div className="t-row"><span>Sell-through (TTM)</span><b>{fmtNum(showTip.n.demand)}</b></div>
          <div className="t-row"><span>On hand</span><b>{fmtNum(showTip.n.units)}</b></div>
          {showTip.n.capital ? (
            <div className="t-row">
              <span>Capital tied up</span><b>{fmtUsd(showTip.n.capital)}</b>
            </div>
          ) : null}
          {showTip.n.unitValue ? (
            <div className="t-row t-sub">
              <span>Implied per unit</span><b>{fmtUsd(showTip.n.unitValue)}</b>
            </div>
          ) : null}
          <div className="t-row">
            <span>Cover</span>
            <b>{showTip.n.cover === null ? 'no sales' : `${showTip.n.cover.toFixed(1)} mo`}</b>
          </div>
          {showTip.n.sub ? <div className="t-cat">{showTip.n.sub}</div> : null}
          {showTip.n.risk ? (
            <div className="t-cat" style={{ color: 'var(--an-crit-ink)', fontWeight: 620 }}>
              {showTip.n.risk} model{showTip.n.risk === 1 ? '' : 's'} over 12 months
            </div>
          ) : null}
          {showTip.n.drillable ? <div className="t-cat">Click to see models</div> : null}
        </div>
      ) : null}

      <div className="an-legend">
        <span><i className="an-swatch" style={{ background: 'var(--an-good)' }} />Healthy (under {coverThreshold} mo)</span>
        <span><i className="an-swatch" style={{ background: 'var(--an-warn)' }} />Watch ({coverThreshold}&ndash;12 mo)</span>
        <span><i className="an-swatch" style={{ background: 'var(--an-crit)' }} />Over 12 mo (in the band above)</span>
        <span style={{ color: 'var(--an-muted)' }}>
          Bubble size = {hasCapital ? 'capital tied up' : 'units on hand'}
        </span>
      </div>

      {/* Quick-find. Hovering bubbles still works; this is for when you
          already know which family or model you want to look at. At family
          level each row also expands to its sub-model breakdown, so "which
          Levos exactly?" is answerable without leaving this view. */}
      {finder.length ? (
        <div className="an-finder">
          <div className="an-finder-label">
            Jump to {drill || !twoLayer ? 'model' : 'family'}
            {!drill && twoLayer ? ' · expand for sub-model detail' : ''}
          </div>
          <div className="an-finder-chips">
            {finder.map((n) => {
              const off = n.cover === null || (n.cover ?? 0) > RISK_THRESHOLD
              const isPinned = pinned === n.key
              const isOpen = expanded === n.label
              const canExpand = n.drillable && Boolean(byFamily?.[n.label]?.length)
              return (
                <span key={n.key} className={`an-chipwrap${isOpen ? ' open' : ''}`}>
                  <button
                    className={`an-chipbtn${off ? ' off' : ''}${isPinned ? ' on' : ''}${canExpand ? ' hascaret' : ''}`}
                    onClick={() => {
                      if (off) { setShowRisk(true); return }
                      if (n.drillable) { changeLayer(n.label); return }
                      const cx = x(n.demand)
                      const cy = y(n.cover ?? 0)
                      setPinned(n.key)
                      setActive({ n, x: cx, y: cy })
                    }}
                    title={off
                      ? `${n.label} — over 12 months cover, shown in the band above`
                      : n.drillable
                        ? `${n.label} — click to drill into the chart`
                        : `${n.label} — ${fmtNum(n.units)} units on hand`}>
                    {n.label}
                    <span className="an-chipbtn-n">{fmtNum(n.units)}</span>
                  </button>
                  {canExpand ? (
                    <button className={`an-caret${isOpen ? ' open' : ''}`}
                      aria-label={`${isOpen ? 'Hide' : 'Show'} ${n.label} models`}
                      aria-expanded={isOpen}
                      onClick={() => setExpanded(isOpen ? null : n.label)}>
                      ▾
                    </button>
                  ) : null}
                </span>
              )
            })}
          </div>

          {expanded && byFamily?.[expanded]?.length ? (
            <div className="an-breakdown">
              <div className="an-breakdown-head">
                <span className="an-breakdown-title">{expanded} — every model</span>
                <button className="an-breakdown-drill" onClick={() => changeLayer(expanded)}>
                  Plot these on the chart →
                </button>
                <button className="an-breakdown-close" onClick={() => setExpanded(null)}
                  aria-label="Close breakdown">✕</button>
              </div>
              <div className="an-breakdown-body">
                <table className="an-table">
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th className="num">On hand</th>
                      <th className="num">TTM sold</th>
                      <th className="num">Cover</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...(byFamily[expanded] ?? [])]
                      .sort((a, b) => {
                        // Worst first: no sales, then longest cover. That is
                        // the order the restock conversation runs in.
                        const av = a.estMonthsOfSupply === null ? Infinity : a.estMonthsOfSupply
                        const bv = b.estMonthsOfSupply === null ? Infinity : b.estMonthsOfSupply
                        if (av !== bv) return bv - av
                        return b.onHandUnits - a.onHandUnits
                      })
                      .map((m) => {
                        const mos = m.estMonthsOfSupply
                        const tone = mos === null ? 'crit'
                          : mos > RISK_THRESHOLD ? 'crit'
                            : mos > coverThreshold ? 'warn' : 'good'
                        const label = mos === null ? 'No sales'
                          : mos > RISK_THRESHOLD ? 'Over a year'
                            : mos > coverThreshold ? 'Watch' : 'Healthy'
                        return (
                          <tr key={m.model}>
                            <td className="name">{m.model}</td>
                            <td className="num">{fmtNum(m.onHandUnits)}</td>
                            <td className="num">{fmtNum(m.ttmSellThroughUnits)}</td>
                            <td className="num">
                              {mos === null
                                ? <span style={{ color: 'var(--an-crit-ink)' }}>—</span>
                                : `${mos.toFixed(1)} mo`}
                            </td>
                            <td><span className={`an-chip ${tone}`}>{label}</span></td>
                          </tr>
                        )
                      })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {showRisk ? (
        <div className="an-risk-overlay" role="dialog" aria-modal="true"
          onClick={() => setShowRisk(false)}>
          <div className="an-risk-card" onClick={(e) => e.stopPropagation()}>
            <div className="an-risk-head">
              <div>
                <h4 className="an-risk-h">
                  Over 12 months cover{drill ? ` — ${drill}` : ''}
                </h4>
                <p className="an-risk-note">
                  Ranked by units on hand, not by cover. Cover here runs from twelve months to
                  several thousand, so a proportional scale would put everything except the
                  single worst item at zero width — and once stock is past a year, twice the
                  ratio is not twice the problem. Units are bounded and additive, so the bar
                  answers the question actually being asked: where is the stock. Items with no
                  recorded sales have no cover ratio at all — undefined, not infinite.
                </p>
              </div>
              <button className="an-risk-close" onClick={() => setShowRisk(false)} aria-label="Close">
                ✕
              </button>
            </div>
            <div className="an-risk-body">
              <RiskBreakdown nodes={offPlot} byFamily={byFamily}
                atModelLevel={Boolean(drill) || !twoLayer} />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}


/* Stuck inventory, ranked by units on hand.
 *
 * Deliberately not a quadrant. Cover past twelve months is an unbounded
 * ratio — measured on live data it reaches 15,600 months against a median of
 * 42 — so any proportional cover axis collapses to one visible item and a row
 * of slivers. It is also the wrong question: at 40 months and at 400 months
 * the decision is identical (stop buying, move what is here), so the extra
 * precision buys nothing.
 *
 * Units on hand is bounded, additive, and is the thing with money in it, so
 * bar length is units and severity is carried by colour. That makes the view
 * a Pareto: the top few rows are usually most of the problem, which is what
 * makes it actionable rather than merely alarming.
 */
function RiskBreakdown({ nodes, byFamily, atModelLevel }: {
  nodes: Node[]
  byFamily?: Record<string, QuadPoint[]>
  atModelLevel: boolean
}) {
  const [open, setOpen] = useState<string | null>(null)

  // Rank by money where the pack provides it, falling back to units. Same
  // reasoning as the bubble scale: 30 stuck Rovals matter more than 300
  // stuck cages, and a units-only ordering buries the expensive rows.
  const hasCapital = nodes.some((n) => (n.capital ?? 0) > 0)
  const wt = (n: Node) => (hasCapital ? (n.capital ?? 0) : n.units)
  const ranked = [...nodes].sort((a, b) => wt(b) - wt(a))

  const total = nodes.reduce((s, n) => s + n.units, 0)
  const totalCapital = nodes.reduce((s, n) => s + (n.capital ?? 0), 0)
  const peak = Math.max(...ranked.map(wt), 1)
  const noSalesUnits = nodes.reduce((s, n) => s + (n.cover === null ? n.units : 0), 0)

  // Concentration: how much of the stuck stock sits in the worst few rows.
  // This is what separates "a handful of bad SKUs" from "a systemic problem",
  // and the two call for different conversations.
  const topN = Math.min(3, ranked.length)
  const topWeight = ranked.slice(0, topN).reduce((s, n) => s + wt(n), 0)
  const allWeight = ranked.reduce((s, n) => s + wt(n), 0)
  const topPct = allWeight ? Math.round((topWeight / allWeight) * 100) : 0

  // Models that are stuck but whose FAMILY aggregate reads healthy, so they
  // never surface as a family row. Measured on live data this is ~18% of all
  // stuck units — a Levo family at 8 months can still hide a specific Levo
  // sitting on 40, because summing a family averages the bad model away. The
  // whole reason this panel exists is to stop that happening silently.
  const hidden = (() => {
    if (atModelLevel || !byFamily) return []
    const shown = new Set(nodes.map((n) => n.label))
    const out: { family: string; m: QuadPoint }[] = []
    for (const [fam, models] of Object.entries(byFamily)) {
      if (shown.has(fam)) continue
      for (const m of models) {
        if (m.onHandUnits > 0 &&
          (m.estMonthsOfSupply === null || m.estMonthsOfSupply > RISK_THRESHOLD)) {
          out.push({ family: fam, m })
        }
      }
    }
    return out.sort((a, b) => b.m.onHandUnits - a.m.onHandUnits)
  })()
  const hiddenUnits = hidden.reduce((s, h) => s + h.m.onHandUnits, 0)

  const severity = (cover: number | null) =>
    cover === null ? 'none' : cover > 60 ? 'deep' : cover > 24 ? 'high' : 'over'

  const coverText = (cover: number | null) =>
    cover === null ? 'no sales'
      : cover > 999 ? '999+ mo'
        : `${Math.round(cover)} mo`

  return (
    <div className="an-rb">
      <div className="an-rb-summary">
        <span>
          {totalCapital > 0 ? (
            <><b>{fmtUsd(totalCapital)}</b> tied up — {fmtNum(total)} units across{' '}</>
          ) : (
            <><b>{fmtNum(total)}</b> units tied up across{' '}</>
          )}
          <b>{nodes.length}</b> {atModelLevel ? 'models' : 'families'}
        </span>
        {topPct >= 50 && nodes.length > topN ? (
          <span className="an-rb-conc">
            Concentrated — the top {topN} hold {topPct}% of{' '}
            {hasCapital ? 'the value' : 'it'}
          </span>
        ) : null}
        {noSalesUnits > 0 ? (
          <span className="an-rb-nosale">
            {fmtNum(noSalesUnits)} units with no recorded sales at all
          </span>
        ) : null}
      </div>

      <ul className="an-rb-list">
        {ranked.map((n) => {
          const kids = !atModelLevel ? (byFamily?.[n.label] ?? []) : []
          const canOpen = kids.length > 0
          const isOpen = open === n.key
          const sev = severity(n.cover)
          return (
            <li key={n.key} className={`an-rb-item${isOpen ? ' open' : ''}`}>
              <div className={`an-rb-row${canOpen ? ' can' : ''}`}
                onClick={canOpen ? () => setOpen(isOpen ? null : n.key) : undefined}>
                {canOpen ? (
                  <button className={`an-rb-caret${isOpen ? ' open' : ''}`}
                    aria-expanded={isOpen}
                    aria-label={`${isOpen ? 'Hide' : 'Show'} ${n.label} models`}
                    onClick={(e) => { e.stopPropagation(); setOpen(isOpen ? null : n.key) }}>
                    ▾
                  </button>
                ) : <span className="an-rb-caret ghost" />}

                <span className="an-rb-name">
                  {n.label}
                  {n.sub ? <em>{n.sub}</em> : null}
                </span>

                <span className="an-rb-barwrap">
                  <span className={`an-rb-bar ${sev}`}
                    style={{ width: `${Math.max(2, (wt(n) / peak) * 100)}%` }} />
                </span>

                <span className="an-rb-units">
                  {hasCapital && n.capital ? fmtUsd(n.capital) : fmtNum(n.units)}
                  {hasCapital && n.capital ? (
                    <em>{fmtNum(n.units)} u</em>
                  ) : null}
                </span>
                <span className={`an-rb-cover ${sev}`}>{coverText(n.cover)}</span>
              </div>

              {isOpen && canOpen ? (
                <div className="an-rb-kids">
                  <table className="an-table">
                    <thead>
                      <tr>
                        <th>Model</th>
                        <th className="num">On hand</th>
                        <th className="num">TTM sold</th>
                        <th className="num">Cover</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...kids]
                        // Only the models actually carrying stuck stock: a
                        // family row is here because of specific models, and
                        // padding the list with healthy ones hides them.
                        .filter((m) => m.onHandUnits > 0 &&
                          (m.estMonthsOfSupply === null ||
                            m.estMonthsOfSupply > RISK_THRESHOLD))
                        .sort((a, b) => {
                          // No sales first, then most units. Same order the
                          // restock conversation runs in.
                          const an_ = a.estMonthsOfSupply === null ? 1 : 0
                          const bn = b.estMonthsOfSupply === null ? 1 : 0
                          if (an_ !== bn) return bn - an_
                          return b.onHandUnits - a.onHandUnits
                        })
                        .map((m) => (
                          <tr key={m.model}>
                            <td className="name">{m.model}</td>
                            <td className="num">{fmtNum(m.onHandUnits)}</td>
                            <td className="num">{fmtNum(m.ttmSellThroughUnits)}</td>
                            <td className="num">
                              <span className={`an-rb-cover ${severity(m.estMonthsOfSupply)}`}>
                                {coverText(m.estMonthsOfSupply)}
                              </span>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </li>
          )
        })}
      </ul>

      {hidden.length ? (
        <div className="an-rb-hidden">
          <div className="an-rb-hidden-head">
            <span className="an-rb-hidden-t">
              Also stuck — inside families that read healthy
            </span>
            <span className="an-rb-hidden-n">
              {fmtNum(hiddenUnits)} units · {hidden.length} model{hidden.length === 1 ? '' : 's'}
            </span>
          </div>
          <p className="an-rb-hidden-note">
            These sit in families whose combined cover is under a year, so the family
            never appears above. Summing a family averages its worst models away.
          </p>
          <table className="an-table">
            <thead>
              <tr>
                <th>Model</th>
                <th>Family</th>
                <th className="num">On hand</th>
                <th className="num">TTM sold</th>
                <th className="num">Cover</th>
              </tr>
            </thead>
            <tbody>
              {hidden.slice(0, 12).map(({ family, m }) => (
                <tr key={`${family}:${m.model}`}>
                  <td className="name">{m.model}</td>
                  <td>{family}</td>
                  <td className="num">{fmtNum(m.onHandUnits)}</td>
                  <td className="num">{fmtNum(m.ttmSellThroughUnits)}</td>
                  <td className="num">
                    <span className={`an-rb-cover ${severity(m.estMonthsOfSupply)}`}>
                      {coverText(m.estMonthsOfSupply)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {hidden.length > 12 ? (
            <p className="an-rb-hidden-more">
              plus {hidden.length - 12} more, smaller by units on hand
            </p>
          ) : null}
        </div>
      ) : null}

      <p className="an-rb-legend">
        <span><i className="over" /> 12–24 mo</span>
        <span><i className="high" /> 24–60 mo</span>
        <span><i className="deep" /> over 60 mo</span>
        <span><i className="none" /> no sales</span>
      </p>
    </div>
  )
}
