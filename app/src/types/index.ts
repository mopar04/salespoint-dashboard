// Domain model — generalized from the predecessor's Store+Audit to the network.
// Hierarchy: Market -> Region -> Territory (rep) -> Retailer -> Store (door, leaf).

export type Tier = 'Ultra' | 'Pro' | 'Standard'
export type CriterionValue = 1 | 5 | 10 | null
export type EvidenceKind = 'photo' | 'video' | 'audio' | 'text'

// BDM-entered/system-verified reference data. This is never inferred from
// observational scores and an official tier is never awarded by a calculation.
export interface FloorshareEvidence {
  category: string
  specializedShare: string
  source: string
  evidence: string
}

export interface AccountKnowledgeBaseline {
  officialTier: Tier
  tierSource: string
  tierVerifiedDate: string
  lastPresenceScore: string
  lastPresenceRate: string
  premiumBikeStatus: string
  premiumEquipmentStatus: string
  premiumMixBike: string
  premiumMixTires: string
  premiumMixWheels: string
  premiumMixShoes: string
  premiumMixHelmets: string
  premiumMixSaddles: string
  bookingStatus: string
  bookingMilestone: string
  creditGoodStanding: string
  directDebit: string
  sConnectFreshness: string
  educationTurboCertification: string
  npiSWorksDemos: string
  floorshareEvidence?: FloorshareEvidence[]
  detailedBrandMatrixStatus?: 'not_started' | 'attach_ready' | 'attached_or_imported'
  historicalNotes: string
}

export interface CriterionProvenance {
  input: 'manual' | 'ai_suggestion'
  aiBaseline: CriterionValue
  finalScore: CriterionValue
  overrideFlag: boolean
  overrideReason: string
}

export interface Market {
  id: string
  name: string
  countries: string[]
}

export interface Region {
  id: string
  name: string
  country: string
  marketId: string
  leader?: { name: string; email: string }
}

export interface Territory {
  id: string
  code: string
  regionId: string
  rep: { name: string; email: string }
  location?: string
}

export interface Retailer {
  id: string
  name: string
  territoryId: string
  accountNumber: string
  creditGood: boolean
  directDebit: boolean
  accountEmail?: string // rep-maintained; stored durably in retailer-overrides.json
}

export interface Store {
  id: string
  retailerId: string
  regionId: string
  territoryId: string
  name: string
  address: string | null
  city: string
  state: string
  country: string
  demographics: { marketPopulation: number; medianIncome: number } | null
  floorPlanUrl: string | null
  status: string
}

export type AuditStatus = 'final' | 'under_appeal' | 'amended' | 'upheld'

export interface Appeal {
  date: string
  retailerResponse: string
  repComments: string
  photos: string[] // filenames; bytes live in audit-photos.json
  outcome?: 'amended' | 'upheld'
  reviewedBy?: string
  reviewedDate?: string
}

export interface Audit {
  id: string
  storeId: string
  date: string
  auditor: string
  criterionScores: Record<string, CriterionValue>
  notes: string
  categoryNotes?: Record<string, string> // per-category notes (round-trips on edit)
  baseline?: AccountKnowledgeBaseline // BDM-known / system-verified; never score-derived
  criterionProvenance?: Record<string, CriterionProvenance>
  photos: { pillar: string; url: string }[]
  status?: AuditStatus
  appeal?: Appeal
  updatedAt?: string
  edits?: { at: string; editor: string }[]
}

// ---- Real sales feed (sell-in / sell-through) ----
// One cell of the by-tier breakdown: sell-in units, sell-through units, sell-in $.
export interface TierCell {
  in: number
  thru: number
  rev: number
}

export interface SalesSummary {
  sellInUSD: number
  sellInQty: number
  sellThruQty: number
  sellInUSDByMonth?: number[]
  sellInQtyByMonth?: number[]
  sellThruByMonth?: number[]
  byCategory?: Record<string, number>
  byCategoryIn?: Record<string, number>
  // Trailing-12-month sell-in revenue ($) keyed by model line (Item Category Map,
  // same key space as byCategory / byCategoryIn). Drives the Sell-In Revenue by
  // Model Line panel (Standard vs Premium split via isPremiumFamily).
  byLineRev?: Record<string, number>
  // Trailing-12-month breakdown by category group ("Performance" | "Turbo Active"
  // | "Fitness") -> tier label -> { in, thru, rev }. Drives the by-Tier panels.
  byTier?: Record<string, Record<string, TierCell>>
}

// ---- Scoring config (workbook-canonical) ----
export interface Criterion {
  id: string
  name: string
  weight: number
  gate: boolean
  anchors: { '1': string; '5': string; '10': string }
}
export interface Category {
  id: string
  name: string
  weight: number
  blurb: string
  criteria: Criterion[]
}
export interface ScoringConfig {
  programYear: string
  title: string
  tiers: { ultra: number; pro: number }
  premiumBikeCutoff: number
  mixBands: { ultra: number; pro: number }
  bookingClose: string
  presenceRebate: { fullAt: number; zeroAt: number; maxPct: number }
  eligibilityFloor: string[]
  scale: Record<string, string>
  categories: Category[]
}

// ---- Computed ----
export interface CategoryResult {
  categoryId: string
  name: string
  weight: number
  score: number | null // 1-10
}
export interface ScoreResult {
  composite: number | null // 1-10
  tier: Tier
  categories: CategoryResult[]
  eligible: boolean
  failedGates: string[] // criterion names that block Ultra
  ultraBlocked: boolean
}
