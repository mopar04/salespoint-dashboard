import { defineConfig, loadEnv, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
import fs from 'node:fs'
import crypto from 'node:crypto'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
// Runtime data lives outside git. Default is ../data/secured; set SALESPOINT_DATA_DIR
// to point the app at another copy (OneDrive today, a synced SharePoint library later).
// It can be set in the shell, or once in the git-ignored app/.env.local (see
// .env.example). The shell wins when both are set.
const configuredRoot = loadEnv('development', here, 'SALESPOINT_').SALESPOINT_DATA_DIR
const securedRoot = path.resolve(here, configuredRoot || path.join('..', 'data', 'secured'))
if (configuredRoot && !fs.existsSync(securedRoot)) {
  console.warn(`\nSALESPOINT_DATA_DIR points to a folder that does not exist:\n  ${securedRoot}\n`)
}
const recordsRoot = path.join(securedRoot, 'Operational Records')
const csv = (value: unknown) => `"${String(value ?? '').replace(/"/g, '""')}"`
const slug = (value: unknown, fallback: string) => {
  const clean = String(value ?? '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
  return clean || fallback
}
const safeId = (value: unknown, fallback: string) => {
  const clean = String(value ?? '').replace(/[^A-Za-z0-9_-]/g, '')
  return clean || fallback
}
const writeAtomic = (file: string, content: string | Buffer) => {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  const temp = `${file}.${process.pid}.${Date.now()}.tmp`
  fs.writeFileSync(temp, content)
  fs.renameSync(temp, file)
}
const sha = (value: string | Buffer) => crypto.createHash('sha256').update(value).digest('hex')

interface Hierarchy { market?: string; country?: string; regionId?: string; regionName?: string; territoryId?: string; territoryCode?: string; retailerId?: string; retailerName?: string }
function retailerRoot(h: Hierarchy) {
  const market = slug(h.market, 'unknown-market')
  const country = slug(h.country, 'unknown-country')
  const region = `${safeId(h.regionId, 'unknown-region')}-${slug(h.regionName, 'region')}`
  const territory = `${safeId(h.territoryId ?? h.territoryCode, 'unknown-territory')}-${slug(h.territoryCode, 'territory')}`
  const retailer = `${safeId(h.retailerId, 'unknown-retailer')}-${slug(h.retailerName, 'retailer')}`
  return path.join(recordsRoot, 'markets', market, country, 'regions', region, 'territories', territory, 'retailers', retailer)
}
function auditRecordDir(h: Hierarchy, audit: { id: string; date?: string }) {
  const when = new Date(audit.date || Date.now())
  const year = Number.isFinite(when.valueOf()) ? String(when.getUTCFullYear()) : 'undated'
  const month = Number.isFinite(when.valueOf()) ? String(when.getUTCMonth() + 1).padStart(2, '0') : '00'
  return path.join(retailerRoot(h), 'audits', year, month, `audit_${safeId(audit.id, crypto.randomUUID())}`)
}
function findAuditDirs(): string[] {
  if (!fs.existsSync(recordsRoot)) return []
  const out: string[] = []
  const walk = (dir: string) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const next = path.join(dir, entry.name)
      if (entry.isDirectory()) walk(next)
      else if (entry.name === 'audit.json') out.push(path.dirname(next))
    }
  }
  walk(recordsRoot)
  return out
}
function rebuildIndexes() {
  const rows = findAuditDirs().map((dir) => {
    const audit = JSON.parse(fs.readFileSync(path.join(dir, 'audit.json'), 'utf8')) as Record<string, unknown>
    const h = (audit.recordHierarchy ?? {}) as Hierarchy
    return { auditId: String(audit.id), auditDate: String(audit.date ?? ''), retailerId: h.retailerId ?? '', territoryId: h.territoryId ?? '', regionId: h.regionId ?? '', path: path.relative(recordsRoot, dir) }
  }).sort((a, b) => b.auditDate.localeCompare(a.auditDate) || a.auditId.localeCompare(b.auditId))
  const indexRoot = path.join(recordsRoot, 'indexes')
  fs.mkdirSync(indexRoot, { recursive: true })
  const write = (name: string, list: typeof rows) => writeAtomic(path.join(indexRoot, name), ['audit_id,audit_date,retailer_id,territory_id,region_id,record_path', ...list.map((r) => [r.auditId, r.auditDate, r.retailerId, r.territoryId, r.regionId, r.path].map(csv).join(','))].join('\n') + '\n')
  write('audits.csv', rows)
  const groups: Array<[string, keyof typeof rows[number]]> = [['retailers', 'retailerId'], ['territories', 'territoryId'], ['regions', 'regionId']]
  for (const [folder, field] of groups) {
    const destination = path.join(indexRoot, folder); fs.mkdirSync(destination, { recursive: true })
    for (const key of new Set(rows.map((row) => String(row[field])).filter(Boolean))) write(path.join(folder, `${safeId(key, 'unknown')}.csv`), rows.filter((row) => String(row[field]) === key))
  }
  writeAtomic(path.join(indexRoot, 'manifest.json'), JSON.stringify({ generatedAt: new Date().toISOString(), auditCount: rows.length, rebuildable: true }, null, 2) + '\n')
}
function contentType(file: string) { return file.endsWith('.json') ? 'application/json' : file.endsWith('.js') ? 'text/javascript; charset=utf-8' : file.endsWith('.png') ? 'image/png' : file.endsWith('.pdf') ? 'application/pdf' : file.endsWith('.mp4') ? 'video/mp4' : 'application/octet-stream' }
function requestBody(req: import('node:http').IncomingMessage): Promise<Buffer> { return new Promise((resolve, reject) => { const chunks: Buffer[] = []; req.on('data', (chunk) => chunks.push(Buffer.from(chunk))); req.on('end', () => resolve(Buffer.concat(chunks))); req.on('error', reject) }) }
function savedOrder(payload: Record<string, unknown>) {
  const h = (payload.hierarchy ?? {}) as Hierarchy
  const retailer = retailerRoot(h)
  const savedAt = String(payload.savedAt ?? new Date().toISOString())
  const when = new Date(savedAt)
  const orderId = safeId(payload.orderId, crypto.randomUUID())
  const orderDir = path.join(retailer, 'prebook-orders', String(when.getUTCFullYear()), String(when.getUTCMonth() + 1).padStart(2, '0'), `order_${orderId}`)
  const existing = fs.existsSync(orderDir)
  const priorVariants = existing && fs.existsSync(path.join(orderDir, 'variants')) ? fs.readdirSync(path.join(orderDir, 'variants')).filter((name) => name.startsWith('variant_')).length : 0
  const variantNumber = priorVariants + 1
  const variantId = `variant_${String(variantNumber).padStart(3, '0')}-${slug(payload.variantLabel, 'saved-order')}`
  const variantDir = path.join(orderDir, 'variants', variantId)
  const header = (payload.header ?? {}) as Record<string, unknown>
  const headerColumns = ['order_id','variant_id','parent_order_id','variant_label','status','saved_at','retailer_id','account_number','retailer_name','market','country','region_id','territory_id','created_by','program_year','currency','source_version']
  const headerRow: Record<string, unknown> = { order_id: orderId, variant_id: variantId, parent_order_id: payload.parentOrderId ?? orderId, variant_label: payload.variantLabel ?? 'Saved order', status: payload.status ?? 'saved', saved_at: savedAt, retailer_id: h.retailerId, account_number: header.accountNumber, retailer_name: h.retailerName, market: h.market, country: h.country, region_id: h.regionId, territory_id: h.territoryId, created_by: payload.actor ?? 'Local BDM', program_year: header.programYear ?? 'PY27', currency: 'USD', source_version: 'V1-local' }
  const one = (columns: string[], row: Record<string, unknown>) => `${columns.join(',')}\n${columns.map((key) => csv(row[key])).join(',')}\n`
  fs.mkdirSync(variantDir, { recursive: true })
  writeAtomic(path.join(variantDir, 'order-header.csv'), one(headerColumns, headerRow))
  const lineColumns = ['order_id','variant_id','line_number','sku','product_name','category','family','model','tier','size','color','quantity','unit_price','extended_price','discount_pct','net_price','recommendation_source','reason_code']
  const lines = Array.isArray(payload.lines) ? payload.lines as Record<string, unknown>[] : []
  writeAtomic(path.join(variantDir, 'order-lines.csv'), [lineColumns.join(','), ...lines.map((line, index) => lineColumns.map((key) => csv(({ ...line, order_id: orderId, variant_id: variantId, line_number: index + 1, extended_price: Number(line.quantity ?? 0) * Number(line.unit_price ?? 0), net_price: Number(line.quantity ?? 0) * Number(line.unit_price ?? 0) } as Record<string, unknown>)[key])).join(','))].join('\n') + '\n')
  const summaryColumns = ['order_id','variant_id','saved_at','total_units','gross_value','discount_value','net_value','projected_sell_through','margin_estimate','program_tier','booking_status','calculation_version']
  const summary = { ...((payload.summary ?? {}) as Record<string, unknown>), order_id: orderId, variant_id: variantId, saved_at: savedAt, calculation_version: 'V1-PY27' }
  writeAtomic(path.join(variantDir, 'order-summary.csv'), one(summaryColumns, summary))
  const integrity = ['order-header.csv','order-lines.csv','order-summary.csv'].map((name) => `${sha(fs.readFileSync(path.join(variantDir, name)))}  ${name}`).join('\n') + '\n'
  writeAtomic(path.join(variantDir, 'integrity.sha256'), integrity)
  if (!existing) writeAtomic(path.join(orderDir, 'order-header.csv'), one(headerColumns, headerRow))
  const eventColumns = ['order_id','event_id','event_at','event_type','actor','variant_id','prior_variant_id','notes']
  const event = [orderId, crypto.randomUUID(), savedAt, existing ? 'variant_saved' : 'order_saved', payload.actor ?? 'Local BDM', variantId, priorVariants ? `variant_${String(priorVariants).padStart(3, '0')}` : '', payload.notes ?? ''].map(csv).join(',')
  const eventFile = path.join(orderDir, 'order-events.csv')
  if (!fs.existsSync(eventFile)) writeAtomic(eventFile, `${eventColumns.join(',')}\n${event}\n`); else fs.appendFileSync(eventFile, `${event}\n`)
  const variants = fs.readdirSync(path.join(orderDir, 'variants')).sort()
  writeAtomic(path.join(orderDir, 'order-index.csv'), `order_id,variant_id,record_path\n${variants.map((name) => [orderId, name, path.relative(recordsRoot, path.join(orderDir, 'variants', name))].map(csv).join(',')).join('\n')}\n`)
  return { orderId, variantId, path: path.relative(recordsRoot, variantDir) }
}

