import { Link } from 'react-router-dom'
import { ClipboardList, AlertTriangle } from 'lucide-react'
import type { Db } from '@/data'
import type { Store } from '@/types'
import { storeResult } from '@/lib/rollup'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui'
import { TierPill } from '@/components/common'
import { fmtCompactMoney, fmtScore } from '@/lib/utils'

// Two attention cards for Region (DMD) and Territory (BDM) pages, always ordered
// by sell-in revenue so the biggest accounts surface first.
export function ActionItems({ db, stores }: { db: Db; stores: Store[] }) {
  const sellIn = (s: Store) => db.sales?.[s.retailerId]?.sellInUSD ?? 0
  const link = (s: Store) => `/region/${s.regionId}/territory/${s.territoryId}/retailer/${s.retailerId}`

  const needingAudit = stores
    .filter((s) => !storeResult(db, s))
    .sort((a, b) => sellIn(b) - sellIn(a))
    .slice(0, 5)

  const reviewNeeded = stores
    .map((s) => ({ s, res: storeResult(db, s) }))
    .filter((x) => x.res?.composite != null && x.res.composite <= 5.0)
    .sort((a, b) => sellIn(b.s) - sellIn(a.s))
    .slice(0, 8)

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader className="flex items-center gap-2"><ClipboardList size={15} className="text-blue-500" /><CardTitle>Audits Needing Completion</CardTitle></CardHeader>
        <CardContent className="pt-0">
          <div className="mb-2 text-xs text-ink-500">Top 5 sell-in accounts without an audit on file.</div>
          {needingAudit.length === 0 ? <div className="text-sm text-ink-400">Every account here has been audited.</div> : (
            <ul className="space-y-2 text-sm">
              {needingAudit.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-2">
                  <Link to={link(s)} className="truncate hover:text-[color:var(--color-spec-red)]">{s.name}</Link>
                  <span className="shrink-0 tabular-nums font-semibold text-ink-700">{fmtCompactMoney(sellIn(s))}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex items-center gap-2"><AlertTriangle size={15} className="text-[color:var(--color-spec-red)]" /><CardTitle>Performance Review Needed</CardTitle></CardHeader>
        <CardContent className="pt-0">
          <div className="mb-2 text-xs text-ink-500">Composite ≤ 5.0 — largest accounts first for corrective action.</div>
          {reviewNeeded.length === 0 ? <div className="text-sm text-ink-400">No audited accounts at or below 5.0.</div> : (
            <ul className="space-y-2 text-sm">
              {reviewNeeded.map(({ s, res }) => (
                <li key={s.id} className="flex items-center justify-between gap-2">
                  <span className="flex min-w-0 items-center gap-2">
                    <Link to={link(s)} className="truncate hover:text-[color:var(--color-spec-red)]">{s.name}</Link>
                    <span className="shrink-0 text-xs text-ink-400">{fmtCompactMoney(sellIn(s))}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2">
                    <span className="tabular-nums font-semibold text-[color:var(--color-spec-red)]">{fmtScore(res!.composite)}</span>
                    <TierPill tier={res!.tier} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
