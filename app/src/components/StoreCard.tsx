import { Link } from 'react-router-dom'
import { MapPin } from 'lucide-react'
import type { Db } from '@/data'
import type { Store } from '@/types'
import { storeResult, latestAudit } from '@/lib/rollup'
import { TierPill } from '@/components/common'
import { abbrev, fmtCompactMoney, fmtRate, fmtScore, fmtDate } from '@/lib/utils'

export function StoreCard({ db, store }: { db: Db; store: Store }) {
  const terr = db.territories.find((t) => t.id === store.territoryId)
  const res = storeResult(db, store)
  const la = latestAudit(db, store.id)
  const sales = db.sales?.[store.retailerId]
  const rate = sales && sales.sellInQty > 0 ? sales.sellThruQty / sales.sellInQty : null

  return (
    <Link to={`/region/${store.regionId}/territory/${store.territoryId}/retailer/${store.retailerId}`}
      className="block rounded-xl border border-ink-200 bg-white p-4 shadow-sm transition hover:border-[color:var(--color-spec-red)] hover:shadow">
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold tracking-wide text-[color:var(--color-spec-red)]">{abbrev(store.name)}</span>
        <span className="text-[11px] font-medium text-ink-400">{terr?.code}</span>
      </div>
      <div className="mt-1 truncate font-semibold text-ink-900">{store.name}</div>
      <div className="flex items-center gap-1 text-xs text-ink-500"><MapPin size={12} /> {store.city ? store.city + ', ' : ''}{store.state}</div>

      <div className="mt-3 flex items-end justify-between border-t border-ink-100 pt-2.5">
        <div>
          <div className="text-[10px] uppercase tracking-wide text-ink-400">Tailwind</div>
          {res ? (
            <span className="flex items-center gap-2"><span className="font-bold tabular-nums">{fmtScore(res.composite)}</span><TierPill tier={res.tier} /></span>
          ) : (
            <span className="mt-0.5 inline-block rounded bg-ink-100 px-1.5 py-0.5 text-[11px] text-ink-500">Not audited</span>
          )}
        </div>
        <div className="text-right">
          <div className="text-[10px] uppercase tracking-wide text-ink-400">Sell-in</div>
          <div className="font-bold tabular-nums text-ink-900">{fmtCompactMoney(sales?.sellInUSD ?? 0)}</div>
          <div className="text-[11px] text-ink-500">{fmtRate(rate)} sell-through</div>
        </div>
      </div>
      <div className="mt-2 flex items-center justify-between text-[11px] text-ink-400">
        <span className="truncate">BDM · {terr?.rep.name ?? '—'}</span>
        <span className="shrink-0">{la ? fmtDate(la.date) : 'Never audited'}</span>
      </div>
    </Link>
  )
}
