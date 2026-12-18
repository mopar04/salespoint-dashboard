"""
Data Intake Studio — sales-extract (Streamlit UI)
=================================================

Local UI for converting standardized Tableau exports (UTF-16 TSV) into the
runtime JSON feeds the Network Dashboard + PreBook consume.

Run:
    streamlit run app.py --server.maxUploadSize 1000

All parsing is deterministic Python in the script layer — no AI, no network,
no per-row compute cost. The same input always produces the same output.
"""

import json
import os
import zipfile
from datetime import datetime

import streamlit as st

import sales_extract as sx
from destinations import (RUNTIME_ROOT_DEFAULT, describe_targets,
                          promotion_checklist, build_copy_commands)

st.set_page_config(page_title="Sales Extract — Data Intake Studio",
                   page_icon="📦", layout="wide")

STAGING_DEFAULT = os.path.expanduser("~/Desktop/sales-extract-staged")


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------

for key, default in [("results", {}), ("merged", {}), ("staged_paths", {})]:
    if key not in st.session_state:
        st.session_state[key] = default


def fmt(n):
    return f"{n:,}" if isinstance(n, (int, float)) else str(n)


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

st.title("📦 Sales Extract")
st.caption(f"{sx.VERSION} · Data Intake Studio · converts UTF-16 TSV exports "
           "into runtime feeds — deterministic, local, no AI in the data path")

with st.expander("What this tool does / the rules it enforces", expanded=False):
    st.markdown("""
**Input:** the standardized Tableau wide report — UTF-16, tab-delimited `.csv`,
9 structural columns, a blank metric header, then 12/18/24/36 contiguous
monthly columns.

**Enforced automatically:**
- **Bikes and Equipment never merge.** Rows are split on `Item Line`
  (`B` / `E`); off-domain rows are excluded and reported.
- **A blank cell is missing/not-reported (null), not zero.** A reported `0`
  stays a numeric zero.
- **Total / Grand Total rows are excluded** before aggregating.
- **Horizon must be 12/18/24/36 contiguous months** — never silently truncated.
- **On-hand is a stock, not a flow** — the latest reported month only, never
  summed across time.
- **Nothing overwrites a live feed.** Output goes to a staging folder; you
  promote it explicitly after review.
    """)

# ---------------------------------------------------------------------------
# Sidebar — folders
# ---------------------------------------------------------------------------

with st.sidebar:
    st.header("Folders")
    staging_dir = st.text_input(
        "Staging output folder", value=STAGING_DEFAULT,
        help="Where generated files land. Never a live runtime path.")
    staging_dir = sx.clean_path(staging_dir)

    runtime_root = st.text_input(
        "Dashboard version folder", value=RUNTIME_ROOT_DEFAULT,
        help="The 'Network Dashboard V1.6 — Version N' folder you want to "
             "refresh. Used to generate exact placement instructions.")
    runtime_root = sx.clean_path(runtime_root)

    st.divider()
    st.header("Options")
    quarantine = st.number_input(
        "On-hand quarantine threshold (units)", min_value=0, value=500, step=50,
        help="Single-row on-hand above this is quarantined for review rather "
             "than trusted — catches mis-attributed subtotals.")
    jump_pct = st.number_input(
        "Large-jump flag (% change vs current)", min_value=1.0, value=25.0,
        step=5.0)

    st.divider()
    st.caption("**Large files:** always paste the path rather than uploading. "
               "Nothing is copied — it reads in place. A 325 MB export takes "
               "~2 minutes and about 0.7 GB of memory.")


# ---------------------------------------------------------------------------
# Step 1 — source
# ---------------------------------------------------------------------------

st.header("1 · Choose a source export")

col_a, col_b = st.columns([3, 2])
with col_a:
    src_raw = st.text_input(
        "Full path to the export",
        placeholder="Drag the .csv from Finder into Terminal, then paste here",
        help="Backslash-escaped paths from drag-and-drop are handled.")
    src_path = sx.clean_path(src_raw)
