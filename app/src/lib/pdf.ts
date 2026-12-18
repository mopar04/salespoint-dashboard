// Audit-results PDF (pdf-lib). Scorecard + notes + embedded photos + an in-PDF
// "Appeal Score" button that opens a pre-filled email to the rep (mailto link).
import { PDFDocument, StandardFonts, rgb, PDFString } from 'pdf-lib'
import type { Db } from '@/data'
import type { Audit, Store, Retailer } from '@/types'
import { computeScore } from '@/lib/scoring'
import { loadPhotos } from '@/lib/localData'
import { fmtDate } from '@/lib/utils'
import type { ElevationPlan } from '@/lib/elevation'

function dataUrlToBytes(dataUrl: string): { bytes: Uint8Array; png: boolean } {
  const [head, b64] = dataUrl.split(',')
  const bin = atob(b64 ?? '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
  return { bytes, png: /png/i.test(head) }
}

function wrap(s: string, n: number): string[] {
  const out: string[] = []
  let cur = ''
  for (const w of s.split(/\s+/)) {
    if ((cur + ' ' + w).trim().length > n) { if (cur) out.push(cur.trim()); cur = w } else cur += ' ' + w
  }
  if (cur.trim()) out.push(cur.trim())
  return out
}

export async function buildAuditPdf(db: Db, audit: Audit, store: Store, retailer: Retailer | undefined, repEmail: string): Promise<Uint8Array> {
  const eligible = !!retailer && retailer.creditGood && retailer.directDebit
  const res = computeScore(audit.criterionScores, db.config, eligible)
  const doc = await PDFDocument.create()
  const font = await doc.embedFont(StandardFonts.Helvetica)
  const bold = await doc.embedFont(StandardFonts.HelveticaBold)
  const M = 48
  let page = doc.addPage([612, 792])
  let y = 792 - M
  const red = rgb(0.898, 0.098, 0.216), ink = rgb(0.12, 0.13, 0.14), gray = rgb(0.42, 0.45, 0.5), midGray = rgb(0.58, 0.6, 0.64)
  const t = (s: string, x: number, yy: number, size = 10, f = font, c = ink) => page.drawText(s, { x, y: yy, size, font: f, color: c })
  const ensure = (space = 40) => { if (y < M + space) { page = doc.addPage([612, 792]); y = 792 - M } }

  t('SPECIALIZED — Tailwind Partnership PY27', M, y, 9, bold, red); y -= 22
  t(retailer?.name ?? store.name, M, y, 18, bold); y -= 16
  t(`${store.city ? store.city + ', ' : ''}${store.state}   ·   Acct ${retailer?.accountNumber ?? ''}`, M, y, 9, font, gray); y -= 13
  t(`Audited ${fmtDate(audit.date)} by ${audit.auditor}${audit.status && audit.status !== 'final' ? `   ·   ${audit.status.replace('_', ' ')}` : ''}`, M, y, 9, font, gray); y -= 24

  t('Composite', M, y + 4, 9, font, gray)
  t(`${res.composite != null ? res.composite.toFixed(2) : '—'} / 10     ${res.tier}`, M + 70, y, 16, bold, red); y -= 28

  for (const cat of db.config.categories) {
    ensure(40)
    const cs = res.categories.find((c) => c.categoryId === cat.id)?.score
    t(`${cat.name}  (${Math.round(cat.weight * 100)}%)`, M, y, 11, bold)
    t(cs != null ? cs.toFixed(1) : '—', 545, y, 11, bold); y -= 15
    for (const cr of cat.criteria) {
      ensure(16)
      const v = audit.criterionScores[cr.id]
      const nf = cr.gate ? bold : font            // gated (10-required) criteria stand out
      t(cr.name, M + 12, y, 9, nf, cr.gate ? ink : gray)
      if (cr.gate) t('10 Required for Ultra', M + 12 + nf.widthOfTextAtSize(cr.name, 9) + 8, y, 7.5, font, midGray)
      t(v != null ? String(v) : '—', 548, y, 9); y -= 12
    }
    y -= 5
  }

  if (audit.notes) {
    ensure(40); t('Notes', M, y, 11, bold); y -= 14
    for (const line of wrap(audit.notes, 95)) { ensure(14); t(line, M, y, 9, font, gray); y -= 12 }
    y -= 6
  }

  const entry = await loadPhotos(audit.id)
  const pics = [...entry.audit, ...entry.appeal]
  if (pics.length) {
    ensure(110); t('Photo evidence', M, y, 11, bold); y -= 96
    let x = M
    for (const p of pics.slice(0, 8)) {
      try {
        const source = p.dataUrl ?? (p.url ? `data:image/jpeg;base64,${btoa(String.fromCharCode(...new Uint8Array(await (await fetch(p.url)).arrayBuffer())))}` : '')
        if (!source) continue
        const { bytes, png } = dataUrlToBytes(source)
        const img = png ? await doc.embedPng(bytes) : await doc.embedJpg(bytes)
        const d = img.scaleToFit(115, 85)
        if (x + d.width > 612 - M) { x = M; y -= 96; ensure(96) }
        page.drawImage(img, { x, y, width: d.width, height: d.height })
        x += d.width + 10
      } catch { /* skip unreadable image */ }
    }
    y -= 18
  }

  if (audit.appeal?.retailerResponse) {
    ensure(50); t('Appeal on file', M, y, 11, bold, red); y -= 14
    for (const line of wrap('Retailer: ' + audit.appeal.retailerResponse, 95)) { ensure(14); t(line, M, y, 9, font, gray); y -= 12 }
    y -= 6
  }

  // "Appeal Score" button -> mailto the rep (subtle outlined pill, not a filled block)
  ensure(46)
  const bx = M, by = y - 26, bw = 116, bh = 20
  page.drawRectangle({ x: bx, y: by, width: bw, height: bh, borderColor: red, borderWidth: 0.8, color: rgb(1, 1, 1) })
  t('Appeal Score', bx + 13, by + 6.5, 9.5, bold, red)
  t('>', bx + bw - 13, by + 6, 9.5, bold, red)
  try {
    const subject = encodeURIComponent(`Tailwind audit appeal — ${store.name} (${audit.date})`)
    const body = encodeURIComponent(`Retailer ${retailer?.name ?? store.name} (acct ${retailer?.accountNumber ?? ''}) requests an appeal of the PY27 audit dated ${audit.date} — score ${res.composite != null ? res.composite.toFixed(2) : ''} (${res.tier}).\n\nReason for appeal:\n\n`)
    const annot = doc.context.register(doc.context.obj({
      Type: 'Annot', Subtype: 'Link', Rect: [bx, by, bx + bw, by + bh], Border: [0, 0, 0],
      A: { Type: 'Action', S: 'URI', URI: PDFString.of(`mailto:${repEmail}?subject=${subject}&body=${body}`) },
    }))
    page.node.addAnnot(annot)
  } catch { /* annotation best-effort */ }
  t('Retailer — tap to email your rep and start an appeal.', M, by - 12, 7.5, font, midGray)

  return doc.save()
}

export async function buildElevationPdf({ retailerName, auditDate, plan, officialTier, tierSource }: {
  retailerName: string
  auditDate: string
  plan: ElevationPlan
  officialTier: string
  tierSource: string
}): Promise<Uint8Array> {
  const doc = await PDFDocument.create()
  const font = await doc.embedFont(StandardFonts.Helvetica)
  const bold = await doc.embedFont(StandardFonts.HelveticaBold)
  const M = 48, W = 612, H = 792
  const red = rgb(0.898, 0.098, 0.216), ink = rgb(0.12, 0.13, 0.14), gray = rgb(0.42, 0.45, 0.5), violet = rgb(0.35, 0.2, 0.62)
  let page = doc.addPage([W, H]); let y = H - M
  const t = (s: string, x: number, yy: number, size = 10, f = font, c = ink) => page.drawText(s, { x, y: yy, size, font: f, color: c })
  const ensure = (space = 42) => { if (y < M + space) { page = doc.addPage([W, H]); y = H - M } }
  const lines = (text: string, width: number, size = 9) => {
    const words = text.split(/\s+/); const output: string[] = []; let line = ''
    for (const word of words) { const candidate = line ? `${line} ${word}` : word; if (font.widthOfTextAtSize(candidate, size) > width && line) { output.push(line); line = word } else line = candidate }
    if (line) output.push(line); return output
  }
  const paragraph = (text: string, x: number, width: number, size = 9, color = gray) => { for (const line of lines(text, width, size)) { ensure(14); t(line, x, y, size, font, color); y -= size + 3 } }

  t('SPECIALIZED — Tailwind Partnership PY27', M, y, 9, bold, red); y -= 23
  t('How to Elevate This Score', M, y, 20, bold, violet); y -= 18
  t(retailerName || 'Selected retailer', M, y, 11, bold); y -= 14
  t(`Scorecard review date: ${auditDate}`, M, y, 9, font, gray); y -= 24
  t('Scorecard recommendation', M, y + 4, 8, bold, gray)
  t(`${plan.composite?.toFixed(2) ?? '—'} / 10`, M + 125, y, 15, bold, violet); y -= 22
  t(`Reaching for: ${plan.target} scorecard recommendation at ${plan.targetFloor.toFixed(1)}${plan.delta === null ? '' : plan.delta > 0 ? ` · ${plan.delta.toFixed(2)} to go` : ' · score threshold met'}`, M, y, 9, font, ink); y -= 14
  t(`Current BDM-verified tier: ${officialTier}${tierSource ? ` · ${tierSource}` : ''}`, M, y, 9, bold, ink); y -= 22

  if (plan.gates.length) {
    ensure(54); t(`Gate items requiring a 10 for Ultra (${plan.gates.length})`, M, y, 11, bold, red); y -= 15
    for (const gate of plan.gates) { ensure(40); t(`${gate.name} — ${gate.current ?? 'Not scored'} → 10`, M, y, 9, bold); y -= 12; paragraph(`10 anchor: ${gate.anchor10}`, M + 10, W - 2 * M - 10, 8, gray); y -= 5 }
  }

  ensure(42); t('Ranked action levers by weighted composite impact', M, y, 11, bold); y -= 15
  paragraph('Each impact is simulated through the scorecard’s weighted composite engine by moving that criterion to its 10 anchor. This supports a BDM conversation; it is not an official tier determination.', M, W - 2 * M, 8, gray); y -= 6
  for (const [index, lever] of plan.levers.entries()) {
    ensure(45); t(`${index + 1}. ${lever.name}${lever.gate ? ' [Ultra gate]' : ''}`, M, y, 9.5, bold); t(`+${lever.impact.toFixed(2)}`, 520, y, 9.5, bold, violet); y -= 12
    t(`${lever.categoryName} · ${lever.current ?? 'Not scored'} → 10`, M + 10, y, 8.5, font, gray); y -= 11
    paragraph(`Action to verify: ${lever.anchor10}`, M + 10, W - 2 * M - 10, 8.5, ink); y -= 5
  }

  ensure(82); t('Program references and verification', M, y, 11, bold); y -= 14
  paragraph('Master scorecard: NA PY27 Tailwinds Scorecard_6.25.26.xlsx (category weights, criterion weights, 1/5/10 anchors, and Ultra gates).', M, W - 2 * M, 8.5, gray)
  paragraph('Program guide: Tailwind Partnership 2027 FINAL USA v5 2.pdf (PY27 program context and requirements).', M, W - 2 * M, 8.5, gray)
  paragraph(`BDM verification disclaimer: This action plan is a scorecard recommendation only. It does not grant, change, or verify an official Tailwind tier. The current BDM-verified tier is ${officialTier}; BDM verification remains required.`, M, W - 2 * M, 8.5, red)
  return doc.save()
}

export function downloadPdf(bytes: Uint8Array, filename: string) {
  const arrayBuffer = new ArrayBuffer(bytes.byteLength)
  new Uint8Array(arrayBuffer).set(bytes)
  const blob = new Blob([arrayBuffer], { type: 'application/pdf' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
