import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, ShieldAlert, ShieldCheck, ImageOff, History, Pencil, Gavel, FileDown, Trash2 } from 'lucide-react'
import type { Db } from '@/data'
import type { Store, Audit, ScoreResult, CriterionValue } from '@/types'
import { Card, CardContent, CardHeader, CardTitle, Button, Badge, Dialog, Tooltip, Input, Label, Textarea } from '@/components/ui'
import { TierPill } from '@/components/common'
import { computeScore } from '@/lib/scoring'
import { cn, fmtScore, fmtDate } from '@/lib/utils'
import { nextAuditId } from '@/lib/mutations'

// Compact scorecard card for the profile page: composite + tier, one weighted
// bar per PY27 category (workbook-canonical).
export function ScorecardCard({ db, result }: { db: Db; result: ScoreResult }) {
  return (
    <Card className="lg:col-span-2">
      <CardHeader className="flex items-center justify-between">
        <CardTitle className="normal-case">Latest Audit Scorecard</CardTitle>
        <div className="flex items-center gap-2">
          <span className={cn('text-2xl font-bold tabular-nums', result.composite !== null && result.composite < db.config.tiers.pro && 'text-[color:var(--color-spec-red)]')}>
            {fmtScore(result.composite)}
          </span>
          <TierPill tier={result.tier} />
        </div>
      </CardHeader>
      <CardContent className="space-y-3 pt-0">
        {db.config.categories.map((cat) => {
          const score = result.categories.find((c) => c.categoryId === cat.id)?.score ?? null
          return (
            <div key={cat.id}>
              <div className="flex justify-between text-sm">
                <span className="text-ink-700">{cat.name} <span className="text-ink-400">{Math.round(cat.weight * 100)}%</span></span>
                <span className="tabular-nums font-medium text-ink-800">{fmtScore(score)}</span>
              </div>
              <div className="mt-1 h-2 overflow-hidden rounded-full bg-ink-100">
                <div className="h-full" style={{ width: `${((score ?? 0) / 10) * 100}%`, background: 'var(--color-spec-red)' }} />
              </div>
            </div>
          )
        })}
        {result.ultraBlocked && (
          <div className="pt-1 text-xs text-amber-700">Ultra blocked: {result.failedGates.length ? result.failedGates.slice(0, 3).join(', ') : 'eligibility floor'}{result.failedGates.length > 3 ? '…' : ''}</div>
        )}
      </CardContent>
    </Card>
  )
}

