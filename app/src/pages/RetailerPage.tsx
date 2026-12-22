import { useMemo, useState, type ReactNode } from 'react'
import { useAtom } from 'jotai'
import { useParams, useNavigate, Link } from 'react-router-dom'
import { Printer, Plus, MapPin, DollarSign, Percent, Award, Send, Gavel, TrendingUp, Sparkles, ShieldAlert, CheckCircle2, ShoppingCart, LayoutDashboard, Bike, Package } from 'lucide-react'
import { dbAtom } from '@/state/atoms'
import { storesOfRetailer, storeResult } from '@/lib/rollup'
import { computeScore } from '@/lib/scoring'
import { updateAudit } from '@/lib/mutations'
import { saveAuditRecord, deleteAuditRecord, saveRetailerOverride } from '@/lib/localData'
import { buildAuditPdf, downloadPdf } from '@/lib/pdf'
import { Card, CardHeader, CardTitle, CardContent, Button, Badge, Input } from '@/components/ui'
import { TierPill, KpiCard } from '@/components/common'
import { ScorecardCard, GateStatus, AuditHistory, FloorPlanSlot } from '@/components/scorecard'
import { SellThroughPanel } from '@/components/SellThroughPanel'
import { RetailerAnalysis } from '@/components/RetailerAnalysis'
import { PremiumQuadrantPanel } from '@/components/PremiumQuadrantPanel'
import { accountForRetailer } from '@/lib/analysisData'
import { AnalysisHighlights } from '@/components/AnalysisHighlights'
import { platform } from '@/lib/platform'
import '@/components/analysis.css'
import '@/components/quadrant.css'
import { TrendChart } from '@/components/TrendChart'
import { AppealModal } from '@/components/AppealModal'
import { Breadcrumbs } from '@/components/nav/Breadcrumbs'
import { cn, fmtMoney, fmtRate, fmtDate, fmtScore } from '@/lib/utils'
import type { Db } from '@/data'
import type { Audit, ScoreResult, Tier, CriterionValue, ScoringConfig } from '@/types'

