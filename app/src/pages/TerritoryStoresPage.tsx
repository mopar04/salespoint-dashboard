import { useMemo, useState } from 'react'
import { useAtomValue } from 'jotai'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { Search, Plus, DollarSign, Percent, Store as StoreIcon, AlertTriangle } from 'lucide-react'
import { dbAtom } from '@/state/atoms'
import { territoryAgg, retailersOfTerritory, storesOfRetailer, storeResult } from '@/lib/rollup'
import { StoreCard } from '@/components/StoreCard'
import { ActionItems } from '@/components/ActionItems'
import { PremiumQuadrantPanel } from '@/components/PremiumQuadrantPanel'
import { accountForRetailer } from '@/lib/analysisData'
import { KpiCard } from '@/components/common'
import { Button, Input } from '@/components/ui'
import { Breadcrumbs } from '@/components/nav/Breadcrumbs'
import { fmtMoney, fmtRate, cn } from '@/lib/utils'
import '@/components/analysis.css'
import '@/components/quadrant.css'

type TierFilter = 'All' | 'Ultra' | 'Pro' | 'Standard' | 'Not audited'
const FILTERS: TierFilter[] = ['All', 'Ultra', 'Pro', 'Standard', 'Not audited']

export function TerritoryStoresPage() {
  const db = useAtomValue(dbAtom)
  const { regionId, territoryId } = useParams()
  const region = db.regions.find((r) => r.id === regionId)
  const terr = db.territories.find((t) => t.id === territoryId)
  const agg = useMemo(() => (terr ? territoryAgg(db, terr.id) : null), [db, terr])
  const stores = useMemo(() => (terr ? retailersOfTerritory(db, terr.id).flatMap((r) => storesOfRetailer(db, r.id)) : []), [db, terr])
  const states = useMemo(() => ['All', ...Array.from(new Set(stores.map((s) => s.state).filter(Boolean))).sort()], [stores])

  const navigate = useNavigate()

  // The quadrant identifies retailers by ACCOUNT NUMBER, which is the join key
  // the analysis packs use. The route needs the dashboard's own retailer id,
  // so map one to the other once rather than per click.
  const routeByAccount = useMemo(() => {
    const map = new Map<string, string>()
    for (const s of stores) {
      const retailer = db.retailers.find((r) => r.id === s.retailerId)
      const acct = accountForRetailer(retailer)
      if (acct && !map.has(acct)) {
        map.set(acct, `/region/${s.regionId}/territory/${s.territoryId}/retailer/${s.retailerId}`)
      }
    }
    return map
  }, [db, stores])

  const [q, setQ] = useState('')
  const [tier, setTier] = useState<TierFilter>('All')
  const [stateF, setStateF] = useState('All')

  if (!region || !terr || !agg) return <div className="text-sm text-ink-500">Territory not found.</div>

  const filtered = stores.filter((s) => {
    if (stateF !== 'All' && s.state !== stateF) return false
    if (q && !`${s.name} ${s.city} ${s.state}`.toLowerCase().includes(q.toLowerCase())) return false
    if (tier !== 'All') {
      const res = storeResult(db, s)
      if (tier === 'Not audited') return !res
      return !!res && res.tier === tier
    }
    return true
  })

  return (
    <div>
      <Breadcrumbs items={[
        { label: db.market.name, to: '/' },
        { label: region.country, to: `/market/${region.country}` },
        { label: region.name, to: `/region/${region.id}` },
        { label: terr.code },
      ]} />
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink-900">{terr.code} · {terr.rep.name}</h1>
          <div className="text-sm text-ink-500">{stores.length} locations{terr.rep.email ? ` · ${terr.rep.email}` : ''}</div>
        </div>
        <Link to="/audit/new"><Button variant="primary"><Plus size={15} /> New Audit</Button></Link>
      </div>

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Sell-in (PY26)" value={fmtMoney(agg.sellInUSD)} icon={<DollarSign size={15} />} />
        <KpiCard label="Sell-through rate" value={fmtRate(agg.sellThruRate)} icon={<Percent size={15} />} />
        <KpiCard label="Doors" value={agg.doorCount} icon={<StoreIcon size={15} />} />
        <KpiCard label="Needs attention" value={agg.needsAttention.length} icon={<AlertTriangle size={15} />} />
      </div>

      <div className="mb-2 text-sm font-semibold text-ink-700">Needs attention · {terr.code}</div>
      <div className="mb-6"><ActionItems db={db} stores={stores} /></div>

      {/* Retailer bubbles for this territory. Clicking one goes to that
          retailer's page — the same destination as its tile below, so the
          chart is a way into the book rather than a separate read of it. */}
      <div className="mb-6">
        <PremiumQuadrantPanel
          scopeKey={[terr.id, terr.code]}
          scopeLabel={terr.code}
          level="retailer"
          onPick={(key) => {
            const to = routeByAccount.get(key)
            if (to) navigate(to)
          }}
        />
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name or city" className="pl-8" />
        </div>
        <div className="flex flex-wrap gap-1">
          {FILTERS.map((f) => (
            <button key={f} onClick={() => setTier(f)}
              className={cn('rounded-lg border px-2.5 py-1.5 text-xs font-medium',
                tier === f ? 'border-[color:var(--color-spec-red)] bg-[color:var(--color-spec-red-50)] text-[color:var(--color-spec-red-700)]' : 'border-ink-200 bg-white text-ink-600 hover:bg-ink-50')}>
              {f}
            </button>
          ))}
        </div>
        <select value={stateF} onChange={(e) => setStateF(e.target.value)} className="h-9 rounded-lg border border-ink-200 bg-white px-2 text-sm text-ink-700">
          {states.map((s) => <option key={s} value={s}>{s === 'All' ? 'All states' : s}</option>)}
        </select>
      </div>

      {filtered.length === 0 ? (
        <div className="text-sm text-ink-400">No stores match your filters.</div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((s) => <StoreCard key={s.id} db={db} store={s} />)}
        </div>
      )}
    </div>
  )
}
