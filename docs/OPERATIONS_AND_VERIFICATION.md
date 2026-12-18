# Operations and Verification

## Node and local runtime

Use Node 22. The known safe local runtime is:

```bash
export PATH="/opt/homebrew/opt/node@22/bin:$PATH"
node --version
npm ci
npm run build
npm run dev -- --host 127.0.0.1 --port 5190 --strictPort
```

Expected routes:

```text
http://127.0.0.1:5190/
http://127.0.0.1:5190/prebook/index.html
```

## iCloud operating discipline

The original V1 runtime is shared between personal and IT-managed work Macs by iCloud Drive.

1. Wait until source files are fully downloaded/synced before restarting Vite.
2. If port 5190 is held by an old process, stop that listener before starting a new server.
3. A launcher or browser tab can show stale source when it reuses an existing listener.
4. Hard-refresh after a source change.
5. Do not assume a recovery folder is an active populated runtime.

## Required smoke checks

### Dashboard

- App loads with populated hierarchy.
- Bikes sales are visible.
- Equipment summary appears at Network and country/market scope.
- Equipment category/family/model disclosure does not collapse its parent when a nested row is toggled.
- Confirm Bikes and Equipment are separate domains.

### PreBook

- Store Overview → Recommended Buy navigation works from both header and overview CTA.
- Recommended Buy loads the selected retailer baseline.
- Month selector is Jan–Dec display order; default is all selected.
- A selected sell-in month uses the factual prior-year sell-through month two months later.
- A changed month selection changes baseline and Optimize My Order inherits it.
- Unresolved legacy mapping count/download is available when applicable.

### Data integrity

- `sales.json`, `equipment/index.json`, and scope detail JSON parse.
- Equipment logical scope filenames match decoded runtime scope names.
- PreBook embedded APPDATA parses with `JSON.parse`; do not rewrite it.
- Runtime is built under Node 22.

## Local persistence and enterprise boundary

Local writes work only when served by Dashboard Vite middleware. A standalone/static PreBook preview is view/download only.

Before multi-user deployment, preserve UI behavior but replace local write endpoints with authenticated APIs. The logical storage contract is documented in `source-authority/V1_AUDIT_AND_PREBOOK_RECORD_STORAGE_CONTRACT.md`.