// ---- Read-only category + criteria breakdown of the latest audit ----
export function Scorecard({ db, result, audit }: { db: Db; result: ScoreResult; audit: Audit | null }) {
  return (
    <div className="space-y-3">
      {db.config.categories.map((cat) => {
        const catRes = result.categories.find((c) => c.categoryId === cat.id)
        return (
          <Card key={cat.id}>
            <CardHeader className="flex items-center justify-between">
              <CardTitle>{cat.name} · {Math.round(cat.weight * 100)}%</CardTitle>
              <span className="text-sm font-bold tabular-nums">{fmtScore(catRes?.score ?? null)}</span>
            </CardHeader>
            <CardContent className="pt-0">
              <div className="divide-y divide-[color:var(--color-line)]">
                {cat.criteria.map((cr) => {
                  const v = audit?.criterionScores[cr.id] ?? null
                  return (
                    <div key={cr.id} className="flex items-center justify-between gap-3 py-1.5 text-sm">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <Tooltip label={`1: ${cr.anchors['1']}  ·  5: ${cr.anchors['5']}  ·  10: ${cr.anchors['10']}`}>
                          <span className="truncate text-gray-700">{cr.name}</span>
                        </Tooltip>
                        {cr.gate && (
                          <span className="rounded bg-amber-50 px-1 text-[10px] font-semibold text-amber-700" title="Must be a 10 for Ultra">
                            ULTRA 10
                          </span>
                        )}
                        <span className="text-[11px] text-gray-400">×{Math.round(cr.weight * 100)}%</span>
                      </span>
                      <span className={cn('tabular-nums font-medium', cr.gate && v !== 10 && 'text-[color:var(--color-spec-red)]')}>
                        {v ?? '—'}
                      </span>
                    </div>
                  )
                })}
              </div>
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}

// ---- Eligibility floor + Ultra gate status ----
export function GateStatus({ result }: { result: ScoreResult }) {
  return (
    <Card>
      <CardHeader><CardTitle>Eligibility & Gates</CardTitle></CardHeader>
      <CardContent className="space-y-2 pt-0 text-sm">
        <div className="flex items-center gap-2">
          {result.eligible ? <ShieldCheck size={16} className="text-emerald-600" /> : <ShieldAlert size={16} className="text-[color:var(--color-spec-red)]" />}
          <span>{result.eligible ? 'Eligibility floor met (credit + Direct Debit).' : 'Eligibility floor NOT met (credit and/or Direct Debit).'}</span>
        </div>
        <div className="flex items-start gap-2">
          {result.ultraBlocked ? <ShieldAlert size={16} className="mt-0.5 text-amber-600" /> : <ShieldCheck size={16} className="mt-0.5 text-emerald-600" />}
          {result.ultraBlocked ? (
            <span>
              Ultra blocked by:{' '}
              <span className="text-gray-700">{result.failedGates.length ? result.failedGates.join(', ') : 'eligibility floor'}</span>
            </span>
          ) : <span>All Ultra gates satisfied (every flagged criterion = 10).</span>}
        </div>
      </CardContent>
    </Card>
  )
}

export function AuditHistory({ db, store, onAppeal, onExport, onDelete }: {
  db: Db; store: Store; onAppeal: (a: Audit) => void; onExport: (a: Audit) => void; onDelete: (a: Audit) => void
}) {
  const audits = db.audits.filter((a) => a.storeId === store.id).sort((a, b) => b.date.localeCompare(a.date))
  const retailer = db.retailers.find((r) => r.id === store.retailerId)
  const eligible = !!retailer && retailer.creditGood && retailer.directDebit
  return (
    <Card>
      <CardHeader className="flex items-center gap-2"><History size={15} className="text-ink-400" /><CardTitle>Audit History</CardTitle></CardHeader>
      <CardContent className="pt-0">
        {audits.length === 0 ? <div className="text-sm text-ink-400">No audits on file.</div> : (
          <ul className="divide-y divide-[color:var(--color-line)] text-sm">
            {audits.map((a) => {
              const res = computeScore(a.criterionScores, db.config, eligible, a.baseline?.officialTier ?? 'Standard')
              return (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-ink-800">{fmtDate(a.date)}</span>
                    <span className="tabular-nums font-semibold">{fmtScore(res.composite)}</span>
                    <TierPill tier={res.tier} />
                    {a.status && a.status !== 'final' && <Badge className="border-amber-200 bg-amber-50 capitalize text-amber-700">{a.status.replace('_', ' ')}</Badge>}
                    {a.updatedAt && <span className="text-[11px] text-ink-400">· edited</span>}
                  </span>
                  <span className="no-print flex items-center gap-1">
                    <Link to={`/audit/new?edit=${a.id}`}><Button size="sm" variant="ghost"><Pencil size={13} /> Edit</Button></Link>
                    <Button size="sm" variant="ghost" onClick={() => onAppeal(a)}><Gavel size={13} /> Appeal</Button>
                    <Button size="sm" variant="ghost" onClick={() => onExport(a)}><FileDown size={13} /> PDF</Button>
                    <Button size="sm" variant="ghost" className="text-[color:var(--color-spec-red)] hover:bg-red-50" onClick={() => onDelete(a)}><Trash2 size={13} /> Delete</Button>
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

export function FloorPlanSlot({ store }: { store: Store }) {
  return (
    <Card>
      <CardHeader><CardTitle>Floor Plan</CardTitle></CardHeader>
      <CardContent className="pt-0">
        {store.floorPlanUrl ? (
          <img src={store.floorPlanUrl} alt="Floor plan" className="w-full rounded-lg border border-[color:var(--color-line)]" />
        ) : (
          <div className="flex h-32 flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-[color:var(--color-line)] text-gray-400">
            <ImageOff size={20} />
            <span className="text-xs">Floor-plan slot — none uploaded</span>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

// ---- New-audit editor ----
const VALUES: CriterionValue[] = [1, 5, 10]
export function NewAuditDialog({ db, store, open, onClose, onSave }: {
  db: Db; store: Store; open: boolean; onClose: () => void; onSave: (a: Audit) => void
}) {
  const [scores, setScores] = useState<Record<string, CriterionValue>>({})
  const [auditor, setAuditor] = useState('')
  const [date, setDate] = useState('2026-08-15')
  const [notes, setNotes] = useState('')

  function save() {
    onSave({ id: nextAuditId(db), storeId: store.id, date, auditor, criterionScores: scores, notes, photos: [] })
    setScores({}); setNotes(''); onClose()
  }

  return (
    <Dialog open={open} onClose={onClose} title={`New audit · ${store.name}`}>
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div><Label>Auditor</Label><Input value={auditor} onChange={(e) => setAuditor(e.target.value)} /></div>
          <div><Label>Date</Label><Input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></div>
        </div>
        {db.config.categories.map((cat) => (
          <div key={cat.id}>
            <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">{cat.name}</div>
            <div className="space-y-1">
              {cat.criteria.map((cr) => (
                <div key={cr.id} className="flex items-center justify-between gap-2 text-sm">
                  <span className="truncate text-gray-700">{cr.name}{cr.gate && <span className="ml-1 text-[10px] text-amber-600">ULTRA 10</span>}</span>
                  <div className="flex gap-1">
                    {VALUES.map((v) => (
                      <button key={v} onClick={() => setScores((s) => ({ ...s, [cr.id]: v }))}
                        className={cn('h-7 w-7 rounded border text-xs font-medium', scores[cr.id] === v ? 'border-[color:var(--color-spec-red)] bg-red-50 text-[color:var(--color-spec-red-dark)]' : 'border-[color:var(--color-line)] text-gray-500 hover:bg-gray-50')}>
                        {v}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
        <div><Label>Notes</Label><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={save}><Check size={14} /> Save audit</Button>
        </div>
      </div>
    </Dialog>
  )
}