with col_b:
    uploaded = st.file_uploader("…or upload (small files only)", type=["csv"],
                                help="Exports over ~200 MB should use the path "
                                     "box — uploading copies the whole file.")

if uploaded is not None and not src_path:
    tmp = os.path.join(staging_dir, "_uploads")
    os.makedirs(tmp, exist_ok=True)
    src_path = os.path.join(tmp, uploaded.name)
    with open(src_path, "wb") as fh:
        fh.write(uploaded.getbuffer())
    st.info(f"Uploaded → {uploaded.name}")

if src_path and os.path.exists(src_path):
    mb = os.path.getsize(src_path) / 1024 / 1024
    if mb > 200:
        st.info(f"**Large export — {mb:,.0f} MB.** Expect roughly "
                f"{mb / 3.5:.0f}–{mb / 2.5:.0f} seconds and about "
                f"{mb * 2.2 / 1024:.1f} GB of memory. Close other heavy apps "
                "and leave the tab open while it runs.")
    else:
        st.caption(f"Source is {mb:,.1f} MB.")

detected = sx.detect_meta_from_filename(src_path) if src_path else None
if detected:
    bits = []
    if detected["horizon"]:
        bits.append(f"**{detected['horizon']} months**")
    if detected["domain"]:
        bits.append(f"**{sx.DOMAIN_LABEL[detected['domain']]}**")
    if detected["markets"]:
        bits.append("market " + "/".join(detected["markets"]))
    if bits:
        st.caption("Filename suggests: " + " · ".join(bits) +
                   " — the file's own contents always win.")

default_domain = 0
if detected and detected["domain"] == sx.DOMAIN_EQUIP:
    default_domain = 1
domain_label = st.radio(
    "Domain to extract", ["Bikes (Item Line = B)", "Equipment (Item Line = E)"],
    index=default_domain, horizontal=True)
domain = sx.DOMAIN_BIKE if domain_label.startswith("Bikes") else sx.DOMAIN_EQUIP

run = st.button("▶ Extract", type="primary", disabled=not src_path)

if run:
    if not os.path.exists(src_path):
        st.error(f"File not found: {src_path}")
    else:
        try:
            bar = st.progress(0.0, text="Reading…")
            size = os.path.getsize(src_path)

            def progress(rows):
                bar.progress(min(0.95, rows / max(size / 350, 1)),
                             text=f"Parsed {rows:,} rows…")

            with st.spinner("Extracting…"):
                records, diag = sx.extract(src_path, domain, progress=progress)
            bar.progress(1.0, text="Done")

            feed = (sx.build_eqsales(records, diag) if domain == sx.DOMAIN_EQUIP
                    else sx.build_bike_staging(records, diag))
            onhand = sx.build_onhand(records, diag, quarantine)

            st.session_state.results[domain] = {
                "feed": feed, "onhand": onhand, "diag": diag,
                "source": src_path,
            }
            st.success(f"Extracted {diag['recordCount']:,} "
                       f"{diag['domainLabel'].lower()} records.")
        except sx.ContractError as e:
            st.error(f"**Contract violation — nothing was written.**\n\n{e}")
        except Exception as e:  # noqa: BLE001
            st.error(f"Extraction failed: {e}")


# ---------------------------------------------------------------------------
# Step 2 — diagnostics
# ---------------------------------------------------------------------------

