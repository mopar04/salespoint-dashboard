# data/secured — runtime feeds & the roster injection pattern

The app loads these files at runtime (via the Vite local middleware in dev, and via
the authenticated API in the Azure target).

| File | Committed? | Notes |
|---|---|---|
| `sales.json` | ❌ No | Bikes sell-in/sell-through feed (real data) |
| `equipment/` | ❌ No | Compact index + lazy scope-detail files (real data) |
| `prebook/appdata.js` | ❌ No | PreBook `window.APPDATA`, moved byte-for-byte out of index.html |
| `prebook/onhand_feed.js` | ❌ No | PreBook on-hand side-car (`window.PREBOOK_ONHAND`), written by the pipeline |
| `prebook/monthly_model_sellthrough_profiles.js` | ❌ No | PreBook monthly history profiles |
| `roster.sample.json` | ✅ Yes | **DE-IDENTIFIED** — synthetic names/emails, real structure |
| `roster.json` | ❌ **No — git-ignored** | **Real personnel data. Never commit.** |

This whole folder is git-ignored except this README and `*.sample.json`. Point the
app at a different copy by setting `SALESPOINT_DATA_DIR` in `app/.env.local` (copy
`app/.env.example`), or for one run with `SALESPOINT_DATA_DIR=/path/to/secured npm run dev`.

## Why roster.json is not in the repo

`roster.json` contains real NA sales-org names and emails (personnel PII). Committing
it to git — even a private repo — puts PII into version history permanently and leaks
it on any fork, clone, or visibility change. It is therefore **git-ignored**, and only
the de-identified `roster.sample.json` is committed.

`roster.sample.json` preserves **all** structure the app needs — market, region IDs,
territory IDs, codes, and locations are identical to production — so the app builds and
runs fully. Only the human names/emails are synthetic (`Rep NN (Sample)` /
`rep.nn.sample@example.com`).

## Local development

```bash
cp roster.sample.json roster.json
```
Runs the app with safe placeholder rep names. Do **not** commit the copy
(`.gitignore` already blocks `data/secured/roster.json`).

## Production / deploy

Inject the **real** `roster.json` at deploy time from secure config — never from git:

- **Interim (App Service / Static Web App):** deploy the real roster as a protected
  build artifact or mount it from Azure Key Vault / secure app configuration; keep it
  out of the repo and CDN.
- **Target (Azure SQL):** the hierarchy (market → region → territory → retailer) moves
  into SQL per `azure-migration/schema.sql`, and the API serves it — retiring the flat
  `roster.json` entirely. This is the clean end state.

Treat the real roster like a secret: it belongs in Key Vault / secure config, not source control.
