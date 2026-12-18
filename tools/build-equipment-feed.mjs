import fs from 'node:fs'
import path from 'node:path'

// Build the compact equipment runtime feed (index.json + lazy per-scope
// details) from an eqsales.json source.
//
// Input resolution, in order:
//   1. a path passed on the command line   node build-equipment-feed.mjs <path>
//   2. the EQSALES_PATH environment variable
//   3. the default location below
//
// The source deliberately lives OUTSIDE the output directory: this script
// replaces the whole equipment folder, so an input stored inside it would be
// destroyed by its own run.

const root = path.resolve(import.meta.dirname, '..')
const DEFAULT_RAW = path.join(root, 'data/secured/equipment-source/eqsales.json')

const rawPath = process.argv[2]
  ? path.resolve(process.argv[2])
  : (process.env.EQSALES_PATH ? path.resolve(process.env.EQSALES_PATH) : DEFAULT_RAW)

const salesPath = path.join(root, 'data/secured/sales.json')
const rosterPath = path.join(root, 'data/secured/roster.json')
const outDir = path.join(root, 'data/secured/equipment')

for (const [label, p] of [['equipment source', rawPath], ['sales.json', salesPath], ['roster.json', rosterPath]]) {
  if (!fs.existsSync(p)) {
    console.error(`Missing ${label}: ${p}`)
    if (label === 'equipment source') {
      console.error('Pass a path as the first argument, set EQSALES_PATH, or place the file at the default location above.')
    }
    process.exit(1)
  }
}

const raw = JSON.parse(fs.readFileSync(rawPath, 'utf8'))
const bikes = JSON.parse(fs.readFileSync(salesPath, 'utf8'))
const roster = JSON.parse(fs.readFileSync(rosterPath, 'utf8'))
const months = raw.meta?.months ?? []
const monthCount = months.length || 12
const retailerByAccount = new Map((bikes.retailers ?? []).map(r => [String(r.accountNumber).replace(/\D/g, ''), r]))
const territoryById = new Map([...(roster.territories ?? []), ...(bikes.territories ?? [])].map(t => [t.id, t]))
const regionById = new Map((roster.regions ?? []).map(r => [r.id, r]))
const scopes = new Map()
const mappedAccounts = new Set()
let unmatchedRecords = 0

function blank() { return { sellInUSD: 0, sellInQty: 0, sellThruQty: 0, sellInUSDByMonth: Array(monthCount).fill(0), sellInQtyByMonth: Array(monthCount).fill(0), sellThruByMonth: Array(monthCount).fill(0), byCategory: {}, byCategoryIn: {}, byLineRev: {} } }
function scope(id, label, kind) { if (!scopes.has(id)) scopes.set(id, { id, label, kind, summary: blank(), tree: {} }); return scopes.get(id) }
function add(s, r) {
  const m = r.metrics ?? {}; const inQ = m.sellInQty ?? []; const thru = m.sellThroughQty ?? []; const rev = m.sellInRevenueUSD ?? []
  for (let i = 0; i < monthCount; i++) { s.sellInQty += Number(inQ[i] ?? 0); s.sellThruQty += Number(thru[i] ?? 0); s.sellInUSD += Number(rev[i] ?? 0); s.sellInQtyByMonth[i] += Number(inQ[i] ?? 0); s.sellThruByMonth[i] += Number(thru[i] ?? 0); s.sellInUSDByMonth[i] += Number(rev[i] ?? 0) }
  const cat = r.category || 'Uncategorized'; s.byCategory[cat] = (s.byCategory[cat] ?? 0) + thru.reduce((a, v) => a + Number(v ?? 0), 0); s.byCategoryIn[cat] = (s.byCategoryIn[cat] ?? 0) + inQ.reduce((a, v) => a + Number(v ?? 0), 0); s.byLineRev[cat] = (s.byLineRev[cat] ?? 0) + rev.reduce((a, v) => a + Number(v ?? 0), 0)
}
function treeAdd(tree, r) {
  const cat = r.category || 'Uncategorized', fam = r.family || 'Uncategorized', model = r.model || 'Unspecified'; const c = tree[cat] ??= { summary: blank(), families: {} }; const f = c.families[fam] ??= { summary: blank(), models: {} }; const mod = f.models[model] ??= blank(); add(c.summary, r); add(f.summary, r); add(mod, r)
}
function apply(target, r) { add(target.summary, r); treeAdd(target.tree, r) }

for (const r of raw.records ?? []) {
  const account = String(r.customer ?? '').match(/-\s*(\d+)\s*$/)?.[1]
  const retailer = account ? retailerByAccount.get(account) : undefined
  const targets = [scope('network', 'Network', 'network')]
  if (retailer) {
    mappedAccounts.add(retailer.id)
    const territory = territoryById.get(retailer.territoryId)
    const region = territory && regionById.get(territory.regionId)
    targets.push(scope(retailer.id, retailer.name, 'retailer'))
    if (territory) targets.push(scope(`territory:${territory.id}`, territory.code, 'territory'))
    if (region) {
      targets.push(scope(`region:${region.id}`, region.name, 'region'))
      targets.push(scope(`country:${region.country}`, region.country, 'country'))
    }
  } else unmatchedRecords++
  for (const t of targets) apply(t, r)
}

// Build into a temporary directory, then swap it into place. A crash partway
// through therefore leaves the live equipment feed untouched instead of
// deleting it and failing before the replacement is written.
const tmpDir = `${outDir}.tmp-${process.pid}`
const oldDir = `${outDir}.old-${process.pid}`
fs.rmSync(tmpDir, { recursive: true, force: true })
fs.mkdirSync(path.join(tmpDir, 'details'), { recursive: true })

const summaries = {}
for (const s of scopes.values()) {
  summaries[s.id] = { label: s.label, kind: s.kind, ...s.summary }
  fs.writeFileSync(path.join(tmpDir, 'details', `${s.id}.json`), JSON.stringify({ scope: s.id, label: s.label, categories: s.tree }))
}
const index = { meta: { months, source: path.basename(rawPath), sourcePath: rawPath, generatedAt: new Date().toISOString(), rawRecords: raw.records?.length ?? 0, mappedRecords: (raw.records?.length ?? 0) - unmatchedRecords, unmatchedRecords, mappedRetailers: mappedAccounts.size }, summaries }
fs.writeFileSync(path.join(tmpDir, 'index.json'), JSON.stringify(index))

let swapped = false
try {
  if (fs.existsSync(outDir)) fs.renameSync(outDir, oldDir)
  fs.renameSync(tmpDir, outDir)
  swapped = true
  fs.rmSync(oldDir, { recursive: true, force: true })
} catch (err) {
  if (!swapped && fs.existsSync(oldDir) && !fs.existsSync(outDir)) {
    fs.renameSync(oldDir, outDir)   // put the previous feed back
  }
  fs.rmSync(tmpDir, { recursive: true, force: true })
  console.error(`Failed to replace the equipment feed: ${err.message}`)
  console.error('The previous feed has been left in place.')
  process.exit(1)
}

console.log(JSON.stringify({ index: path.join(outDir, 'index.json'), source: rawPath, scopes: scopes.size, rawRecords: index.meta.rawRecords, mappedRecords: index.meta.mappedRecords, unmatchedRecords, mappedRetailers: mappedAccounts.size }))