result = st.session_state.results.get(domain)
if result:
    diag = result["diag"]
    st.header("2 · Review the extraction")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Records", fmt(diag["recordCount"]))
    c2.metric("Months", f"{diag['monthCount']}")
    c3.metric("Retailers", fmt(diag["uniqueAccounts"]))
    c4.metric("Models", fmt(diag["uniqueModels"]))
    st.caption(f"Horizon: {diag['months'][0]} → {diag['months'][-1]} · "
               f"markets: {', '.join(sorted(diag['markets'])) or 'n/a'}")

    for w in diag["headerWarnings"]:
        st.warning(w)

    if diag["offDomainRowsSkipped"]:
        other = ("Equipment" if domain == sx.DOMAIN_BIKE else "Bikes")
        st.info(f"**{diag['offDomainRowsSkipped']:,} off-domain rows excluded** "
                f"(they belong to {other}). This is the domain guard working — "
                "Bikes and Equipment must never merge.")
        with st.expander("What was excluded"):
            st.json(diag["offDomainBreakdown"])

    with st.expander("Cell accounting — blank vs zero", expanded=False):
        d1, d2, d3 = st.columns(3)
        d1.metric("Blank (null / not reported)", fmt(diag["blankCells"]))
        d2.metric("Reported zeros", fmt(diag["reportedZeroCells"]))
        d3.metric("Negative values", fmt(diag["negativeCells"]))
        st.caption("Blanks are preserved as null — never coerced to 0. "
                   "Negatives are returns/credits and are kept as-is.")

    with st.expander("Metric totals (reconcile against the export's own "
                     "Grand Total row)", expanded=True):
        st.dataframe(
            [{"metric": k, "total": v} for k, v in diag["metricTotals"].items()],
            hide_index=True, use_container_width=True)
        st.caption("Quantities should match the source exactly. Revenue may "
                   "differ by a few dollars (Tableau rounds each cell) and by "
                   "any off-domain rows correctly excluded above.")

    if diag["incompleteRecords"]:
        with st.expander(f"⚠ {diag['incompleteRecords']:,} records missing a "
                         "metric"):
            st.json(diag["incompleteSamples"])
    if diag["customersMissingAccount"]:
        with st.expander("⚠ Customers with no account number "
                         "(cannot join to the dashboard)"):
            st.json(diag["customersMissingAccount"])
            st.caption("These are surfaced, never silently mapped.")

    oh = result["onhand"]["stats"]
    with st.expander(f"On-hand snapshot — {oh['pairs']:,} retailer×model pairs",
                     expanded=False):
        e1, e2, e3 = st.columns(3)
        e1.metric("Retailers", fmt(oh["retailers"]))
        e2.metric("Pairs", fmt(oh["pairs"]))
        e3.metric("Quarantined", fmt(oh["quarantined"]))
        st.caption(f"As-of {result['onhand']['asOfLatest']} — latest reported "
                   "month only. On-hand persists month to month, so it is "
                   "never summed across time.")
        if oh["quarantined"]:
            st.warning("Quarantined rows exceed the threshold and are held out "
                       "of the feed pending review.")
            st.dataframe(result["onhand"]["quarantine"][:50],
                         hide_index=True, use_container_width=True)

    # -----------------------------------------------------------------------
    # Step 3 — reconcile vs current
    # -----------------------------------------------------------------------
    st.header("3 · Reconcile against the current feed")
    st.caption("Optional but recommended: compare with the feed currently live "
               "so a coverage drop or a large swing is caught before promotion.")
    cur_raw = st.text_input(
        "Path to the current feed (optional)",
        placeholder="…/data/secured/equipment/eqsales.json  or a prior staged file")
    cur_path = sx.clean_path(cur_raw)
    if cur_path and os.path.exists(cur_path):
        try:
            current = json.load(open(cur_path, encoding="utf-8"))
            rep = sx.reconcile(result["feed"], current, jump_pct)
            if rep["status"] == "compared":
                st.dataframe(rep["metrics"], hide_index=True,
                             use_container_width=True)
                cov = rep["coverage"]
                g1, g2, g3 = st.columns(3)
                g1.metric("Customers", fmt(cov["customersNew"]),
                          delta=cov["customersNew"] - cov["customersCurrent"])
                g2.metric("Models", fmt(cov["modelsNew"]),
                          delta=cov["modelsNew"] - cov["modelsCurrent"])
                g3.metric("Flagged metrics", len(rep["flaggedMetrics"]))
                if rep["flaggedMetrics"]:
                    st.error(f"Large jumps flagged: "
                             f"{', '.join(rep['flaggedMetrics'])} — review "
                             "before promoting.")
                if cov["customersDroppedCount"] or cov["modelsDroppedCount"]:
                    st.warning(
                        f"{cov['customersDroppedCount']} customers and "
                        f"{cov['modelsDroppedCount']} models present before are "
                        "missing now. New names are fine; disappearances are "
                        "the risk.")
                    with st.expander("What disappeared"):
                        st.write("**Customers dropped**", cov["customersDropped"])
                        st.write("**Models dropped**", cov["modelsDropped"])
                with st.expander("New identities (novelty is not failure)"):
                    st.write("**Customers added**", cov["customersAdded"])
                    st.write("**Models added**", cov["modelsAdded"])

            # --- history stability -------------------------------------
            st.subheader("History stability")
            st.caption("Most of a re-pull is history you've already loaded — "
                       "closed months should be identical. This checks that "
                       "they are, so the only genuinely new content is the "
                       "recent months.")
            hs = sx.history_stability(result["feed"], current)
            if hs["status"] == "checked":
                h1, h2, h3 = st.columns(3)
                h1.metric("Overlapping months", len(hs["overlapMonths"]))
                h2.metric("Cells checked", fmt(hs["cellsChecked"]))
                h3.metric("Changed", fmt(hs["changedCells"]))
                if hs["newMonths"]:
                    st.success(f"New months in this pull: "
                               f"{', '.join(hs['newMonths'])}")
                if hs["changedCells"] == 0:
                    st.success("History is stable — every overlapping month "
                               "matches. Only the new months differ.")
                else:
                    st.warning(
                        f"{hs['changedCells']:,} previously-reported values "
                        "changed. That's a restatement, a changed report "
                        "filter, or a bad export — review before promoting.")
                    st.caption(hs["note"])
                    st.write("**Changed by month**", hs["changedByMonth"])
                    st.write("**Changed by metric**", hs["changedByMetric"])
                    with st.expander("Sample of changed values"):
                        st.dataframe(hs["samples"], hide_index=True,
                                     use_container_width=True)
            elif hs["status"] == "no-overlap":
                st.info(hs["note"])
        except Exception as e:  # noqa: BLE001
            st.error(f"Couldn't read the current feed: {e}")

    # -----------------------------------------------------------------------
    # Step 4 — write staged files
    # -----------------------------------------------------------------------
    st.header("4 · Generate the files")
    stem = "eqsales" if domain == sx.DOMAIN_EQUIP else "bikesales"

    if st.button("💾 Write staged files", type="primary"):
        try:
            written = {}
            written["feed"] = sx.write_staged(result["feed"], staging_dir,
                                              f"{stem}.json")
            written["onhand_js"] = sx.write_staged(
                result["onhand"], staging_dir, "onhand_feed.js",
                as_js_global="PREBOOK_ONHAND")
            written["onhand_json"] = sx.write_staged(
                result["onhand"], staging_dir, f"onhand_{stem}.json")
            written["diag"] = sx.write_staged(diag, staging_dir,
                                              f"diagnostics_{stem}.json")
            st.session_state.staged_paths[domain] = written
            st.success(f"Wrote {len(written)} files to {staging_dir}")
        except Exception as e:  # noqa: BLE001
            st.error(f"Write failed: {e}")

    written = st.session_state.staged_paths.get(domain)
    if written:
        for label, p in written.items():
            if os.path.exists(p):
                with open(p, "rb") as fh:
                    st.download_button(f"⬇ {os.path.basename(p)}", fh.read(),
                                       file_name=os.path.basename(p),
                                       key=f"dl_{label}")

        # -------------------------------------------------------------------
        # Step 5 — WHERE THE FILES GO
        # -------------------------------------------------------------------
        st.header("5 · Where these files go to refresh the dashboard")
        st.caption("Copy each file to the destination below, then restart the "
                   "dev server and hard-refresh the browser.")

        targets = describe_targets(domain, runtime_root, written)

        for t in targets:
            icon = {"ready": "✅", "script": "⚙️", "blocked": "🛑"}[t["state"]]
            with st.container(border=True):
                st.markdown(f"### {icon} {t['file']}")
                if t["state"] == "blocked":
                    st.error(f"**Do not copy this yet — {t['why']}**")
                else:
                    st.markdown(f"**Goes to:** `{t['dest']}`")
                    st.caption(t["why"])
                if t.get("command"):
                    st.code(t["command"], language="bash")
                if t.get("note"):
                    st.info(t["note"])

        st.subheader("All copy commands")
        st.caption("Paste into Terminal. Review the destinations above first — "
                   "these overwrite live feeds.")
        st.code(build_copy_commands(targets), language="bash")

        st.subheader("After copying")
        for i, step in enumerate(promotion_checklist(domain), start=1):
            st.markdown(f"{i}. {step}")

        # Bundle everything, including the instructions, as a zip.
        bundle = os.path.join(staging_dir, f"{stem}_bundle.zip")
        try:
            with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
                for p in written.values():
                    if os.path.exists(p):
                        z.write(p, os.path.basename(p))
                lines = [f"# {stem} — placement instructions",
                         f"Generated {datetime.now():%Y-%m-%d %H:%M}",
                         f"Tool: {sx.VERSION}", ""]
                for t in targets:
                    lines += [f"## {t['file']}",
                              f"State: {t['state']}",
                              f"Destination: {t['dest']}",
                              f"Why: {t['why']}", ""]
                    if t.get("command"):
                        lines += ["```", t["command"], "```", ""]
                lines += ["## After copying", ""]
                lines += [f"{i}. {s}" for i, s in
                          enumerate(promotion_checklist(domain), start=1)]
                z.writestr("PLACEMENT_INSTRUCTIONS.md", "\n".join(lines))
            with open(bundle, "rb") as fh:
                st.download_button("⬇ Download everything + instructions (.zip)",
                                   fh.read(), file_name=os.path.basename(bundle))
        except Exception as e:  # noqa: BLE001
            st.caption(f"(bundle not written: {e})")


