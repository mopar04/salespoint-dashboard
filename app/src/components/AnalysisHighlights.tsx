// Overview-tab highlight strip.
//
// A compact read on both domains side by side, so the Overview tab answers
// "how is this account doing commercially?" at a glance and points into the
// deeper Bikes / Equipment reviews. Bikes and Equipment stay visually separate
// here too — the numbers are never combined into one total.

import { useEffect, useState } from 'react'
import { loadAnalysisPack, type AnalysisPack, type Domain } from '@/lib/analysisData'
import { Delta, fmtNum, fmtUsd } from '@/components/AnalysisCharts'

export function AnalysisHighlights({ account, onOpen }: {
  account: string | null
  onOpen: (tab: 'bikes' | 'equipment') => void
}) {
  const [packs, setPacks] = useState<Record<Domain, AnalysisPack | null>>({ B: null, E: null })
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    let live = true
    if (!account) { setLoaded(true); return }
    Promise.all([loadAnalysisPack('B', account), loadAnalysisPack('E', account)])
      .then(([b, e]) => {
        if (!live) return
        setPacks({ B: b, E: e })
        setLoaded(true)
      })
    return () => { live = false }
  }, [account])

  if (!loaded) return null
  if (!packs.B && !packs.E) return null

  return (
    <div className="an-root">
      <div className="an-hl">
        {packs.B ? <Card pack={packs.B} tone="bikes" onOpen={() => onOpen('bikes')} /> : null}
        {packs.E ? <Card pack={packs.E} tone="equipment" onOpen={() => onOpen('equipment')} /> : null}
      </div>
    </div>
  )
}

function Card({ pack, tone, onOpen }: {
  pack: AnalysisPack; tone: 'bikes' | 'equipment'; onOpen: () => void
}) {
  const k = pack.kpis
  const color = tone === 'bikes' ? '#1baf7a' : '#eb6834'

  // Last 12 complete months of sell-through, as a compact shape.
  const bars = pack.trend.filter((t) => !t.partial).slice(-12)
  const max = Math.max(...bars.map((b) => b.sellThroughUnits), 1)

  const heavy = pack.inventory.buckets
    .filter((b) => b.bucket === 'Excess' || b.bucket === 'Stagnant')
    .reduce((a, b) => a + b.units, 0)
  const heavyPct = k.currentOnHandUnits ? Math.round((heavy / k.currentOnHandUnits) * 100) : 0

  return (
    <div className={`an-hl-card ${tone}`}>
      <div className="an-hl-head">
        <span className="an-hl-title">{pack.domainLabel}</span>
        <span className="an-hl-meta">{pack.windows.compareShortLabel}</span>
      </div>

      <div className="an-hl-row">
        <span className="an-hl-v">{fmtUsd(k.ttmRevenue)}</span>
        <Delta pct={k.revenueYoYPct} />
      </div>
      <div className="an-hl-meta">
        {fmtNum(k.ttmSellThroughUnits)} sold · {fmtNum(k.currentOnHandUnits)} on hand
        {k.estMonthsOfSupply !== null ? ` · ${k.estMonthsOfSupply.toFixed(1)} mo cover` : ''}
      </div>

      {bars.length ? (
        <div className="an-hl-bars" aria-hidden>
          {bars.map((b, i) => (
            <i key={i} className="an-hl-bar"
              style={{
                height: `${Math.max(4, (b.sellThroughUnits / max) * 100)}%`,
                background: color,
                opacity: 0.35 + 0.65 * (b.sellThroughUnits / max),
              }} />
          ))}
        </div>
      ) : null}

      {heavyPct >= 20 ? (
        <span className={`an-chip ${heavyPct >= 40 ? 'crit' : 'warn'}`}>
          {heavyPct}% of stock beyond 12 months cover
        </span>
      ) : null}

      <button className="an-hl-link" onClick={onOpen}>
        Open the {pack.domainLabel.toLowerCase()} review →
      </button>
    </div>
  )
}
