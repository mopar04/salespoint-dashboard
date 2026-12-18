// Growth vs Premiumization quadrant.
//
// X = revenue growth, Y = premium share of sell-in revenue. Both axes are
// SELL-IN: it is complete at shipment, where S-Connect sell-through is
// enabled per store and so is not comparable across the network.
//
// Bubble AREA is TTM revenue (r = k*sqrt(revenue)) — a bubble twice the width
// must mean four times the money, which radius-scaling gets wrong by a
// factor of the radius.
//
// Fill is the premium-share CHANGE in percentage points, which is what turns
// a static position into a direction: two territories can sit in the same
// quadrant travelling opposite ways.
//
// Labels are OFF by default and appear on hover. At territory level that is
// a nicety; at retailer level, where a peer set runs to 200 doors, a labelled
// scatter is unreadable.

import { useMemo, useState } from 'react'
import { fmtUsd } from '@/components/AnalysisCharts'

export interface QuadEntity {
  key: string
  label: string
  ttmRevenue: number
  priorRevenue: number
  ttmUnits: number
  growthPct: number | null
  growthPlotted?: number
  growthClamped?: boolean
  premiumSharePct: number | null
  priorPremiumSharePct: number | null
  premiumDeltaPp: number | null
  quadrant: string | null
  direction: string | null
  region?: string
  territory?: string
  country?: string
  /** Roster ids, present on territory bubbles when the hierarchy resolved.
   *  They are what a click navigates to — the bubble's own key is the
   *  EXPORT territory code, which no route uses. */
  territoryId?: string
  regionId?: string
  zeroRevenueUnitSharePct?: number | null
  unclassifiedSharePct?: number | null
  liquidationFlag?: boolean
  liquidationPriorWindow?: { model: string; month: string; discountPct: number }[]
  /** Where the entity sat a year ago. Retained on the payload — the
   *  trajectory arrows were removed as visual noise, not the data. */
  priorPosition?: { growthPct: number | null; premiumSharePct: number | null } | null
}

export interface QuadPayload {
  level: string
  lens: string
  lensLabel: string
  domain: string
  entities: QuadEntity[]
  insufficientHistory: QuadEntity[]
  unmeasurable: QuadEntity[]
  immaterial: QuadEntity[]
  keyAccounts: QuadEntity[]
  dividers: {
    x: number
    y: number | null
    meanGrowthPct: number | null
    yBasis: string
  }
  clamp: { loPct: number | null; hiPct: number | null; percentiles: number[]; clampedCount: number }
  windows: { currentMonths: string[]; priorMonths: string[]; spanMonths: number; label: string; isFullYear: boolean }
  gates: {
    materialityFloor: { minRevenue: number; minUnits: number; excluded: number }
    liquidationFlagged: number
    zeroRevenueEntities: number
    unclassifiedSharePct: number
    unclassifiedWarning: boolean
    excludedTerritories: { entity: string; reason: string }[]
  }
  reconciliation: Record<string, number | boolean>
  focusAccount?: string | null
}

const W = 620
const H = 340
const PAD = { l: 50, r: 18, t: 22, b: 42 }

const QUADRANT_NAME: Record<string, string> = {
  'compounding': 'Compounding',
  'premium-at-risk': 'Premium at Risk',
  'growth-to-convert': 'Growth to Convert',
  'structural-risk': 'Structural Risk',
}

// Every quadrant resolves to an action. A label alone tells a rep nothing
// they can do on Monday.
const QUADRANT_ACTION: Record<string, string> = {
  'compounding': 'Protect and supply first — this is the proof case.',
  'premium-at-risk': 'Diagnose supply and floor space before acting. Mix is right; volume is not.',
  'growth-to-convert': 'Lead the premium conversation here. Demand is proven, mix has not moved.',
  'structural-risk': 'Investigate with market evidence before any recommendation.',
}

// Bubble fill is the QUADRANT — the commercial stance the position implies.
// Direction of mix travel moves to the ring around each bubble, so a viewer
// still sees both: where the entity sits, and which way it is going. Two
// territories in the same quadrant can be travelling opposite ways, and
// losing that layer entirely would flatten the chart back to a static
// snapshot.
const QUAD_FILL: Record<string, string> = {
  'compounding': '#1baf7a',          // green  — invest / growing
  'premium-at-risk': '#3b82f6',      // blue   — stable
  'growth-to-convert': '#eb9834',    // orange — opportunity
  'structural-risk': '#d03b3b',      // red    — potential divestment
}

