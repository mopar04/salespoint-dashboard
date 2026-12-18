# Data Intake Studio — Architecture Charter

**Status:** Draft for review (Product Owner + Global Tech). Design artifact, not built code.
**Author context:** Consolidation of the scattered PY27 intake tools into one governed hub.
**Related:** `README.md` (this folder), `../Network Dashboard V1.6 — Version 2/docs/DATA_CONTRACT.md`,
`../Network Dashboard V1.6 — Version 2/data/raw-intake-NOT-RUNTIME/INGESTION_SCOPE_18mo36mo_ONHAND.md`.

---

## 1. Why this exists

Today the PY27 data-prep tools live as **separate, drifting one-offs** scattered across Cowork 1:

| Tool (current location) | What it does | Framework |
|---|---|---|
| `Pre Bridge File Builder/` | Legacy→PY27 SKU bridge builder (upload pricelist + order form + sell-through → override editor → bridge workbook + review queue) | Streamlit |
| `Sales Json Generator/` ("Tailwind Sales.json Builder") | Combines US/CA/MX sell-through → rebuilds `sales.json`; diff-vs-current + large-jump flagging; device-code SharePoint upload | Streamlit |
| `Track Street SKU List Workflow/` | (empty stub) | — |

Each one **independently re-implements the same primitives** — file parsing, product-identity
resolution, review, and promotion — and they have already drifted apart:

- The Sales Json Generator reads **`.xlsx`**, but the current source standard is **UTF-16 TSV `.csv`**
  (standard Tableau export; CSV-only going forward for a flatter single export path).
- Its promotion target is hardcoded to a **stale app folder** (`SalesPoint-Retailer-Dashboard`), not the
  current Project Prime runtime.
- It has **no equipment domain** and **no bikes-only guard**, so it can silently merge Equipment into a
  Bikes feed — a violation of the domain-separation boundary.
- The Bridge builder resolves identity with one set of rules; a future on-hand tool would need the *same*
  resolution but would, as a one-off, re-write it slightly differently.

