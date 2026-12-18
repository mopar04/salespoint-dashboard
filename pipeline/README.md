# Data Intake Studio

**The central hub for PY27 data-prep tools** — parsing raw Tableau exports, building the
legacy→PY27 bridge, generating runtime feeds (`sales.json`, equipment, on-hand), and
promoting them safely into the Network Dashboard + PreBook runtime.

This folder consolidates what used to be several scattered one-off tools into one governed
place with a shared architecture. Start with **`CHARTER.md`** for the design; use this README
for what's here today and how to run it.

---

## What lives here

```
Data Intake Studio/
├── README.md                 ← you are here
├── CHARTER.md                ← architecture: shell + shared services + plugin jobs
└── tools/
    ├── legacy-sku-map/        (was: Pre Bridge File Builder) — Streamlit
    ├── bike-sales-build/      (was: Sales Json Generator)    — Streamlit
    └── track-street-sku/      (was: Track Street SKU List Workflow) — empty stub
```

> The three tools above are the **current, as-is** intake apps, moved here unchanged. The
> Charter describes the target state where they become plugins over shared parse / identity /
> promotion services. Until that refactor lands, run them as documented below — but read the
> **Known drift** notes first.

---

## Source data standard (go-forward)

- **Format:** UTF-16, tab-delimited `.csv` (the standard Tableau export; despite the `.csv`
  extension the delimiter is a tab). **CSV-only going forward** — flatter, single export path.
- **Structural columns:** `Terr Division | Territory | Customer | Location State | Location Full
  | Item Line | Rider Exp / Alt Prod | Item Category Map | Item Model | <blank metric header> |
  Month YYYY …`
- **Metrics:** `Sell In Revenue USD`, `Sell In Quantity`, `Sell Through Qty`, `Available Quantity`.
- **Horizons:** 12, 18, 24, or 36 contiguous months. Validate the count; never silently truncate.
- **Domains:** `Item Line = B` → Bikes, `= E` → Equipment. **Never merge domains.**
- **Blanks:** a blank month cell is missing/not-reported (null), **not** zero. A reported `0`
  stays a numeric zero. Exclude Total / Grand Total rows before aggregating.

Full rules: `../Network Dashboard V1.6 — Version 2/docs/DATA_CONTRACT.md`.

---

## Governance — the promotion pipeline (applies to every tool)

No raw import ever overwrites an active runtime feed directly. Every feed goes through:

```
Raw Tableau export
  → dry-run validator
  → normalized/staged output + diagnostics (coverage, mapped/bridged/unmatched, freshness)
  → reconciliation (diff vs current, large-jump flags) + browser smoke test
  → explicit Product Owner promotion
  → active compact runtime feed (data/secured/…)
```

Unmatched/unbridged identities are surfaced and reviewed — **never** silently mapped, and never
allowed to offset or become a different product.

---

## Tools — run processes

All three are local Streamlit apps. General pattern:

```bash
cd tools/<tool>
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py             # opens http://localhost:8501
```

### 1. `legacy-sku-map/`  (Pre Bridge File Builder, v1.3)
Builds the legacy→PY27 SKU bridge — the identity backbone every other feed depends on.

- **Inputs:** NorthAm Pricelist (Bike), PY27 Pre-Booking USA Order Form, Retailers Sell-in &
  Sell-through (US). Optional direct/allocation override CSVs.
- **Output:** bridge workbook (`Prebook_Bridge_Tool_Output_v1_3.xlsx`) with tabs:
  master PY27 SKU, history-model→PY27, legacy-SKU→PY27, review queue, allocation bridge.
- **Logic notes (v1.3):** model year from last 2 digits of SKU block 1; size code from block 2;
  size is **not** a model-match key (used only for final SKU selection within a matched line);
  tier-crossing blocked except S-Level≈Pro; FRM/FRAME→frame-only targets; color plays no role.
- **Review before trusting:** the **review queue** tab is the governed exception list — resolve
  it before the bridge feeds anything downstream.

### 2. `bike-sales-build/`  (Tailwind Sales.json Builder)
Rebuilds Bikes `sales.json` from sell-through workbooks; diffs vs current and flags large jumps
before upload.

- **Inputs:** US / CA / MX sell-through + current `sales.json` (structure/template source of truth).
- **Output:** regenerated `sales.json` (`sales` + `aggregate` sections; preserves `meta`,
  `regions`, `territories`, `retailers`, `stores`, `audits`). Output **schema still matches** the
  runtime `SalesSummary` type.
- **Optional:** device-code Microsoft Graph upload to overwrite remote `sales.json`.
- ⚠️ **Known drift — do not run blind (see Charter §6 checklist):**
  - Reads **`.xlsx`**, but the current standard is **UTF-16 TSV `.csv`** → won't read today's
    Tableau exports as-is.
  - **No bikes-only (`Item Line == 'B'`) guard** → could silently fold Equipment into `sales.json`.
  - **No horizon validation** → accepts any month count, not just {12,18,24,36}.
  - Default upload path points at the **stale** `SalesPoint-Retailer-Dashboard` folder, **not**
    the current Project Prime runtime. **Verify the target before uploading.**
  - New retailers get synthetic territory/region IDs that don't join `roster.json`.

### 3. `track-street-sku/`  (Track Street SKU List Workflow)
Empty stub — retained as a placeholder. See Charter §7 (open decisions) for its disposition.

---

## Roadmap (from the Charter)

1. **`onhand-extract`** — new first plugin: Available Quantity → identity-resolved, compact
   per-retailer×model on-hand feed (as-of dated) → feeds the PreBook BDM on-hand offset.
2. **`legacy-sku-map`** — re-host as the shared identity service (the second plugin validates
   the plugin abstraction).
3. **`bike-sales-build`** — re-host onto shared parse/identity/promotion (clears the drift above).
4. **`eq-feed-build`** — wrap the existing `build-equipment-feed.mjs` equipment feed contract.

---

## Boundaries (short version)

- Heavy parsing runs in the **script layer, never in a browser tab**.
- **Bikes and Equipment stay separate** — reject/split mixed files.
- **Available Quantity is evidence**, not an unconditional 1:1 backout — offsets are governed,
  BDM-selected partial reductions with a product-level explanation and freshness.
- Never rewrite PreBook's `window.APPDATA` — new behavior rides as external data files.