const QUAD_STANCE: Record<string, string> = {
  'compounding': 'Invest / growing',
  'premium-at-risk': 'Stable',
  'growth-to-convert': 'Opportunity',
  'structural-risk': 'Potential divestment',
}

export function PremiumQuadrant({ data, onPick, anonymise = false }: {
  data: QuadPayload
  onPick?: (key: string, entity: QuadEntity) => void
  anonymise?: boolean
}) {
  // Territory codes are short and there are only a few dozen, so they can sit
  // on the plot permanently. A retailer peer set runs to 200 named doors and
  // would be unreadable, so those stay hover-only.
  const persistentLabels = data.level === 'territory' && data.entities.length <= 40
  const [hover, setHover] = useState<QuadEntity | null>(null)
  const [pinned, setPinned] = useState<string | null>(null)

  const plot = data.entities
  const yDiv = data.dividers.y

  const bounds = useMemo(() => {
    const gs = plot.map((e) => e.growthPlotted ?? e.growthPct ?? 0)
    const ss = plot.map((e) => e.premiumSharePct ?? 0)
    const gmin = Math.min(...gs, data.dividers.x, 0)
    const gmax = Math.max(...gs, data.dividers.x, 0)
    // Pad so bubbles near an extreme are not clipped by the frame.
    const gpad = Math.max((gmax - gmin) * 0.12, 5)
    const smin = Math.min(...ss, yDiv ?? 0)
    const smax = Math.max(...ss, yDiv ?? 0)
    const spad = Math.max((smax - smin) * 0.12, 3)
    return {
      x0: gmin - gpad, x1: gmax + gpad,
      y0: Math.max(0, smin - spad), y1: Math.min(100, smax + spad),
    }
  }, [plot, yDiv, data.dividers.x])

  const px = (g: number) =>
    PAD.l + ((g - bounds.x0) / (bounds.x1 - bounds.x0 || 1)) * (W - PAD.l - PAD.r)
  const py = (s: number) =>
    H - PAD.b - ((s - bounds.y0) / (bounds.y1 - bounds.y0 || 1)) * (H - PAD.t - PAD.b)

  // Area proportional to revenue, so radius scales with the square root.
  const maxRev = Math.max(...plot.map((e) => e.ttmRevenue), 1)
  const r = (rev: number) => 4 + Math.sqrt(Math.max(rev, 0) / maxRev) * 18

  const shown = hover ?? plot.find((e) => e.key === pinned) ?? null
  const focus = data.focusAccount

  const xTicks = niceTicks(bounds.x0, bounds.x1, 6)
  const yTicks = niceTicks(bounds.y0, bounds.y1, 5)

  return (
    <div className="pq-wrap">
      <svg className="pq" viewBox={`0 0 ${W} ${H}`} role="img"
        onMouseLeave={() => setHover(null)}
        onClick={() => setPinned(null)}>

        {/* Only the diagonal is shaded and named. Growing-and-premium and
            shrinking-and-below-mix are the two positions that carry an
            unambiguous reading; the off-diagonal quadrants are genuinely
            mixed cases, and colouring them would assert a judgement the
            position does not support. They stay white. */}
        {yDiv !== null ? (
          <g className="pq-quads">
            <rect x={px(data.dividers.x)} y={PAD.t}
              width={Math.max(0, W - PAD.r - px(data.dividers.x))}
              height={Math.max(0, py(yDiv) - PAD.t)} className="pq-q good" />
            <rect x={PAD.l} y={py(yDiv)}
              width={Math.max(0, px(data.dividers.x) - PAD.l)}
              height={Math.max(0, H - PAD.b - py(yDiv))} className="pq-q bad" />
          </g>
        ) : null}

        {/* grid */}
        {xTicks.map((t) => (
          <line key={`gx${t}`} x1={px(t)} x2={px(t)} y1={PAD.t} y2={H - PAD.b}
            className="pq-grid" />
        ))}
        {yTicks.map((t) => (
          <line key={`gy${t}`} x1={PAD.l} x2={W - PAD.r} y1={py(t)} y2={py(t)}
            className="pq-grid" />
        ))}

        {/* dividers — both values printed, per the caption rule: a quadrant
            chart whose thresholds are invisible is unreadable a month later */}
        <line x1={px(data.dividers.x)} x2={px(data.dividers.x)}
          y1={PAD.t} y2={H - PAD.b} className="pq-div" />
        <text x={px(data.dividers.x) + 5} y={PAD.t + 11} className="pq-divlab">
          0% growth
        </text>
        {yDiv !== null ? (
          <>
            <line x1={PAD.l} x2={W - PAD.r} y1={py(yDiv)} y2={py(yDiv)}
              className="pq-div-mix" />
            <text x={W - PAD.r - 6} y={py(yDiv) - 6} textAnchor="end"
              className="pq-divlab-mix">
              national premium mix {yDiv.toFixed(1)}%
            </text>
          </>
        ) : null}

        {/* network mean growth — secondary reference so a viewer can see both
            "growing" and "growing faster than the network" */}
        {data.dividers.meanGrowthPct !== null ? (
          <>
            <line x1={px(data.dividers.meanGrowthPct)}
              x2={px(data.dividers.meanGrowthPct)}
              y1={PAD.t} y2={H - PAD.b} className="pq-mean" />
            <text x={px(data.dividers.meanGrowthPct) + 4} y={H - PAD.b - 6}
              className="pq-meanlab">
              network {data.dividers.meanGrowthPct.toFixed(1)}%
            </text>
          </>
        ) : null}

        {/* corner names, low contrast — the reader should never need a legend
            to know what a position means */}
        {yDiv !== null ? (
          <g className="pq-corner">
            <text x={W - PAD.r - 8} y={PAD.t + 16} textAnchor="end"
              className="good">Growing and premium</text>
            <text x={PAD.l + 8} y={H - PAD.b - 10} className="bad">
              Shrinking and below mix
            </text>
          </g>
        ) : null}

        {/* axes */}
        <line x1={PAD.l} x2={W - PAD.r} y1={H - PAD.b} y2={H - PAD.b} className="pq-axis" />
        <line x1={PAD.l} x2={PAD.l} y1={PAD.t} y2={H - PAD.b} className="pq-axis" />
        {xTicks.map((t) => (
          <text key={`tx${t}`} x={px(t)} y={H - PAD.b + 15} textAnchor="middle"
            className="pq-tick">{t > 0 ? `+${t}` : t}%</text>
        ))}
        {yTicks.map((t) => (
          <text key={`ty${t}`} x={PAD.l - 7} y={py(t) + 3} textAnchor="end"
            className="pq-tick">{t}%</text>
        ))}
        <text x={(PAD.l + W - PAD.r) / 2} y={H - 12} textAnchor="middle"
          className="pq-axislab">
          Revenue growth, {w12(data)} →
        </text>
        <text x={14} y={(PAD.t + H - PAD.b) / 2} textAnchor="middle"
          transform={`rotate(-90 14 ${(PAD.t + H - PAD.b) / 2})`}
          className="pq-axislab">
          {data.lens === 'lens2'
            ? 'Premium mix (MSRP $4,000+, % of revenue)'
            : 'Premium mix (Expert+ and Turbo, % of revenue)'}
        </text>

        {/* bubbles */}
        {plot.map((e) => {
          const cx = px(e.growthPlotted ?? e.growthPct ?? 0)
          const cy = py(e.premiumSharePct ?? 0)
          const rad = r(e.ttmRevenue)
          const isFocus = focus && e.key === focus
          const dim = Boolean(focus) && !isFocus
          return (
            <g key={e.key}
              className={`pq-bub${isFocus ? ' focus' : ''}${dim ? ' dim' : ''}`
                + (onPick ? ' clickable' : '')}
              onMouseEnter={() => setHover(e)}
              // Clear on the bubble's own leave, not only the chart's. The
              // guard stops a stale clear when the pointer has already moved
              // on to a neighbouring bubble — enter fires before leave, so an
              // unguarded clear would blank the card that just opened.
              onMouseLeave={() => setHover((c) => (c?.key === e.key ? null : c))}
              onClick={(ev) => { ev.stopPropagation(); setPinned(e.key); onPick?.(e.key, e) }}>
              <circle cx={cx} cy={cy} r={rad}
                fill={QUAD_FILL[e.quadrant ?? ''] ?? '#98a2b3'} />
              {e.growthClamped ? (
                // Never silently truncate: a clamped point is marked and its
                // true value is in the tooltip.
                <text x={cx} y={cy + 3} textAnchor="middle" className="pq-clampmark">
                  {(e.growthPct ?? 0) > 0 ? '›' : '‹'}
                </text>
              ) : null}
            </g>
          )
        })}

        {/* Territory codes, drawn above their bubble. Only entities carrying
            real weight are labelled — labelling a bubble too small to read
            adds clutter without adding information. */}
        {persistentLabels ? plot
          .filter((e) => r(e.ttmRevenue) >= 7)
          .map((e) => (
            <text key={`lb${e.key}`}
              x={px(e.growthPlotted ?? e.growthPct ?? 0)}
              y={py(e.premiumSharePct ?? 0) - r(e.ttmRevenue) - 4}
              textAnchor="middle" className="pq-bublab">{e.label}</text>
          )) : null}

        {/* the focus account is always labelled — this page answers
            "where do I sit", so its own bubble may never be anonymous */}
        {focus ? plot.filter((e) => e.key === focus).map((e) => (
          <text key={`fl${e.key}`}
            x={px(e.growthPlotted ?? e.growthPct ?? 0)}
            y={py(e.premiumSharePct ?? 0) - r(e.ttmRevenue) - 7}
            textAnchor="middle" className="pq-focuslab">{e.label}</text>
        )) : null}
      </svg>

      {shown ? <QuadTip e={shown} data={data} anonymise={anonymise} /> : null}

      <MoversTable data={data} anonymise={anonymise} onPick={onPick} />

      <QuadCaption data={data} />
    </div>
  )
}

