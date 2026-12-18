// Roll-up selectors. Equal-weight at every level (swappable to size-weighted
// later via a weight accessor). Headline composite rolls up hierarchically:
//   Retailer = avg(doors) · Territory = avg(retailers) · Region = avg(territories) · Network = avg(regions)
// Tier-mix and needs-attention are counted at the leaf (door) level within scope.
import type { Db } from '@/data'
import type { Audit, Store, Tier, ScoreResult } from '@/types'
import { computeScore, tierFromComposite } from './scoring'

export interface Agg {
  composite: number | null
  tier: Tier
  doorCount: number
  scoredCount: number
  tierMix: Record<Tier, number>
  needsAttention: AttentionItem[]
  sellInUSD: number
  sellThruQty: number
  sellInQty: number
  sellThruRate: number | null
}

export interface AttentionItem {
  storeId: string
  storeName: string
  reason: string
  composite: number | null
}

const avg = (xs: number[]): number | null =>
  xs.length ? +(xs.reduce((a, b) => a + b, 0) / xs.length).toFixed(2) : null

export function latestAudit(db: Db, storeId: string): Audit | null {
  const list = db.audits
    .filter((a) => a.storeId === storeId)
    .sort((a, b) => b.date.localeCompare(a.date))
  return list[0] ?? null
}

export function storeResult(db: Db, store: Store): ScoreResult | null {
  const la = latestAudit(db, store.id)
  if (!la) return null
  const retailer = db.retailers.find((r) => r.id === store.retailerId)
  const eligible = !!retailer && retailer.creditGood && retailer.directDebit
  return computeScore(la.criterionScores, db.config, eligible, la.baseline?.officialTier ?? 'Standard')
}

// ---- scope helpers ----
export const storesOfRetailer = (db: Db, retailerId: string) =>
  db.stores.filter((s) => s.retailerId === retailerId)
export const retailersOfTerritory = (db: Db, territoryId: string) =>
  db.retailers.filter((r) => r.territoryId === territoryId)
export const territoriesOfRegion = (db: Db, regionId: string) =>
  db.territories.filter((t) => t.regionId === regionId)

function attentionFor(db: Db, store: Store, res: ScoreResult | null): AttentionItem | null {
  const proFloor = db.config.tiers.pro
  if (!res) return { storeId: store.id, storeName: store.name, reason: 'No audit on file', composite: null }
  if (!res.eligible)
    return { storeId: store.id, storeName: store.name, reason: 'Eligibility floor not met', composite: res.composite }
  if (res.composite !== null && res.composite < proFloor)
    return { storeId: store.id, storeName: store.name, reason: `At risk — below Pro floor (${proFloor.toFixed(1)})`, composite: res.composite }
  if (res.composite !== null && res.composite >= db.config.tiers.ultra && res.ultraBlocked)
    return { storeId: store.id, storeName: store.name, reason: 'Ultra score, blocked by a gate', composite: res.composite }
  return null
}

function aggFromStores(db: Db, stores: Store[], composites: number[]): Agg {
  const tierMix: Record<Tier, number> = { Ultra: 0, Pro: 0, Standard: 0 }
  const needsAttention: AttentionItem[] = []
  let scored = 0
  for (const s of stores) {
    const res = storeResult(db, s)
    if (res && res.composite !== null) {
      scored++
      tierMix[res.tier]++
    }
    const a = attentionFor(db, s, res)
    if (a) needsAttention.push(a)
  }
  // Sell-in / sell-through roll up by unique retailer in scope.
  let sellInUSD = 0, sellThruQty = 0, sellInQty = 0
  if (db.sales) {
    for (const rid of new Set(stores.map((s) => s.retailerId))) {
      const sm = db.sales[rid]
      if (sm) {
        sellInUSD += sm.sellInUSD ?? 0
        sellThruQty += sm.sellThruQty ?? 0
        sellInQty += sm.sellInQty ?? 0
      }
    }
  }
  const composite = avg(composites)
  return {
    composite,
    tier: tierFromComposite(composite, db.config),
    doorCount: stores.length,
    scoredCount: scored,
    tierMix,
    needsAttention: needsAttention.sort((a, b) => (a.composite ?? -1) - (b.composite ?? -1)),
    sellInUSD,
    sellThruQty,
    sellInQty,
    sellThruRate: sellInQty > 0 ? sellThruQty / sellInQty : null,
  }
}

export function retailerAgg(db: Db, retailerId: string): Agg {
  const stores = storesOfRetailer(db, retailerId)
  const comps = stores
    .map((s) => storeResult(db, s)?.composite)
    .filter((c): c is number => c != null)
  return aggFromStores(db, stores, comps)
}

export function territoryAgg(db: Db, territoryId: string): Agg {
  const retailers = retailersOfTerritory(db, territoryId)
  const comps = retailers
    .map((r) => retailerAgg(db, r.id).composite)
    .filter((c): c is number => c != null)
  const stores = retailers.flatMap((r) => storesOfRetailer(db, r.id))
  return { ...aggFromStores(db, stores, comps) }
}

export function regionAgg(db: Db, regionId: string): Agg {
  const terrs = territoriesOfRegion(db, regionId)
  const comps = terrs
    .map((t) => territoryAgg(db, t.id).composite)
    .filter((c): c is number => c != null)
  const stores = db.stores.filter((s) => s.regionId === regionId)
  return { ...aggFromStores(db, stores, comps) }
}

export function networkAgg(db: Db): Agg {
  const comps = db.regions
    .map((r) => regionAgg(db, r.id).composite)
    .filter((c): c is number => c != null)
  return { ...aggFromStores(db, db.stores, comps) }
}
