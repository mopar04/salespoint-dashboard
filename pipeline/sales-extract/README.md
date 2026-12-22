# sales-extract

**Converts standardized Tableau exports (UTF-16 TSV) into the runtime JSON feeds
the Network Dashboard + PreBook consume — and tells you exactly where to put
them.**

Part of the Data Intake Studio. Pure Python standard library plus Streamlit for
the UI. Deterministic: no AI in the data path, no network calls, no per-row
compute cost. The same input always produces the same output.

---

## Why this tool exists

Before it, there was no single path from a fresh export to a refreshed
dashboard:

- `bike-sales-build` reads `.xlsx`, but the current standard is UTF-16 TSV — it
  can't read today's exports. It also has no bikes-only guard, so it could
  silently fold Equipment into `sales.json`.
- `build-equipment-feed.mjs` doesn't read a Tableau export at all — it starts
  from an already-processed `eqsales.json`.
- `onhand-extract` only reads `Available Quantity`.

`sales-extract` covers the missing step: **raw export → validated, staged feeds**,
for both domains, with the governance rules enforced in code.

---

## Install & run

```bash
cd "tools/sales-extract"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py --server.maxUploadSize 1000
```

The raised upload cap matters — these exports run 60 MB+. For large files
prefer the **path box** over the uploader: drag the `.csv` from Finder into
Terminal, copy the path, paste it in. Backslash-escaped paths are handled.

### Command line

```bash
python3 sales_extract.py "/path/to/export.csv" --domain E --out ./staged
python3 sales_extract.py "/path/to/export.csv" --domain B --out ./staged
```

### Tests

```bash
python3 -m unittest test_sales_extract -v      # 43 tests
```

---

## Large files (up to ~325 MB)

These exports get big. The tool is built to handle them, measured on a
**326 MB / 750,400-row** synthetic file:

| | |
|---|---|
| **Parse time** | ~95 seconds |
| **Peak memory** | ~660 MB (~2× the file) |
| **Write time** | ~14 seconds |
| **Peak incl. write** | ~710 MB |

Comfortable on any modern Mac. How it stays that way:

- **Streaming row-by-row parse** — the source file is never loaded whole.
- **String interning** — a retailer name recurring on a million rows is stored
  once, not a million times.
- **Streaming JSON write** — output is serialized record-by-record, so a large
  feed never needs a second full copy in memory.

**Always paste the path rather than uploading** for big files. Uploading copies
the whole file first; the path box reads it in place.

### Most of a re-pull is history you already have

Historical months don't change — only the newest months carry new content, so a
325 MB re-pull is typically well under 30 MB of genuinely new data. The tool
uses that fact as a **safety check** rather than a shortcut:

> **History stability** compares every month present in both the new pull and
> the current feed. Those closed months should be **identical**. If they moved,
> that's a restatement, a changed report filter, or a bad export — and it's
> surfaced for review instead of being silently promoted.

Comparison is by **month name**, not column position, so a shifted window
(e.g. a 36-month range rolling forward) still lines up correctly. The result
tells you two things at a glance: *which months are genuinely new*, and
*whether anything you already trusted changed underneath you*.

> On-hand (`availableQty`) is the expected exception — it's a live snapshot,
> not a closed ledger, so it legitimately moves.

The full file still has to be **read** each time (that's the only way to know
what changed), but the **review surface stays small**: new months plus any
flagged restatements.

---

## Input contract

The standardized Tableau wide report:

| | |
|---|---|
| **Encoding** | UTF-16 with BOM (UTF-8 also accepted) |
| **Delimiter** | Tab — despite the `.csv` extension |
| **Structural columns** | `Terr Division · Territory · Customer · Location State · Location Full · Item Line · Rider Exp / Alt Prod · Item Category Map · Item Model` |
| **Column 10** | Blank header — holds the metric name |
| **Metrics** | `Sell In Revenue USD`, `Sell In Quantity`, `Sell Through Qty`, `Available Quantity` |
| **Months** | 12, 18, 24, or 36 **contiguous** columns |
| **Domain** | `Item Line = B` → Bikes · `= E` → Equipment |

Typical files: **36 months for Bikes**, **18 months for Equipment**, one market
(US / CA / MX) at a time. The filename usually carries the horizon, domain, and
market — the tool reads those as a **hint** and cross-checks them against the
file's contents. **The file always wins**; a mismatch is surfaced as a warning,
never auto-corrected.

---

## Rules enforced in code

