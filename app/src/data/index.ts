// Static fixtures emitted by generate_data.py (canonical synthetic roster).
// These seed the persisted store on first load; thereafter the app reads/writes
// the localStorage-backed copy so edits and new audits survive a refresh.
import market from './market.json'
import regions from './regions.json'
import territories from './territories.json'
import retailers from './retailers.json'
import stores from './stores.json'
import audits from './audits.json'
import config from './scoringConfig.json'
import type {
  Market, Region, Territory, Retailer, Store, Audit, ScoringConfig, SalesSummary,
} from '@/types'

/** Data-freshness stamp written by the intake pipeline to
 *  data/secured/data_freshness.json. Optional — absent on older data sets. */
export interface DataFreshness {
  version?: string
  generatedAt?: string
  latestMonth?: string | null
  pullDate?: string | null
  mixedPullDates?: boolean
  mixedLatestMonths?: boolean
  domains?: {
    domain: string
    label: string
    latestMonth?: string | null
    monthCount?: number
    firstMonth?: string | null
    sources?: { file: string; pullDate?: string | null; pullDateSource?: string; fileCreated?: string; markets?: string[] }[]
  }[]
}

export interface Db {
  market: Market
  regions: Region[]
  territories: Territory[]
  retailers: Retailer[]
  stores: Store[]
  audits: Audit[]
  config: ScoringConfig
  meta?: { source: 'sample' | 'local'; loadedAt?: string }
  sales?: Record<string, SalesSummary>
  salesAggregate?: SalesSummary
  salesMonths?: string[]
  // Equipment remains an independently refreshed feed; never merge it into Bikes sales.
  equipmentSales?: Record<string, SalesSummary>
  equipmentSalesAggregate?: SalesSummary
  equipmentSalesMonths?: string[]
  // Data-freshness stamp written by the intake pipeline (data/secured/data_freshness.json).
  // Optional: absent on older data sets, in which case the header shows no claim.
  freshness?: DataFreshness
}

export const seedDb: Db = {
  market: market as Market,
  regions: regions as Region[],
  territories: territories as Territory[],
  retailers: retailers as Retailer[],
  stores: stores as Store[],
  audits: audits as unknown as Audit[],
  config: config as ScoringConfig,
}

export const SEED_VERSION = 'py27-v1'
