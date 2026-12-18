import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle } from 'lucide-react'
import type { Tier, SalesSummary } from '@/types'
import type { Db } from '@/data'
import type { Agg, AttentionItem } from '@/lib/rollup'
import { Badge, Card, CardContent, CardHeader, CardTitle } from '@/components/ui'
import { cn, fmtScore, fmtMoney, tierClasses } from '@/lib/utils'

export function TierPill({ tier }: { tier: Tier }) {
  return <Badge className={tierClasses(tier)}>{tier}</Badge>
}

export function ScoreBig({ composite, proFloor = 6 }: { composite: number | null; proFloor?: number }) {
  const atRisk = composite !== null && composite < proFloor
  return (
    <span className={cn('text-4xl font-bold tabular-nums', atRisk ? 'text-[color:var(--color-spec-red)]' : 'text-gray-900')}>
      {fmtScore(composite)}
    </span>
  )
}

export function KpiCard({ label, value, sub, icon }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode }) {
  return (
    <Card>
      <CardContent className="pt-4">
        <div className="flex items-center gap-2">
          {icon && <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[color:var(--color-spec-red-50)] text-[color:var(--color-spec-red)]">{icon}</span>}
          <div className="text-[11px] font-semibold uppercase tracking-wide text-ink-400">{label}</div>
        </div>
        <div className="mt-2 text-2xl font-bold tabular-nums text-ink-900">{value}</div>
        {sub && <div className="mt-0.5 text-xs text-ink-500">{sub}</div>}
      </CardContent>
    </Card>
  )
}

// Erik's-style tier distribution: a labeled bar per tier.
const TIER_BAR: Record<Tier, string> = { Ultra: 'bg-amber-400', Pro: 'bg-blue-500', Standard: 'bg-ink-300' }
export function TierDistribution({ mix }: { mix: Record<Tier, number> }) {
  const total = mix.Ultra + mix.Pro + mix.Standard
  const order: Tier[] = ['Ultra', 'Pro', 'Standard']
  const label: Record<Tier, string> = { Ultra: 'Ultra Partner', Pro: 'Pro Partner', Standard: 'Standard' }
  return (
    <div className="space-y-3">
      {order.map((t) => (
        <div key={t}>
          <div className="mb-1 flex items-center justify-between text-xs">
            <span className="flex items-center gap-2">
              <span className={cn('rounded px-1.5 py-0.5 font-medium', tierClasses(t))}>{label[t]}</span>
              <span className="tabular-nums text-ink-500">{mix[t]} {mix[t] === 1 ? 'store' : 'stores'}</span>
            </span>
            <span className="tabular-nums font-medium text-ink-600">{total ? Math.round((mix[t] / total) * 100) : 0}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-ink-100">
            <div className={cn('h-full', TIER_BAR[t])} style={{ width: `${total ? (mix[t] / total) * 100 : 0}%` }} />
          </div>
        </div>
      ))}
      {total === 0 && <div className="text-xs text-ink-400">No audited doors yet — tiers populate as audits are recorded.</div>}
    </div>
  )
}

const TIER_BG: Record<Tier, string> = { Ultra: 'bg-emerald-500', Pro: 'bg-blue-500', Standard: 'bg-gray-400' }

export function TierMixBar({ mix }: { mix: Record<Tier, number> }) {
  const total = mix.Ultra + mix.Pro + mix.Standard
  if (!total) return <div className="text-sm text-gray-400">No scored doors yet.</div>
  const order: Tier[] = ['Ultra', 'Pro', 'Standard']
  return (
    <div>
      <div className="flex h-3 w-full overflow-hidden rounded-full">
        {order.map((t) => mix[t] > 0 && (
          <div key={t} className={TIER_BG[t]} style={{ width: `${(mix[t] / total) * 100}%` }} />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-3 text-xs text-gray-600">
        {order.map((t) => (
          <span key={t} className="flex items-center gap-1.5">
            <span className={cn('h-2.5 w-2.5 rounded-full', TIER_BG[t])} /> {t} · {mix[t]}
          </span>
        ))}
      </div>
    </div>
  )
}

export function NeedsAttentionFeed({ db, items, limit = 8 }: { db: Db; items: AttentionItem[]; limit?: number }) {
  if (!items.length) return <div className="text-sm text-gray-400">Nothing flagged — every door is clear.</div>
  const linkFor = (storeId: string) => {
    const s = db.stores.find((x) => x.id === storeId)
    if (!s) return undefined
    return `/region/${s.regionId}/territory/${s.territoryId}/retailer/${s.retailerId}`
  }
  return (
    <ul className="divide-y divide-[color:var(--color-line)]">
      {items.slice(0, limit).map((it) => {
        const to = linkFor(it.storeId)
        return (
          <li key={it.storeId} className="flex items-center justify-between gap-2 py-2 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              <AlertTriangle size={14} className="shrink-0 text-[color:var(--color-spec-red)]" />
              {to ? <Link to={to} className="truncate font-medium hover:text-[color:var(--color-spec-red)]">{it.storeName}</Link>
                : <span className="truncate font-medium">{it.storeName}</span>}
            </span>
            <span className="shrink-0 text-xs text-gray-500">{it.reason}</span>
          </li>
        )
      })}
    </ul>
  )
}

export function aggHeadline(agg: Agg) {
  return `${agg.scoredCount}/${agg.doorCount} doors scored`
}

export function SalesCard({ summary, months }: { summary?: SalesSummary; months?: string[] }) {
  if (!summary) return null
  const series = summary.sellInUSDByMonth ?? []
  const max = Math.max(1, ...series)
  return (
    <Card>
      <CardHeader><CardTitle>Sell-in / Sell-through · PY26</CardTitle></CardHeader>
      <CardContent className="pt-0">
        <div className="flex flex-wrap gap-6">
          <div>
            <div className="text-2xl font-bold tabular-nums">{fmtMoney(summary.sellInUSD)}</div>
            <div className="text-xs text-gray-500">sell-in revenue</div>
          </div>
          <div>
            <div className="text-2xl font-bold tabular-nums">{summary.sellThruQty.toLocaleString()}</div>
            <div className="text-xs text-gray-500">sell-through units</div>
          </div>
          <div>
            <div className="text-2xl font-bold tabular-nums">{summary.sellInQty.toLocaleString()}</div>
            <div className="text-xs text-gray-500">sell-in units</div>
          </div>
        </div>
        {series.length > 0 && (
          <>
            <div className="mt-4 flex h-16 items-end gap-1">
              {series.map((v, i) => (
                <div key={i} className="flex-1 rounded-t" title={`${months?.[i] ?? ''}: ${fmtMoney(v)}`}
                  style={{ height: `${Math.max(2, (v / max) * 100)}%`, background: 'var(--color-spec-red)' }} />
              ))}
            </div>
            {months && months.length > 0 && (
              <div className="mt-1 flex justify-between text-[10px] text-gray-400">
                <span>{months[0]}</span><span>{months[months.length - 1]}</span>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
