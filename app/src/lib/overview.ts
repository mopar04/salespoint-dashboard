// Shared overview derivation — totals for a set of regions (NorAm = all regions,
// market page = one country's regions). Reuses regionAgg roll-ups.
import type { Db } from '@/data'
import type { Region, Tier, SalesSummary } from '@/types'
import { regionAgg, type Agg, type AttentionItem } from '@/lib/rollup'

export interface OverviewNet {
  sellInUSD: number
  sellThruQty: number
  sellInQty: number
  sellThruRate: number | null
  doorCount: number
  scoredCount: number
  tierMix: Record<Tier, number>
  needsAttention: AttentionItem[]
}

export interface RegionRow { region: Region; agg: Agg }
export interface RankedStore { s: Db['stores'][number]; v: number }

export function deriveOverview(db: Db, regions: Region[]): {
  regionRows: RegionRow[]; net: OverviewNet; ranked: RankedStore[]
} {
  const regionRows = regions.map((r) => ({ region: r, agg: regionAgg(db, r.id) }))
  const aggs = regionRows.map((x) => x.agg)
  const sum = (f: (a: Agg) => number) => aggs.reduce((s, a) => s + f(a), 0)
  const sellInQty = sum((a) => a.sellInQty)
  const sellThruQty = sum((a) => a.sellThruQty)
  const net: OverviewNet = {
    sellInUSD: sum((a) => a.sellInUSD),
    sellThruQty,
    sellInQty,
    sellThruRate: sellInQty > 0 ? sellThruQty / sellInQty : null,
    doorCount: sum((a) => a.doorCount),
    scoredCount: sum((a) => a.scoredCount),
    tierMix: { Ultra: sum((a) => a.tierMix.Ultra), Pro: sum((a) => a.tierMix.Pro), Standard: sum((a) => a.tierMix.Standard) },
    needsAttention: aggs.flatMap((a) => a.needsAttention).sort((x, y) => (x.composite ?? -1) - (y.composite ?? -1)),
  }
  const ids = new Set(regions.map((r) => r.id))
  const ranked = db.stores
    .filter((s) => ids.has(s.regionId))
    .map((s) => ({ s, v: db.sales?.[s.retailerId]?.sellInUSD ?? 0 }))
    .filter((x) => x.v > 0)
    .sort((a, b) => b.v - a.v)
  return { regionRows, net, ranked }
}

// Sum per-store sell-through/in by model family across a scope (for the
// scope-level Sell-Through panels: NorAm = all regions, market = one country,
// region = a single region). Rolls up byCategory/byCategoryIn (units by model
// line) plus byLineRev (sell-in $ by line) and byTier (units + $ by category
// group/tier) so the by-Tier and Revenue panels work at every scope.
export function scopeSales(db: Db, regions: Region[]): SalesSummary {
  const ids = new Set(regions.map((r) => r.id))
  const retailerIds = new Set(db.stores.filter((s) => ids.has(s.regionId)).map((s) => s.retailerId))
  const out: SalesSummary = {
    sellInUSD: 0, sellInQty: 0, sellThruQty: 0,
    byCategory: {}, byCategoryIn: {}, byLineRev: {}, byTier: {},
  }
  for (const rid of retailerIds) {
    const s = db.sales?.[rid]
    if (!s) continue
    out.sellInUSD += s.sellInUSD
    out.sellInQty += s.sellInQty
    out.sellThruQty += s.sellThruQty
    for (const [k, v] of Object.entries(s.byCategory ?? {})) out.byCategory![k] = (out.byCategory![k] ?? 0) + v
    for (const [k, v] of Object.entries(s.byCategoryIn ?? {})) out.byCategoryIn![k] = (out.byCategoryIn![k] ?? 0) + v
    for (const [k, v] of Object.entries(s.byLineRev ?? {})) out.byLineRev![k] = (out.byLineRev![k] ?? 0) + v
    for (const [group, tiers] of Object.entries(s.byTier ?? {})) {
      const g = (out.byTier![group] ??= {})
      for (const [tier, c] of Object.entries(tiers)) {
        const cell = (g[tier] ??= { in: 0, thru: 0, rev: 0 })
        cell.in += c.in
        cell.thru += c.thru
        cell.rev += c.rev
      }
    }
  }
  return out
}

// Equipment retains its own compact scope summaries; detailed hierarchy is lazy-loaded.
export function scopeEquipmentSales(db: Db, regions: Region[]): SalesSummary {
  if (regions.length === db.regions.length) return db.equipmentSalesAggregate ?? { sellInUSD: 0, sellInQty: 0, sellThruQty: 0 }
  const countries = new Set(regions.map((r) => r.country))
  if (countries.size === 1) {
    const country = [...countries][0]
    const countrySummary = db.equipmentSales?.[`country:${country}`]
    if (countrySummary) return countrySummary
  }
  if (regions.length === 1) return db.equipmentSales?.[`region:${regions[0].id}`] ?? { sellInUSD: 0, sellInQty: 0, sellThruQty: 0 }
  const regionIds = new Set(regions.map((r) => r.id))
  const retailerIds = new Set(db.stores.filter((s) => regionIds.has(s.regionId)).map((s) => s.retailerId))
  const out: SalesSummary = { sellInUSD: 0, sellInQty: 0, sellThruQty: 0 }
  for (const id of retailerIds) { const s = db.equipmentSales?.[id]; if (s) { out.sellInUSD += s.sellInUSD; out.sellInQty += s.sellInQty; out.sellThruQty += s.sellThruQty } }
  return out
}
