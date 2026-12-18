# Session log — 18 August 2026

Data Intake Studio + Network Dashboard V3. Written so the reasoning behind
each decision survives, not just the change itself. Where something is a
judgement call, the alternative considered is stated.

---

## 1. `sales-extract` — raw export to runtime feed

**Problem.** No single path existed from a fresh Tableau export to a refreshed
dashboard. `bike-sales-build` still read `.xlsx` while the standard had moved
to UTF-16 TSV; `build-equipment-feed.mjs` started from an already-processed
`eqsales.json`; `onhand-extract` only read `Available Quantity`.

**Built.** A deterministic parser (pure standard library, no AI in the data
path) that reads the standardized wide report and emits staged feeds per
domain, with the data contract enforced in code:

- Bikes and Equipment split on `Item Line`; off-domain rows excluded and
  counted, never merged.
- A blank month stays `null` (not reported); a reported `0` stays zero.
- Total / Grand Total rows dropped before aggregation, checked across all
  identity columns rather than just the first row.
- Horizon must be 12/18/24/36 **and contiguous**; otherwise the run aborts.
- On-hand is a stock: latest reported month only, never summed across time.
- Output goes to staging. Promotion is a separate, explicit step.

**Verified** against the CA/MX reference pair. All quantity metrics matched the
files' own Grand Total rows exactly. Revenue differed for two explainable
reasons, both confirmed:

| File | Metric | Grand Total | Extracted | Explanation |
|---|---|---|---|---|
| Bike 36mo | quantities | — | exact | — |
| Bike 36mo | revenue | 185,427,720 | 185,427,799 | +79 rounding across 55,208 cells |
| EQ 18mo | quantities | — | exact | — |
| EQ 18mo | revenue | 13,621,279 | 13,532,733 | −88,620 BIKE FEE excluded, +74 rounding |

**Finding worth keeping.** The EQ export contains **964 `Item Line = B`
"BIKE FEE" rows** — bike revenue sitting inside an equipment file. The domain
guard excludes them correctly. The old `bike-sales-build` had no such guard,
so this is exactly the silent contamination that tool could have introduced.

---

## 2. Large-file handling (325 MB)

Profiled on a synthetic 326 MB / 750,400-row file: **~95s parse, ~660 MB peak,
~710 MB including the write.**

Three things keep it there: a streaming row-by-row parse (the file is never
loaded whole), `sys.intern` on identity strings (a retailer name recurring on
a million rows is stored once), and a streaming JSON write (no second full
copy of the output in memory).

**Guidance:** paste the path rather than uploading for anything large —
uploading copies the file first.

---

## 3. History stability — turning an observation into a check

The user observed that historical months don't change between pulls; only the
newest months carry new content, so a 325 MB re-pull is typically well under
30 MB of genuinely new data.

That does **not** allow skipping the read — scanning is the only way to know
what changed. It does enable a safety check: every month present in both the
new pull and the current feed **should be identical**. If a closed month
moved, that is a restatement, a changed report filter, or a bad export, and it
is surfaced rather than silently promoted.

Comparison is by **month name, not column position**, so a rolling 36-month
window still aligns. On-hand is the expected exception — it is a live
snapshot, not a closed ledger.

**Bug found and fixed here.** Comparing a feed against an identical copy
reported **70,846 changed values**. Cause: 4,863 model lines have size/spec
variants sharing one identity key; the comparison kept only the last variant
and flagged every sibling as changed. Both sides are now aggregated before
comparison — **0 false positives across 1.9M cells**, while still catching a
single injected +500 restatement. Two regression tests lock this down.

This mattered because the false alarm would have fired on the first real run
and made the whole check untrustworthy.

---

## 4. `build-equipment-feed.mjs` — three changes

The script had a hardcoded source path pointing at a per-machine archive
folder (`/Users/zacweggeland/.hermes/...` — note: not the current user).

Asked whether an environment variable was the right long-term fix, the answer
was **no**: an env var is invisible coupling. It works when the pipeline runs
the script and silently misbehaves when a person runs it by hand. Env vars
belong to deploy config and secrets, not to "which input file do I read."

That question surfaced a worse problem. The script does
`fs.rmSync(outDir, ...)` — it **wipes the entire equipment folder** each run.
Placing its input inside that folder means the script destroys its own source.
Three changes:

