// Territory / region business review.
//
// Renders the same review a retailer gets — the numbers come from the same
// build_pack, so a rollup can never disagree with the retailers under it —
// plus two panels that only make sense above retailer level:
//
//   * Distribution: WHERE the stock sits, by the cover of the retailer
//     holding it. The headline months-of-supply figure is units-weighted and
//     answers "how long does this last?"; it cannot show that a healthy
//     blended number is hiding most units parked with slow movers.
//
//   * Transfer candidates: the same model overstocked at one door and
//     running short at another, within the same scope.

import { useEffect, useState } from 'react'
import {
  loadAnalysisPack, type AnalysisPack, type Domain,
} from '@/lib/analysisData'
import { RetailerAnalysis } from '@/components/RetailerAnalysis'
import { Panel, fmtNum } from '@/components/AnalysisCharts'

const BAND_COLOR: Record<string, string> = {
  Healthy: 'var(--an-good)',
  Watch: 'var(--an-warn)',
  'Over a year': 'var(--an-serious)',
  'No sales': 'var(--an-crit)',
}

export function ScopeAnalysis({ domain, scopeKey, scopeLabel }: {
  domain: Domain
  scopeKey: string
  scopeLabel: string
}) {
  const [pack, setPack] = useState<AnalysisPack | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'missing'>('loading')

  useEffect(() => {
    let live = true
    setState('loading')
    loadAnalysisPack(domain, scopeKey).then((p) => {
      if (!live) return
      setPack(p)
      setState(p ? 'ready' : 'missing')
    })
    return () => { live = false }
  }, [domain, scopeKey])

  if (state === 'loading') return <div className="an-empty">Loading analysis…</div>
  if (state === 'missing' || !pack) {
    return (
      <div className="an-empty">
        No {domain === 'B' ? 'bike' : 'equipment'} rollup available for {scopeLabel}.
        <br />
        <span style={{ fontSize: 12 }}>
          Territory and region rollups are produced by the data refresh.
        </span>
      </div>
    )
  }

  return (
    <>
      <RetailerAnalysis domain={domain} account={scopeKey} retailerName={scopeLabel} />
      <div className="an-root">
        <DistributionPanel pack={pack} />
        <TransferPanel pack={pack} />
      </div>
    </>
  )
}

