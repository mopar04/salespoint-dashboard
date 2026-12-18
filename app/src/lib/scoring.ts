// PY27 master-scorecard review engine.
// The composite is a BDM review recommendation only. The verified baseline
// remains the sole source of an official Tailwind tier.
import type { ScoringConfig, ScoreResult, CategoryResult, Tier, CriterionValue } from '@/types'

export function tierFromComposite(_composite: number | null, _config: ScoringConfig): Tier {
  // Retained for compatibility. Tier award is intentionally not automated.
  return 'Standard'
}

export function computeScore(
  scores: Record<string, CriterionValue>,
  config: ScoringConfig,
  eligible: boolean,
  officialTier: Tier = 'Standard',
): ScoreResult {
  const categories: CategoryResult[] = []
  const failedGates: string[] = []
  let compositeNumerator = 0
  let scoredCategoryWeight = 0

  for (const category of config.categories) {
    let categoryNumerator = 0
    let criterionWeight = 0
    for (const criterion of category.criteria) {
      const value = scores[criterion.id]
      if (value === 1 || value === 5 || value === 10) {
        categoryNumerator += value * criterion.weight
        criterionWeight += criterion.weight
      }
      if (criterion.gate && value !== 10) failedGates.push(criterion.name)
    }
    const score = criterionWeight > 0 ? +(categoryNumerator / criterionWeight).toFixed(2) : null
    categories.push({ categoryId: category.id, name: category.name, weight: category.weight, score })
    if (score !== null) {
      compositeNumerator += score * category.weight
      scoredCategoryWeight += category.weight
    }
  }

  return {
    // Renormalized while incomplete so field reviewers can see a provisional
    // recommendation; coverage is displayed separately and must be verified.
    composite: scoredCategoryWeight > 0 ? +(compositeNumerator / scoredCategoryWeight).toFixed(2) : null,
    tier: officialTier,
    categories,
    eligible,
    failedGates,
    ultraBlocked: failedGates.length > 0 || !eligible,
  }
}