**The cost of the status quo:** the parse logic, the PY27 catalog + legacy-bridge join, and the
promotion/governance pipeline get written three or four times, drift independently, and each new intake
need spins up another silo. The identity-join especially is governance-critical (*"never silently map
unknown identities"*) and must not exist in four subtly-different copies.

The project already anticipated this: the V1 README names a **"Data Intake Studio"** as a *"separate
dedicated POC workstream."* This charter is that Studio, built as a **plugin host over shared services**
rather than a pile of one-offs.

---

## 2. Design principle

> The value is not a shared launcher. The value is **shared services** — because parse + identity-join +
> promotion is needed by nearly every intake activity.

| Activity | UTF-16 TSV parse | Identity join (PY27 + bridge) | Promotion pipeline |
|---|---|---|---|
| On-hand (Available Quantity) extraction | ✅ | ✅ | ✅ |
| Legacy→PY27 SKU mapping (*is* the bridge builder) | ✅ | ✅ | ✅ |
| Historical Bike sales → `sales.json` | ✅ | ✅ | ✅ |
| Historical Equipment sales → compact feed | ✅ | ✅ | ✅ |
| JSON reformat / flatten | — | — | ✅ |

Build these once as audited shared services; each job then declares *inputs → transform → flat output* and
inherits everything else.

---

## 3. Architecture

A thin **shell** (UI) + **shared services** + **pluggable jobs**.

```
Data Intake Studio
│
├── shell (thin UI: pick files → run job → review diagnostics → promote)
│     Standardize on Streamlit — two existing tools already use it, so this is
│     "consolidate what you have," not a new framework.
│
├── shared services  (the real value — written once, audited once)
│   ├── parse         UTF-16 TSV reader: blank-metric-header handling, Total/Grand
│   │                 Total row exclusion, blank≠zero, detected-and-validated month
│   │                 window {12,18,24,36} with fail-loud on anything else.
│   ├── identity      PY27 catalog + approved legacy bridge → {mapped | bridged |
│   │                 unmatched}. The ONE audited resolver. Unmatched never offsets
│   │                 or maps into a different product.
│   ├── domain-router Item Line B→Bikes, E→Equipment. Rejects/splits mixed B/E files.
│   │                 No job may silently merge domains.
│   ├── promotion     dry-run validator → staged output + diagnostics → reconcile
│   │                 (diff vs current, large-jump flags) → explicit Product Owner
│   │                 promotion → active feed. Correct, current runtime target.
│   └── diagnostics   coverage counts, freshness/as-of, exception export, audit log.
│
└── jobs (plugins — each: declare inputs → run() → {flatOutput, diagnostics, coverage})
    ├── legacy-sku-map    (re-host of Pre Bridge File Builder)
    ├── bike-sales-build  (re-host of Sales Json Generator — see §6 migration checklist)
    ├── eq-feed-build     (wraps the existing build-equipment-feed.mjs contract)
    ├── onhand-extract    (new — first NEW plugin; feeds the PreBook on-hand offset)
    └── (future job) …
```

### Job contract (every plugin implements this small interface)
```
inputs:   declared source files + params (horizon, region, domain)
run():    parse (shared) → resolve identity (shared) → transform (job-specific) → emit
output:   { flatOutput: <compact JSON feed>, diagnostics, coverage: {mapped,bridged,unmatched} }
```
Everything else — UI chrome, the identity join, the promotion step, the audit trail — is inherited.
Adding tool #5 becomes a script, not a project.

---

## 4. Hard boundaries (inherited from the V1 contract — non-negotiable)

1. **Heavy parsing runs in the script/back-end layer, never in a browser tab.** The Studio UI is a thin
   front-end that drives scripts. (README safety rule #3; also the practical reality of 60–300 MB UTF-16
   files.)
2. **Bikes and Equipment stay separate** feeds, calculations, and outputs. Mixed B/E input is rejected or
   explicitly split — never silently merged.
3. **Never silently map unknown retailer/product identities.** Surface exceptions; require governed review.
4. **No import overwrites an active feed** without dry-run validation, staged output, reconciliation, and
   explicit promotion approval.
5. **`window.APPDATA` is opaque** — never rewritten by a job. New behavior rides as external data files.
6. **Available Quantity is evidence, not an unconditional 1:1 subtraction** — any offset is a governed,
   BDM-selected partial reduction with a product-level explanation and source freshness.

---

## 5. Azure migration path (the Studio is the on-ramp, not a detour)

The plugin architecture maps cleanly onto the enterprise target, so building it now is forward-compatible:

```
Local Studio (today)          Enterprise Studio (Azure target)
──────────────────────        ─────────────────────────────────
Streamlit shell            →  Web app (behind Entra ID)
shared services (scripts)  →  Server-side functions / API
promotion pipeline         →  The real staged-promotion service
                              (Azure SQL indexes + Blob artifacts)
job plugins                →  Same plugins, server-hosted
```

Same seam-replacement discipline as the V1→Azure Dashboard work: preserve the logic, replace the
transport. Nothing here forecloses the CIE future platform; the Studio is a V1-era consolidation.

---

## 6. Initial roadmap & the "two plugins validate the abstraction" rule

Build the shell **plugin-shaped from day one**, but prove it with real jobs — one plugin is a guess, two is
a validated abstraction:

1. **`onhand-extract` (first NEW plugin).** Extract Available Quantity from the raw UTF-16 TSVs, resolve to
   PY27/bridge identity, emit a compact per-retailer×model on-hand feed with an as-of month. Feeds the
   PreBook BDM on-hand offset. *(Scope: `raw-intake-NOT-RUNTIME/INGESTION_SCOPE_18mo36mo_ONHAND.md`.)*
2. **`legacy-sku-map` (re-host Pre Bridge File Builder).** The second plugin — and the real test of whether
   the shared `identity` service is right, since the bridge builder *is* the identity resolver.
3. **`bike-sales-build` (re-host Sales Json Generator)** — migration checklist below.
4. **`eq-feed-build`** — wrap the existing `build-equipment-feed.mjs` contract as a job.

### `bike-sales-build` migration checklist (drift found in the current Sales Json Generator)
The output **schema still matches** the runtime `SalesSummary` type — the drift is in inputs, scope, and
validation. On re-host, the shared services fix all of these:

- [ ] **Input format:** retire the `.xlsx`/openpyxl reader → shared UTF-16 TSV parser (Tableau CSV export
      is the go-forward standard).
- [ ] **Domain guard:** enforce `Item Line == 'B'` bikes-only via the shared domain-router; reject/split
      any Equipment rows instead of silently folding them into `sales.json`.
- [ ] **Horizon validation:** replace permissive "take whatever month columns exist" with the shared
      validated window {12,18,24,36}; fail loud on anything else; no silent truncation.
- [ ] **Promotion target:** point at the current Project Prime runtime `data/secured/`, not the stale
      `SalesPoint-Retailer-Dashboard` path.
- [ ] **Identity:** new retailers resolve through the shared resolver against `roster.json`'s real
      territory/region IDs, not synthetic `us-unknown` / `us-t-<n>` placeholders.
- [ ] **Blank vs zero:** preserve the contract distinction (blank = missing/null; reported 0 = numeric 0)
      rather than skipping both.

---

## 7. Open decisions (for Product Owner / Global Tech)

1. Confirm Streamlit as the standard shell framework (both existing tools already use it).
2. Ownership of the shared `identity` service and the approved-bridge governance workflow.
3. Where the promoted feeds land during the local phase vs. the Azure phase (SQL/Blob).
4. Whether `eq-feed-build` wraps `build-equipment-feed.mjs` as-is or is re-implemented as a native job.
5. Retirement plan / final home for the empty `Track Street SKU List Workflow` stub.