function DistributionPanel({ pack }: { pack: AnalysisPack }) {
  const d = pack.distribution
  if (!d || !d.totalUnits) return null
  const shown = d.bands.filter((b) => b.units > 0)
  const atRisk = d.atRiskSharePct ?? 0

  return (
    <Panel
      title={distributionTitle(d.atRiskSharePct, pack.kpis.estMonthsOfSupply)}
      takeaway={`${fmtNum(d.totalUnits)} units held across ${d.holders} retailers. Bands are the cover of the retailer holding the stock, not of the stock itself.`}
      caveat={d.note}>
      <div className="an-dist-bar">
        {shown.map((b) => (
          <div key={b.band} className="an-dist-seg"
            style={{
              width: `${b.unitSharePct}%`,
              background: BAND_COLOR[b.band] ?? 'var(--an-muted)',
            }}
            title={`${b.band}: ${fmtNum(b.units)} units across ${b.holders} retailers`}>
            {b.unitSharePct >= 8 ? `${Math.round(b.unitSharePct)}%` : ''}
          </div>
        ))}
      </div>
      <div className="an-legend" style={{ marginTop: 9 }}>
        {shown.map((b) => (
          <span key={b.band}>
            <i className="an-swatch" style={{ background: BAND_COLOR[b.band] ?? 'var(--an-muted)' }} />
            {b.band} · {fmtNum(b.units)} units · {b.holders} retailer{b.holders === 1 ? '' : 's'}
          </span>
        ))}
      </div>

      {d.top20PctHolderShare !== undefined ? (
        <p className="an-caveat">
          The largest fifth of holders carry <b>{d.top20PctHolderShare}%</b> of this scope's units
          {atRisk >= 40 ? ` — and ${atRisk}% of all units sit with retailers carrying over a year of cover or no recorded sales.` : '.'}
        </p>
      ) : null}

      {d.worstHolders?.length ? (
        <details className="an-details">
          <summary>Retailers holding stock they are not moving ({d.worstHolders.length})</summary>
          <table className="an-table" style={{ marginTop: 8 }}>
            <thead>
              <tr>
                <th>Retailer</th>
                <th className="num">On hand</th>
                <th className="num">TTM sold</th>
                <th className="num">Cover</th>
              </tr>
            </thead>
            <tbody>
              {d.worstHolders.map((h) => (
                <tr key={h.retailer}>
                  <td className="name">{h.retailer}</td>
                  <td className="num">{fmtNum(h.onHandUnits)}</td>
                  <td className="num">{fmtNum(h.ttmSellThroughUnits)}</td>
                  <td className="num">
                    {h.estMonthsOfSupply === null
                      ? <span style={{ color: 'var(--an-crit-ink)', fontWeight: 620 }}>no sales</span>
                      : `${h.estMonthsOfSupply.toFixed(1)} mo`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      ) : null}
    </Panel>
  )
}

function TransferPanel({ pack }: { pack: AnalysisPack }) {
  const t = pack.transfers
  const [open, setOpen] = useState<string | null>(null)
  if (!t || !t.candidateCount) return null

  const totalMovable = t.candidates.reduce((a, c) => a + c.movableUnits, 0)

  return (
    <Panel
      title={`${t.candidateCount} model${t.candidateCount === 1 ? '' : 's'} are overstocked at one retailer and running short at another`}
      takeaway={`Roughly ${fmtNum(totalMovable)} units sit beyond ${t.thresholds.surplusOverMonths} months of cover in this scope while another retailer here is under ${t.thresholds.demandUnderMonths} months on the same model.`}
      caveat={t.note}>
      <div className="an-xfer">
        {t.candidates.slice(0, 12).map((c) => {
          const isOpen = open === c.model
          return (
            <div key={c.model} className={`an-xfer-row${isOpen ? ' open' : ''}`}>
              <button className="an-xfer-head" onClick={() => setOpen(isOpen ? null : c.model)}>
                <span className="an-xfer-model">{c.model}</span>
                <span className="an-xfer-cat">{c.category}</span>
                <span className="an-xfer-units">{fmtNum(c.movableUnits)} units</span>
                <span className={`an-xfer-caret${isOpen ? ' open' : ''}`}>▾</span>
              </button>
              {isOpen ? (
                <div className="an-xfer-body">
                  <div className="an-xfer-side">
                    <div className="an-xfer-side-label surplus">Sitting on stock</div>
                    {c.surplusHolders.map((h) => (
                      <div key={h.retailer} className="an-xfer-holder">
                        <span className="nm">{h.retailer}</span>
                        <span className="mt">
                          {fmtNum(h.onHandUnits)} on hand ·{' '}
                          {h.estMonthsOfSupply === null
                            ? 'no sales'
                            : `${h.estMonthsOfSupply.toFixed(1)} mo`}
                        </span>
                      </div>
                    ))}
                  </div>
                  <div className="an-xfer-arrow">→</div>
                  <div className="an-xfer-side">
                    <div className="an-xfer-side-label short">Selling it, running low</div>
                    {c.shortHolders.map((h) => (
                      <div key={h.retailer} className="an-xfer-holder">
                        <span className="nm">{h.retailer}</span>
                        <span className="mt">
                          sold {fmtNum(h.ttmSellThroughUnits)} · {fmtNum(h.onHandUnits)} left ·{' '}
                          {h.estMonthsOfSupply?.toFixed(1)} mo
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          )
        })}
      </div>
      {t.candidateCount > 12 ? (
        <p className="an-caveat">
          Showing the 12 largest by movable units, of {t.candidateCount} matched models.
        </p>
      ) : null}
    </Panel>
  )
}

function distributionTitle(atRisk: number | undefined, headline: number | null): string {
  const h = headline === null ? null : headline.toFixed(1)
  if (atRisk === undefined) return 'Where the stock sits'
  if (atRisk >= 60) {
    return h
      ? `Cover reads ${h} months overall, but ${atRisk}% of units sit with retailers who are not moving them`
      : `${atRisk}% of units sit with retailers who are not moving them`
  }
  if (atRisk >= 30) return `${atRisk}% of units sit with retailers carrying over a year of cover`
  return `Stock is broadly held by retailers who are moving it — ${atRisk}% is not`
}
