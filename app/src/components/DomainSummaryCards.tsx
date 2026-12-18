// Bikes and Equipment summary cards for a scope's Overview tab.
//
// These are the primary way into the two business reviews. The tab strip
// alone did not work: on a page already full of similarly-weighted buttons,
// three more read as chrome rather than as the main thing on the page. A
// large card that actually shows how the domain is performing earns
// attention on its own, and the tabs become secondary navigation for people
// who already know where they are going.
//
// Both cards share a layout and a metric set so the two domains read the
// same way. Their sparklines are scaled independently: equipment moves far
// more units than bikes, so a shared axis would flatten the bike trend to a
// flat line. They stay visually distinct (green / orange) because the two
// domains are never combined into one figure.

import { useEffect, useState } from 'react'
import { Bike, Package, ArrowRight } from 'lucide-react'
import { loadAnalysisPack, type AnalysisPack, type Domain, type TrendPoint } from '@/lib/analysisData'
import { Delta, fmtNum, fmtUsd } from '@/components/AnalysisCharts'

const TONE: Record<Domain, { color: string; soft: string; label: string }> = {
  B: { color: '#1baf7a', soft: 'rgba(27,175,122,.10)', label: 'Bikes' },
  E: { color: '#eb6834', soft: 'rgba(235,104,52,.10)', label: 'Equipment' },
}

export function DomainSummaryCards({ scopeKey, scopeLabel, onOpen }: {
  scopeKey: string
  scopeLabel: string
  onOpen: (tab: 'bikes' | 'equipment') => void
}) {
  const [packs, setPacks] = useState<Record<Domain, AnalysisPack | null>>({ B: null, E: null })
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    let live = true
    setLoaded(false)
    Promise.all([loadAnalysisPack('B', scopeKey), loadAnalysisPack('E', scopeKey)])
      .then(([b, e]) => {
        if (!live) return
        setPacks({ B: b, E: e })
        setLoaded(true)
      })
    return () => { live = false }
  }, [scopeKey])

  if (!loaded || (!packs.B && !packs.E)) return null

  return (
    <div className="an-root">
      <div className="an-domaincards">
        {packs.B ? <Card pack={packs.B} domain="B" scopeLabel={scopeLabel} onOpen={() => onOpen('bikes')} /> : null}
        {packs.E ? <Card pack={packs.E} domain="E" scopeLabel={scopeLabel} onOpen={() => onOpen('equipment')} /> : null}
      </div>
    </div>
  )
}

function Card({ pack, domain, onOpen }: {
  pack: AnalysisPack; domain: Domain; scopeLabel: string; onOpen: () => void
}) {
  const t = TONE[domain]
  const k = pack.kpis
  const bars = pack.trend.filter((x) => !x.partial).slice(-12)
  // Each sparkline is scaled to its OWN peak. A shared ceiling was tried and
  // was wrong: equipment moves an order of magnitude more units than bikes
  // (tubes and tyres against complete bikes), so one shared axis flattened
  // the bike bars to nothing. Comparing raw unit counts across the two
  // domains is meaningless anyway — the shape of each trend is the point.
  const peak = Math.max(...bars.map((b) => b.sellThroughUnits), 1)

  // Health split by units, from the inventory buckets already computed.
  const buckets = pack.inventory.buckets
  const unitsIn = (name: string) => buckets.find((b) => b.bucket === name)?.units ?? 0
  const healthy = unitsIn('Lean') + unitsIn('Healthy')
  const watch = unitsIn('Watch')
  const heavy = unitsIn('Excess') + unitsIn('Stagnant')
  const totalUnits = healthy + watch + heavy
  const heavyPct = totalUnits ? Math.round((heavy / totalUnits) * 100) : 0

  return (
    <button className="an-domaincard" onClick={onOpen}
      style={{ ['--dc' as string]: t.color, ['--dc-soft' as string]: t.soft }}>
      <span className="an-dc-head">
        <span className="an-dc-icon">{domain === 'B' ? <Bike size={17} /> : <Package size={17} />}</span>
        <span className="an-dc-name">{t.label}</span>
        <span className="an-dc-window">{pack.windows.compareShortLabel}</span>
      </span>

      <span className="an-dc-figure">
        <span className="an-dc-value">{fmtUsd(k.ttmRevenue)}</span>
        <span className="an-dc-delta"><Delta pct={k.revenueYoYPct} /></span>
      </span>
      <span className="an-dc-cap">Sell-in revenue, trailing 12 months</span>

      <Spark bars={bars} peak={peak} color={t.color} />

      <span className="an-dc-stats">
        <span><b>{fmtNum(k.ttmSellThroughUnits)}</b> sold</span>
        <span><b>{fmtNum(k.currentOnHandUnits)}</b> on hand</span>
        <span><b>{k.estMonthsOfSupply === null ? '—' : `${k.estMonthsOfSupply.toFixed(1)}`}</b> mo cover</span>
      </span>

      {totalUnits ? (
        <span className="an-dc-health" title={`${fmtNum(healthy)} healthy · ${fmtNum(watch)} watch · ${fmtNum(heavy)} over 12 months`}>
          <span style={{ width: `${(healthy / totalUnits) * 100}%`, background: 'var(--an-good)' }} />
          <span style={{ width: `${(watch / totalUnits) * 100}%`, background: 'var(--an-warn)' }} />
          <span style={{ width: `${(heavy / totalUnits) * 100}%`, background: 'var(--an-crit)' }} />
        </span>
      ) : null}

      <span className="an-dc-foot">
        {heavyPct >= 20 ? (
          <span className={`an-dc-flag${heavyPct >= 40 ? ' bad' : ''}`}>
            {heavyPct}% over 12 months cover
          </span>
        ) : (
          <span className="an-dc-flag ok">Inventory broadly healthy</span>
        )}
        <span className="an-dc-cta">
          Full review <ArrowRight size={13} />
        </span>
      </span>
    </button>
  )
}