1. **Input moved out of the output directory** — default is now
   `data/secured/equipment-source/eqsales.json`, a sibling of `equipment/`.
   The source that produced the current feed is therefore retained, which is
   also the audit trail.
2. **CLI argument, not env var** — `node tools/build-equipment-feed.mjs [path]`.
   Zero config for the default case, explicit and visible when overridden.
   The env var still works as a fallback. Missing input gives a clear message
   instead of a stack trace.
3. **Build to temp, then swap** — a crash partway through no longer destroys
   the live feed. Tested with malformed JSON: `index.json` and all detail
   files intact, no temp folders left behind.

The aggregation logic — every join, rollup and calculation — is **byte-identical**
to the original. Verified by diff. Only input resolution and output writing changed.

---

## 5. Deterministic analysis layer

The Retailer Business Review master prompt splits cleanly: roughly 80% is
deterministic arithmetic, ~20% is judgement.

**Decision: precompute the deterministic layer for every retailer**, not only
those above $100k. The gate saves nothing — this is milliseconds per retailer
on data already parsed — and a threshold introduces a cliff edge and a rule to
maintain. Cost only matters for the AI narrative layer, which stays on-demand
behind a button once the Azure endpoint exists.

Performance: **331 bike packs in 20s, 309 equipment packs in 13s.** At full
network scale: **3,197 packs across 1,765 retailers in 34.8s.**

### 5a. The like-for-like bug (most important finding of the day)

18 months is the practical ceiling for equipment exports — too many SKUs to
pull 36. That leaves a full 12-month TTM but only **6 prior months**. The
engine was comparing 12 months against 6.

On the top equipment retailer:

| | Reported | Actual |
|---|---|---|
| Revenue growth | **+219%** | **−51.8%** |

**A sign flip, headed for a retailer-facing document.**

Fixed by measuring growth over a **symmetric window** — the most recent N
complete months against the N before them, where N is whatever both sides
support. Windows are asserted never to overlap.

The engine also **refuses to call a 6-vs-6 comparison "YoY."** It is labelled
`6mo vs prior 6mo` / "6-month momentum", and the methodology states that
because the halves cover different parts of the calendar, seasonality alone
can move the number. Bikes at 36 months still get a true 12-vs-12.

Same discipline on seasonality: with 18 months, only 6 calendar months have
the two observations needed for a genuine average. That is surfaced, not
presented as a full-year seasonal shape.

### 5b. Interpretation rules carried into the UI

- Months of supply is **undefined, not infinite**, where trailing sell-through
  is zero. Those models get their own list rather than being ranked at the top
  of an excess list.
- Partial months render shaded on trend charts and are excluded from totals.
- Seasonal averages carried by one outlying year are flagged.
- NPI matches are labelled **candidates**, with the reminder that a launch
  commonly also clears the outgoing generation.

---

## 6. NPI / Promo calendar

206 events, Feb 2022 to Sep 2026. Bikes 76 · Equipment 102 · network-wide 28.
A single shared asset — all retailers reference the same events; it never
multiplies per account.

**Naming collision, deliberately avoided.** In this calendar "Tier" is a
product **launch-importance** rating (Tier 1 = major launch or network promo,
Tier 5 = minor colourway drop). It is unrelated to the retailer partnership
tier, and the two run in **opposite directions** — retailer Ultra is the top,
launch Tier 1 is the top. Carried everywhere as **`launchTier`**, never a bare
`tier`, and labelled "Launch tier 1" in the UI. Cheap now, confusing to
unwind later.

Hand-maintained variants (`Tier 2 `, `Tier3`, `N/A`) are normalised.

The ±1-month matching window is already earning its keep: it catches the
**Tarmac SL9 launch dated June 30** against a July movement — exactly the
"a launch dated the 28th shows its effect the following month" case.

---

## 7. Dashboard UI

**Tabs replace stacked panels.** The retailer page previously rendered
`SellThroughAnalytics` and `EquipmentAnalytics` full-width, one after the
other, plus collapsible carets — an unreadable scroll. Now **Overview /
Bikes / Equipment** as large colour-coded card buttons, which also makes the
domain boundary visible in the UI rather than only in the data.

**Overview highlights** — a two-card strip showing each domain's TTM revenue,
delta (labelled with its real window), sold/on-hand/cover, a 12-month
sparkline, and a risk chip. The two domains are never summed.