export function RetailerPage() {
  const [tab, setTab] = useState<'overview' | 'bikes' | 'equipment'>('overview')
  const [db, setDb] = useAtom(dbAtom)
  const nav = useNavigate()
  const { regionId, territoryId, retailerId } = useParams()
  const region = db.regions.find((r) => r.id === regionId)
  const terr = db.territories.find((t) => t.id === territoryId)
  const retailer = db.retailers.find((r) => r.id === retailerId)
  const doors = useMemo(() => (retailer ? storesOfRetailer(db, retailer.id) : []), [db, retailer])
  const [doorId, setDoorId] = useState<string | null>(null)
  const [appealAudit, setAppealAudit] = useState<Audit | null>(null)
  const [emailDraft, setEmailDraft] = useState<string | null>(null)

  if (!region || !terr || !retailer) return <div className="text-sm text-ink-500">Retailer not found.</div>
  const store = doors.find((d) => d.id === doorId) ?? doors[0]
  if (!store) return <div className="text-sm text-ink-500">This retailer has no door locations.</div>

  const result = storeResult(db, store)
  const sales = db.sales?.[retailer.id]
  const rate = sales && sales.sellInQty > 0 ? sales.sellThruQty / sales.sellInQty : null
  const eligible = retailer.creditGood && retailer.directDebit

  const storeAudits = db.audits.filter((a) => a.storeId === store.id)
  // Analysis packs are keyed by the retailer's account number — the same key
  // the equipment feed joins on.
  const analysisAccount = useMemo(() => accountForRetailer(retailer), [retailer])

  const trend = storeAudits
    .slice().sort((a, b) => a.date.localeCompare(b.date))
    .map((a) => { const r = computeScore(a.criterionScores, db.config, eligible, a.baseline?.officialTier ?? 'Standard'); return r.composite != null ? { date: a.date, composite: r.composite, tier: r.tier } : null })
    .filter((p): p is { date: string; composite: number; tier: ReturnType<typeof computeScore>['tier'] } => !!p)
  const pendingAppeals = storeAudits.filter((a) => a.status === 'under_appeal')
  const latest = storeAudits.slice().sort((a, b) => b.date.localeCompare(a.date))[0]

  async function exportPdf(a: Audit) {
    const bytes = await buildAuditPdf(db, a, store, retailer, terr!.rep.email)
    downloadPdf(bytes, `audit-${store.name.replace(/\W+/g, '-')}-${a.date}.pdf`)
  }
  async function sendToRetail() {
    if (!latest) { alert('No audit on file to send yet.'); return }
    await exportPdf(latest)
    if (retailer!.accountEmail) {
      const subject = encodeURIComponent(`Your Specialized Tailwind audit results — ${store.name}`)
      const body = encodeURIComponent(`Hi,\n\nAttached are your latest Tailwind Partnership PY27 audit results (please attach the PDF that just downloaded).\n\nThanks,\n${terr!.rep.name}`)
      window.location.href = `mailto:${retailer!.accountEmail}?subject=${subject}&body=${body}`
    } else {
      alert('PDF downloaded. Add an account email on the profile to pre-fill a message to the retailer.')
    }
  }
  async function deleteAudit(a: Audit) {
    if (!confirm(`Delete the ${fmtDate(a.date)} scorecard? This cannot be undone.`)) return
    const newDb = { ...db, audits: db.audits.filter((entry) => entry.id !== a.id) }
    setDb(newDb); await deleteAuditRecord(a.id)
  }
  function launchPrebook() {
    const prebookUrl = platform().prebookUrl
    if (!prebookUrl) return
    // Same-domain static module next to the dashboard.
    // The query preserves retailer context for the existing PY27 Prebook runtime.
    const url = new URL(prebookUrl, window.location.origin)
    url.searchParams.set('retailerId', retailer!.id)
    url.searchParams.set('accountNumber', retailer!.accountNumber)
    url.searchParams.set('storeId', store.id)
    url.searchParams.set('retailerName', retailer!.name)
    url.searchParams.set('returnTo', window.location.pathname)
    window.open(url.toString(), '_blank', 'noopener,noreferrer')
  }
  function saveEmail() {
    const email = (emailDraft ?? '').trim()
    setDb({ ...db, retailers: db.retailers.map((r) => (r.id === retailer!.id ? { ...r, accountEmail: email } : r)) })
    saveRetailerOverride(retailer!.id, { accountEmail: email })
    setEmailDraft(null)
  }
  async function resolveAppeal(a: Audit, outcome: 'amended' | 'upheld') {
    const now = new Date().toISOString()
    const merged: Audit = { ...a, status: outcome, appeal: a.appeal ? { ...a.appeal, outcome, reviewedDate: now, reviewedBy: terr!.rep.name } : a.appeal }
    const newDb = updateAudit(db, merged)
    setDb(newDb); await saveAuditRecord(newDb, merged)
    if (outcome === 'amended') nav(`/audit/new?edit=${a.id}`)
  }

  return (
    <div>
      <Breadcrumbs items={[
        { label: db.market.name, to: '/' },
        { label: region.country, to: `/market/${region.country}` },
        { label: region.name, to: `/region/${region.id}` },
        { label: terr.code, to: `/region/${region.id}/territory/${terr.id}` },
        { label: retailer.name },
      ]} />

      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-ink-900">{retailer.name}</h1>
          <div className="mt-1 flex items-center gap-1.5 text-sm text-ink-500">
            <MapPin size={13} /> {store.city ? `${store.city}, ` : ''}{store.state}{store.address ? ` · ${store.address}` : ''}
          </div>
        </div>
        <div className="no-print flex flex-wrap gap-2">
          <Button size="sm" onClick={() => window.print()}><Printer size={14} /> Print</Button>
          <Button size="sm" onClick={sendToRetail}><Send size={14} /> Send Audit Results to Retail</Button>
          <Button size="sm" onClick={launchPrebook} disabled={!platform().prebookUrl} title={platform().prebookUrl ? undefined : 'PreBook is not in this pilot version yet'}><ShoppingCart size={14} /> Build Prebook Order</Button>
          <Link to={`/audit/new?store=${store.id}`}><Button size="sm" variant="primary"><Plus size={14} /> New audit</Button></Link>
        </div>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2 text-xs">
        <Badge className="border-ink-200 bg-ink-50 text-ink-600">{terr.code} · {terr.rep.name}</Badge>
        <Badge className="border-ink-200 bg-ink-50 text-ink-600">{region.name}</Badge>
        <Badge className="border-ink-200 bg-ink-50 capitalize text-ink-600">{store.status}</Badge>
        {result && <TierPill tier={result.tier} />}
        <Badge className={eligible ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-red-200 bg-red-50 text-[color:var(--color-spec-red)]'}>
          {eligible ? 'Eligibility floor met' : 'Eligibility floor not met'}
        </Badge>
      </div>

      {/* Pending-appeal action item */}
      {pendingAppeals.map((a) => (
        <div key={a.id} className="no-print mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm">
          <span className="flex items-center gap-2 text-amber-800"><Gavel size={15} /> Appeal pending review — audit {fmtDate(a.date)}.</span>
          <span className="flex gap-2">
            <Button size="sm" onClick={() => resolveAppeal(a, 'amended')}>Amend (edit scores)</Button>
            <Button size="sm" variant="ghost" onClick={() => resolveAppeal(a, 'upheld')}>Uphold original</Button>
          </span>
        </div>
      ))}

      {doors.length > 1 && (
        <div className="no-print mb-4 flex flex-wrap gap-1.5">
          {doors.map((d) => (
            <button key={d.id} onClick={() => setDoorId(d.id)}
              className={`rounded-lg border px-3 py-1 text-sm ${d.id === store.id ? 'border-[color:var(--color-spec-red)] bg-[color:var(--color-spec-red-50)] text-[color:var(--color-spec-red-700)]' : 'border-ink-200 bg-white text-ink-600 hover:bg-ink-50'}`}>
              {d.name}
            </button>
          ))}
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Sell-in (PY26)" value={fmtMoney(sales?.sellInUSD ?? 0)} icon={<DollarSign size={15} />} />
        <KpiCard label="Sell-through" value={(sales?.sellThruQty ?? 0).toLocaleString()} sub="units" icon={<Percent size={15} />} />
        <KpiCard label="Sell-through rate" value={fmtRate(rate)} sub="units sold ÷ bought" />
        <KpiCard label="Compliance tier" value={result ? result.tier : 'Not audited'} sub={result ? `composite ${result.composite?.toFixed(1)}` : 'no audit yet'} icon={<Award size={15} />} />
      </div>

      {/* Domain tabs. Bikes and Equipment are separate reviews rather than one
          long scroll — which also keeps the domain boundary visible in the UI. */}
      <div className="an-root no-print">
        <div className="an-tabs">
          <button className={`an-tab tone-overview${tab === 'overview' ? ' active' : ''}`}
            onClick={() => setTab('overview')}>
            <span className="an-tab-icon"><LayoutDashboard size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Overview</span>
              <span className="an-tab-sub">Compliance, program &amp; audits</span>
            </span>
          </button>
          <button className={`an-tab tone-bikes${tab === 'bikes' ? ' active' : ''}`}
            onClick={() => setTab('bikes')}>
            <span className="an-tab-icon"><Bike size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Bikes</span>
              <span className="an-tab-sub">Business review &amp; inventory</span>
            </span>
          </button>
          <button className={`an-tab tone-equipment${tab === 'equipment' ? ' active' : ''}`}
            onClick={() => setTab('equipment')}>
            <span className="an-tab-icon"><Package size={18} /></span>
            <span className="an-tab-text">
              <span className="an-tab-title">Equipment</span>
              <span className="an-tab-sub">Business review &amp; inventory</span>
            </span>
          </button>
        </div>
      </div>

      {tab === 'bikes' ? (
        <>
        {/* Trailhead: the peer set is the account's own territory, which is
            how reps read the page — "where do I sit against my neighbours",
            not against the network. */}
        {terr ? (
          <PremiumQuadrantPanel
            scopeKey={[terr.id, terr.code]}
            scopeLabel={terr.code}
            level="retailer"
            focusAccount={analysisAccount ?? undefined}
          />
        ) : null}
        <RetailerAnalysis domain="B" account={analysisAccount} retailerName={retailer.name} />
        </>
      ) : tab === 'equipment' ? (
        <RetailerAnalysis domain="E" account={analysisAccount} retailerName={retailer.name} />
      ) : (
      <>
      <AnalysisHighlights account={analysisAccount} onOpen={setTab} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {result ? (
          <ScorecardCard db={db} result={result} />
        ) : (
          <Card className="lg:col-span-2">
            <CardContent className="py-10 text-center text-sm text-ink-500">
              No audit on file yet — this is a real account from the sell-in feed.<br />
              Use <b>New audit</b> to record the first PY27 scorecard.
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader><CardTitle>Store Profile</CardTitle></CardHeader>
          <CardContent className="space-y-1.5 pt-0 text-sm">
            <Stat k="Account" v={retailer.accountNumber} />
            <Stat k="Address" v={store.address ?? <span className="italic text-ink-400">missing</span>} />
            <Stat k="City / State" v={`${store.city || '—'}, ${store.state}`} />
            <Stat k="Region / Rep" v={`${region.name} · ${terr.rep.name}`} />
            <div className="flex items-center justify-between gap-2">
              <span className="text-ink-500">Account email</span>
              {emailDraft === null ? (
                <span className="flex items-center gap-2">
                  <span className="font-medium text-ink-800">{retailer.accountEmail || <span className="italic text-ink-400">none</span>}</span>
                  <button className="text-xs text-[color:var(--color-spec-red)]" onClick={() => setEmailDraft(retailer.accountEmail ?? '')}>edit</button>
                </span>
              ) : (
                <span className="flex items-center gap-1">
                  <Input value={emailDraft} onChange={(e) => setEmailDraft(e.target.value)} placeholder="account@shop.com" className="h-7 w-44 text-xs" />
                  <Button size="sm" variant="primary" onClick={saveEmail}>Save</Button>
                </span>
              )}
            </div>
            <Stat k="Credit / Direct Debit" v={`${retailer.creditGood ? 'OK' : 'Issue'} · ${retailer.directDebit ? 'On' : 'Off'}`} />
          </CardContent>
        </Card>

        {/* Compliance trend over time */}
        {trend.length >= 2 && (
          <Card className="lg:col-span-3">
            <CardHeader className="flex items-center gap-2"><TrendingUp size={15} className="text-[color:var(--color-spec-red)]" /><CardTitle>Compliance trend</CardTitle></CardHeader>
            <CardContent className="pt-0"><TrendChart points={trend} /></CardContent>
          </Card>
        )}

        <ElevateScoreCard db={db} result={result} audit={latest ?? null} />

        <SellThroughPanel summary={sales} months={db.salesMonths} />

        {/* Bikes and Equipment analytics moved onto their own tabs above —
            stacking both full-width made this page an unreadable scroll. */}

        <div className="lg:col-span-2"><AuditHistory db={db} store={store} onAppeal={setAppealAudit} onExport={exportPdf} onDelete={deleteAudit} /></div>
        {result && <GateStatus result={result} />}

        <div className="lg:col-span-3"><FloorPlanSlot store={store} /></div>
      </div>
      </>
      )}

      {appealAudit && (
        <AppealModal open onClose={() => setAppealAudit(null)} db={db} setDb={setDb} audit={appealAudit} store={store} retailer={retailer} />
      )}
    </div>
  )
}

function Stat({ k, v }: { k: string; v: ReactNode }) {
  return <div className="flex justify-between gap-3"><span className="text-ink-500">{k}</span><span className="text-right font-medium text-ink-800">{v}</span></div>
}

// ---- "How to elevate this score" recommendations ----
// Ranks improvement levers by their marginal impact on the PY27 composite,
// mirroring scoring.ts: composite = Σ(catScore × catWeight) renormalized over
// scored categories, catScore = Σ(value × critWeight) renormalized over scored
// criteria. Raising one already-scored criterion to 10 lifts the composite by
//   (catWeight / Σ scored catWeights) × (critWeight / Σ scored critWeights) × (10 − value)
interface Lever {
  id: string
  name: string
  categoryName: string
  value: 1 | 5
  gate: boolean
  impact: number
  anchor10: string
}

function elevationLevers(config: ScoringConfig, scores: Record<string, CriterionValue>): Lever[] {
  // Denominators, computed exactly as scoring.ts renormalizes (scored items only).
  let compWeight = 0
  const catScoredW: Record<string, number> = {}
  for (const cat of config.categories) {
    let catW = 0
    for (const cr of cat.criteria) {
      const v = scores[cr.id]
      if (v === 1 || v === 5 || v === 10) catW += cr.weight
    }
    catScoredW[cat.id] = catW
    if (catW > 0) compWeight += cat.weight
  }
  if (compWeight <= 0) return []
  const levers: Lever[] = []
  for (const cat of config.categories) {
    const catW = catScoredW[cat.id]
    if (catW <= 0) continue
    for (const cr of cat.criteria) {
      const v = scores[cr.id]
      if (v === 1 || v === 5) {
        const impact = (cat.weight / compWeight) * (cr.weight / catW) * (10 - v)
        levers.push({ id: cr.id, name: cr.name, categoryName: cat.name, value: v, gate: cr.gate, impact, anchor10: cr.anchors['10'] })
      }
    }
  }
  return levers.sort((a, b) => b.impact - a.impact)
}

interface GateItem { id: string; name: string; categoryName: string; value: CriterionValue }
function gateCriteria(config: ScoringConfig, scores: Record<string, CriterionValue>): GateItem[] {
  const out: GateItem[] = []
  for (const cat of config.categories)
    for (const cr of cat.criteria)
      if (cr.gate) out.push({ id: cr.id, name: cr.name, categoryName: cat.name, value: scores[cr.id] ?? null })
  return out
}

function ElevateScoreCard({ db, result, audit }: { db: Db; result: ScoreResult | null; audit: Audit | null }) {
  const Header = (
    <CardTitle className="flex items-center gap-2 normal-case">
      <Sparkles size={16} className="text-[color:var(--color-spec-red)]" /> How to Elevate This Score — PY27 Tailwind
    </CardTitle>
  )

  if (!result || !audit) {
    return (
      <Card className="lg:col-span-3">
        <CardHeader>{Header}</CardHeader>
        <CardContent className="py-8 text-center text-sm text-ink-500">
          No audit yet — complete an audit to get tailored recommendations.
        </CardContent>
      </Card>
    )
  }

  const composite = result.composite
  const proFloor = db.config.tiers.pro
  const ultraFloor = db.config.tiers.ultra
  const levers = elevationLevers(db.config, audit.criterionScores)
  const top = levers.slice(0, 5)
  const gates = gateCriteria(db.config, audit.criterionScores)
  const blockingGates = gates.filter((g) => g.value !== 10)

  const isUltra = result.tier === 'Ultra'
  const target: Tier = result.tier === 'Standard' ? 'Pro' : 'Ultra'
  const targetFloor = target === 'Ultra' ? ultraFloor : proFloor
  const gap = composite !== null ? Math.max(0, +(targetFloor - composite).toFixed(1)) : null
  const nearUltra = composite !== null && composite >= ultraFloor - 0.5
  const showGateCallout = nearUltra && result.ultraBlocked && blockingGates.length > 0

  return (
    <Card className="lg:col-span-3">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            {Header}
            <div className="mt-0.5 text-xs text-ink-500">Highest-impact actions to raise this door's composite</div>
          </div>
          <div className="flex items-center gap-2">
            <span className={cn('text-2xl font-bold tabular-nums', composite !== null && composite < proFloor && 'text-[color:var(--color-spec-red)]')}>
              {fmtScore(composite)}
            </span>
            <TierPill tier={result.tier} />
          </div>
        </div>
      </CardHeader>
      <CardContent className="pt-0">
        {composite === null ? (
          <div className="py-6 text-center text-sm text-ink-500">
            This audit has no scored criteria yet — score criteria to get tailored recommendations.
          </div>
        ) : (
          <>
            {!isUltra && (
              <div className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-ink-100 pb-3 text-xs text-ink-500">
                <span>Reaching for</span>
                <TierPill tier={target} />
                <span className="tabular-nums">at <b className="text-ink-700">{targetFloor.toFixed(1)}</b></span>
                {gap !== null && gap > 0 && <span className="text-ink-400">· {gap.toFixed(1)} to go</span>}
                {gap === 0 && <span className="text-emerald-700">· composite already meets the {target} threshold</span>}
              </div>
            )}

            {!result.eligible && (
              <div className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-[color:var(--color-spec-red)]">
                <ShieldAlert size={14} className="mt-0.5 shrink-0" />
                <span>Good-standing credit and an active Direct Debit are program prerequisites — the eligibility floor must be met before Ultra, regardless of score.</span>
              </div>
            )}

            {showGateCallout && (
              <div className="mb-3 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-xs text-amber-800">
                <div className="flex items-center gap-1.5 font-semibold"><ShieldAlert size={14} /> These gate items must each be a 10 to reach Ultra.</div>
                <ul className="mt-1.5 space-y-1">
                  {blockingGates.map((g) => (
                    <li key={g.id} className="flex items-center justify-between gap-2">
                      <span className="truncate">{g.name} <span className="text-amber-600">· {g.categoryName}</span></span>
                      <span className="shrink-0 tabular-nums font-medium">{g.value ?? '—'} → 10</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {isUltra ? (
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-sm font-medium text-emerald-700">
                  <CheckCircle2 size={15} /> You're at Ultra — maintain these gate criteria at 10.
                </div>
                <ul className="divide-y divide-[color:var(--color-line)]">
                  {gates.map((g) => (
                    <li key={g.id} className="flex items-center justify-between gap-3 py-1.5 text-sm">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <span className="truncate text-ink-700">{g.name}</span>
                        <span className="text-[11px] text-ink-400">{g.categoryName}</span>
                      </span>
                      <span className={cn('tabular-nums font-medium', g.value === 10 ? 'text-emerald-700' : 'text-[color:var(--color-spec-red)]')}>{g.value ?? '—'}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : top.length > 0 ? (
              <div>
                <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-400">
                  Top {top.length} {top.length === 1 ? 'lever' : 'levers'} by composite impact
                </div>
                <ul className="divide-y divide-[color:var(--color-line)]">
                  {top.map((lever) => (
                    <li key={lever.id} className="flex items-start justify-between gap-3 py-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-sm font-medium text-ink-800">{lever.name}</span>
                          {lever.gate && <span className="rounded bg-amber-50 px-1 text-[10px] font-semibold text-amber-700" title="Must be a 10 for Ultra">Gate</span>}
                        </div>
                        <div className="mt-0.5 text-xs text-ink-500">{lever.categoryName} · scored {lever.value} → 10</div>
                        <div className="mt-0.5 text-xs text-ink-400">{lever.anchor10}</div>
                      </div>
                      <div className="shrink-0 text-right">
                        <div className="text-sm font-semibold tabular-nums text-emerald-700">+{lever.impact.toFixed(1)}</div>
                        <div className="text-[10px] uppercase tracking-wide text-ink-400">composite</div>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="py-4 text-center text-sm text-ink-500">
                Every scored criterion is already at 10 — score the remaining criteria to surface new levers.
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
