// Sell-through window logic. Months arrive as labels like "July 2025"; arrays
// (sellInUSDByMonth / sellInQtyByMonth / sellThruByMonth) align to that list.
// byCategory is a full-period total per model family (not monthly).
import type { SalesSummary } from '@/types'

export type Window = 'QTD' | 'YTD' | '12M'
export const WINDOWS: Window[] = ['QTD', 'YTD', '12M']

const MONTH_NAMES = ['january', 'february', 'march', 'april', 'may', 'june', 'july',
  'august', 'september', 'october', 'november', 'december']

function parseMonth(label: string): { y: number; m: number } {
  const parts = label.trim().toLowerCase().split(/\s+/)
  return { m: MONTH_NAMES.indexOf(parts[0]) + 1, y: parseInt(parts[parts.length - 1]) || 0 }
}

export function windowIdx(months: string[], w: Window): number[] {
  const n = months.length
  if (!n) return []
  if (w === '12M') return months.map((_, i) => i)
  const last = parseMonth(months[n - 1])
  const rows = months.map((mo, i) => ({ mo: parseMonth(mo), i }))
  if (w === 'YTD') return rows.filter((x) => x.mo.y === last.y).map((x) => x.i)
  const q0 = Math.floor((last.m - 1) / 3) * 3 + 1 // first month of latest quarter
  return rows.filter((x) => x.mo.y === last.y && x.mo.m >= q0 && x.mo.m <= last.m).map((x) => x.i)
}

const sumWin = (arr: number[] | undefined, idx: number[]) =>
  (arr ?? []).reduce((s, v, i) => (idx.includes(i) ? s + v : s), 0)

export interface SellWindow {
  sellInUSD: number
  sellThruQty: number
  sellInQty: number
  rate: number | null
  byCategory: [string, number][]
  thruSeries: number[]
  sellInSeries: number[]
}

export function computeWindow(s: SalesSummary, idx: number[]): SellWindow {
  const sellInQty = sumWin(s.sellInQtyByMonth, idx)
  const sellThruQty = sumWin(s.sellThruByMonth, idx)
  return {
    sellInUSD: sumWin(s.sellInUSDByMonth, idx),
    sellThruQty,
    sellInQty,
    rate: sellInQty > 0 ? sellThruQty / sellInQty : null,
    byCategory: Object.entries(s.byCategory ?? {}).sort((a, b) => b[1] - a[1]),
    thruSeries: idx.map((i) => s.sellThruByMonth?.[i] ?? 0),
    sellInSeries: idx.map((i) => s.sellInUSDByMonth?.[i] ?? 0),
  }
}

export function windowRate(s: SalesSummary | undefined, idx: number[]): number | null {
  if (!s) return null
  const thru = sumWin(s.sellThruByMonth, idx)
  const inq = sumWin(s.sellInQtyByMonth, idx)
  return inq > 0 ? thru / inq : null
}

// Model-line dual bars (sell-through over sell-in). Grouped Standard vs Premium,
// like the Erik's "Sell-Through by Item Category" card.
const PREMIUM_KEYWORDS = ['COMO', 'VADO', 'LEVO', 'KENEVO', 'CREO', 'TURBO', 'TARMAC',
  'EPIC', 'ROUBAIX', 'DIVERGE', 'CRUX', 'STUMPJUMPER', 'SJ', 'ENDURO', 'TERO', 'AETHOS', 'S-WORKS', 'SWORKS']

export function isPremiumFamily(name: string): boolean {
  const u = name.toUpperCase()
  return PREMIUM_KEYWORDS.some((k) => u.includes(k))
}

export interface ModelRow { name: string; thru: number; in: number; premium: boolean }

// Discontinued/remnant families may still carry sell-through against zero or legacy
// sell-in. They are excluded from executive model-line context and its totals/scales.
const DISCONTINUED_MODEL_FAMILIES = ['SHIV', 'SEQUOIA', 'CROSSTRAIL', 'EXPEDITION', 'VENGE', 'ALIBI', 'LANGSTER', 'CROSSROADS', 'KENEVO', 'LEVO HT']

function isDiscontinuedModelFamily(name: string): boolean {
  const u = name.toUpperCase()
  return DISCONTINUED_MODEL_FAMILIES.some((family) => u.includes(family))
}

export function modelRows(s: SalesSummary | undefined): ModelRow[] {
  if (!s) return []
  const thru = s.byCategory ?? {}
  const sin = s.byCategoryIn ?? {}
  const names = new Set([...Object.keys(thru), ...Object.keys(sin)])
  return [...names]
    .map((name) => ({ name, thru: thru[name] ?? 0, in: sin[name] ?? 0, premium: isPremiumFamily(name) }))
    .filter((r) => !isDiscontinuedModelFamily(r.name))
    .filter((r) => r.thru > 0 || r.in > 0)
    .sort((a, b) => b.in - a.in)
}

// ===========================================================================
// Sell-Through-by-Model-Tier analytics (matches the reference screenshots).
// Source data: SalesSummary.byTier (built in tools/build_sales_all.py from the
// sell-in feed) and SalesSummary.byLineRev. The taxonomy (Performance / Turbo
// Active / Fitness) and tier ladders mirror the predecessor "Erik's" concept;
// see build_sales_all.py for the exact category-map + tier-parse rules.
// ===========================================================================

