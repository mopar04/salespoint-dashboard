import { useMemo } from 'react'
import { useAtomValue } from 'jotai'
import { Link } from 'react-router-dom'
import { dbAtom } from '@/state/atoms'
import { regionAgg } from '@/lib/rollup'
import { KpiCard, NeedsAttentionFeed, TierDistribution } from '@/components/common'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui'
import { Breadcrumbs } from '@/components/nav/Breadcrumbs'
import { fmtMoney } from '@/lib/utils'
import { TrendingUp, TrendingDown, DollarSign, Percent, Store, AlertTriangle } from 'lucide-react'
import type { Tier } from '@/types'

export function NetworkPage() {
  const db = useAtomValue(dbAtom)
  const regionRows = useMemo(() => db.regions.map((r) => ({ region: r, agg: regionAgg(db, r.id) })), [db])
  // Derive network totals from the region roll-ups (avoids a second full cascade).
  const net = useMemo(() => {
    const aggs = regionRows.map((x) => x.agg)
    const sum = (f: (a: typeof aggs[number]) => number) => aggs.reduce((s, a) => s + f(a), 0)
    const sellInQty = sum((a) => a.sellInQty)
    const sellThruQty = sum((a) => a.sellThruQty)
    const tierMix: Record<Tier, number> = {
      Ultra: sum((a) => a.tierMix.Ultra), Pro: sum((a) => a.tierMix.Pro), Standard: sum((a) => a.tierMix.Standard),
    }
    return {
      sellInUSD: sum((a) => a.sellInUSD),
      sellThruQty,
      sellInQty,
      sellThruRate: sellInQty > 0 ? sellThruQty / sellInQty : null,
      doorCount: sum((a) => a.doorCount),
      scoredCount: sum((a) => a.scoredCount),
      tierMix,
      needsAttention: aggs.flatMap((a) => a.needsAttention).sort((x, y) => (x.composite ?? -1) - (y.composite ?? -1)),
    }
  }, [regionRows])

  const ranked = useMemo(() =>
    db.stores
      .map((s) => ({ s, v: db.sales?.[s.retailerId]?.sellInUSD ?? 0 }))
      .filter((x) => x.v > 0)
      .sort((a, b) => b.v - a.v),
  [db])
  const top = ranked.slice(0, 5)
  const bottom = [...ranked].reverse().slice(0, 5)
  const linkFor = (s: typeof db.stores[number]) => `/region/${s.regionId}/territory/${s.territoryId}/retailer/${s.retailerId}`

  return (
    <div>
      <Breadcrumbs items={[{ label: db.market.name }]} />
      <h1 className="mb-4 text-xl font-bold">Network Overview · {db.market.name}</h1>

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Sell-in (PY26)" value={fmtMoney(net.sellInUSD)} sub={`${db.regions.length} regions`} icon={<DollarSign size={15} />} />
        <KpiCard label="Sell-through rate" value={net.sellThruRate != null ? `${Math.round(net.sellThruRate * 100)}%` : '—'} sub="units sold ÷ bought" icon={<Percent size={15} />} />
        <KpiCard label="Doors" value={net.doorCount} sub={`${net.scoredCount} scored`} icon={<Store size={15} />} />
        <KpiCard label="Needs attention" value={net.needsAttention.length} sub="flagged doors" icon={<AlertTriangle size={15} />} />
      </div>

      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Region comparison</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[color:var(--color-line)] text-left text-xs uppercase text-gray-500">
                  <th className="py-2">Region</th><th>Sell-in (PY26)</th><th>Sell-through rate</th><th>Doors</th><th>Flagged</th>
                </tr>
              </thead>
              <tbody>
                {regionRows.map(({ region, agg }) => (
                  <tr key={region.id} className="border-b border-[color:var(--color-line)] last:border-0">
                    <td className="py-2"><Link to={`/region/${region.id}`} className="font-medium hover:text-[color:var(--color-spec-red)]">{region.name}</Link></td>
                    <td className="tabular-nums font-semibold">{fmtMoney(agg.sellInUSD)}</td>
                    <td className="tabular-nums text-gray-600">{agg.sellThruRate != null ? `${Math.round(agg.sellThruRate * 100)}%` : '—'}</td>
                    <td className="tabular-nums text-gray-600">{agg.doorCount}</td>
                    <td className="tabular-nums text-gray-600">{agg.needsAttention.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader><CardTitle>Tier distribution</CardTitle></CardHeader>
            <CardContent className="pt-0"><TierDistribution mix={net.tierMix} /></CardContent>
          </Card>
          <Card>
            <CardHeader className="flex items-center gap-2"><AlertTriangle size={15} className="text-[color:var(--color-spec-red)]" /><CardTitle>Needs attention</CardTitle></CardHeader>
            <CardContent className="pt-0"><NeedsAttentionFeed db={db} items={net.needsAttention} /></CardContent>
          </Card>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="flex items-center gap-2"><TrendingUp size={15} className="text-emerald-600" /><CardTitle>Top accounts · sell-in</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <ul className="divide-y divide-[color:var(--color-line)] text-sm">
              {top.map(({ s, v }) => (
                <li key={s.id} className="flex justify-between py-1.5">
                  <Link to={linkFor(s)} className="truncate hover:text-[color:var(--color-spec-red)]">{s.name}</Link>
                  <span className="tabular-nums font-semibold">{fmtMoney(v)}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex items-center gap-2"><TrendingDown size={15} className="text-ink-400" /><CardTitle>Lowest sell-in</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <ul className="divide-y divide-[color:var(--color-line)] text-sm">
              {bottom.map(({ s, v }) => (
                <li key={s.id} className="flex justify-between py-1.5">
                  <Link to={linkFor(s)} className="truncate hover:text-[color:var(--color-spec-red)]">{s.name}</Link>
                  <span className="tabular-nums font-semibold text-ink-600">{fmtMoney(v)}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