| Rule | Behaviour |
|---|---|
| **Bikes ≠ Equipment** | Rows split on `Item Line`. Off-domain rows excluded and reported, never merged. |
| **Blank ≠ zero** | A blank cell stays `null` (missing / not reported). A reported `0` stays a numeric zero. |
| **Totals excluded** | `Total` / `Grand Total` rows dropped before aggregating — checked across all identity columns, not just row 1. |
| **Horizon validated** | Must be 12/18/24/36 **and** contiguous. Otherwise the run aborts — never silently truncated. |
| **On-hand is a stock** | Latest reported month only, never summed across time. Size variants of one model line are summed at that single snapshot (legitimate). |
| **Outliers quarantined** | Single-row on-hand above the threshold (default 500) is held out for review — catches mis-attributed subtotals. |
| **Nothing overwrites live data** | All output goes to a staging folder. Promotion is a separate, explicit, human step. |
| **Novelty ≠ failure** | New product or retailer names are valid input. *Disappearances* are what the reconciliation flags. |

---

## Outputs

| File | What it is |
|---|---|
| `eqsales.json` / `bikesales.json` | Normalized records: identity + 12/18/24/36-month arrays per metric |
| `onhand_feed.js` | `window.PREBOOK_ONHAND` side-car for PreBook's on-hand offset slider |
| `onhand_<domain>.json` | Same on-hand data as plain JSON |
| `diagnostics_<domain>.json` | Full audit trail — counts, exclusions, totals, warnings |
| `<domain>_bundle.zip` | All of the above **plus `PLACEMENT_INSTRUCTIONS.md`** |

---

## Where the files go

The UI generates this per run against whichever version folder you point it at
(**Step 5**), including copy-paste commands. Summary:

| File | Destination | Notes |
|---|---|---|
| `eqsales.json` | `data/secured/equipment/eqsales.json` | Input to the builder — the dashboard doesn't read it directly |
| *(then run)* `tools/build-equipment-feed.mjs` | writes `data/secured/equipment/index.json` + `details/*.json` | **This is what refreshes Equipment** |
| `onhand_feed.js` | `app/public/prebook/data/onhand_feed.js` | Side-car global; never touches `window.APPDATA` |
| `bikesales.json` | 🛑 **staging only** | Must clear the governed legacy→PY27 bridge. The pipeline then rebuilds `sales.json` from it with `build_sales_json.py` (never copy it over `sales.json`) |
| `diagnostics_*.json` | keep in staging | Evidence for what was loaded and excluded |

### After copying

1. **Stop the dev server** (Ctrl+C in its own window).
2. Equipment: **run the builder** and sanity-check `mappedRetailers` /
   `unmatchedRecords` in its output.
3. **Restart** `npm run dev` from the folder you updated — open the URL it
   prints, don't assume the old port.
4. **Hard-refresh** the browser (Cmd+Shift+R).
5. **Smoke-test** a retailer you know.
6. **Keep the diagnostics file** with the run.

> ⚠️ `build-equipment-feed.mjs` has a **hard-coded source path** near the top
> pointing at a per-machine archive folder. Point it at the `eqsales.json` you
> just copied before running it.

---

## Reconciling a run

The extraction totals are meant to be checked against the export's **own Grand
Total row**:

- **Quantity metrics should match exactly.**
- **Revenue may differ slightly**, for two legitimate reasons:
  1. **Off-domain exclusions.** The EQ export contains ~964 `Item Line = B`
     "BIKE FEE" rows. Those are bike revenue sitting in an equipment file; the
     domain guard correctly excludes them, so extracted revenue is lower than
     the file's Grand Total by exactly that amount.
  2. **Cell rounding.** Tableau rounds each cell to whole dollars, so summing
     tens of thousands of cells drifts by tens of dollars — well under 0.0001%.

Verified against the CA/MX reference pair:

| File | Metric | Grand Total | Extracted | Explanation |
|---|---|---|---|---|
| Bike 36mo | All quantities | — | **exact match** | — |
| Bike 36mo | Revenue | 185,427,720 | 185,427,799 | +79 rounding across 55,208 cells |
| EQ 18mo | All quantities | — | **exact match** | — |
| EQ 18mo | Revenue | 13,621,279 | 13,532,733 | −88,620 BIKE FEE excluded, +74 rounding |

---

## Merging markets

Exports arrive per market; the runtime feeds are network-wide. The **Merge**
panel combines staged feeds of the **same domain and same horizon**:

- Mismatched horizons → **refused**.
- Mismatched domains → **refused** (Bikes and Equipment never merge).
- Identities appearing in more than one file are **summed**, and the count is
  reported.

---

## Suggested order for a full refresh

1. **Bridge first** — run `legacy-sku-map` and clear its review queue. It's the
   identity backbone everything else joins on, and a fresh pull may contain new
   product names.
2. **Bikes** — extract each market, merge, reconcile, then build `sales.json`
   from bridged output.
3. **Equipment** — extract each market, merge, copy `eqsales.json`, run the
   builder.
4. **On-hand** — copy `onhand_feed.js`, restart, hard-refresh, smoke-test.