**Quadrant chart** (demand × cover, bubble = units on hand) replaced a stacked
bar for inventory health, because a bar cannot separate "a lot of stock" from
"stock that isn't moving."

**Revised after review.** Broad-assortment retailers carry enough extreme
outliers that the axis stretched until every healthy model collapsed onto the
baseline. Fixed by:

- Capping the cover axis at **18 months** with fixed 0/6/12/18 gridlines — the
  scale is now stable across retailers, so two accounts are comparable.
- Removing models beyond 18 months, and any holding stock with no recorded
  sales, from the plot entirely.
- Moving those to a loud **High Risk Inventory** tile that opens an overlay
  listing every affected SKU. They are promoted, not hidden — a table naming
  each SKU is more useful than indistinguishable dots in a corner.
- Reducing chart height ~30% for screen-share legibility.

**Freshness stamp** in the header: "Data updated up to <month> as of data pull
on <date>." The export carries **no pull date** — no header or footer metadata
— so the date resolves from a filename stamp (`_8.18`, `8.18.26`, `2026-08-18`,
`081826`) and falls back to the file's creation date, always recording which
was used.

**Join key correction.** Analysis packs are keyed by `Retailer.accountNumber`
— the same key the equipment feed builder joins on. An earlier version parsed
the number out of the display name, which is correct for PreBook's data but
wrong for the dashboard roster.

---

## 8. Environment and operational notes

- **V3 runs on port 5200**, V2 (frozen) on 5180, so the demo build stays up.
  `strictPort` is deliberate: it fails loudly rather than drifting to another
  port and silently serving an older build.
- **Fixed drop folder** for raw exports:
  `~/Desktop/Sell_In_Sell_Through_Reports/Linked to Refresh Dashboard App`.
  Nothing is read until **Push files** is pressed, so a folder still being
  filled cannot be processed by accident.
- **Raw exports should stay outside OneDrive** — regenerable, large, read
  once. Syncing ~2 GB per refresh cycle costs a lot and buys nothing. Watch
  for Known Folder Move redirecting Desktop/Documents into OneDrive.
- **`requirements.txt` gap (my error):** the launcher only tested
  `import streamlit`, so an environment created before pandas/openpyxl were
  added passed the check and then failed mid-run. It now verifies every
  dependency and re-checks after install.
- **Calendar resolution** originally walked the filesystem — slow over
  OneDrive and silently found nothing. Now checks explicit candidate paths and
  is a visible field in the sidebar.

---

## 9. Governance held

Worth recording that the boundaries behaved as designed under a real run:

- **Analysis packs promoted; `bikesales.json` did not.** An unbridged bike
  identity may be stored and analysed but must not become a recommendation or
  an export SKU. Analysis is descriptive, so it flows; the feed that drives
  orders stays blocked.
- **The bridge review queue is a hard gate.** If a historical identity cannot
  be confidently resolved to a current PY27 SKU, the run stops and exports
  `bridge_review_queue.csv`. It is not auto-passable.
- **Promotion is never automatic.** A `.bak` copy is kept of every replaced
  file.

---

## 10. Open items

1. **Bridge end-to-end** — dependencies are now installed, but its first real
   execution has not been observed. Expect it to stop at the review queue.
2. **Per-family on-hand offset** (Mountain / Road / Premium) under the master
   PreBook slider.
3. **Equipment step-4 tab in PreBook** — the analysis work confirmed the
   equipment feed is real and rich (16 categories, no apparel; Category →
   Family → Model with 12 months of history), so that tab has a foundation.
4. **"Generate Detailed Analysis"** AI narrative layer — deliberately deferred
   until the Azure endpoint exists. Should be generated on demand, logged, and
   reviewed before leaving the building.
5. **254 quarantined on-hand rows** at full network scale — worth reviewing in
   the diagnostics.
6. **4 npm high-severity vulnerabilities** — do not run `npm audit fix`
   blindly; likely dev-only tooling, and a major bump could break a working
   build. Handle deliberately before the GT handoff.

---

## Test coverage

69 tests passing across `test_sales_extract.py` (45) and `test_analysis.py`
(24), covering blank-vs-zero, domain separation, horizon validation,
Total-row exclusion, on-hand latest-month-not-summed, merge guards, streaming
write round-trip, history stability including the duplicate-identity
regression, symmetric growth windows, undefined-vs-infinite cover, and the
launchTier naming separation.
