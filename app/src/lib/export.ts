// Backup / restore: JSON export (full, restorable), CSV export (per-door
// scorecard), and a printable view (window.print via the detail page).
import type { Db } from '@/data'
import { storeResult } from './rollup'

export function exportJson(db: Db): string {
  return JSON.stringify(db, null, 2)
}

export function parseDbJson(text: string): Db {
  const obj = JSON.parse(text)
  for (const k of ['market', 'regions', 'territories', 'retailers', 'stores', 'audits', 'config']) {
    if (!(k in obj)) throw new Error(`Restore file is missing "${k}".`)
  }
  return obj as Db
}

function csvCell(v: unknown): string {
  const s = v === null || v === undefined ? '' : String(v)
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

// Flat per-door scorecard — one row per store/door with composite + category scores.
export function exportStoresCsv(db: Db): string {
  const cats = db.config.categories
  const header = [
    'Store ID', 'Door', 'Retailer', 'Account', 'Territory', 'Rep', 'Region', 'Country',
    'City', 'State', 'Latest Audit', 'Composite', 'Tier', 'Eligible', 'Ultra Blocked',
    ...cats.map((c) => c.name),
  ]
  const rows = db.stores.map((s) => {
    const retailer = db.retailers.find((r) => r.id === s.retailerId)
    const terr = db.territories.find((t) => t.id === s.territoryId)
    const region = db.regions.find((r) => r.id === s.regionId)
    const la = db.audits
      .filter((a) => a.storeId === s.id)
      .sort((a, b) => b.date.localeCompare(a.date))[0]
    const res = storeResult(db, s)
    const catScores = cats.map((c) => res?.categories.find((x) => x.categoryId === c.id)?.score ?? '')
    return [
      s.id, s.name, retailer?.name ?? '', retailer?.accountNumber ?? '', terr?.code ?? '',
      terr?.rep.name ?? '', region?.name ?? '', s.country, s.city, s.state,
      la?.date ?? '', res?.composite ?? '', res?.tier ?? '',
      res ? (res.eligible ? 'Yes' : 'No') : '', res ? (res.ultraBlocked ? 'Yes' : 'No') : '',
      ...catScores,
    ].map(csvCell).join(',')
  })
  return [header.map(csvCell).join(','), ...rows].join('\n')
}

export function download(filename: string, content: string, mime = 'text/plain') {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
