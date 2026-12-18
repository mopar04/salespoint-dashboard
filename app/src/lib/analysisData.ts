// Retailer analysis packs produced by the Data Intake Studio pipeline.
//
// Shape mirrors the equipment feed: a compact index loaded up front, plus
// per-retailer detail packs fetched lazily on demand. A network of ~1,800
// retailers x 2 domains is far too much to load eagerly.
//
// Every number here is computed deterministically upstream — this module only
// fetches and caches. It never derives figures of its own, so what the page
// shows always matches what the pipeline reconciled.

export type Domain = 'B' | 'E'

export interface AnalysisIndexRow {
  account: string
  retailer: string
  domain: Domain
  ttmRevenue: number
  revenueYoYPct: number | null
  ttmSellThroughUnits: number
  currentOnHandUnits: number
  estMonthsOfSupply: number | null
  activeModels: number
  excessUnits: number
  stagnantUnits: number
}

export interface AnalysisIndex {
  version?: string
  generatedAt?: string
  retailers: AnalysisIndexRow[]
  scopes?: (AnalysisIndexRow & { scopeKind?: string; retailerCount?: number })[]
}

export interface Kpis {
  ttmRevenue: number
  lifetimeRevenue: number
  ttmSellInUnits: number
  ttmSellThroughUnits: number
  avgSellInValuePerUnit: number | null
  currentOnHandUnits: number
  onHandAsOf: string | null
  estMonthsOfSupply: number | null
  activeModels: number
  newModels: number
  exitedModels: number
  sellThroughRate3mo: number | null
  sellThroughRate6mo: number | null
  sellThroughRate12mo: number | null
  comparePeriodMonths: number
  compareIsFullYear: boolean
  compareSeasonallyComparable: boolean
  compareLabel: string
  compareShortLabel: string
  compareCurrentRevenue: number
  comparePriorRevenue: number
  revenueYoYPct: number | null
  compareCurrentSellInUnits: number
  comparePriorSellInUnits: number
  sellInUnitsYoYPct: number | null
  compareCurrentSellThroughUnits: number
  comparePriorSellThroughUnits: number
  sellThroughYoYPct: number | null
}

export interface CategoryRow {
  category: string
  ttmRevenue: number
  comparePriorRevenue: number
  revenueYoYPct: number | null
  ttmSellThroughUnits: number
  sellThroughYoYPct: number | null
  revenueSharePct: number
  onHandUnits: number
  estMonthsOfSupply: number | null
}

export interface FamilyRow {
  family: string
  ttmSellThroughUnits: number
  sellThroughYoYPct: number | null
  onHandUnits: number
  ttmRevenue: number
  estMonthsOfSupply: number | null
  bucket: string | null
  modelCount: number
  stockedModelCount: number
  highRiskModels: number
  highRiskUnits: number
}

export interface ModelRow {
  model: string
  category: string
  family: string
  ttmRevenue: number
  ttmSellThroughUnits: number
  sellThroughYoYPct: number | null
  onHandUnits: number
  estMonthsOfSupply: number | null
  bucket: string | null
}

export interface TrendPoint {
  month: string
  revenue: number
  sellInUnits: number
  sellThroughUnits: number
  partial: boolean
  /** Sell-in revenue split by internal family, non-zero entries only,
   *  ordered high to low. Absent on packs built before the taxonomy
   *  change, so always guard before reading. */
  byFamily?: Record<string, number>
  /** Sell-through units by the same families. */
  unitsByFamily?: Record<string, number>
}

export interface SeasonRow {
  month: string
  years: number
  avgSellThroughUnits: number
  values: number[]
  singleYearDriven: boolean
}

export interface NpiEventRef {
  date: string
  product: string
  category: string
  kind: string
  launchTier: number | null
  launchTierLabel: string | null
}

export interface NpiFlag {
  month: string
  sellThroughUnits: number
  vsAveragePct: number | null
  direction: 'spike' | 'trough'
  zScore: number
  candidateEvents: NpiEventRef[]
  note: string
}

export interface DistributionBand {
  band: string
  units: number
  holders: number
  unitSharePct: number
}

export interface Distribution {
  totalUnits: number
  holders: number
  bands: DistributionBand[]
  atRiskUnits?: number
  atRiskSharePct?: number
  top20PctHolderShare?: number
  worstHolders?: {
    retailer: string
    onHandUnits: number
    ttmSellThroughUnits: number
    estMonthsOfSupply: number | null
    band: string
  }[]
  note: string
}

export interface TransferHolder {
  retailer: string
  territory: string
  onHandUnits: number
  ttmSellThroughUnits: number
  estMonthsOfSupply: number | null
}

