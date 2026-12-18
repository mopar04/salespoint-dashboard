import { useMemo, useState } from 'react'
import { LayoutDashboard, Bike, Package } from 'lucide-react'
import { ScopeAnalysis } from '@/components/ScopeAnalysis'
import { PremiumQuadrantPanel } from '@/components/PremiumQuadrantPanel'
import { DomainSummaryCards } from '@/components/DomainSummaryCards'
import '@/components/analysis.css'
import '@/components/quadrant.css'
import { useAtomValue } from 'jotai'
import { useParams, Link } from 'react-router-dom'
import { dbAtom } from '@/state/atoms'
import { territoryAgg, retailerAgg, retailersOfTerritory, storesOfRetailer, latestAudit } from '@/lib/rollup'
import { KpiCard, TierMixBar, NeedsAttentionFeed } from '@/components/common'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui'
import { Breadcrumbs } from '@/components/nav/Breadcrumbs'
import { fmtMoney } from '@/lib/utils'
import { EquipmentAnalytics } from '@/components/EquipmentAnalytics'

export function TerritoryPage() {
  const [tab, setTab] = useState<'overview' | 'bikes' | 'equipment'>('overview')
  const db = useAtomValue(dbAtom)
  const { regionId, territoryId } = useParams()
  const region = db.regions.find((r) => r.id === regionId)
  const terr = db.territories.find((t) => t.id === territoryId)
  const agg = useMemo(() => (terr ? territoryAgg(db, terr.id) : null), [db, terr])
  const retailerRows = useMemo(
    () => (terr ? retailersOfTerritory(db, terr.id).map((r) => ({ r, agg: retailerAgg(db, r.id), doors: storesOfRetailer(db, r.id) })) : []),
    [db, terr],
  )
  if (!region || !terr || !agg) return <div className="text-sm text-gray-500">Territory not found.</div>

  // Outstanding audits = doors with no audit on file.
  const outstanding = retailerRows.flatMap(({ doors }) => doors.filter((s) => !latestAudit(db, s.id)))

  return (
    <div>
      <Breadcrumbs items={[{ label: db.market.name, to: '/' }, { label: region.name, to: `/region/${region.id}` }, { label: terr.code }]} />
      <h1 className="text-xl font-bold">{terr.code} · {terr.rep.name}</h1>
      <div className="mb-4 text-sm text-gray-500">{terr.rep.email}</div>

      <div className="an-root no-print">
        <div className="an-tabs">
          <button className={`an-tab tone-overview${tab === 'overview' ? ' active' : ''}`}
            onClick={() => setTab('overview')}>
            <span className="an-tab-icon"><LayoutDashboard size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Overview</span>
              <span className="an-tab-sub">Retailers, audits &amp; attention</span>
            </span>
          </button>
          <button className={`an-tab tone-bikes${tab === 'bikes' ? ' active' : ''}`}
            onClick={() => setTab('bikes')}>
            <span className="an-tab-icon"><Bike size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Bikes</span>
              <span className="an-tab-sub">Business review &amp; inventory</span>
            </span>
          </button>
          <button className={`an-tab tone-equipment${tab === 'equipment' ? ' active' : ''}`}
            onClick={() => setTab('equipment')}>
            <span className="an-tab-icon"><Package size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Equipment</span>
              <span className="an-tab-sub">Business review &amp; inventory</span>
            </span>
          </button>
        </div>
      </div>

      {tab === 'bikes' ? (
        <ScopeAnalysis domain="B" scopeKey={`territory-${terr.id}`} scopeLabel={terr.code} />
      ) : tab === 'equipment' ? (
        <ScopeAnalysis domain="E" scopeKey={`territory-${terr.id}`} scopeLabel={terr.code} />
      ) : (
      <>
      <DomainSummaryCards scopeKey={`territory-${terr.id}`} scopeLabel={terr.code} onOpen={setTab} />
      {/* On the overview, where the page actually lands. Plots this
          territory's retailers — the Trailhead peer set without an account
          highlighted. Both key forms are offered: the export keys by code
          ("US-17") while the roster may key by an internal id, and the
          pipeline writes both aliases. */}
      <div className="mb-4">
        <PremiumQuadrantPanel scopeKey={[terr.id, terr.code]}
          scopeLabel={terr.code} level="retailer" />
      </div>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Sell-in (PY26)" value={fmtMoney(agg.sellInUSD)} sub={`${agg.doorCount} doors`} />
        <KpiCard label="Sell-through rate" value={agg.sellThruRate != null ? `${Math.round(agg.sellThruRate * 100)}%` : '—'} sub="units sold ÷ bought" />
        <KpiCard label="Retailers" value={retailerRows.length} />
        <KpiCard label="Outstanding audits" value={outstanding.length} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Retailers</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[color:var(--color-line)] text-left text-xs uppercase text-gray-500">
                  <th className="py-2">Retailer</th><th>Account</th><th>Sell-in</th><th>Rate</th><th>Doors</th><th>Floor</th>
                </tr>
              </thead>
              <tbody>
                {retailerRows.map(({ r, agg: a, doors }) => (
                  <tr key={r.id} className="border-b border-[color:var(--color-line)] last:border-0">
                    <td className="py-2"><Link to={`/region/${region.id}/territory/${terr.id}/retailer/${r.id}`} className="font-medium hover:text-[color:var(--color-spec-red)]">{r.name}</Link></td>
                    <td className="text-gray-500">{r.accountNumber}</td>
                    <td className="tabular-nums font-semibold">{fmtMoney(a.sellInUSD)}</td>
                    <td className="tabular-nums text-gray-600">{a.sellThruRate != null ? `${Math.round(a.sellThruRate * 100)}%` : '—'}</td>
                    <td className="tabular-nums text-gray-600">{doors.length}</td>
                    <td className="text-xs">{!r.creditGood || !r.directDebit ? <span className="text-[color:var(--color-spec-red)]">floor ✗</span> : <span className="text-emerald-600">floor ✓</span>}</td>
                  </tr>
                ))}
                {retailerRows.length === 0 && <tr><td colSpan={6} className="py-3 text-gray-400">Empty book — no retailers assigned.</td></tr>}
              </tbody>
            </table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Health</CardTitle></CardHeader>
          <CardContent className="space-y-4 pt-0">
            <TierMixBar mix={agg.tierMix} />
            <div>
              <div className="mb-1 text-xs font-semibold uppercase text-gray-500">Needs attention</div>
              <NeedsAttentionFeed db={db} items={agg.needsAttention} limit={6} />
            </div>
          </CardContent>
        </Card>
      </div>
      <div className="mt-4"><EquipmentAnalytics summary={db.equipmentSales?.[`territory:${terr.id}`]} scopeId={`territory:${terr.id}`} scopeLabel={terr.code} /></div>
      </>
      )}
    </div>
  )
}
