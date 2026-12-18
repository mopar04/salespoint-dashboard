import { computeScore } from '@/lib/scoring'
import type { CriterionValue, ScoringConfig, ScoreResult, Tier } from '@/types'

export interface ElevationLever {
  id: string
  name: string
  categoryName: string
  current: CriterionValue
  target: 10
  impact: number
  gate: boolean
  anchor10: string
}

export interface ElevationGate {
  id: string
  name: string
  categoryName: string
  current: CriterionValue
  anchor10: string
}

export interface ElevationPlan {
  composite: number | null
  target: Tier
  targetFloor: number
  delta: number | null
  scoreThresholdMet: boolean
  gateCount: number
  gates: ElevationGate[]
  levers: ElevationLever[]
  eligible: boolean
}

/**
 * The action plan deliberately simulates each criterion at its workbook 10-anchor
 * through the production score engine. This preserves the engine's scored-item
 * renormalization and makes each impact a true weighted-composite delta.
 */
export function buildElevationPlan(
  config: ScoringConfig,
  scores: Record<string, CriterionValue>,
  eligible: boolean,
  officialTier: Tier = 'Standard',
): ElevationPlan {
  const result: ScoreResult = computeScore(scores, config, eligible, officialTier)
  const composite = result.composite
  const allCriteria = config.categories.flatMap((category) => category.criteria.map((criterion) => ({ category, criterion })))
  const gates = allCriteria
    .filter(({ criterion }) => criterion.gate && scores[criterion.id] !== 10)
    .map(({ category, criterion }) => ({
      id: criterion.id,
      name: criterion.name,
      categoryName: category.name,
      current: scores[criterion.id] ?? null,
      anchor10: criterion.anchors['10'],
    }))

  const qualifiesForUltraRecommendation = composite !== null && composite >= config.tiers.ultra && gates.length === 0 && eligible
  const target: Tier = qualifiesForUltraRecommendation ? 'Ultra' : composite !== null && composite >= config.tiers.pro ? 'Ultra' : 'Pro'
  const targetFloor = target === 'Ultra' ? config.tiers.ultra : config.tiers.pro
  const delta = composite === null ? null : Math.max(0, +(targetFloor - composite).toFixed(2))

  const levers = allCriteria
    .filter(({ criterion }) => scores[criterion.id] !== 10)
    .map(({ category, criterion }) => {
      const next = computeScore({ ...scores, [criterion.id]: 10 }, config, eligible, officialTier).composite
      return {
        id: criterion.id,
        name: criterion.name,
        categoryName: category.name,
        current: scores[criterion.id] ?? null,
        target: 10 as const,
        impact: composite !== null && next !== null ? +(next - composite).toFixed(2) : 0,
        gate: criterion.gate,
        anchor10: criterion.anchors['10'],
      }
    })
    .sort((a, b) => b.impact - a.impact || Number(b.gate) - Number(a.gate) || a.name.localeCompare(b.name))

  return { composite, target, targetFloor, delta, scoreThresholdMet: composite !== null && composite >= targetFloor, gateCount: gates.length, gates, levers, eligible }
}

export function currentScoreLabel(value: CriterionValue): string {
  return value === null ? 'Not scored' : String(value)
}