/* Who moved most.
 *
 * Ranked by distance from the network centroid — the chart shows position,
 * this shows magnitude, and a scatter cannot answer "who changed" at a
 * glance. Distance is computed on NORMALISED axes: growth runs in tens of
 * percent and premium share in single digits, so raw Euclidean distance
 * would be almost entirely a growth ranking wearing a two-axis label. */
function MoversTable({ data, anonymise, onPick }: {
  data: QuadPayload; anonymise: boolean
  onPick?: (key: string, entity: QuadEntity) => void
}) {
  const [open, setOpen] = useState(false)
  const rows = useMemo(() => {
    const plot = data.entities
    if (!plot.length) return []
    const gs = plot.map((e) => e.growthPct ?? 0)
    const ss = plot.map((e) => e.premiumSharePct ?? 0)
    const gRange = Math.max(...gs) - Math.min(...gs) || 1
    const sRange = Math.max(...ss) - Math.min(...ss) || 1
    const cx = data.dividers.meanGrowthPct ?? 0
    const cy = data.dividers.y ?? 0
    return plot
      .map((e) => {
        const dx = ((e.growthPct ?? 0) - cx) / gRange
        const dy = ((e.premiumSharePct ?? 0) - cy) / sRange
        return { e, dist: Math.sqrt(dx * dx + dy * dy) }
      })
      .sort((a, b) => b.dist - a.dist)
  }, [data])

  if (!rows.length) return null
  const shown = open ? rows : rows.slice(0, 6)

  return (
    <div className="pq-movers">
      <div className="pq-movers-head">
        <span>Furthest from the network centre</span>
        <span className="pq-movers-sub">
          {data.dividers.meanGrowthPct?.toFixed(1)}% growth ·{' '}
          {data.dividers.y?.toFixed(1)}% premium
        </span>
      </div>
      <table className="pq-movers-table">
        <thead>
          <tr>
            <th>{data.level === 'territory' ? 'Territory' : 'Retailer'}</th>
            <th className="num">Revenue</th>
            <th className="num">Growth</th>
            <th className="num">Premium</th>
            <th className="num">Change</th>
            <th>Position</th>
          </tr>
        </thead>
        <tbody>
          {shown.map(({ e }) => {
            const isFocus = data.focusAccount && e.key === data.focusAccount
            const name = anonymise && !isFocus ? 'Peer retailer' : e.label
            return (
              <tr key={e.key} className={isFocus ? 'focus' : ''}
                onClick={() => onPick?.(e.key, e)}>
                <td className="name">{name}</td>
                <td className="num">{fmtUsd(e.ttmRevenue)}</td>
                <td className="num">
                  {e.growthPct === null ? '—'
                    : `${e.growthPct > 0 ? '+' : ''}${e.growthPct.toFixed(1)}%`}
                </td>
                <td className="num">
                  {e.premiumSharePct === null ? '—' : `${e.premiumSharePct.toFixed(1)}%`}
                </td>
                <td className={`num pq-delta ${e.direction ?? ''}`}>
                  {e.premiumDeltaPp === null ? '—'
                    : `${e.premiumDeltaPp > 0 ? '+' : ''}${e.premiumDeltaPp.toFixed(1)}pp`}
                </td>
                <td>
                  {e.quadrant ? (
                    <span className={`pq-tip-q ${e.quadrant}`}>
                      {QUAD_STANCE[e.quadrant]}
                    </span>
                  ) : '—'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {rows.length > 6 ? (
        <button className="pq-movers-more" onClick={() => setOpen(!open)}>
          {open ? 'Show fewer' : `Show all ${rows.length}`}
        </button>
      ) : null}
    </div>
  )
}

/* The axis may only say "vs prior year" when the windows actually are a
   year. A short export leaves fewer complete months, and labelling a 6-vs-6
   as year-over-year is the specific error that produced a +219% reading when
   the truth was -51.8%. */
function w12(data: QuadPayload) {
  return data.windows.isFullYear
    ? 'trailing twelve months vs prior year'
    : `trailing ${data.windows.spanMonths} months vs the ${data.windows.spanMonths} before`
}

function niceTicks(lo: number, hi: number, count: number) {
  const span = hi - lo
  if (span <= 0) return [lo]
  const raw = span / count
  const mag = Math.pow(10, Math.floor(Math.log10(raw)))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag)
    .find((s) => s >= raw) ?? mag * 10
  const out: number[] = []
  for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) {
    out.push(Math.round(t * 10) / 10)
  }
  return out
}

function QuadTip({ e, data, anonymise }: {
  e: QuadEntity; data: QuadPayload; anonymise: boolean
}) {
  const isFocus = data.focusAccount && e.key === data.focusAccount
  // On a view that can reach a retailer, peer identities are withheld — but
  // the account's own bubble is always named.
  const name = anonymise && !isFocus ? 'Peer retailer' : e.label
  return (
    <div className="pq-tip">
      <div className="pq-tip-head">
        <b>{name}</b>
        {e.quadrant ? (
          <span className={`pq-tip-q ${e.quadrant}`}>
            {QUAD_STANCE[e.quadrant] ?? QUADRANT_NAME[e.quadrant]}
          </span>
        ) : null}
      </div>
      <div className="pq-tip-rows">
        <span><i>Sell-in revenue</i><b>{fmtUsd(e.ttmRevenue)}</b></span>
        <span><i>Growth</i><b>{e.growthPct === null ? '—' : `${e.growthPct > 0 ? '+' : ''}${e.growthPct.toFixed(1)}%`}</b></span>
        <span><i>Premium share</i><b>{e.premiumSharePct === null ? '—' : `${e.premiumSharePct.toFixed(1)}%`}</b></span>
        <span><i>Change vs prior</i><b>{e.premiumDeltaPp === null ? '—' : `${e.premiumDeltaPp > 0 ? '+' : ''}${e.premiumDeltaPp.toFixed(1)}pp`}</b></span>
        <span><i>Units</i><b>{e.ttmUnits.toLocaleString()}</b></span>
      </div>

      {e.growthClamped ? (
        <p className="pq-tip-note">
          Plotted at the axis limit. True growth {e.growthPct?.toFixed(1)}%.
        </p>
      ) : null}
      {e.liquidationFlag ? (
        <p className="pq-tip-note warn">
          Clearance detected in the prior window
          {e.liquidationPriorWindow?.length
            ? ` (${e.liquidationPriorWindow[0].model}, ${e.liquidationPriorWindow[0].month}, ${e.liquidationPriorWindow[0].discountPct}% below baseline)`
            : ''}
          . Part of any premium-share gain may be last year's clearance dropping
          out of the comparison rather than a real mix shift.
        </p>
      ) : null}
      {(e.zeroRevenueUnitSharePct ?? 0) >= 10 ? (
        <p className="pq-tip-note warn">
          {e.zeroRevenueUnitSharePct}% of units shipped at $0 (warranty, demo,
          team). Premium share is computed on paid units only.
        </p>
      ) : null}
      {e.quadrant ? (
        <p className="pq-tip-action">{QUADRANT_ACTION[e.quadrant]}</p>
      ) : null}
      {/* A red bubble is a prompt to investigate, never a verdict. A retailer
          holds a claim on its market, and releasing it is only justified when
          the surrounding market shows demand that claim is blocking —
          divesting in a declining market is a pure deficit. */}
      {e.quadrant === 'structural-risk' ? (
        <p className="pq-tip-note">
          Not a divestment recommendation. Pair with market evidence —
          nearby-door growth, penetration against benchmark, premium mix — and
          resolve to divest, divest only with a named successor, or retain and
          fix.
        </p>
      ) : null}
    </div>
  )
}

// A screenshot of this chart will travel without its page, so everything
// needed to read it correctly is printed underneath.
function QuadCaption({ data }: { data: QuadPayload }) {
  const g = data.gates
  const w = data.windows
  const excluded = g.excludedTerritories ?? []
  return (
    <div className="pq-caption">
      <div className="pq-legend">
        <span><i style={{ background: QUAD_FILL['compounding'] }} /> invest / growing</span>
        <span><i style={{ background: QUAD_FILL['premium-at-risk'] }} /> stable</span>
        <span><i style={{ background: QUAD_FILL['growth-to-convert'] }} /> opportunity</span>
        <span><i style={{ background: QUAD_FILL['structural-risk'] }} /> potential divestment</span>
        <span className="pq-legend-size">bubble area = sell-in revenue</span>
      </div>

      <p className="pq-cap-line">
        <b>{data.lensLabel}</b> lens · {data.entities.length} {data.level === 'territory' ? 'territories' : 'retailers'} ·{' '}
        {w.currentMonths[0]}–{w.currentMonths[w.currentMonths.length - 1]} vs{' '}
        {w.priorMonths[0]}–{w.priorMonths[w.priorMonths.length - 1]}
        {!w.isFullYear ? ` (${w.spanMonths}-month windows — not a year-over-year figure)` : ''}
        {' '}· premium divider {data.dividers.y?.toFixed(1)}% ({data.dividers.yBasis})
        {' '}· growth divider 0%
      </p>

      <p className="pq-cap-line muted">
        Both axes use sell-in revenue. Materiality floor{' '}
        {fmtUsd(g.materialityFloor.minRevenue)} TTM revenue or {g.materialityFloor.minUnits} units
        {g.materialityFloor.excluded ? ` — ${g.materialityFloor.excluded} excluded` : ''}.
        {data.clamp.clampedCount ? ` ${data.clamp.clampedCount} point(s) clamped to the ${data.clamp.percentiles[0]}th/${data.clamp.percentiles[1]}th percentile; true values in tooltips.` : ''}
        {data.insufficientHistory.length ? ` ${data.insufficientHistory.length} with no prior window are not plotted.` : ''}
        {data.unmeasurable.length ? ` ${data.unmeasurable.length} could not be classified.` : ''}
        {data.keyAccounts.length ? ` ${data.keyAccounts.length} key account(s) shown separately.` : ''}
      </p>

      {/* Every degraded state must be visible. A silently degraded chart is
          worse than an absent one. */}
      {g.unclassifiedWarning ? (
        <p className="pq-cap-warn">
          {g.unclassifiedSharePct}% of revenue could not be classified to a tier —
          above the 5% threshold, so the premium share is not trustworthy.
        </p>
      ) : null}
      {g.liquidationFlagged ? (
        <p className="pq-cap-warn subtle">
          {g.liquidationFlagged} entit{g.liquidationFlagged === 1 ? 'y' : 'ies'} had a
          clearance event in the prior window — marked, and their premium-share
          gain is partly artificial.
        </p>
      ) : null}
      {g.zeroRevenueEntities ? (
        <p className="pq-cap-warn subtle">
          {g.zeroRevenueEntities} entit{g.zeroRevenueEntities === 1 ? 'y' : 'ies'} ship
          10%+ of units at $0. Premium share uses paid units only.
        </p>
      ) : null}
      {excluded.length ? (
        <p className="pq-cap-line muted">
          Excluded from comparison: {excluded.map((x) => x.entity).join(', ')}.
        </p>
      ) : null}
      <p className="pq-cap-line muted">
        Sell-in is what Specialized shipped and billed — not retail revenue,
        and it carries no margin information.
      </p>
    </div>
  )
}