function securedLocalData(): Plugin {
  return { name: 'secured-local-data', configureServer(server) { server.middlewares.use(async (req, res, next) => {
    if (!req.url || !req.url.startsWith('/local/')) return next()
    const url = new URL(req.url, 'http://localhost')
    const name = decodeURIComponent(url.pathname.slice('/local/'.length))
    try {
      if (name === 'records/audits' && req.method === 'GET') {
        const audits = findAuditDirs().map((dir) => JSON.parse(fs.readFileSync(path.join(dir, 'audit.json'), 'utf8'))).sort((a, b) => String(b.date).localeCompare(String(a.date)))
        res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(audits)); return
      }
      if (name === 'records/audits' && req.method === 'POST') {
        const payload = JSON.parse((await requestBody(req)).toString('utf8')) as { audit: Record<string, unknown>; hierarchy: Hierarchy }
        const dir = auditRecordDir(payload.hierarchy, payload.audit as { id: string; date?: string }); fs.mkdirSync(path.join(dir, 'evidence'), { recursive: true })
        const priorManifest = fs.existsSync(path.join(dir, 'evidence-manifest.json')) ? JSON.parse(fs.readFileSync(path.join(dir, 'evidence-manifest.json'), 'utf8')) : { audit: [], appeal: [] }
        const record = { ...payload.audit, recordHierarchy: payload.hierarchy, recordSavedAt: new Date().toISOString() }
        writeAtomic(path.join(dir, 'audit.json'), JSON.stringify(record, null, 2) + '\n'); writeAtomic(path.join(dir, 'evidence-manifest.json'), JSON.stringify(priorManifest, null, 2) + '\n')
        writeAtomic(path.join(dir, 'integrity.sha256'), `${sha(fs.readFileSync(path.join(dir, 'audit.json')))}  audit.json\n${sha(fs.readFileSync(path.join(dir, 'evidence-manifest.json')))}  evidence-manifest.json\n`); rebuildIndexes()
        res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ ok: true, path: path.relative(recordsRoot, dir) })); return
      }
      if (name.startsWith('records/audits/') && req.method === 'DELETE') {
        const id = safeId(name.slice('records/audits/'.length), ''); const found = findAuditDirs().find((dir) => path.basename(dir) === `audit_${id}`)
        if (found) fs.rmSync(found, { recursive: true, force: true }); rebuildIndexes(); res.end('{"ok":true}'); return
      }
      if (name === 'records/evidence' && req.method === 'POST') {
        const meta = JSON.parse(String(req.headers['x-record-meta'] ?? '{}')) as { auditId: string; hierarchy: Hierarchy; bucket?: 'audit' | 'appeal'; name?: string; mime?: string }
        // Evidence belongs beside its audit, which is filed under the audit's own month.
        const dir = findAuditDirs().find((item) => path.basename(item) === `audit_${safeId(meta.auditId, '')}`) ?? auditRecordDir(meta.hierarchy, { id: meta.auditId }); const bytes = await requestBody(req); const hash = sha(bytes); const ext = (meta.name?.match(/\.[A-Za-z0-9]{1,8}$/)?.[0] ?? (meta.mime === 'image/png' ? '.png' : '.bin')).toLowerCase(); const fileName = `${hash}${ext}`
        fs.mkdirSync(path.join(dir, 'evidence'), { recursive: true }); writeAtomic(path.join(dir, 'evidence', fileName), bytes)
        const manifestFile = path.join(dir, 'evidence-manifest.json'); const manifest = fs.existsSync(manifestFile) ? JSON.parse(fs.readFileSync(manifestFile, 'utf8')) : { audit: [], appeal: [] }; const bucket = meta.bucket === 'appeal' ? 'appeal' : 'audit'
        if (!manifest[bucket].some((item: { sha256: string }) => item.sha256 === hash)) manifest[bucket].push({ sha256: hash, file: fileName, name: meta.name ?? fileName, mime: meta.mime ?? 'application/octet-stream', bytes: bytes.length, url: `/local/records/evidence/${encodeURIComponent(meta.auditId)}/${encodeURIComponent(fileName)}` })
        writeAtomic(manifestFile, JSON.stringify(manifest, null, 2) + '\n'); res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ ok: true, file: fileName, sha256: hash, url: `/local/records/evidence/${encodeURIComponent(meta.auditId)}/${encodeURIComponent(fileName)}` })); return
      }
      if (name.startsWith('records/evidence/') && req.method === 'GET') {
        const [, , auditId, fileName] = name.split('/'); const dir = findAuditDirs().find((item) => path.basename(item) === `audit_${safeId(auditId, '')}`)
        if (fileName === 'manifest') { const manifest = dir && path.join(dir, 'evidence-manifest.json'); if (!manifest || !fs.existsSync(manifest)) { res.statusCode = 404; res.end('{}'); return }; res.setHeader('Content-Type', 'application/json'); fs.createReadStream(manifest).pipe(res); return }
        const file = dir && path.join(dir, 'evidence', path.basename(fileName ?? ''))
        if (!file || !fs.existsSync(file)) { res.statusCode = 404; res.end(); return }; res.setHeader('Content-Type', contentType(file)); fs.createReadStream(file).pipe(res); return
      }
      if (name === 'records/orders' && req.method === 'POST') { const result = savedOrder(JSON.parse((await requestBody(req)).toString('utf8'))); res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ ok: true, ...result })); return }
      // Legacy local JSON remains deliberately supported as archive/fallback only.
      const file = path.resolve(securedRoot, name)
      if (!file.startsWith(`${securedRoot}${path.sep}`)) { res.statusCode = 403; res.end('{}'); return }
      if (req.method === 'POST' && name.endsWith('.json')) { writeAtomic(file, await requestBody(req)); res.setHeader('Content-Type', 'application/json'); res.end('{"ok":true}'); return }
      if (req.method === 'GET' && fs.existsSync(file)) { res.setHeader('Content-Type', contentType(file)); res.setHeader('Cache-Control', 'no-store'); fs.createReadStream(file).pipe(res); return }
      res.statusCode = 404; res.end('{}')
    } catch (error) { console.error('[secured-local-data]', error); res.statusCode = 500; res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify({ ok: false, error: 'local record operation failed' })) }
  }) } }
}
// V3 (Bikes + Equipment) serves on its own port so the frozen bikes build can
// stay running for demos at the same time. strictPort keeps it honest: it
// fails loudly instead of silently drifting to another port.
export default defineConfig({ plugins: [react(), tailwindcss(), securedLocalData()], resolve: { alias: { '@': path.resolve(here, './src') } }, server: { port: 5200, strictPort: true } })
