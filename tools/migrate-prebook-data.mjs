#!/usr/bin/env node
// One-time move of PreBook's runtime data out of app/public/prebook/ into the
// secured data folder (outside git), so PreBook's code can live in the repo.
//
//   node tools/migrate-prebook-data.mjs --from "<old V3 root>" [--data-dir <dir>] [--check]
//
// --from      a V3 folder whose app/public/prebook/index.html still embeds
//             window.APPDATA (the pre-split version).
// --data-dir  where runtime data lives. Defaults to $SALESPOINT_DATA_DIR, then
//             <repo>/data/secured. Output goes to <data-dir>/prebook/.
// --check     verify only; write nothing.
//
// APPDATA is copied byte-for-byte: the exact JSON text between
// "window.APPDATA=" and the closing ";</script>" is written unchanged, and its
// sha256 is checked after writing. Values and shape are never touched.
// Prints counts and hashes only, never data.

import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import { fileURLToPath } from 'node:url'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const opt = (name) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : undefined }
const from = opt('--from')
const check = args.includes('--check')
const dataDir = path.resolve(opt('--data-dir') || process.env.SALESPOINT_DATA_DIR || path.join(repo, 'data', 'secured'))
if (!from) { console.error('usage: node tools/migrate-prebook-data.mjs --from "<old V3 root>" [--data-dir <dir>] [--check]'); process.exit(2) }

const sha = (buf) => crypto.createHash('sha256').update(buf).digest('hex')
const srcPrebook = path.join(path.resolve(from), 'app', 'public', 'prebook')
const outDir = path.join(dataDir, 'prebook')

const MARK = '<script>window.APPDATA='
const html = fs.readFileSync(path.join(srcPrebook, 'index.html'), 'utf8')
const start = html.indexOf(MARK)
if (start < 0) { console.error('No inline window.APPDATA in source index.html (already split?)'); process.exit(1) }
if (html.indexOf(MARK, start + 1) >= 0) { console.error('More than one inline APPDATA block; refusing.'); process.exit(1) }
const jsonStart = start + MARK.length
const end = html.indexOf(';</script>', jsonStart)
if (end < 0) { console.error('APPDATA block is not terminated by ;</script>'); process.exit(1) }
const json = html.slice(jsonStart, end)
const parsed = JSON.parse(json) // must be valid JSON; throws otherwise
const summary = Object.fromEntries(Object.entries(parsed).map(([k, v]) => [k, Array.isArray(v) ? v.length : typeof v]))

const appdata = Buffer.from(`window.APPDATA=${json};\n`, 'utf8')
const files = [
  { name: 'appdata.js', buf: appdata, payloadSha: sha(Buffer.from(json, 'utf8')) },
  ...['monthly_model_sellthrough_profiles.js', 'onhand_feed.js'].map((name) => {
    const src = path.join(srcPrebook, 'data', name)
    return fs.existsSync(src) ? { name, buf: fs.readFileSync(src) } : { name, missing: src }
  }),
]

console.log(`APPDATA: ${json.length} bytes, sha256 ${sha(Buffer.from(json, 'utf8'))}`)
console.log(`APPDATA keys: ${JSON.stringify(summary)}`)
console.log(`${check ? 'Would write' : 'Writing'} to ${outDir}`)
if (!check) fs.mkdirSync(outDir, { recursive: true })
let failed = false
for (const f of files) {
  if (f.missing) { console.warn(`  ! ${f.name}: not found at source, skipped`); continue }
  const dest = path.join(outDir, f.name)
  if (!check) {
    const tmp = `${dest}.tmp-${process.pid}`
    fs.writeFileSync(tmp, f.buf); fs.renameSync(tmp, dest)
    const ok = sha(fs.readFileSync(dest)) === sha(f.buf)
    failed ||= !ok
    console.log(`  ${ok ? '✓' : '✗'} ${f.name} ${f.buf.length} bytes sha256 ${sha(f.buf)}`)
  } else {
    console.log(`  · ${f.name} ${f.buf.length} bytes sha256 ${sha(f.buf)}`)
  }
}
if (failed) { console.error('Hash mismatch after write.'); process.exit(1) }
console.log(check ? 'Check only; nothing written.' : 'Done. Start the app and open /prebook/index.html.')
