import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { DollarSign, Percent, Store, ClipboardCheck, Award, History, Gavel } from 'lucide-react'
import type { Db } from '@/data'
import type { Region } from '@/types'
import { deriveOverview, scopeSales, scopeEquipmentSales } from '@/lib/overview'
import { storeResult } from '@/lib/rollup'
import { KpiCard, TierDistribution, TierPill } from '@/components/common'
import { SellThroughPanel } from '@/components/SellThroughPanel'
import { PremiumQuadrantPanel } from '@/components/PremiumQuadrantPanel'
import { SellThroughAnalytics } from '@/components/SellThroughAnalytics'
import { EquipmentAnalytics } from '@/components/EquipmentAnalytics'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui'
import { fmtMoney, fmtRate, fmtScore, fmtDate, fmtCompactMoney } from '@/lib/utils'
import '@/components/analysis.css'
import '@/components/quadrant.css'

export function OverviewBody({ db, regions, scopeLabel }: { db: Db; regions: Region[]; scopeLabel: string }) {
  const { net, ranked } = useMemo(() => deriveOverview(db, regions), [db, regions])
  const sales = useMemo(() => scopeSales(db, regions), [db, regions])
  const equipment = useMemo(() => scopeEquipmentSales(db, regions), [db, regions])
  const equipmentScopeId = regions.length === db.regions.length ? 'network' : `country:${regions[0]?.country ?? ''}`

  // Each market tab must plot its own territories against its own dividers.
  // A single 'network' payload served every tab the same all-markets chart,
  // with a NorAm-wide premium average being read as a national one.
  const quadrantScope = useMemo(() => {
    if (regions.length === db.regions.length) return 'network'
    const country = regions[0]?.country
    return country ? `market-${country}` : 'network'
  }, [regions, db.regions.length])

  const ids = useMemo(() => new Set(regions.map((r) => r.id)), [regions])
  const linkFor = (s: Db['stores'][number]) => `/region/${s.regionId}/territory/${s.territoryId}/retailer/${s.retailerId}`
  const latestAuditLinkFor = (s: Db['stores'][number]) => {
    const retailerStoreIds = new Set(db.stores.filter((store) => store.retailerId === s.retailerId).map((store) => store.id))
    const latest = db.audits.filter((audit) => retailerStoreIds.has(audit.storeId)).sort((a, b) => b.date.localeCompare(a.date) || (b.updatedAt ?? '').localeCompare(a.updatedAt ?? ''))[0]
    return latest ? `/audit/new?edit=${latest.id}` : linkFor(s)
  }

  // Top performers: highest audited composite; fall back to top sell-in accounts.
  const audited = useMemo(() =>
    db.stores.filter((s) => ids.has(s.regionId))
      .map((s) => ({ s, res: storeResult(db, s) }))
      .filter((x) => x.res?.composite != null)
      .sort((a, b) => (b.res!.composite!) - (a.res!.composite!))
      .slice(0, 5), [db, ids])

  const inScopeStoreIds = useMemo(() => new Set(db.stores.filter((s) => ids.has(s.regionId)).map((s) => s.id)), [db, ids])
  const recent = useMemo(() =>
    db.audits.filter((a) => inScopeStoreIds.has(a.storeId))
      .sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5)
      .map((a) => ({ a, store: db.stores.find((s) => s.id === a.storeId)! })),
  [db, inScopeStoreIds])
  const appeals = useMemo(() =>
    db.audits.filter((a) => a.status === 'under_appeal' && inScopeStoreIds.has(a.storeId))
      .map((a) => ({ a, store: db.stores.find((s) => s.id === a.storeId)! })),
  [db, inScopeStoreIds])

  // Top accounts by sell-in revenue, with sell-through revenue overlaid.
  // Sell-through $ is derived: sell-through units × avg sell-in unit price.
  const accountRows = useMemo(() =>
    ranked.slice(0, 6).map(({ s, v }) => {
      const sm = db.sales?.[s.retailerId]
      const thru = sm && sm.sellInQty > 0 ? sm.sellThruQty * (sm.sellInUSD / sm.sellInQty) : 0
      return { s, sellIn: v, thru }
    }), [ranked, db])
  const acctMax = useMemo(() => Math.max(1, ...accountRows.flatMap((r) => [r.sellIn, r.thru])), [accountRows])

  return (
    <>
      {appeals.length > 0 && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-800">
            <Gavel size={15} /> {appeals.length} appeal{appeals.length > 1 ? 's' : ''} pending review
          </div>
          <ul className="mt-1 space-y-0.5 text-sm text-amber-800">
            {appeals.slice(0, 6).map(({ a, store }) => (
              <li key={a.id}><Link to={linkFor(store)} className="font-medium underline">{store.name}</Link> · audit {fmtDate(a.date)}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Sell-in (PY26)" value={fmtMoney(net.sellInUSD)} sub={scopeLabel} icon={<DollarSign size={15} />} />
        <KpiCard label="Sell-through rate" value={fmtRate(net.sellThruRate)} sub="units sold ÷ bought" icon={<Percent size={15} />} />
        <KpiCard label="Doors" value={net.doorCount} sub={`${net.scoredCount} audited`} icon={<Store size={15} />} />
        <KpiCard label="Audits on file" value={recent.length === 0 ? 0 : db.audits.filter((a) => inScopeStoreIds.has(a.storeId)).length} sub="recorded" icon={<ClipboardCheck size={15} />} />
      </div>

      {/* Growth vs Premiumization sits directly under the KPI row: on the
          landing page it is the headline read on whether Ride to Premium is
          working, and it belongs above the audit-oriented panels. */}
      <div className="mb-4">
        <PremiumQuadrantPanel
          scopeKey={quadrantScope}
          scopeLabel={scopeLabel}
          level="territory" />
      </div>

      <div className="mb-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Tier distribution</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <div className="mb-3 text-xs text-ink-500">Based on the most recent audit for each store. Stores without an audit are not shown.</div>
            <TierDistribution mix={net.tierMix} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex items-center gap-2"><DollarSign size={15} className="text-[color:var(--color-spec-red)]" /><CardTitle>Top accounts</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <div className="mb-2 flex items-center gap-3 text-[10px] text-ink-500">
              <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-full" style={{ background: 'var(--color-spec-red)' }} /> Sell-through $</span>
              <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-full bg-ink-300" /> Sell-in $</span>
            </div>
            <div className="space-y-2.5">
              {accountRows.map(({ s, sellIn, thru }) => (
                <div key={s.id}>
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <Link to={linkFor(s)} className="truncate hover:text-[color:var(--color-spec-red)]">{s.name}</Link>
                    <span className="shrink-0 tabular-nums"><b className="text-ink-800">{fmtCompactMoney(thru)}</b> <span className="text-ink-400">/ {fmtCompactMoney(sellIn)}</span></span>
                  </div>
                  <div className="relative mt-1 h-2.5 overflow-hidden rounded-full bg-ink-100">
                    <div className="absolute inset-y-0 left-0 rounded-full bg-ink-300" style={{ width: `${(sellIn / acctMax) * 100}%` }} />
                    <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${(thru / acctMax) * 100}%`, background: 'var(--color-spec-red)' }} />
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex items-center gap-2"><Award size={15} className="text-amber-500" /><CardTitle>Top Tailwind Scores</CardTitle></CardHeader>
          <CardContent className="pt-0">
            {audited.length > 0 ? (
              <ul className="space-y-2 text-sm">
                {audited.map(({ s, res }) => (
                  <li key={s.id} className="flex items-center justify-between">
                    <Link to={linkFor(s)} className="truncate hover:text-[color:var(--color-spec-red)]">{s.name}</Link>
                    <span className="flex items-center gap-2"><span className="tabular-nums font-semibold">{fmtScore(res!.composite)}</span><TierPill tier={res!.tier} /></span>
                  </li>
                ))}
              </ul>
            ) : <div className="text-sm text-ink-400">No audits recorded yet — Tailwind scores appear as stores are audited.</div>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex items-center gap-2"><History size={15} className="text-ink-400" /><CardTitle>Recent audits</CardTitle></CardHeader>
          <CardContent className="pt-0">
            {recent.length === 0 ? <div className="text-sm text-ink-400">No audits recorded yet.</div> : (
              <ul className="space-y-2 text-sm">
                {recent.map(({ a, store }) => {
                  const res = storeResult(db, store)
                  return (
                    <li key={a.id}><Link to={latestAuditLinkFor(store)} className="flex items-center justify-between rounded-lg px-2 py-1.5 -mx-2 hover:bg-ink-50 hover:text-[color:var(--color-spec-red)]"><span className="min-w-0"><span className="font-medium">{store.name}</span>
                        <span className="ml-2 text-xs text-ink-400">{fmtDate(a.date)} · {a.auditor}</span></span>
                      {res && <span className="flex shrink-0 items-center gap-2"><span className="tabular-nums font-semibold">{fmtScore(res.composite)}</span><TierPill tier={res.tier} /></span>}</Link></li>
                  )
                })}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <SellThroughPanel summary={sales} months={db.salesMonths}
          subtitle={`Sell-through vs sell-in · ${scopeLabel} · trailing 12 months`} />
      </div>
      <div className="mt-4"><EquipmentAnalytics summary={equipment} scopeId={equipmentScopeId} scopeLabel={scopeLabel} /></div>

      {/* Trailing-12-month sell-through & sell-in analytics by model tier / line */}
      <div className="mt-4">
        <SellThroughAnalytics summary={sales} scopeLabel={scopeLabel} />
      </div>
      <div className="mt-4"><EquipmentAnalytics summary={equipment} scopeId={equipmentScopeId} scopeLabel={scopeLabel} title="Trailing 12-Month Sell-In Revenue by Model Line" revenueOnly /></div>
    </>
  )
}
