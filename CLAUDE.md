# SalesPoint Dashboard (Network Dashboard V3: Bikes + Equipment)

Retailer network dashboard and PY27 PreBook tool for Specialized NorAm, plus the
Data Intake Studio pipeline that refreshes its feeds. Product Owner: Zac Weggeland.

## Layout

```
app/                    React 18 + TS + Vite 6 + Tailwind v4 dashboard; PreBook at app/public/prebook
sharepoint/             SPFx web part that hosts app/ in SharePoint (pilot; see its README)
tools/                  build-equipment-feed.mjs (eqsales.json -> equipment/index.json + details/)
pipeline/sales-extract/ Python refresh pipeline + Streamlit UI (port 8501)
pipeline/<siblings>/    onhand-extract, legacy-sku-map, bike-sales-build, track-street-sku
docs/                   Architecture, data contract, operations (Copilot era, dated Aug 3)
source-authority/       PY27 bridge/catalog contracts, Azure + storage contracts
```

## Run

- Node **22.x** only (Node 26 caused filesystem errors). `cd app && npm ci && npm run dev`.
- Runtime port is **5200** (pinned in vite.config.ts, strictPort). Older docs saying 5190 are stale.
- Dashboard: http://127.0.0.1:5200/ · PreBook: http://127.0.0.1:5200/prebook/index.html
- Build check: `cd app && npm run build`. Pipeline tests: `cd pipeline/sales-extract && python -m pytest`.
- PreBook test (synthetic data): `node app/public/prebook/tests/supply-month-selector.test.mjs`.

- SharePoint package: `cd sharepoint && npm ci && npm run build && npm test`.

## Data boundary (hard rule)

Real data never enters git. The app reads runtime feeds through one seam:
`vite.config.ts` serves a secured data root at `/local/*` (today `../data/secured/`
in the OneDrive Cowork V3 folder on Zac's Mac). Treat the data source as swappable:
it may move to a SharePoint library, Azure Blob/API or another store, so keep
source locations in config (env var or a git-ignored local config), never hardcoded
paths, and keep the feed contracts in `docs/DATA_CONTRACT.md` as the stable interface.
In the cloud, work against the synthetic fixtures in `app/src/data/` (from
`app/generate_data.py`) and `data/secured/README.md`. Never print, copy, or commit
retailer names, account numbers, rep names/emails or sales figures from real files.
"Code only" never means less data at runtime. The dashboard, Audit and PreBook need
full sales history, on-hand inventory and every other feed to make recommendations
and buying decisions; those load at runtime from the secured data source.
PreBook: code lives in git (`app/public/prebook/index.html` is a code-only shell);
its data loads at runtime from `<data root>/prebook/` via `/local/prebook/*`:
`appdata.js` (window.APPDATA), `onhand_feed.js`, `monthly_model_sellthrough_profiles.js`.
Never put data back into `app/public/`.
All feed reads and record saves go through `app/src/lib/dataSource.ts` (chosen per host in
`platform.ts`); components never call `fetch('/local/...')` themselves.

Data root = `$SALESPOINT_DATA_DIR` if set (shell, or git-ignored `app/.env.local`; see
`app/.env.example`), else `../data/secured` (vite.config.ts).
One-time setup from an older V3 copy whose index.html still embeds APPDATA:
`node tools/migrate-prebook-data.mjs --from "<old V3 root>" [--data-dir <root>]`
(copies byte-for-byte and checks sha256; prints hashes and counts only).

Raw exports: one shared folder feeds the refresh and Zac's other tools (PO decision, Dec 22):
`<OneDrive>/Retailer Analysis Automation/1 - Sales Data (linked to Refresh Dashboard App)`,
at the top of OneDrive, outside Cowork. Cowork holds an older same-named copy: never read it.
Resolved by `destinations.find_exports_folder()` (`$SALESPOINT_EXPORTS_DIR` overrides). Newest pull per domain + markets wins. Columns are
read by name; from Nov 2026 the exports add Channel, and only INDEPENDENT RETAIL rows are used
(own stores and e-commerce are left out, matching earlier exports). Zac's Desktop
"... alias" is a Finder alias to it: fine for drag and drop, but code must use the real path.

## Non-negotiables (from the Copilot handoff)

- Bikes and Equipment stay separate domains.
- Available Quantity is evidence, never an automatic subtraction.
- No recommendation or export SKU without a governed legacy->PY27 bridge.
- Roll up by territory number.
- Treat PreBook `APPDATA` contents as opaque: never edit its values or shape. Relocating it
  byte-for-byte from index.html into a runtime feed file is approved by the Product Owner (Dec 18).
- `/local/records/*` endpoints in vite.config.ts are dev adapters, not an API design.
- No Azure migration code until the Product Owner approves it. SharePoint work follows the
  approved pilot steps below; real data goes on a site only once its access is restricted.

## Refresh flow (current)

`Refresh Dashboard.command` -> `pipeline/sales-extract/pipeline_app.py` -> pipeline.py
promotes feeds into the V3 folder (`destinations.py` resolves it; never "Cowork 1").
Bikes: once the legacy->PY27 bridge is clear, the pipeline places `bikesales.json`
and rebuilds `sales.json` from it (`pipeline/sales-extract/build_sales_json.py`;
trailing window = the current sales.json's month count, 13 today). Each rebuild also moves
retailers to the territory number they last had activity under in the export (PO decision,
Dec 22); ties and unknown numbers stay put. The header flags
"bikes shown through <month>" whenever sales.json lags the freshness stamp.

## Hosting direction

SharePoint-only pilot, approved by the Product Owner Dec 22, 2026: SPFx web part, feeds in
a read-only library, saves in a second library, no Azure. Step 1 (web part on sample data)
is in `sharepoint/`; next are real feeds, then PreBook and saves, then the pilot group.
Audience: sales ops and commercial leadership (DMD and up), in restricted libraries on the
Retail Intelligence site. Azure (Entra-authenticated API, SQL, Blob) may come later as
another `DataSource`. Sales/equipment feeds stay static, prebuilt files. Do not put sales
data in SharePoint lists (5,000-item view threshold).

## Working rules

- Branch + pull request for every change; Zac reviews and merges.
- Ignore OneDrive conflict copies (`*-SPEC-G2X0H24HKP.*`), `*.bak`, `*.tmp-*`.
