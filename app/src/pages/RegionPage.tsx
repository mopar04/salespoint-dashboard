import { useMemo, useState } from 'react'
import { useAtomValue } from 'jotai'
import { useParams, Link } from 'react-router-dom'
import { Plus, DollarSign, Percent, Store as StoreIcon, AlertTriangle, LayoutDashboard, Bike, Package } from 'lucide-react'
import { dbAtom } from '@/state/atoms'
import { regionAgg, territoryAgg, territoriesOfRegion, retailersOfTerritory } from '@/lib/rollup'
import { scopeSales, scopeEquipmentSales } from '@/lib/overview'
import { KpiCard } from '@/components/common'
import { TerritoryTile } from '@/components/tiles'
import { ActionItems } from '@/components/ActionItems'
import { SellThroughAnalytics } from '@/components/SellThroughAnalytics'
import { EquipmentAnalytics } from '@/components/EquipmentAnalytics'
import { Button } from '@/components/ui'
import { Breadcrumbs } from '@/components/nav/Breadcrumbs'
import { ScopeAnalysis } from '@/components/ScopeAnalysis'
import { PremiumQuadrantPanel } from '@/components/PremiumQuadrantPanel'
import { DomainSummaryCards } from '@/components/DomainSummaryCards'
import '@/components/analysis.css'
import '@/components/quadrant.css'
import { fmtMoney, fmtRate } from '@/lib/utils'

export function RegionPage() {
  const [tab, setTab] = useState<'overview' | 'bikes' | 'equipment'>('overview')
  const db = useAtomValue(dbAtom)
  const { regionId } = useParams()
  const region = db.regions.find((r) => r.id === regionId)
  const agg = useMemo(() => (region ? regionAgg(db, region.id) : null), [db, region])
  const terrRows = useMemo(
    () => (region ? territoriesOfRegion(db, region.id).map((t) => ({ t, agg: territoryAgg(db, t.id), retailerCount: retailersOfTerritory(db, t.id).length })) : []),
    [db, region],
  )
  const regionStores = useMemo(() => (region ? db.stores.filter((s) => s.regionId === region.id) : []), [db, region])
  // Region-scoped sell-in/sell-through summary (carries byTier / byLineRev).
  const sales = useMemo(() => (region ? scopeSales(db, [region]) : undefined), [db, region])
  const equipment = useMemo(() => (region ? scopeEquipmentSales(db, [region]) : undefined), [db, region])
  if (!region || !agg) return <div className="text-sm text-ink-500">Region not found.</div>

  return (
    <div>
      <Breadcrumbs items={[
        { label: db.market.name, to: '/' },
        { label: region.country, to: `/market/${region.country}` },
        { label: region.name },
      ]} />

      {/* Compact revenue/store header (top third) */}
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink-900">{region.name}</h1>
          <div className="text-sm text-ink-500">{region.country} · {terrRows.length} territories{region.leader ? ` · DMD ${region.leader.name}` : ''}</div>
        </div>
        <Link to="/audit/new"><Button variant="primary"><Plus size={15} /> New Audit</Button></Link>
      </div>
      <div className="an-root no-print">
        <div className="an-tabs">
          <button className={`an-tab tone-overview${tab === 'overview' ? ' active' : ''}`}
            onClick={() => setTab('overview')}>
            <span className="an-tab-icon"><LayoutDashboard size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Overview</span>
              <span className="an-tab-sub">Territories &amp; attention</span>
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
        <ScopeAnalysis domain="B" scopeKey={`region-${region.id}`} scopeLabel={region.name} />
      ) : tab === 'equipment' ? (
        <ScopeAnalysis domain="E" scopeKey={`region-${region.id}`} scopeLabel={region.name} />
      ) : (
      <>
      <DomainSummaryCards scopeKey={`region-${region.id}`} scopeLabel={region.name} onOpen={setTab} />
      {/* One bubble per TERRITORY, scoped to this region's market. Territory
          is the stable rollup key — reps change, territories do not. */}
      <div className="mb-4">
        {/* This region's own territories, against its own dividers. Asking
            for the market served every region the same country-wide chart. */}
        <PremiumQuadrantPanel
          scopeKey={[`region-${region.id}`, `region-${region.name}`]}
          scopeLabel={region.name} level="territory" />
      </div>
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Sell-in (PY26)" value={fmtMoney(agg.sellInUSD)} sub={`${agg.doorCount} doors`} icon={<DollarSign size={15} />} />
        <KpiCard label="Sell-through rate" value={fmtRate(agg.sellThruRate)} sub="units sold ÷ bought" icon={<Percent size={15} />} />
        <KpiCard label="Territories" value={terrRows.length} icon={<StoreIcon size={15} />} />
        <KpiCard label="Needs attention" value={agg.needsAttention.length} sub="flagged doors" icon={<AlertTriangle size={15} />} />
      </div>

      {/* Territory / rep tiles */}
      <div className="mb-2 text-sm font-semibold text-ink-700">Territories</div>
      {terrRows.length === 0 ? (
        <div className="text-sm text-ink-400">No territories assigned to this region.</div>
      ) : (
        <div className="tt-grid">
          {terrRows.map(({ t, agg: a, retailerCount }) => (
            <TerritoryTile key={t.id} region={region} terr={t} agg={a} retailerCount={retailerCount}
              share={a.sellInUSD / Math.max(...terrRows.map((x) => x.agg.sellInUSD), 1)} />
          ))}
        </div>
      )}

      {/* Trailing-12-month sell-through & sell-in analytics, scoped to this region */}
      <div className="mt-6">
        <SellThroughAnalytics summary={sales} scopeLabel={region.name} />
        <div className="mt-4"><EquipmentAnalytics summary={equipment} scopeId={`region:${region.id}`} scopeLabel={region.name} /></div>
      </div>

      <div className="mt-6 mb-2 text-sm font-semibold text-ink-700">Needs attention · {region.name}</div>
      <ActionItems db={db} stores={regionStores} />
      </>
      )}
    </div>
  )
}