export interface TransferCandidate {
  model: string
  category: string
  movableUnits: number
  surplusHolders: TransferHolder[]
  shortHolders: TransferHolder[]
}

export interface Transfers {
  candidates: TransferCandidate[]
  candidateCount: number
  thresholds: { surplusOverMonths: number; demandUnderMonths: number; minSurplusUnits: number }
  note: string
}

export interface AnalysisPack {
  version: string
  generatedAt: string
  retailer: string
  account: string
  domain: Domain
  domainLabel: string
  months: string[]
  windows: {
    ttm: string[]
    prior: string[]
    partialExcluded: string[]
    compareCurrent: string[]
    comparePrior: string[]
    compareMonths: number
    compareIsFullYear: boolean
    compareSeasonallyComparable: boolean
    compareLabel: string
    compareShortLabel: string
  }
  kpis: Kpis
  categories: CategoryRow[]
  experienceMix: { family: string; ttmRevenue: number; sharePct: number; priorSharePct: number; revenueYoYPct: number | null }[]
  models: {
    qualifyingCount: number
    totalActive: number
    thresholds: { minTtmSellThroughUnits: number; minOnHandUnits: number; minTtmRevenue: number; note: string }
    winners: ModelRow[]
    watchList: ModelRow[]
    stagnant: ModelRow[]
    stagnantCount: number
    scatter?: ModelRow[]
    /** Layer 1 of the quadrant: one row per family (Item Category Map).
     *  Cover is computed from summed units, never averaged ratios. */
    families?: FamilyRow[]
    /** Layer 2: sub-models grouped by family, for drill-down. */
    scatterByFamily?: Record<string, ModelRow[]>
  }
  inventory: {
    buckets: { bucket: string; models: number; units: number; unitSharePct: number }[]
    definitions: Record<string, string>
    sensitivity: { sellThroughPerMonth3mo: number | null; sellThroughPerMonth6mo: number | null; sellThroughPerMonth12mo: number | null; note: string }
  }
  trend: TrendPoint[]
  seasonality: SeasonRow[]
  seasonalityMeta: { calendarYearsCovered: number; reliable: boolean; note: string }
  npiFlags: NpiFlag[]
  locations: { location: string; onHandUnits: number; ttmSellThroughUnits: number; sellThroughYoYPct: number | null; estMonthsOfSupply: number | null }[]
  methodology: Record<string, string>
  /** Present on territory/region/country/network rollups only. */
  scopeKind?: 'retailer' | 'territory' | 'region' | 'country' | 'network'
  retailerCount?: number
  distribution?: Distribution
  /** Territory and region only — moving stock further afield is impractical. */
  transfers?: Transfers
}

async function fetchJson<T>(url: string): Promise<T | null> {
  try {
    const res = await fetch(url, { cache: 'no-store' })
    if (!res.ok) return null
    const text = await res.text()
    return text.trim() ? (JSON.parse(text) as T) : null
  } catch {
    return null
  }
}

let indexPromise: Promise<AnalysisIndex | null> | null = null
const packCache = new Map<string, AnalysisPack | null>()

/** The compact index for every retailer, loaded once and shared. */
export function loadAnalysisIndex(): Promise<AnalysisIndex | null> {
  if (!indexPromise) indexPromise = fetchJson<AnalysisIndex>('/local/analysis/index.json')
  return indexPromise
}

/** One retailer's pack for one domain. Cached, including misses, so a
 *  retailer with no pack doesn't refetch on every tab switch. */
export async function loadAnalysisPack(domain: Domain, account: string): Promise<AnalysisPack | null> {
  const key = `${domain}-${account}`
  if (packCache.has(key)) return packCache.get(key) ?? null
  const pack = await fetchJson<AnalysisPack>(`/local/analysis/details/${key}.json`)
  packCache.set(key, pack)
  return pack
}

const quadCache = new Map<string, unknown>()

export interface QuadrantIndex {
  keys: string[]
  hierarchyMapped: number
  hierarchyNote: string | null
  territoryKeys: string[]
  regionKeys: string[]
  markets: string[]
  generatedAt: string
}

let quadIndex: QuadrantIndex | null | undefined

/** The manifest of every quadrant payload the last refresh wrote.
 *
 *  Fetched once. It exists so a page that finds nothing can say what IS
 *  available rather than failing silently — the failure mode that made this
 *  take days to diagnose.
 */
export async function loadQuadrantIndex(): Promise<QuadrantIndex | null> {
  if (quadIndex === undefined) {
    quadIndex = await fetchJson<QuadrantIndex>(
      '/local/analysis/quadrant/_index.json')
  }
  return quadIndex ?? null
}

