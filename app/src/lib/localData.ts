// Local-first V1 record repository. Legacy audits.json/audit-photos.json are read
// only as compatibility fallback; all new audit/evidence writes use Operational Records.
import { seedDb, type Db, type DataFreshness } from '@/data'
import { platform } from '@/lib/platform'
import type { Region, Territory, Retailer, Store, SalesSummary, Audit, EvidenceKind } from '@/types'

interface RosterFile { market?: Db['market']; regions: Region[]; territories: Territory[] }
interface SalesFile { meta?: { months?: string[] }; regions?: Region[]; territories?: Territory[]; retailers?: Retailer[]; stores?: Store[]; audits?: Db['audits']; sales?: Record<string, SalesSummary>; aggregate?: SalesSummary }
interface EquipmentIndexFile { meta?: { months?: string[] }; summaries?: Record<string, SalesSummary> }
export type { DataFreshness }
export interface RecordHierarchy { market: string; country: string; regionId: string; regionName: string; territoryId: string; territoryCode: string; retailerId: string; retailerName: string }
export interface PhotoFile { name: string; dataUrl?: string; url?: string; file?: File; kind?: EvidenceKind; mime?: string }
export interface PhotoEntry { audit: PhotoFile[]; appeal: PhotoFile[] }

const fetchJson = <T>(path: string) => platform().dataSource.readJson<T>(path)
function clone<T>(x: T): T { return JSON.parse(JSON.stringify(x)) as T }
function applyRoster(seed: Db, roster: RosterFile): Db {
  const db = clone(seed); if (roster.market) db.market = roster.market; db.regions = roster.regions; db.territories = roster.territories
  const synthTerrRegion = new Map(seed.territories.map((t) => [t.id, t.regionId])); const realByRegion = new Map<string, string[]>()
  for (const t of roster.territories) realByRegion.set(t.regionId, [...(realByRegion.get(t.regionId) ?? []), t.id])
  const counters = new Map<string, number>(); const retailerNewTerr = new Map<string, string>()
  for (const r of db.retailers) { const region = synthTerrRegion.get(r.territoryId); const pool = region ? realByRegion.get(region) : undefined; if (!region || !pool?.length) continue; const regionId: string = region; const i = (counters.get(regionId) ?? 0) % pool.length; counters.set(regionId, i + 1); r.territoryId = pool[i]; retailerNewTerr.set(r.id, pool[i]) }
  for (const s of db.stores) { const territoryId = retailerNewTerr.get(s.retailerId); if (territoryId) s.territoryId = territoryId }
  return db
}
function applySales(db: Db, sales: SalesFile): Db { const out = clone(db); if (sales.regions) { const ids = new Set(out.regions.map((r) => r.id)); out.regions = [...out.regions, ...sales.regions.filter((r) => !ids.has(r.id))] }; if (sales.territories) { const ids = new Set(out.territories.map((t) => t.id)); out.territories = [...out.territories, ...sales.territories.filter((t) => !ids.has(t.id))] }; if (sales.retailers) out.retailers = sales.retailers; if (sales.stores) out.stores = sales.stores; if (sales.audits) out.audits = sales.audits; if (sales.sales) out.sales = sales.sales; if (sales.aggregate) out.salesAggregate = sales.aggregate; if (sales.meta?.months) out.salesMonths = sales.meta.months; return out }
function hierarchyFor(db: Db, audit: Audit): RecordHierarchy | null {
  const store = db.stores.find((item) => item.id === audit.storeId); const retailer = db.retailers.find((item) => item.id === store?.retailerId); const territory = db.territories.find((item) => item.id === (store?.territoryId ?? retailer?.territoryId)); const region = db.regions.find((item) => item.id === (store?.regionId ?? territory?.regionId));
  if (!store || !retailer || !territory || !region) return null
  return { market: db.market.id, country: region.country, regionId: region.id, regionName: region.name, territoryId: territory.id, territoryCode: territory.code, retailerId: retailer.id, retailerName: retailer.name }
}

export async function loadLocalData(): Promise<Db | null> {
  const roster = await fetchJson<RosterFile>('roster.json'); if (!roster?.regions || !roster.territories) return null
  let db = applyRoster(seedDb, roster); const sales = await fetchJson<SalesFile>('sales.json'); if (sales) db = applySales(db, sales)
  const equipment = await fetchJson<EquipmentIndexFile>('equipment/index.json'); if (equipment?.summaries) db = { ...db, equipmentSales: equipment.summaries, equipmentSalesAggregate: equipment.summaries.network, equipmentSalesMonths: equipment.meta?.months }
  const records = await platform().dataSource.listAudits(); if (records?.length) db.audits = records; else { const legacy = await fetchJson<Audit[]>('audits.json'); if (legacy) db.audits = legacy }
  const overrides = await fetchJson<Record<string, Partial<Retailer>>>('retailer-overrides.json'); if (overrides) db.retailers = db.retailers.map((r) => overrides[r.id] ? { ...r, ...overrides[r.id] } : r)
  const freshness = await fetchJson<DataFreshness>('data_freshness.json'); if (freshness) db.freshness = freshness
  db.meta = { source: 'local', loadedAt: new Date().toISOString() }; return db
}

export async function saveAuditRecord(db: Db, audit: Audit): Promise<boolean> { const hierarchy = hierarchyFor(db, audit); if (!hierarchy) return false; return platform().dataSource.saveAudit(audit, hierarchy) }
export async function deleteAuditRecord(id: string): Promise<boolean> { return platform().dataSource.deleteAudit(id) }
export async function storeEvidence(db: Db, audit: Audit, file: File, bucket: 'audit' | 'appeal'): Promise<PhotoFile | null> {
  const hierarchy = hierarchyFor(db, audit); if (!hierarchy) return null
  return platform().dataSource.saveEvidence({ auditId: audit.id, hierarchy, bucket }, file)
}
export async function loadPhotos(auditId: string): Promise<PhotoEntry> { const granular = await platform().dataSource.loadEvidence(auditId); if (granular) return granular; const old = await fetchJson<Record<string, PhotoEntry>>('audit-photos.json'); return old?.[auditId] ?? { audit: [], appeal: [] } }
// Compatibility exports retained for components not yet calling storeEvidence directly.
export async function saveAudits(_audits: Audit[]): Promise<boolean> { return true }
export async function savePhotos(_auditId: string, _entry: PhotoEntry): Promise<boolean> { return true }
export async function saveRetailerOverride(retailerId: string, fields: Partial<Retailer>): Promise<boolean> { const all = (await fetchJson<Record<string, Partial<Retailer>>>('retailer-overrides.json')) ?? {}; all[retailerId] = { ...all[retailerId], ...fields }; return platform().dataSource.writeJson('retailer-overrides.json', all) }
