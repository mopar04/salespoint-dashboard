import { useEffect } from 'react'
import { Download, ShieldAlert, Sparkles, X } from 'lucide-react'
import { Button, Card, CardContent, Badge } from '@/components/ui'
import { buildElevationPlan, currentScoreLabel } from '@/lib/elevation'
import { buildElevationPdf, downloadPdf } from '@/lib/pdf'
import type { AccountKnowledgeBaseline, CriterionValue, ScoringConfig } from '@/types'

interface Props {
  config: ScoringConfig
  scores: Record<string, CriterionValue>
  baseline: AccountKnowledgeBaseline
  retailerName: string
  auditDate: string
  open: boolean
  onOpen: () => void
  onClose: () => void
}

export function ElevationPlanTile({ config, scores, baseline, retailerName, auditDate, open, onOpen, onClose }: Props) {
  const eligible = baseline.creditGoodStanding === 'Verified good standing' && baseline.directDebit === 'Active'
  const plan = buildElevationPlan(config, scores, eligible, baseline.officialTier)
  const topThree = plan.levers.slice(0, 3)

  useEffect(() => {
    if (!open) return
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [open, onClose])

  async function exportPlan() {
    const bytes = await buildElevationPdf({ retailerName, auditDate, plan, officialTier: baseline.officialTier, tierSource: baseline.tierSource })
    downloadPdf(bytes, `score-elevation-plan-${retailerName.replace(/\W+/g, '-').replace(/^-|-$/g, '') || 'retailer'}-${auditDate}.pdf`)
  }

  return <>
    <Card className="border-2 border-violet-200 bg-violet-50/70">
      <CardContent className="pt-4">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-violet-800"><Sparkles size={14} /> How to Elevate This Score</div>
          <span className="text-lg font-bold tabular-nums text-violet-950">{plan.composite?.toFixed(2) ?? '—'}</span>
        </div>
        <div className="mt-2 text-xs text-violet-950">
          <b>Reaching scorecard recommendation: {plan.target}</b>
          <span className="text-violet-700"> · {plan.delta === null ? 'score criteria to calculate' : plan.delta > 0 ? `${plan.delta.toFixed(2)} to ${plan.targetFloor.toFixed(1)}` : 'score threshold met'}</span>
        </div>
        <div className="mt-1 text-xs text-violet-700">{plan.gateCount} Ultra gate{plan.gateCount === 1 ? '' : 's'} to resolve</div>
        <div className="mt-2 border-t border-violet-200 pt-2 text-xs text-violet-900">
          <span className="font-semibold">Top levers:</span> {topThree.length ? topThree.map((lever) => lever.name).join(' · ') : 'Complete score inputs to rank levers.'}
        </div>
        <Button className="mt-3 w-full" size="sm" onClick={onOpen}>Open detailed action plan</Button>
      </CardContent>
    </Card>

    {open && <div className="fixed inset-0 z-50 bg-ink-900/45 p-3 sm:p-6" role="dialog" aria-modal="true" aria-label="How to Elevate This Score action plan">
      <div className="mx-auto flex h-full w-full max-w-6xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <header className="flex shrink-0 items-start justify-between gap-4 border-b border-ink-200 px-5 py-4 sm:px-7">
          <div><div className="flex items-center gap-2"><Sparkles size={19} className="text-violet-700" /><h2 className="text-lg font-bold text-ink-900">How to Elevate This Score</h2></div><p className="mt-1 text-sm text-ink-500">PY27 Tailwind scorecard action plan · {retailerName || 'Selected retailer'}</p></div>
          <div className="flex gap-2"><Button size="sm" onClick={exportPlan}><Download size={14} /> Export PDF</Button><Button size="sm" variant="ghost" aria-label="Close action plan" onClick={onClose}><X size={18} /></Button></div>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5 sm:px-7">
          <div className="grid gap-3 md:grid-cols-4">
            <Summary label="Scorecard recommendation" value={plan.composite?.toFixed(2) ?? '—'} sub="weighted composite / 10" />
            <Summary label="Reaching for" value={plan.target} sub={plan.delta === null ? 'complete scoring first' : plan.delta > 0 ? `${plan.delta.toFixed(2)} points to ${plan.targetFloor.toFixed(1)}` : 'score threshold met'} />
            <Summary label="Ultra gates" value={String(plan.gateCount)} sub={plan.gateCount ? 'must be 10 for Ultra review' : 'all currently at 10'} tone={plan.gateCount ? 'amber' : 'green'} />
            <Summary label="Current BDM verified tier" value={baseline.officialTier} sub={baseline.tierSource || 'verification source pending'} tone="blue" />
          </div>

          <div className="mt-5 grid gap-5 lg:grid-cols-5">
            <section className="lg:col-span-3"><h3 className="text-sm font-bold text-ink-900">Ranked action levers</h3><p className="mt-1 text-xs text-ink-500">Impact is the deterministic change in this scorecard’s weighted composite if this criterion reaches its 10 anchor; it is not a tier award.</p>
              <div className="mt-3 space-y-3">{plan.levers.length ? plan.levers.map((lever, index) => <article key={lever.id} className="rounded-xl border border-ink-200 bg-white p-4"><div className="flex gap-3"><div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-violet-100 text-xs font-bold text-violet-800">{index + 1}</div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h4 className="font-semibold text-ink-900">{lever.name}</h4>{lever.gate && <Badge className="border-amber-200 bg-amber-50 text-amber-800">Ultra gate</Badge>}</div><div className="mt-1 text-xs text-ink-500">{lever.categoryName} · <b className="text-ink-700">{currentScoreLabel(lever.current)} → 10</b> · <span className="font-semibold text-emerald-700">+{lever.impact.toFixed(2)} composite</span></div><div className="mt-2 rounded-lg bg-ink-50 p-2.5 text-sm text-ink-700"><span className="font-semibold">Action to verify:</span> {lever.anchor10}</div></div></div></article>) : <div className="rounded-xl border border-dashed border-ink-300 p-5 text-sm text-ink-500">No remaining scored action levers. Select scorecard values to produce ranked actions.</div>}</div>
            </section>
            <aside className="space-y-4 lg:col-span-2">
              <section className="rounded-xl border border-amber-300 bg-amber-50 p-4"><div className="flex items-center gap-2 font-semibold text-amber-900"><ShieldAlert size={16} /> Gate items requiring attention</div><p className="mt-1 text-xs text-amber-800">Every listed item needs a 10 before an Ultra scorecard recommendation can be considered.</p><div className="mt-3 space-y-2">{plan.gates.length ? plan.gates.map((gate) => <div key={gate.id} className="rounded-lg border border-amber-200 bg-white/80 p-2.5"><div className="flex justify-between gap-2 text-sm font-medium text-ink-900"><span>{gate.name}</span><span className="shrink-0 text-amber-800">{currentScoreLabel(gate.current)} → 10</span></div><div className="mt-1 text-xs text-ink-500">{gate.categoryName}</div><div className="mt-1 text-xs text-amber-900">{gate.anchor10}</div></div>) : <div className="rounded-lg bg-white/80 p-2.5 text-sm text-emerald-700">All configured gate criteria are currently at 10.</div>}</div></section>
              <section className="rounded-xl border border-blue-200 bg-blue-50 p-4"><h3 className="font-semibold text-blue-950">Verification and program references</h3><ul className="mt-2 space-y-2 text-xs text-blue-900"><li><b>Master scorecard:</b> NA PY27 Tailwinds Scorecard_6.25.26.xlsx — weights, 1/5/10 anchors, and Ultra gates.</li><li><b>Program guide:</b> Tailwind Partnership 2027 FINAL USA v5 2.pdf — PY27 program context and requirements.</li><li><b>BDM verification required:</b> this is a scorecard recommendation for discussion. It does not grant or change the official Tailwind tier; the current BDM-verified tier remains {baseline.officialTier}.</li><li><b>Eligibility floor:</b> {plan.eligible ? 'currently verified in this review.' : 'credit good standing and active Direct Debit still need verification or remediation.'}</li></ul></section>
            </aside>
          </div>
        </div>
      </div>
    </div>}
  </>
}

function Summary({ label, value, sub, tone = 'ink' }: { label: string; value: string; sub: string; tone?: 'ink' | 'amber' | 'green' | 'blue' }) {
  const color = { ink: 'border-ink-200 bg-white', amber: 'border-amber-200 bg-amber-50', green: 'border-emerald-200 bg-emerald-50', blue: 'border-blue-200 bg-blue-50' }[tone]
  return <div className={`rounded-xl border p-3 ${color}`}><div className="text-[10px] font-semibold uppercase tracking-wide text-ink-500">{label}</div><div className="mt-1 text-xl font-bold tabular-nums text-ink-900">{value}</div><div className="mt-0.5 text-xs text-ink-600">{sub}</div></div>
}