export type CategoryGroup = 'Performance' | 'Turbo Active' | 'Fitness'
export const CATEGORY_GROUPS: CategoryGroup[] = ['Performance', 'Turbo Active', 'Fitness']

// Screenshot colors: green Performance, purple Turbo Active, blue Fitness.
export const GROUP_COLOR: Record<CategoryGroup, string> = {
  Performance: '#16a34a',     // green-600
  'Turbo Active': '#7c3aed',  // violet-600
  Fitness: '#2563eb',         // blue-600
}
// Soft track tint behind each group's bars.
export const GROUP_TINT: Record<CategoryGroup, string> = {
  Performance: 'rgba(22,163,74,0.16)',
  'Turbo Active': 'rgba(124,58,237,0.16)',
  Fitness: 'rgba(37,99,235,0.16)',
}

// Tier display order per group (entry-level -> flagship). Tiers present in the
// data but absent here are appended after (alpha-sorted) so nothing is dropped.
const TIER_ORDER: Record<CategoryGroup, string[]> = {
  Performance: ['Base', 'Alloy (no comp)', 'Comp Alloy', 'Sport', 'Elite', 'Comp', 'Expert', 'Pro', 'S-Level', 'SW'],
  'Turbo Active': ['3.0', '4.0', '5.0', '6.0', '1.0'],
  Fitness: ['Core Model', '1.0', '2.0', '3.0', '4.0', '5.0', '6.0'],
}

// Fitness uses its contemporary numeric ladder only. Historic Performance labels
// must not be carried into Fitness by expired taxonomy context.
const FITNESS_VISIBLE_TIERS = ['Core Model', '1.0', '2.0', '3.0', '4.0', '5.0', '6.0']
const TURBO_ACTIVE_VISIBLE_TIERS = ['3.0', '4.0', '5.0', '6.0', '1.0']

function orderTiers(group: CategoryGroup, tiers: string[]): string[] {
  if (group === 'Fitness') return FITNESS_VISIBLE_TIERS.filter((tier) => tiers.includes(tier))
  if (group === 'Turbo Active') return TURBO_ACTIVE_VISIBLE_TIERS.filter((tier) => tiers.includes(tier))
  const order = TIER_ORDER[group]
  const known = order.filter((t) => tiers.includes(t))
  const extra = tiers.filter((t) => !order.includes(t)).sort()
  return [...known, ...extra]
}

export interface TierRow { tier: string; in: number; thru: number; rev: number }
export interface TierGroup {
  group: CategoryGroup
  color: string
  tint: string
  rows: TierRow[]
  totalIn: number
  totalThru: number
  totalRev: number
  maxIn: number   // unit-panel bar scaling (sell-in is the denominator)
  maxRev: number  // revenue-panel bar scaling
}

// Shape SalesSummary.byTier into the three ordered category groups. Each group's
// bars scale to that group's own max (per the SellThroughPanel scaling fix), so a
// small group still reads clearly next to a large one.
export function tierGroups(s: SalesSummary | undefined): TierGroup[] {
  const bt = s?.byTier
  if (!bt) return []
  const out: TierGroup[] = []
  for (const group of CATEGORY_GROUPS) {
    const tiers = bt[group]
    if (!tiers) continue
    const rows: TierRow[] = orderTiers(group, Object.keys(tiers))
      .map((tier) => ({
        tier,
        in: tiers[tier]?.in ?? 0,
        thru: tiers[tier]?.thru ?? 0,
        rev: tiers[tier]?.rev ?? 0,
      }))
      .filter((r) => r.in > 0 || r.thru > 0 || r.rev > 0)
    if (!rows.length) continue
    out.push({
      group,
      color: GROUP_COLOR[group],
      tint: GROUP_TINT[group],
      rows,
      totalIn: rows.reduce((a, r) => a + r.in, 0),
      totalThru: rows.reduce((a, r) => a + r.thru, 0),
      totalRev: rows.reduce((a, r) => a + r.rev, 0),
      maxIn: Math.max(1, ...rows.map((r) => r.in)),
      maxRev: Math.max(1, ...rows.map((r) => r.rev)),
    })
  }
  return out
}

export interface LineRevRow { name: string; rev: number; premium: boolean }
export interface LineRevGroups {
  standard: LineRevRow[]
  premium: LineRevRow[]
  standardTotal: number
  premiumTotal: number
  standardMax: number
  premiumMax: number
}

// Shape SalesSummary.byLineRev into Standard vs Premium columns (premium split
// reuses isPremiumFamily), each sorted desc, scaled to its own max.
export function lineRevRows(s: SalesSummary | undefined): LineRevGroups | null {
  const lr = s?.byLineRev
  if (!lr) return null
  const all = Object.entries(lr)
    .map(([name, rev]) => ({ name, rev, premium: isPremiumFamily(name) }))
    .filter((r) => r.rev > 0)
  if (!all.length) return null
  const standard = all.filter((r) => !r.premium).sort((a, b) => b.rev - a.rev)
  const premium = all.filter((r) => r.premium).sort((a, b) => b.rev - a.rev)
  return {
    standard,
    premium,
    standardTotal: standard.reduce((a, r) => a + r.rev, 0),
    premiumTotal: premium.reduce((a, r) => a + r.rev, 0),
    standardMax: Math.max(1, ...standard.map((r) => r.rev)),
    premiumMax: Math.max(1, ...premium.map((r) => r.rev)),
  }
}