/** Territory numbers embedded in a scope key, as strings.
 *
 *  "ca-e-11-21-26" -> ["11","21","26"];  "T11, 21, 26" -> same;
 *  "CA-11" -> ["11"]. Leading zeros are dropped so "US-05" and "T5" agree.
 */
function territoryNumbers(key: string): string[] {
  return (key.match(/\d+/g) ?? []).map((n) => String(parseInt(n, 10)))
}

/** Filename-safe scope key.
 *
 *  Must mirror `_safe_key` in the pipeline exactly. Territory codes carry
 *  commas and spaces ("T11, 21, 26"); writer and reader run the same
 *  transform so the two can never disagree about a filename.
 */
function safeScopeKey(value: string): string {
  return value
    .trim()
    .replace(/[^A-Za-z0-9\-_]/g, '_')
    .replace(/_+/g, '_')
    .replace(/^_+|_+$/g, '')
}

/** Load a Growth vs Premiumization payload.
 *
 * One file per (scope x level x lens). Both lenses are precomputed by the
 * pipeline rather than derived here: the classification needs the price list
 * and the tier rules, and recomputing it in the browser would risk the two
 * surfaces disagreeing about what "premium" means.
 */
/* Generic in the payload type on purpose. The chart component owns the
 * detailed entity shape; restating it here would give us two definitions
 * free to drift apart, and this layer only needs to fetch and cache. */
export async function loadQuadrant<T extends object>(
  scopeKey: string | string[],
  level: 'territory' | 'retailer',
  lens: 'lens1' | 'lens2',
  focusAccount?: string,
): Promise<T | null> {
  // Several candidate keys may be offered — a territory can be known by its
  // roster id on one page and its code on another, and the pipeline writes
  // both. The first that resolves wins; a miss is not an error.
  const candidates = (Array.isArray(scopeKey) ? scopeKey : [scopeKey])
    .filter(Boolean).map(safeScopeKey)
  const cacheKey = `${candidates.join('|')}-${level}-${lens}`
  if (!quadCache.has(cacheKey)) {
    let found: T | null = null
    for (const c of candidates) {
      if (!c) continue
      found = await fetchJson<T>(
        `/local/analysis/quadrant/${c}-${level}-${lens}.json`)
      if (found) break
    }
    // Nothing matched by name. Fall back to the manifest and match on the
    // TERRITORY NUMBERS in the key, which survive the difference between a
    // roster id ("ca-e-11-21-26"), a display code ("T11, 21, 26") and an
    // export code ("CA-11"). Without this the three forms never meet.
    if (!found) {
      const idx = await loadQuadrantIndex()
      const wanted = new Set(candidates.flatMap(territoryNumbers))
      if (idx && wanted.size) {
        const suffix = `-${level}-${lens}`
        // Prefer the FULLEST match. A page covering territories 11, 21 and 26
        // must not settle for a payload holding only 11 — that would plot a
        // third of the book and compute its divider from a third of the
        // revenue, which reads as a real answer and is not one.
        let match: string | undefined
        let bestCover = 0
        for (const k of idx.keys) {
          if (!k.endsWith(suffix)) continue
          // Strip the suffix before reading numbers: "lens1" and "lens2"
          // otherwise contribute a digit of their own and nothing matches.
          const nums = territoryNumbers(k.slice(0, -suffix.length))
          if (!nums.length || !nums.every((n) => wanted.has(n))) continue
          if (nums.length > bestCover) {
            bestCover = nums.length
            match = k
          }
        }
        if (match) {
          found = await fetchJson<T>(`/local/analysis/quadrant/${match}.json`)
        }
      }
    }
    quadCache.set(cacheKey, found)
  }
  const data = quadCache.get(cacheKey) as T | null
  if (!data) return null
  // The focus account is a view concern, not a property of the stored file:
  // one peer-set payload serves every retailer in it.
  return focusAccount ? { ...data, focusAccount } : data
}

/** Resolve the analysis-pack key for a retailer.
 *
 * The dashboard roster carries `accountNumber` directly — that is the same
 * key the equipment feed builder joins on, so it is authoritative. Some
 * sources instead embed the number at the end of the display name
 * ("EXAMPLE CYCLES - 9000001"), which is the fallback.
 *
 * Non-digits are stripped because account numbers appear with and without
 * separators depending on the export.
 */
export function accountForRetailer(
  retailer: { accountNumber?: string | null; name?: string | null } | null | undefined,
): string | null {
  const direct = String(retailer?.accountNumber ?? '').replace(/\D/g, '')
  if (direct) return direct
  const m = /-\s*(\d+)\s*$/.exec(retailer?.name ?? '')
  return m ? m[1] : null
}
