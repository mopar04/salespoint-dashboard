import { useMemo, type ReactNode } from 'react'
import { ChevronDown, Layers, DollarSign, BarChart3, type LucideIcon } from 'lucide-react'
import type { SalesSummary } from '@/types'
import { Card, CardContent } from '@/components/ui'
import { tierGroups, lineRevRows, type TierGroup, type LineRevRow } from '@/lib/sellThrough'
import { fmtMoney, fmtCompactMoney } from '@/lib/utils'

type MetricCardProps = { icon: LucideIcon; title: string; subtitle: string; children?: ReactNode; equipment?: boolean }
function MetricDisclosure({ icon: Icon, title, subtitle, children, equipment }: MetricCardProps) {
  return <Card><details><summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-4 [&::-webkit-details-marker]:hidden"><div><div className="flex items-center gap-2 text-sm font-semibold text-gray-700"><Icon size={16} className="text-[color:var(--color-spec-red)]" /> {title} — {equipment ? 'Equipment' : 'Bikes'}</div><div className="mt-0.5 text-xs text-ink-500">{equipment ? 'Equipment → category → family → model' : subtitle}</div></div><ChevronDown size={18} className="text-ink-400" /></summary><CardContent className="pt-0">{equipment ? <div className="border-t border-ink-100 pt-4 text-xs text-ink-500">Equipment metrics will populate from the independently refreshed <code>eqsales.json</code> feed.</div> : children}</CardContent></details></Card>
}

function TierUnitRow({ row, max, color, tint }: { row: { tier: string; in: number; thru: number }; max: number; color: string; tint: string }) {
  return <div className="flex items-center gap-2"><span className="w-16 shrink-0 text-right text-[11px] tabular-nums text-ink-700"><b>{row.thru.toLocaleString()}</b> <span className="text-ink-400">/ {row.in.toLocaleString()}</span></span><span className="w-20 shrink-0 truncate text-[11px] font-medium text-ink-600">{row.tier}</span><div className="relative h-2.5 flex-1 overflow-hidden rounded-full bg-ink-100"><div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${(row.in / max) * 100}%`, background: tint }} /><div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${(row.thru / max) * 100}%`, background: color }} /></div></div>
}
function RevRow({ name, rev, max, color }: { name: string; rev: number; max: number; color: string }) {
  return <div className="flex items-center gap-2"><span className="w-24 shrink-0 truncate text-[11px] font-medium text-ink-600" title={name}>{name}</span><div className="relative h-2.5 flex-1 overflow-hidden rounded-full bg-ink-100"><div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${(rev / max) * 100}%`, background: color }} /></div><span className="w-14 shrink-0 text-right text-[11px] tabular-nums font-medium text-ink-700">{fmtCompactMoney(rev)}</span></div>
}
function GroupHeader({ group, color, total }: { group: string; color: string; total: ReactNode }) {
  return <div className="mb-2 flex items-center justify-between gap-2 border-b border-ink-100 pb-1.5"><span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide" style={{ color }}><span className="h-2.5 w-2.5 rounded-full" style={{ background: color }} /> {group}</span><span className="text-[11px] tabular-nums text-ink-500">{total}</span></div>
}

export function SellThroughTierPanel({ summary, subtitle }: { summary?: SalesSummary; subtitle?: string }) {
  const groups = useMemo(() => tierGroups(summary), [summary]); if (!groups.length) return null
  return <div className="space-y-3 lg:col-span-3"><MetricDisclosure icon={Layers} title="Trailing 12-Month Sell-Through by Model Tier" subtitle={subtitle ?? 'Units sold-through over units sold-in · by category group & tier'}><div className="mb-3 flex flex-wrap gap-x-4 gap-y-1 border-b border-ink-100 pb-2 text-[11px] text-ink-500"><span>Sell-through (solid)</span><span>Sell-in (tint)</span><span className="text-ink-400">through / in units</span></div><div className="grid grid-cols-1 gap-x-8 gap-y-5 lg:grid-cols-3">{groups.map((g) => <div key={g.group}><GroupHeader group={g.group} color={g.color} total={<><b className="text-ink-700">{g.totalThru.toLocaleString()}</b> / {g.totalIn.toLocaleString()} units</>} /><div className="space-y-1.5">{g.rows.map((r) => <TierUnitRow key={r.tier} row={r} max={g.maxIn} color={g.color} tint={g.tint} />)}</div></div>)}</div></MetricDisclosure></div>
}

const STANDARD_COLOR = 'var(--color-ink-700, #334155)'; const PREMIUM_COLOR = 'var(--color-spec-red)'
export function RevenueByLinePanel({ summary, subtitle }: { summary?: SalesSummary; subtitle?: string }) {
  const groups = useMemo(() => lineRevRows(summary), [summary]); if (!groups) return null
  const col = (label: string, rows: LineRevRow[], total: number, max: number, color: string) => <div><div className="mb-2 flex items-center justify-between"><span className="text-xs font-semibold uppercase tracking-wide text-ink-400">{label}</span><span className="text-[11px] tabular-nums font-medium text-ink-600">{fmtMoney(total)}</span></div><div className="space-y-1.5">{rows.map((r) => <RevRow key={r.name} name={r.name} rev={r.rev} max={max} color={color} />)}</div></div>
  return <div className="space-y-3 lg:col-span-3"><MetricDisclosure icon={DollarSign} title="Trailing 12-Month Sell-In Revenue by Model Line" subtitle={subtitle ?? 'Sell-in revenue ($) per model line · standard vs premium · trailing 12 months'}><div className="grid grid-cols-1 gap-x-8 gap-y-4 lg:grid-cols-2">{col('Standard model lines', groups.standard, groups.standardTotal, groups.standardMax, STANDARD_COLOR)}{col('Premium model lines', groups.premium, groups.premiumTotal, groups.premiumMax, PREMIUM_COLOR)}</div></MetricDisclosure></div>
}

export function RevenueByTierPanel({ summary, subtitle }: { summary?: SalesSummary; subtitle?: string }) {
  const groups = useMemo(() => tierGroups(summary), [summary]); if (!groups.length) return null
  return <div className="space-y-3 lg:col-span-3"><MetricDisclosure icon={BarChart3} title="Trailing 12-Month Sell-In Revenue by Tier" subtitle={subtitle ?? 'Sell-in revenue ($) per tier · by category group · trailing 12 months'}><div className="grid grid-cols-1 gap-x-8 gap-y-5 lg:grid-cols-3">{groups.map((g: TierGroup) => <div key={g.group}><GroupHeader group={g.group} color={g.color} total={fmtMoney(g.totalRev)} /><div className="space-y-1.5">{g.rows.map((r) => <RevRow key={r.tier} name={r.tier} rev={r.rev} max={g.maxRev} color={g.color} />)}</div></div>)}</div></MetricDisclosure></div>
}

export function SellThroughAnalytics({ summary, scopeLabel }: { summary?: SalesSummary; scopeLabel?: string }) {
  if (!summary || (!summary.byTier && !summary.byLineRev)) return null
  const scope = scopeLabel ? ` · ${scopeLabel}` : ''
  return <div className="grid gap-4 lg:grid-cols-3"><SellThroughTierPanel summary={summary} subtitle={`Units sold-through over units sold-in · by category group & tier${scope} · trailing 12 months`} /><RevenueByLinePanel summary={summary} subtitle={`Sell-in revenue ($) per model line · standard vs premium${scope} · trailing 12 months`} /><RevenueByTierPanel summary={summary} subtitle={`Sell-in revenue ($) per tier · by category group${scope} · trailing 12 months`} /></div>
}
