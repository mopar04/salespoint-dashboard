# Network Dashboard V1.6 + PreBook — Copilot Onboarding Export

## Purpose

This is a clean, portable export of the current **V1 operational runtime** for Microsoft Copilot Cowork onboarding and future enterprise implementation planning. It contains the active Dashboard and PreBook source, the compact runtime data contracts they consume, necessary bridge/profile artifacts, source-authority documents, and verification guidance.

It is **not** a production Azure deployment, a CIE replacement, a raw-sales archive, or a backup of every historical workspace. Do not treat this folder as the live source of truth; it is a reviewable, reproducible transfer package.

## What V1 does

### Network Dashboard

The Dashboard is a local React/Vite operational workspace for retailer hierarchy review and audit workflows.

- Hierarchy: **Network → market/country → region → territory → retailer**.
- Bikes and Equipment remain separate top-level business domains.
- Bike sales are loaded from `data/secured/sales.json`.
- Equipment is loaded from a compact index plus lazy, scope-specific detail files; it is not loaded as one raw monolithic export.
- Equipment uses comparable numeric summaries and progressive disclosure (`category → family → model`), not shared-scale bar charts. Singleton intermediate hierarchy layers are suppressed.
- Local audit/evidence and PreBook order persistence are development seams only; production requires authenticated APIs and enterprise storage.

### PreBook

PreBook is a static module served by the Dashboard Vite runtime at `/prebook/index.html`.

Workflow:

1. **Store Overview** — retailer performance and program foundation.
2. **Recommended Buy** — PY27 baseline demand recommendation from prior-year facts.
3. **Optimize My Order** — retailer/BDM adjustments, tier economics, and product-level editing.
4. **Review & Confirm** — save/export-oriented review.

PreBook rules:

- The approved **PY27 final catalog** is the only recommendable/exportable catalog.
- Prior-year Bike history is retained and routed through an approved legacy-to-PY27 successor bridge.
- A historical identity without a governed current-catalog bridge stays visible as an exception; it must not become an order line.
- The selectable sell-in calendar uses factual monthly retailer/model sell-through where mapped. A selected sell-in month is sized from the equivalent prior-year sell-through month **two months later**: `April sell-in ← June sell-through`.
- `Available Quantity` is a first-class source metric. It may support a governed partial reduction of a demand-led buy; it must never imply a blanket “subtract all on hand” rule.

## Package layout

```text
app/                 Buildable React/Vite Dashboard source and static PreBook runtime
data/secured/        Compact runtime roster, Bike sales, and Equipment feeds
tools/               Current scoped Equipment feed builder
docs/                Copilot-focused technical and operational documents
source-authority/    Current bridge/profile and Azure/storage source artifacts
```

Read `docs/INVENTORY.md` before moving, deleting, or regenerating anything.

## Quick local start

Prerequisite: **Node 22**. Node 26 previously caused low-level filesystem errors in this iCloud/macOS workflow and is not approved for this V1 runtime.

```bash
cd app
export PATH="/opt/homebrew/opt/node@22/bin:$PATH"
npm ci
npm run dev -- --host 127.0.0.1 --port 5190 --strictPort
```

Open:

```text
Dashboard: http://127.0.0.1:5190/
PreBook:   http://127.0.0.1:5190/prebook/index.html
```

`vite.config.ts` derives its local secured-data root relative to the app directory. Keep the sibling `../data/secured/` layout intact.

## Core data contracts

### Bikes

```text
data/secured/sales.json
```

Bikes only. Do not mix Equipment facts into this file.

### Equipment

```text
data/secured/equipment/index.json
data/secured/equipment/details/<logical-scope>.json
```

The index provides summaries. Detail files are loaded only when a user expands a relevant scope. Valid logical scope names include `network`, `country:US`, `region:<id>`, `territory:<id>`, and `R-<retailer-id>`. Files are intentionally stored with decoded logical names; URL encoding a colon only on disk breaks Vite lookup.

### Standardized historical sales input

Future intake files use a UTF-16, tab-delimited wide format despite `.csv` extension. The stable columns are:

```text
Terr Division | Territory | Customer | Location State | Location Full |
Item Line | Rider Exp / Alt Prod | Item Category Map | Item Model |
<blank metric header> | Month YYYY ...
```

Allowed metric values:

```text
Sell In Revenue USD
Sell In Quantity
Sell Through Qty
Available Quantity
```

Supported contiguous histories are **12, 18, 24, and 36 months**. The blank metric header is intentional and normalizes internally to `metric`. Blank reported values are missing/not-reported, not zero. Total/Grand Total hierarchy rows must be excluded before aggregation.

See `docs/DATA_CONTRACT.md` for routing, identity, validation, and promotion rules.

## Enterprise migration boundary

V1 is local-first today. It can move to Azure without a CIE rewrite, but it cannot remain a browser-to-local-filesystem multi-user system.

```text
Current local V1
React/Vite UI → local Vite middleware → local granular folders

Enterprise V1 target
React/Vite UI → Entra-authenticated API → Azure SQL metadata/indexes
                                      → Azure Blob evidence/order artifacts
```

CIE is a separate future platform architecture. Do not replace V1 with CIE as part of a near-term Dashboard/PreBook enterprise rollout.

## Safety rules for Copilot implementation

1. Preserve Bikes and Equipment as independent feeds, calculations, and UI domains.
2. Preserve approved Dashboard/PreBook workflow and calculation semantics unless a scoped product decision explicitly changes them.
3. Do not parse large raw CSV/ZIP facts in React or startup-load them into the app.
4. Raw source is transient/archival; compact normalized feeds are runtime contracts.
5. Never silently map unknown retailer/product identities. Surface exceptions and require governed review.
6. Never make an unbridged historical Bike identity recommendable/exportable.
7. Never rewrite PreBook's embedded `window.APPDATA` payload through an LLM or truncated text tool. Treat it as opaque; add behavior via small external scripts/data files.
8. Do not use a new data import to overwrite active feeds without dry-run validation, atomic staged output, reconciliation, browser smoke tests, and explicit promotion approval.

## Current limitations intentionally retained

- No Entra ID, Azure resources, hosted API, SQL database, Blob Storage, CI/CD, or enterprise security configuration is implemented in this export.
- Audit/order operational history and evidence are omitted from this transfer package by design.
- The local Data Intake Studio is a separate dedicated POC workstream, not included here as completed functionality.
- Current PreBook availability data rules are contract-ready but require governed policy approval before any automatic availability reduction is production-ready.

## Copilot starting instruction

Read `docs/COPILOT_IMPLEMENTATION_PROMPT.md` first, then `docs/ARCHITECTURE_AND_MIGRATION.md`, `docs/DATA_CONTRACT.md`, and `docs/OPERATIONS_AND_VERIFICATION.md`. Inspect the actual runtime source before proposing code changes. Do not infer behavior from folder names or stale artifacts.
