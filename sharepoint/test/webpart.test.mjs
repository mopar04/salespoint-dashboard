// Loads the packaged web part in a stand-in SharePoint page and walks every
// screen. The page has a script policy like SharePoint's, and styles that would
// break the dashboard if they reached it. Run after "npm run build".
//
//   node test/webpart.test.mjs [--compare http://127.0.0.1:5200] [--shots <folder>]
//
// --compare checks each screen's text against the Mac version running on sample data.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const { chromium } = createRequire(import.meta.url)('playwright')
const here = path.dirname(fileURLToPath(import.meta.url))
const arg = (name) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : undefined }
const compare = arg('--compare'), shots = arg('--shots')
const dist = path.join(here, '../dist')
const bundle = fs.readdirSync(dist).find((f) => /^sales-point-web-part.*\.js$/.test(f))
assert.ok(bundle, 'Build the package first: npm run build')

const page = `<!doctype html><html style="font-size:10px"><head><style>
  * { letter-spacing: 3px } button { background: lime !important; border-radius: 0 } h1 { font-size: 80px }
  body { margin: 0; font: 20px serif; color: purple } a { color: orange !important }
</style></head><body><div id="suite" style="height:48px"><h1 style="margin:0;font-size:20px">SharePoint header</h1></div>
<div id="part"></div><script src="/host.js"></script><script src="/bundle.js"></script></body></html>`
// The two SharePoint modules the web part asks for, reduced to what it uses.
const host = `window.define = function () {
  const args = [...arguments], factory = args.pop(), deps = args.pop()
  const stubs = {
    '@microsoft/sp-core-library': { Version: { parse: (v) => v } },
    '@microsoft/sp-webpart-base': { BaseClientSideWebPart: function () {} },
  }
  const missing = deps.filter((d) => !stubs[d]); if (missing.length) throw new Error('Unexpected dependency ' + missing)
  const WebPart = factory(...deps.map((d) => stubs[d])).default
  window.part = new WebPart(); window.part.domElement = document.getElementById('part')
  window.part.render(); window.part.render()
}; window.define.amd = true`
const server = http.createServer((req, res) => {
  const url = req.url.split('?')[0]
  const body = { '/': page, '/host.js': host, '/bundle.js': fs.readFileSync(path.join(dist, bundle)) }[url]
  if (body === undefined) { res.statusCode = 404; res.end(); return }
  res.setHeader('Content-Type', url === '/' ? 'text/html; charset=utf-8' : 'text/javascript; charset=utf-8')
  res.setHeader('Content-Security-Policy', "script-src 'self'")
  res.end(body)
}).listen(0)
const base = `http://127.0.0.1:${server.address().port}/`

const data = (name) => JSON.parse(fs.readFileSync(path.join(here, '../../app/src/data', `${name}.json`), 'utf8'))
const regions = data('regions'), territories = data('territories'), retailers = data('retailers'), stores = data('stores'), audits = data('audits')
const store = stores.find((s) => audits.some((a) => a.storeId === s.id))
const retailer = retailers.find((r) => r.id === store.retailerId)
const terr = territories.find((t) => t.id === store.territoryId)
const routes = {
  overview: '/', us: '/market/US', canada: '/market/Canada', mexico: '/market/Mexico',
  region: `/region/${terr.regionId}`, territory: `/region/${terr.regionId}/territory/${terr.id}`,
  retailer: `/region/${terr.regionId}/territory/${terr.id}/retailer/${retailer.id}`, audit: `/audit/new?store=${store.id}`,
}
for (const r of regions) routes[`region-${r.id}`] = `/region/${r.id}`

const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const tab = await context.newPage()
const problems = [], requests = []
tab.on('pageerror', (e) => problems.push(e.message))
tab.on('console', (m) => { if (m.type() === 'error' && !/favicon|404/.test(m.text())) problems.push(m.text()) })
tab.on('request', (r) => requests.push(r.url()))
const mac = compare ? await context.newPage() : null
tab.setDefaultTimeout(5000)
const norm = (t) => t.replace(/\s+/g, ' ').trim()

try {
  await tab.goto(base)
  for (const [name, route] of Object.entries(routes)) {
    await tab.evaluate((r) => { location.hash = '#' + r }, route)
    await tab.waitForTimeout(250)
    const text = norm(await tab.locator('main').first().innerText())
    assert.ok(text.length > 30 && !/not found/i.test(text), `${name}: ${text.slice(0, 120)}`)
    if (shots) await tab.screenshot({ path: path.join(shots, `${name}-sharepoint.png`) })
    if (mac) {
      await mac.goto(compare + route); await mac.locator('main').first().waitFor(); await mac.waitForTimeout(250)
      assert.equal(text, norm(await mac.locator('main').first().innerText()), `${name} differs from the Mac version`)
      if (shots) await mac.screenshot({ path: path.join(shots, `${name}-mac.png`) })
    }
  }

  // The page's own styles stay out, and sizes ignore its 10px root font.
  await tab.evaluate((r) => { location.hash = '#' + r }, routes.retailer)
  const style = await tab.getByRole('heading', { name: retailer.name, level: 1 }).evaluate((el) => { const s = getComputedStyle(el); return [s.fontSize, s.letterSpacing, s.fontFamily] })
  assert.deepEqual(style.slice(0, 2), ['20px', 'normal']); assert.ok(!/^serif/.test(style[2]))
  assert.equal(await tab.locator('#suite h1').evaluate((el) => getComputedStyle(el).letterSpacing), '3px')
  // It fits below the header without a second scrollbar on the page.
  assert.ok(await tab.evaluate(() => document.documentElement.scrollHeight <= innerHeight), 'page scrolls')

  // PreBook is off, links work by click, and an audit can be added and seen.
  assert.ok(await tab.getByRole('button', { name: /Prebook/ }).isDisabled())
  tab.on('dialog', (d) => d.accept())
  await tab.getByRole('button', { name: 'New audit' }).click()
  await tab.waitForFunction(() => location.hash.startsWith('#/audit/new'))
  for (const five of await tab.getByRole('button', { name: /score 10$/ }).all()) await five.click()
  if (shots) await tab.screenshot({ path: path.join(shots, 'audit-filled.png') })
  await tab.locator('input[type=file][multiple]').first().setInputFiles({ name: 'floor.png', mimeType: 'image/png', buffer: Buffer.from('x') })
  await tab.getByRole('button', { name: 'Submit Scorecard Review' }).click()
  await tab.getByText('Saved. You can continue').waitFor()
  await tab.getByRole('button', { name: 'Return to Retailer Home Page' }).click()
  await tab.waitForFunction(() => location.hash.includes('/retailer/'))
  await tab.evaluate(() => { location.hash = '#/' })
  await tab.getByText(String(audits.length + 1), { exact: true }).first().waitFor()

  assert.deepEqual(await tab.evaluate(() => [localStorage.length, sessionStorage.length]), [0, 0], 'browser storage was used')
  assert.deepEqual(requests.filter((u) => !u.startsWith(base) && !u.startsWith('blob:')), [], 'outside requests')
  assert.deepEqual(requests.filter((u) => u.includes('/local/')), [], 'Mac-only requests')
  await tab.evaluate(() => window.part.onDispose())
  assert.equal(await tab.locator('main').count(), 0)
  assert.deepEqual(problems, [])
  console.log(`Web part: ${Object.keys(routes).length} screens OK${mac ? ', text matches the Mac version' : ''}`)
} catch (e) { console.error('Page problems:', problems.slice(0, 5)); throw e } finally {
  await browser.close(); server.close()
}