# ---------------------------------------------------------------------------
# Merge across markets
# ---------------------------------------------------------------------------

st.divider()
st.header("Merge markets (US + CA + MX)")
st.caption("Exports arrive one market at a time, but the runtime feeds are "
           "network-wide. Merge the staged files for the same domain and "
           "horizon into one feed before promoting.")

merge_raw = st.text_area(
    "Staged feed paths — one per line",
    placeholder="~/Desktop/sales-extract-staged/eqsales_US.json\n"
                "~/Desktop/sales-extract-staged/eqsales_CA_MX.json")
if st.button("🔗 Merge"):
    paths = [sx.clean_path(p) for p in merge_raw.splitlines() if p.strip()]
    try:
        feeds = [json.load(open(p, encoding="utf-8")) for p in paths]
        merged = sx.merge_feeds(feeds)
        out = sx.write_staged(
            merged, staging_dir,
            f"{'eqsales' if merged['meta']['domain'] == 'E' else 'bikesales'}"
            f"_merged.json")
        st.success(f"Merged {len(feeds)} feeds → {merged['meta']['rawRecords']:,} "
                   f"records · markets {', '.join(merged['meta']['markets'])}")
        if merged["meta"]["identityCollisionsSummed"]:
            st.info(f"{merged['meta']['identityCollisionsSummed']:,} identities "
                    "appeared in more than one file and were summed (size/spec "
                    "variants of the same model line).")
        st.code(out)
    except sx.ContractError as e:
        st.error(f"**Merge refused — nothing was written.**\n\n{e}")
    except Exception as e:  # noqa: BLE001
        st.error(f"Merge failed: {e}")
