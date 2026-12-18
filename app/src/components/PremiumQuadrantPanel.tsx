// Page-level wrapper for the Growth vs Premiumization quadrant.
//
// Two surfaces, one chart:
//   * Network Dashboard (market / region / territory) — plots territories.
//   * Trailhead (retailer) — plots the peer set with the account highlighted
//     and its 12-month trajectory drawn.
//
// The lens toggle is mandatory: the model-tier ladder and the $4,000 MSRP
// band produce materially different pictures — a Turbo-heavy value door is
// premium under one and not the other — and a stored figure must never be
// ambiguous about which produced it.

import { useEffect, useState } from 'react'
import { PremiumQuadrant, type QuadPayload, type QuadEntity } from '@/components/PremiumQuadrant'
import { Panel, fmtUsd } from '@/components/AnalysisCharts'
import { loadQuadrant, loadQuadrantIndex, type QuadrantIndex } from '@/lib/analysisData'

// The stance the position implies, matching the bubble colours.
const QUADRANT_NAME: Record<string, string> = {
  'compounding': 'Invest / growing',
  'premium-at-risk': 'Stable',
  'growth-to-convert': 'Opportunity',
  'structural-risk': 'Potential divestment',
}

const QUADRANT_MEANING: Record<string, string> = {
  'compounding': 'Rich mix and growing — the strategy working.',
  'premium-at-risk': 'Mix is right, volume is going backwards.',
  'growth-to-convert': 'Demand is proven; the mix has not moved yet.',
  'structural-risk': 'Core-weighted and contracting.',
}

const QUADRANT_ACTION: Record<string, string> = {
  'compounding': 'Protect this and supply it first. Worth using as the proof case with other doors.',
  'premium-at-risk': 'Diagnose before acting — this is usually supply, floor space or a lost salesperson, not positioning.',
  'growth-to-convert': 'The premium conversation should start here: the demand is already proven, the assortment has not followed.',
  'structural-risk': 'Investigate before concluding anything. A retailer holds a claim on its market, and releasing it is only justified when the surrounding market shows demand that claim is blocking — divesting into a declining market is a pure deficit. Pair this with nearby-door growth, penetration against benchmark and premium mix, then resolve to divest, divest only with a named successor, or retain and fix.',
}

