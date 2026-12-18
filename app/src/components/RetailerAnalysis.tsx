// One domain's business review for one retailer.
//
// Every figure comes straight from the precomputed pack — this component
// renders, it never calculates. That keeps what a rep sees identical to what
// the pipeline reconciled against the source export's own Grand Total rows.
//
// Interpretation rules carried through from the analysis layer:
//   * A growth number is labelled with the window it actually used. An
//     18-month equipment export cannot support a 12-vs-12 comparison, so it
//     is shown as "6mo vs prior 6mo" momentum and never called YoY.
//   * Months of supply is UNDEFINED, not infinite, where there is no trailing
//     sell-through. Those models get their own list.
//   * NPI matches are candidate attributions, not causes.

import { useEffect, useState } from 'react'
import { loadAnalysisPack, type AnalysisPack, type Domain } from '@/lib/analysisData'
import {
  BarChart, Delta, Heatmap, Kpi, Panel, QuadrantChart, SegmentBar, TrendChart,
  fmtNum, fmtPct, fmtUsd,
} from '@/components/AnalysisCharts'

export function RetailerAnalysis({ domain, account, retailerName }: {
  domain: Domain; account: string | null; retailerName: string
}) {
  const [pack, setPack] = useState<AnalysisPack | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'missing'>('loading')

  useEffect(() => {
    let live = true
    if (!account) { setState('missing'); return }
    setState('loading')
    loadAnalysisPack(domain, account).then((p) => {
      if (!live) return
      setPack(p)
      setState(p ? 'ready' : 'missing')
    })
    return () => { live = false }
  }, [domain, account])

  if (state === 'loading') {
    return <div className="an-empty">Loading analysis…</div>
  }
  if (state === 'missing' || !pack) {
    return (
      <div className="an-empty">
        No {domain === 'B' ? 'bike' : 'equipment'} analysis available for this account.
        <br />
        <span style={{ fontSize: 12 }}>
          Analysis packs are produced by the data refresh. If this account is new, it will
          appear after the next run.
        </span>
      </div>
    )
  }

  const k = pack.kpis
  const w = pack.windows
  const cmp = w.compareShortLabel
  const notYoY = !w.compareIsFullYear

  const topCats = pack.categories.slice(0, 10)
  const mix = pack.experienceMix.filter((m) => m.ttmRevenue > 0).slice(0, 8)

  return (
    <div className="an-root">
      {/* ---------- 1. Executive overview ---------- */}
      <section className="an-section">
        <div className="an-section-head">
          <h2 className="an-h2">Executive performance overview</h2>
          <p className="an-sub">
            {pack.domainLabel} performance for {retailerName}. Trailing 12 months
            {w.ttm.length ? ` (${w.ttm[0]} to ${w.ttm[w.ttm.length - 1]})` : ''}, compared on a
            like-for-like {w.compareMonths}-month window.
            {notYoY ? ' This export is too short for a full year-over-year comparison.' : ''}
          </p>
        </div>

        <div className="an-kpis">
          <Kpi hero label="Sell-in revenue — TTM" value={fmtUsd(k.ttmRevenue)}
            sub={<>vs {fmtUsd(k.comparePriorRevenue)} prior {w.compareMonths} mo{' '}
              <Delta pct={k.revenueYoYPct} /> <span style={{ color: 'var(--an-muted)' }}>· {cmp}</span></>} />
          <Kpi label="Sell-through units" value={fmtNum(k.ttmSellThroughUnits)}
            sub={<><Delta pct={k.sellThroughYoYPct} /> · {cmp}</>} />
          <Kpi label="Sell-in units" value={fmtNum(k.ttmSellInUnits)}
            sub={<><Delta pct={k.sellInUnitsYoYPct} /> · {cmp}</>} />
          <Kpi label="On hand now" value={fmtNum(k.currentOnHandUnits)}
            sub={k.onHandAsOf ? `Snapshot · ${k.onHandAsOf}` : undefined} />
          <Kpi label="Est. months of supply"
            value={k.estMonthsOfSupply === null ? '—' : k.estMonthsOfSupply.toFixed(1)}
            sub="On hand ÷ average monthly sell-through" />
          <Kpi label="Avg sell-in value / unit"
            value={k.avgSellInValuePerUnit === null ? '—' : fmtUsd(k.avgSellInValuePerUnit)} />
          <Kpi label="Active models" value={fmtNum(k.activeModels)}
            sub={`${k.newModels} new · ${k.exitedModels} exited`} />
        </div>

        <Panel
          title={trendTitle(pack)}
          takeaway={`Sell-through and sell-in units by month across the full ${pack.months.length}-month export.`}
          caveat={w.partialExcluded.length
            ? `${w.partialExcluded.join(', ')} is incomplete and is shown shaded — it is excluded from every total and growth figure.`
            : undefined}>
          <TrendChart
            months={pack.trend.map((t) => t.month)}
            partialIdx={pack.trend.map((t, i) => (t.partial ? i : -1)).filter((i) => i >= 0)}
            format={fmtNum}
            series={[
              { key: 'thru', label: 'Sell-through units', color: 'var(--an-s1)', values: pack.trend.map((t) => t.sellThroughUnits) },
              { key: 'in', label: 'Sell-in units', color: 'var(--an-s2)', values: pack.trend.map((t) => t.sellInUnits) },
            ]} />
        </Panel>
      </section>

      {/* ---------- 2. Category & portfolio ---------- */}
      <section className="an-section">
        <div className="an-section-head">
          <h2 className="an-h2">Category and portfolio performance</h2>
          <p className="an-sub">Where the revenue sits today, and which categories are carrying inventory.</p>
        </div>

        <div className="an-grid2">
          <Panel title={catTitle(topCats)}
            takeaway="Bar length is TTM sell-in revenue; the chip shows on-hand cover in months."
            caveat="Categories with no trailing sell-through show no cover figure — the ratio is undefined, not infinite.">
            <BarChart
              data={topCats.map((c) => ({
                label: c.category,
                value: c.ttmRevenue,
                chip: c.estMonthsOfSupply === null
                  ? (c.onHandUnits ? 'no sell-through' : '')
                  : `${c.estMonthsOfSupply.toFixed(1)} mo`,
                chipTone: c.estMonthsOfSupply === null
                  ? (c.onHandUnits ? 'crit' : 'neutral')
                  : c.estMonthsOfSupply > 12 ? 'crit'
                    : c.estMonthsOfSupply > 6 ? 'warn' : 'good',
              }))}
              format={fmtUsd} chipWidth={110} />
          </Panel>

          <Panel title="Category detail" takeaway={`Growth compares ${cmp}.`}>
            <table className="an-table">
              <thead>
                <tr>
                  <th>Category</th>
                  <th className="num">TTM rev</th>
                  <th className="num">Share</th>
                  <th className="num">Growth</th>
                  <th className="num">On hand</th>
                </tr>
              </thead>
              <tbody>
                {topCats.map((c) => (
                  <tr key={c.category}>
                    <td className="name">{c.category}</td>
                    <td className="num">{fmtUsd(c.ttmRevenue)}</td>
                    <td className="num">{c.revenueSharePct.toFixed(1)}%</td>
                    <td className="num"><Delta pct={c.revenueYoYPct} /></td>
                    <td className="num">{fmtNum(c.onHandUnits)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>

        {mix.length > 1 ? (
          <Panel title="Revenue mix by rider experience"
            takeaway="Share of TTM sell-in revenue, with the change against the prior comparison window.">
            <table className="an-table">
              <thead>
                <tr>
                  <th>Rider experience</th>
                  <th className="num">TTM revenue</th>
                  <th className="num">Share now</th>
                  <th className="num">Share prior</th>
                  <th className="num">Growth</th>
                </tr>
              </thead>
              <tbody>
                {mix.map((m) => (
                  <tr key={m.family}>
                    <td className="name">{m.family}</td>
                    <td className="num">{fmtUsd(m.ttmRevenue)}</td>
                    <td className="num">{m.sharePct.toFixed(1)}%</td>
                    <td className="num">{m.priorSharePct.toFixed(1)}%</td>
                    <td className="num"><Delta pct={m.revenueYoYPct} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        ) : null}
      </section>

      {/* ---------- 3. Model diagnostics ---------- */}
      <section className="an-section">
        <div className="an-section-head">
          <h2 className="an-h2">Model-level diagnostics</h2>
          <p className="an-sub">
            {pack.models.qualifyingCount} of {pack.models.totalActive} active models clear the
            minimum-volume threshold — at least {pack.models.thresholds.minTtmSellThroughUnits} TTM
            sell-through units, {pack.models.thresholds.minOnHandUnits} units on hand, or{' '}
            {fmtUsd(pack.models.thresholds.minTtmRevenue)} TTM revenue. Thinner models are excluded
            from ranking rather than read as signal.
          </p>
        </div>

        <div className="an-grid2">
          <Panel title="Where demand is real — top sell-through models"
            takeaway="Qualifying models ranked by trailing-12-month sell-through units.">
            <BarChart
              data={pack.models.winners.slice(0, 12).map((m) => ({
                label: m.model,
                value: m.ttmSellThroughUnits,
                color: 'var(--an-good)',
                chip: `${fmtNum(m.onHandUnits)} on hand`,
                chipTone: 'neutral',
              }))}
              format={fmtNum} chipWidth={110} />
          </Panel>

          <Panel title="Where inventory is not earning its place"
            takeaway="Qualifying models carrying more than 12 months of estimated supply."
            caveat="Cover is estimated from the trailing-12-month rate; check the sensitivity panel below before acting on it.">
            <BarChart
              data={pack.models.watchList.slice(0, 12).map((m) => ({
                label: m.model,
                value: m.estMonthsOfSupply ?? 0,
                color: 'var(--an-serious)',
                chip: `${fmtNum(m.onHandUnits)} on hand`,
                chipTone: 'warn',
              }))}
              format={(n) => `${n.toFixed(1)} mo`} chipWidth={110} />
          </Panel>
        </div>

        {pack.models.stagnantCount > 0 ? (
          <Panel
            title={`${pack.models.stagnantCount} model${pack.models.stagnantCount === 1 ? '' : 's'} hold stock with zero trailing sell-through`}
            takeaway="These have no months-of-supply figure at all — the ratio is undefined, not infinite — so they are listed separately rather than ranked alongside slow movers."
            caveat="Worth confirming whether these are genuinely stagnant, newly received, or a data artefact before raising them in a meeting.">
            <table className="an-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Category</th>
                  <th className="num">On hand</th>
                  <th className="num">TTM revenue</th>
                </tr>
              </thead>
              <tbody>
                {pack.models.stagnant.map((m) => (
                  <tr key={m.model}>
                    <td className="name">{m.model}</td>
                    <td>{m.category}</td>
                    <td className="num">{fmtNum(m.onHandUnits)}</td>
                    <td className="num">{fmtUsd(m.ttmRevenue)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        ) : null}
      </section>

      {/* ---------- 4. Inventory health ---------- */}
      <section className="an-section">
        <div className="an-section-head">
          <h2 className="an-h2">Inventory health</h2>
          <p className="an-sub">Every on-hand unit bucketed by estimated months of supply.</p>
        </div>

        <Panel title="Which models are earning their shelf space?"
          takeaway="Each bubble is a family: further right sells more, higher up carries more cover, and bubble size is the capital tied up — units on hand at their implied value, so a wheelset outweighs a stack of cages. The bottom-right quadrant is where inventory is working. Click a family to drill into its individual models, and click empty space to come back."
          caveat="The cover axis stops at 18 months. Models beyond that — and any holding stock with no recorded sales — are kept off the plot so a few extremes cannot flatten everything else onto the baseline; they are listed in the high-risk tile below instead. Hover a bubble, or tap on a tablet, for detail.">
          <QuadrantChart
            families={pack.models.families}
            byFamily={pack.models.scatterByFamily}
            points={(pack.models.scatter ?? []).map((m) => ({
              model: m.model,
              category: m.category,
              ttmSellThroughUnits: m.ttmSellThroughUnits,
              onHandUnits: m.onHandUnits,
              estMonthsOfSupply: m.estMonthsOfSupply,
              bucket: m.bucket,
            }))} />
        </Panel>

        <Panel title={inventoryTitle(pack)}
          takeaway={Object.entries(pack.inventory.definitions)
            .map(([k2, v]) => `${k2}: ${v}`).join(' · ')}>
          <SegmentBar buckets={pack.inventory.buckets} />
        </Panel>

        <Panel title="How sensitive is the months-of-supply estimate?"
          takeaway={pack.inventory.sensitivity.note}
          caveat="If the 3-month rate is well above the 12-month rate, cover is likely overstated — and vice versa.">
          <table className="an-table">
            <thead>
              <tr><th>Window</th><th className="num">Sell-through per month</th></tr>
            </thead>
            <tbody>
              <tr><td className="name">Last 3 months</td><td className="num">{fmtNum(pack.inventory.sensitivity.sellThroughPerMonth3mo)}</td></tr>
              <tr><td className="name">Last 6 months</td><td className="num">{fmtNum(pack.inventory.sensitivity.sellThroughPerMonth6mo)}</td></tr>
              <tr><td className="name">Trailing 12 months (used for cover)</td><td className="num">{fmtNum(pack.inventory.sensitivity.sellThroughPerMonth12mo)}</td></tr>
            </tbody>
          </table>
        </Panel>

        {pack.locations.length > 1 ? (
          <Panel title="Inventory concentration by door"
            takeaway="On-hand units and cover per location.">
            <table className="an-table">
              <thead>
                <tr>
                  <th>Location</th>
                  <th className="num">On hand</th>
                  <th className="num">TTM sell-through</th>
                  <th className="num">Cover</th>
                </tr>
              </thead>
              <tbody>
                {pack.locations.slice(0, 12).map((l) => (
                  <tr key={l.location}>
                    <td className="name">{l.location.length > 46 ? `${l.location.slice(0, 45)}…` : l.location}</td>
                    <td className="num">{fmtNum(l.onHandUnits)}</td>
                    <td className="num">{fmtNum(l.ttmSellThroughUnits)}</td>
                    <td className="num">{l.estMonthsOfSupply === null ? '—' : `${l.estMonthsOfSupply.toFixed(1)} mo`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        ) : null}
      </section>

      {/* ---------- 5. Seasonality & planning ---------- */}
      <section className="an-section">
        <div className="an-section-head">
          <h2 className="an-h2">Seasonality and planning alignment</h2>
          <p className="an-sub">{pack.seasonalityMeta.note}</p>
        </div>

        <Panel title="Average sell-through units by calendar month"
          caveat={pack.seasonalityMeta.reliable
            ? undefined
            : 'Each calendar month appears only once in this export, so this is a single-year shape rather than a seasonal average.'}>
          <Heatmap rows={pack.seasonality} />
        </Panel>

        {pack.npiFlags.length ? (
          <Panel
            title={`${pack.npiFlags.length} unusual month${pack.npiFlags.length === 1 ? '' : 's'} line up with product launches or promotions`}
            takeaway="Candidate explanations only — matched from the shared NPI and promo calendar within one month either side."
            caveat="A launch commonly also clears the outgoing generation, so a spike can be launch-driven on both sides. Confirm both before reading it as organic demand to extrapolate forward.">
            {pack.npiFlags.map((f) => (
              <div key={f.month} style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid var(--an-wash)' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 13 }}>{f.month}</strong>
                  <span className={`an-chip ${f.direction === 'spike' ? 'good' : 'crit'}`}>
                    {f.direction === 'spike' ? '▲' : '▼'} {fmtPct(f.vsAveragePct, 0)} vs average
                  </span>
                  <span style={{ fontSize: 12, color: 'var(--an-muted)' }}>
                    {fmtNum(f.sellThroughUnits)} units
                  </span>
                </div>
                {f.candidateEvents.length ? (
                  <ul style={{ margin: '6px 0 0', paddingLeft: 16, fontSize: 12, color: 'var(--an-ink2)' }}>
                    {f.candidateEvents.map((e, i) => (
                      <li key={`${e.date}-${i}`}>
                        {e.date} · {e.product || e.category}
                        {e.launchTier ? (
                          <span className="an-chip" style={{ marginLeft: 6 }}
                            title={`${e.launchTierLabel ?? ''} — product launch importance, unrelated to retailer partnership tier`}>
                            Launch tier {e.launchTier}
                          </span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="an-caveat">No calendar event within a month of this movement.</p>
                )}
              </div>
            ))}
          </Panel>
        ) : null}
      </section>

      {/* ---------- 6. Methodology ---------- */}
      <section className="an-section">
        <div className="an-section-head">
          <h2 className="an-h2">Methodology and definitions</h2>
        </div>
        <div className="an-card">
          <table className="an-table">
            <tbody>
              {Object.entries(pack.methodology).map(([key, val]) => (
                <tr key={key}>
                  <td className="name" style={{ width: 190, verticalAlign: 'top' }}>{humanise(key)}</td>
                  <td>{val}</td>
                </tr>
              ))}
              <tr>
                <td className="name" style={{ verticalAlign: 'top' }}>Comparison window</td>
                <td>
                  {w.compareLabel} — {w.compareCurrent[0]} to {w.compareCurrent[w.compareCurrent.length - 1]}
                  {' '}against {w.comparePrior[0]} to {w.comparePrior[w.comparePrior.length - 1]}.
                </td>
              </tr>
              <tr>
                <td className="name" style={{ verticalAlign: 'top' }}>Generated</td>
                <td>{new Date(pack.generatedAt).toLocaleString()} · {pack.version}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

// --- insight-led titles: state the finding, not the chart type -------------

function trendTitle(p: AnalysisPack): string {
  const t = p.trend.filter((x) => !x.partial)
  if (t.length < 6) return 'Monthly sell-through and sell-in'
  const half = Math.floor(t.length / 2)
  const recent = t.slice(half).reduce((a, x) => a + x.sellThroughUnits, 0) / (t.length - half)
  const older = t.slice(0, half).reduce((a, x) => a + x.sellThroughUnits, 0) / half
  if (!older) return 'Monthly sell-through and sell-in'
  const ch = (recent - older) / older
  if (ch > 0.12) return 'Sell-through has been trending up across the period'
  if (ch < -0.12) return 'Sell-through has been trending down across the period'
  return 'Sell-through has tracked a stable band across the period'
}

function catTitle(cats: { category: string; ttmRevenue: number }[]): string {
  if (!cats.length) return 'Category revenue'
  const total = cats.reduce((a, c) => a + c.ttmRevenue, 0)
  const top = cats.slice(0, 3)
  const share = total ? top.reduce((a, c) => a + c.ttmRevenue, 0) / total : 0
  const names = top.map((c) => c.category).join(', ')
  return share > 0.6
    ? `${names} carry ${(share * 100).toFixed(0)}% of TTM revenue`
    : `Revenue is spread broadly, led by ${names}`
}

function inventoryTitle(p: AnalysisPack): string {
  const total = p.kpis.currentOnHandUnits
  if (!total) return 'No on-hand inventory recorded'
  const heavy = p.inventory.buckets
    .filter((b) => b.bucket === 'Excess' || b.bucket === 'Stagnant')
    .reduce((a, b) => a + b.units, 0)
  const pct = Math.round((heavy / total) * 100)
  if (pct >= 40) return `${pct}% of on-hand units are in excess or stagnant cover`
  if (pct >= 20) return `${pct}% of on-hand units carry more than 12 months of supply`
  return `Inventory is broadly healthy — ${pct}% sits beyond 12 months of cover`
}

function humanise(key: string): string {
  const map: Record<string, string> = {
    blankVsZero: 'Blank vs zero',
    onHand: 'On-hand',
    partialMonth: 'Partial months',
    monthsOfSupply: 'Months of supply',
    domainSeparation: 'Domain separation',
    npi: 'NPI attribution',
    growthComparison: 'Growth comparison',
  }
  return map[key] ?? key
}