// Monthly sell-through with a hover breakdown by family.
//
// The bar heights are units; the tooltip leads with revenue because that is
// the figure people quote, and shows units beside it so a month carried by a
// few expensive bikes is distinguishable from one carried by volume. Families
// come from the pack already sorted high to low and there are at most five
// (four bike, three equipment), so the whole split fits without scrolling or
// truncation.
//
// The card itself is a <button>, so the hover targets are plain spans and the
// tooltip is rendered outside the flow — nesting anything focusable inside a
// button is invalid and breaks keyboard use. Pointer events stay off the
// tooltip so it can never steal the hover that is keeping it open.
function Spark({ bars, peak, color }: {
  bars: TrendPoint[]; peak: number; color: string
}) {
  const [at, setAt] = useState<number | null>(null)

  const point = at === null ? null : bars[at]
  const fams = point?.byFamily ? Object.entries(point.byFamily) : []
  const units = point?.unitsByFamily ?? {}

  return (
    <span className="an-dc-sparkwrap">
      <span className="an-dc-spark">
        {bars.map((b, i) => {
          const h = b.sellThroughUnits / peak
          return (
            <span
              key={i}
              className={`an-dc-bar${at === i ? ' on' : ''}`}
              style={{
                height: `${Math.max(5, h * 100)}%`,
                background: color,
                opacity: 0.32 + 0.68 * h,
              }}
              onMouseEnter={() => setAt(i)}
              onMouseLeave={() => setAt((c) => (c === i ? null : c))}
            />
          )
        })}
      </span>

      {point ? (
        <span
          className="an-dc-tip"
          style={{
            // Anchor to the hovered bar, then flip side near the edges so the
            // tooltip cannot run outside the card.
            left: `${((at! + 0.5) / bars.length) * 100}%`,
            transform:
              at! < 2 ? 'translateX(-12%)'
              : at! > bars.length - 3 ? 'translateX(-88%)'
              : 'translateX(-50%)',
          }}
        >
          <span className="an-dc-tip-head">
            <b>{point.month}</b>
            <i>{fmtUsd(point.revenue)}</i>
          </span>
          {fams.length ? (
            <span className="an-dc-tip-rows">
              {fams.map(([fam, rev]) => (
                <span key={fam} className="an-dc-tip-row">
                  <em style={{ background: color }} />
                  <span className="an-dc-tip-fam">{fam}</span>
                  <span className="an-dc-tip-rev">{fmtUsd(rev)}</span>
                  <span className="an-dc-tip-u">{fmtNum(units[fam] ?? 0)}</span>
                </span>
              ))}
            </span>
          ) : (
            // Packs built before the family split carry no breakdown. Say so
            // rather than showing an empty box that looks like a bug.
            <span className="an-dc-tip-none">
              Refresh the dashboard for the family breakdown
            </span>
          )}
          <span className="an-dc-tip-foot">
            {fmtNum(point.sellThroughUnits)} sold this month
          </span>
        </span>
      ) : null}
    </span>
  )
}
