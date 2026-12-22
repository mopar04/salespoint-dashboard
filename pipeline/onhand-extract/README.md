# On-Hand Extract  (Data Intake Studio — job 1)

Turns a raw Tableau **Available Quantity** export into a compact per-retailer × **model-line**
**on-hand feed** the PreBook recommendation offset can consume. On-hand is treated as
**evidence for a governed, partial reduction of a demand-led buy — never an automatic 1:1
backout.**

First working job of the Data Intake Studio (see `../../CHARTER.md`). Runs locally, standalone,
until the shared-services refactor lands. Historical data is stable, so periodic manual re-runs
are fine.

---

## Grain: model line, not SKU

On-hand is reported at **Item Model** grain (no size). The runtime catalog carries a separate
index per size/spec SKU, so one historical model line resolves to several catalog indices that
are the **same line**. This tool emits on-hand **keyed by the model line's exact display name**
and **sums across a retailer's size variants**. The only genuine multi-*line* cases are a handful
of bridge entries mapping a legacy name to two different products — those are skipped, never
summed.

---

## Data-integrity safeguards (why you can trust the number)

The sparse Tableau layout repeats a retailer's name once, then leaves it blank on following
rows, so the parser carries it forward. Two things protect against that going wrong:

1. **Total / Grand Total rows are skipped at source.** A rollup row (Territory, Customer, or Item
   Model cell = `Total`/`Grand Total`) is dropped entirely, so its aggregate can never be
   carry-forward-attributed to the last real retailer. (`skipped_total_rows` in diagnostics.)
2. **Implausible positions are quarantined, not emitted.** A real model-line position is many
   small size-variant rows. If any single contributing row exceeds the threshold
   (`--max-row`, default **500**), the whole position is **held out of the feed** and written to
   `onhand_quarantine.json` for review. This catches blank-customer subtotals or dirty source
   rows that slip past rule 1. (`quarantined_pairs` in diagnostics.)

Together these stop a mis-attributed subtotal (e.g. a 96,000-unit rollup landing on one shop)
from ever poisoning the offset math.

---

## What it produces

- `onhand_feed.json`
- `onhand_feed.js`  →  sets `window.PREBOOK_ONHAND = {…}`
- `onhand_quarantine.json`  →  positions held out for review (CLI)

```json
{
  "version": "PY27-onhand-v2",
  "domain": "bike",
  "grain": "model-line (on-hand summed across size/spec variants)",
  "asOfLatest": "July 2026",
  "months_detected": 36,
  "onhand": {
    "<retailerIdx>": { "<modelLineName>": { "qty": 10, "asOf": "July 2026", "via": "mapped" } }
  }
}
```

`qty` = latest reported Available Quantity for that retailer × model line, summed across variants.
`via` is `mapped` (exact current-catalog line) or `bridged` (approved legacy→PY27). `asOf` is that
value's month, so freshness is visible.

**App lookup (zero transformation):** `window.PREBOOK_ONHAND.onhand[curRet][MODELS[mi].model]`.

---

## Inputs

| File | What it is | Where it lives |
|---|---|---|
| Raw export (UTF-16 TSV `.csv`) | Tableau `Available Quantity` export — **Bike** (36mo) or **EQ** (18mo) | `…/Version 2/data/raw-intake-NOT-RUNTIME/` |
| `py27_catalog_runtime.json` | Retailer + model index catalog | `…/Version 2/source-authority/prebook/` |
| `py27_history_bridge_repaired.csv` | Approved legacy→PY27 bridge | `…/Version 2/source-authority/prebook/` |

---

## Reference files auto-load — you only pick the raw export

The catalog and bridge are static, so both the CLI and the UI **find them automatically** and you
don't re-select them each run. Resolution order:

1. Explicit paths in an optional `onhand_config.json` next to the tool
   (`{"catalog_path": "...", "bridge_path": "..."}`).
2. A local `reference/` folder next to the tool (drop copies here if you like).
3. The canonical `…/Version 2/source-authority/prebook/` folder under the same `Cowork 1` root.

If none is found (e.g. folders were renamed), pass `--catalog`/`--bridge` on the CLI or upload them
in the UI. The UI shows which reference file loaded and its modified date, so staleness is visible.

## Run it

### CLI (best for the ~300 MB Bike file — no deps beyond Python 3)
```bash
python3 onhand_extract.py \
  --source "Retailers Sell-in & Sell-through_36mo_Bike_US.csv" \
  --domain bike --max-row 500
```
Catalog and bridge auto-resolve (add `--catalog`/`--bridge` only to override). It prints which
reference files it used, the diagnostics, and any quarantined positions. macOS tip: type `--source `
then **drag the file from Finder** into Terminal to paste the path.

### UI
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```
The catalog and bridge load automatically (with an override uploader each). For the raw export you
can either upload it or **paste its full path** — the path option skips Streamlit's 200 MB uploader
limit, so the 300 MB Bike file needs no `--server.maxUploadSize` bump. The **Quarantine** tab lists
any held-out positions; the threshold is adjustable in the sidebar.

### Verify integration
1. Copy `onhand_feed.js` into `data/secured/prebook/` (or `$SALESPOINT_DATA_DIR/prebook/`).
2. It sets `window.PREBOOK_ONHAND`; look up an order line with `onhand[curRet][MODELS[mi].model]`.
3. The consuming **BDM offset slider** is the next build — this job produces the data half.

---

## Governance guarantees (built in)

- **Never 1:1.** Produces the *evidence*; the offset % is a BDM decision in the app.
- **Skips Total/Grand Total rows at source; quarantines implausible positions.** No mis-attributed
  subtotal reaches the feed.
- **Sums same-line variants; never guesses across lines.** A legacy name mapping to two different
  lines is surfaced, not split.
- **Never guesses identity.** Unmatched retailers/models are surfaced and excluded.
- **Domains stay separate.** A `bike` run rejects `E` rows; B/E never merged.
- **Blank ≠ zero.** Blank month = not-reported (skipped); reported `0` = real zero; negatives flagged.
- **Horizon aware.** Warns if the detected month count isn't 12/18/24/36.

---

## Test

```bash
python3 test_onhand_extract.py     # 17 unit tests, synthetic fixtures, no real data, no deps
```

## Files
```
onhand-extract/
├── onhand_extract.py       core extractor (pure stdlib; CLI + importable)
├── app.py                  Streamlit UI over the core
├── test_onhand_extract.py  synthetic self-test (17 cases)
├── requirements.txt        streamlit (core needs nothing extra)
└── README.md               this file
```