export function PremiumQuadrantPanel({ scopeKey, scopeLabel, level, focusAccount,
  msrpAvailable = true, anonymise = false, onPick }: {
  /** One key, or several to try in order — see loadQuadrant. */
  scopeKey: string | string[]
  scopeLabel: string
  level: 'territory' | 'retailer'
  focusAccount?: string
  /** Lens 2 is disabled outright when no price list is loaded, rather than
   *  falling back to Lens 1 under a Lens 2 label. */
  msrpAvailable?: boolean
  anonymise?: boolean
  onPick?: (key: string) => void
}) {
  const [lens, setLens] = useState<'lens1' | 'lens2'>('lens1')
  const [data, setData] = useState<QuadPayload | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'missing'>('loading')
  const [index, setIndex] = useState<QuadrantIndex | null>(null)

  useEffect(() => {
    let live = true
    setState('loading')
    loadQuadrant<QuadPayload>(scopeKey, level, lens, focusAccount)
      .then(async (d) => {
        if (!live) return
        setData(d)
        setState(d ? 'ready' : 'missing')
        // Only when nothing resolved: the manifest turns a blank card into a
        // statement of what was asked for and what exists.
        if (!d) setIndex(await loadQuadrantIndex())
      })
      .catch(() => { if (live) setState('missing') })
    return () => { live = false }
  }, [Array.isArray(scopeKey) ? scopeKey.join('|') : scopeKey,
      level, lens, focusAccount])

  const asked = (Array.isArray(scopeKey) ? scopeKey : [scopeKey]).filter(Boolean)

  if (state === 'missing') {
    return (
      <div className="an-root">
      <Panel title="Growth vs Premiumization"
        takeaway="This view needs the premium classification built by the refresh pipeline.">
        <p className="pq-cap-line muted">
          No quadrant data for this scope.
        </p>
        <p className="pq-cap-line muted">
          Looked for: <b>{asked.map((k) => `${k}-${level}-${lens}`).join(', ')}</b>
        </p>
        {index ? (
          <>
            <p className="pq-cap-line muted">
              The last refresh wrote <b>{index.keys.length}</b> payload(s) —{' '}
              {index.territoryKeys.length} territor{index.territoryKeys.length === 1 ? 'y' : 'ies'},{' '}
              {index.regionKeys.length} region(s), {index.markets.length} market(s),
              mapping <b>{index.hierarchyMapped}</b> retailers to the org hierarchy.
            </p>
            {index.hierarchyNote ? (
              <p className="pq-cap-warn">{index.hierarchyNote}</p>
            ) : null}
            <p className="pq-cap-line muted">
              Available {level} keys:{' '}
              {index.keys.filter((k) => k.includes(`-${level}-`))
                .slice(0, 8).join(', ') || 'none'}
            </p>
          </>
        ) : (
          <p className="pq-cap-warn">
            No quadrant manifest either — the refresh has not run since this
            feature was added. Re-run it with a bike price list present.
          </p>
        )}
      </Panel>
      </div>
    )
  }
  if (state === 'loading' || !data) return null

  const focus = focusAccount
    ? data.entities.find((e) => e.key === focusAccount)
    : null

  return (
    <div className="an-root">
    <Panel
      title="Growth vs Premiumization"
      takeaway={
        level === 'retailer'
          ? 'Where this account sits against its peer set on revenue growth and premium mix. The arrow shows where it sat twelve months ago.'
          : 'Each bubble is a territory: further right is growing, higher is a richer premium mix, and bubble area is sell-in revenue. Fill shows which way the mix is moving.'
      }>

      <div className="pq-controls">
        <div className="pq-lens" role="group" aria-label="Premium definition">
          <button className={lens === 'lens1' ? 'on' : ''}
            onClick={() => setLens('lens1')}>
            Model tier
          </button>
          <button className={lens === 'lens2' ? 'on' : ''}
            disabled={!msrpAvailable}
            title={msrpAvailable
              ? 'Premium = MSRP $4,000 and above (Tailwind program lens)'
              : 'No price list loaded — MSRP lens unavailable'}
            onClick={() => setLens('lens2')}>
            MSRP $4,000+
          </button>
        </div>
        <span className="pq-scope-note">
          {level === 'retailer' ? (
            <>Compared with <b>{data.entities.length}</b> retailers in {scopeLabel}</>
          ) : (
            <><b>{data.entities.length}</b> territories in {scopeLabel}</>
          )}
        </span>
      </div>

      {level === 'retailer' && focus ? <Verdict e={focus} data={data} /> : null}

      <PremiumQuadrant data={data} onPick={onPick} anonymise={anonymise} />
    </Panel>
    </div>
  )
}

// The retailer page names the quadrant in words with the figures that put the
// account there. A retailer-facing page should never require the reader to
// interpret a scatter plot unaided.
function Verdict({ e, data }: { e: QuadEntity; data: QuadPayload }) {
  const q = e.quadrant ?? ''
  const moved = e.premiumDeltaPp
  return (
    <div className={`pq-verdict ${q}`}>
      <p className="pq-verdict-q">{QUADRANT_NAME[q] ?? 'Not classified'}</p>
      <p className="pq-verdict-sub">{QUADRANT_MEANING[q] ?? ''}</p>

      <div className="pq-verdict-figs">
        <span>
          <b>{e.growthPct === null ? '—' : `${e.growthPct > 0 ? '+' : ''}${e.growthPct.toFixed(1)}%`}</b>
          sell-in revenue growth
        </span>
        <span>
          <b>{e.premiumSharePct === null ? '—' : `${e.premiumSharePct.toFixed(1)}%`}</b>
          premium share (network {data.dividers.y?.toFixed(1)}%)
        </span>
        <span>
          <b>{moved === null ? '—' : `${moved > 0 ? '+' : ''}${moved.toFixed(1)}pp`}</b>
          mix change vs prior year
        </span>
        <span>
          <b>{fmtUsd(e.ttmRevenue)}</b>
          sell-in revenue
        </span>
      </div>

      <p className="pq-verdict-action">{QUADRANT_ACTION[q] ?? ''}</p>

      {/* Falling units with rising ASP is not automatically failure — the
          range is narrowing deliberately. And the quadrant is an input to a
          conversation, never a verdict on the account. */}
      <p className="pq-verdict-caveat">
        A discussion point, not a conclusion. Sell-in is what was shipped and
        billed — not retail revenue, and it carries no margin information.
        Under Ride to Premium a narrowing entry-level assortment can reduce
        units while the business gets healthier, so read this alongside
        price-band performance rather than on its own.
      </p>
    </div>
  )
}
