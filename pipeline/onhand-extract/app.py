"""On-Hand Extract — Data Intake Studio (local tool).

Thin Streamlit UI over onhand_extract. The catalog and bridge are static
reference files, so the app AUTO-LOADS them from their known location and you
only choose the raw export each run (override is available). All heavy parsing
happens in the script layer — never in the browser. Run:  streamlit run app.py
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import streamlit as st

import onhand_extract as oe

st.set_page_config(page_title="On-Hand Extract — Data Intake Studio", layout="wide")
st.title("On-Hand Extract")
st.caption(
    "Extract current on-hand (Available Quantity) into a compact per-retailer × model-line "
    "feed for the PreBook recommendation offset. On-hand is summed across a model's size/spec "
    "variants, and is evidence for a governed, partial reduction — never an automatic 1:1 backout."
)


def _mtime(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return "?"


default_cat, default_bri = oe.resolve_reference_files()

with st.sidebar:
    st.header("Raw export")
    source_file = st.file_uploader("Sell-in/sell-through export (UTF-16 TSV .csv)", type=["csv", "tsv", "txt"])
    source_path_str = st.text_input(
        "…or paste the export's full path",
        help="Use this for the ~300 MB Bike file to skip the 200 MB uploader limit. "
             "On macOS, drag the file into a terminal to copy its path, then paste here.")

    st.divider()
    st.header("Reference files")
    # Catalog — auto-loaded, override available
    if default_cat and default_cat.exists():
        st.caption(f"✓ Catalog: **{default_cat.name}** · modified {_mtime(default_cat)}")
        cat_override = st.file_uploader("Override catalog (optional)", type=["json"], key="cat")
    else:
        st.caption("⚠️ Catalog not auto-found — select it manually.")
        cat_override = st.file_uploader("py27_catalog_runtime.json", type=["json"], key="cat")
    # Bridge — auto-loaded, override available
    if default_bri and default_bri.exists():
        st.caption(f"✓ Bridge: **{default_bri.name}** · modified {_mtime(default_bri)}")
        bri_override = st.file_uploader("Override bridge (optional)", type=["csv"], key="bri")
    else:
        st.caption("⚠️ Bridge not auto-found — select it manually.")
        bri_override = st.file_uploader("py27_history_bridge_repaired.csv", type=["csv"], key="bri")

    st.divider()
    domain = st.radio("Domain", ["bike", "equipment"], horizontal=True,
                      help="B rows → Bikes, E rows → Equipment. Filtered to this domain; domains never merged.")
    max_row = st.number_input("Quarantine threshold (max single row)", min_value=50, max_value=100000,
                              value=500, step=50,
                              help="Any model-line whose largest single contributing row exceeds this is "
                                   "held out of the feed and surfaced for review.")
    run_clicked = st.button("Extract on-hand", type="primary", use_container_width=True)


def _load_catalog_obj():
    if cat_override is not None:
        return json.load(cat_override)
    if default_cat and default_cat.exists():
        return json.loads(default_cat.read_text())
    return None


def _load_bridge_text():
    if bri_override is not None:
        return bri_override.getvalue().decode("utf-8-sig")
    if default_bri and default_bri.exists():
        return default_bri.read_text(encoding="utf-8-sig")
    return None


def _clean_path(s: str) -> str:
    """Normalize a pasted path. Handles the macOS 'drag into Terminal' form,
    which backslash-escapes spaces and special chars (e.g. `Cowork\\ 1`,
    `\\&`) -- those escapes are for the shell, not for a text field."""
    s = s.strip().strip('"').strip("'")
    if "\\ " in s or "\\&" in s or "\\'" in s or "\\(" in s or "\\)" in s:
        s = re.sub(r"\\(.)", r"\1", s)   # drop shell-escape backslashes
    return s


def _load_source_bytes():
    if source_path_str.strip():
        return Path(_clean_path(source_path_str)).expanduser().read_bytes()
    if source_file is not None:
        return source_file.getvalue()
    return None


if run_clicked:
    try:
        source_bytes = _load_source_bytes()
        catalog_obj = _load_catalog_obj()
        if source_bytes is None:
            st.error("Provide the raw export — upload it or paste its path.")
        elif catalog_obj is None:
            st.error("Catalog not found — it wasn't auto-located and none was uploaded.")
        else:
            with st.spinner("Parsing UTF-16 TSV and resolving identity…"):
                result = oe.run(source_bytes, catalog_obj, _load_bridge_text(), domain, int(max_row))
            st.session_state["onhand_result"] = result
    except Exception as exc:  # surface the real failure, never a silent partial
        st.session_state.pop("onhand_result", None)
        st.error(f"Extraction failed: {exc}")

result = st.session_state.get("onhand_result")
if not result:
    st.info("Choose the raw export and click **Extract on-hand**. The catalog and bridge load automatically.")
    st.stop()

feed = result["feed"]
diag = result["diagnostics"]
ex = result["unmatched_examples"]
quar = result["quarantine"]

if not diag["horizon_valid"]:
    st.warning(f"Detected **{diag['horizon_months']}** month columns — not one of the standard 12/18/24/36 "
               f"windows. The feed still generated, but verify the source export is complete.")
if quar:
    st.error(f"**{len(quar)} position(s) quarantined** (held out of the feed) — a single contributing row "
             f"exceeded {diag['max_single_row_threshold']} units, which almost always means a mis-attributed "
             f"subtotal or dirty source. Review them in the **Quarantine** tab before trusting the feed.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Model-line pairs emitted", diag["emitted_pairs"])
c2.metric("Retailers with on-hand", diag["retailers_with_onhand"])
c3.metric("Latest as-of", feed["asOfLatest"] or "—")
c4.metric("Available Qty rows read", diag["available_quantity_rows_read"])

c5, c6, c7, c8 = st.columns(4)
c5.metric("Mapped (exact)", diag["mapped_pairs"])
c6.metric("Bridged (legacy)", diag["bridged_pairs"])
c7.metric("Total rows skipped", diag["skipped_total_rows"])
c8.metric("Quarantined", diag["quarantined_pairs"])

st.divider()
dl1, dl2 = st.columns(2)
feed_json = json.dumps(feed, separators=(",", ":"), ensure_ascii=False)
dl1.download_button("Download onhand_feed.json", feed_json + "\n",
                    file_name="onhand_feed.json", mime="application/json", use_container_width=True)
dl2.download_button("Download onhand_feed.js", f"window.PREBOOK_ONHAND={feed_json};\n",
                    file_name="onhand_feed.js", mime="application/javascript", use_container_width=True)
st.caption("Drop these into the app at `app/public/prebook/data/`. The `.js` sets `window.PREBOOK_ONHAND`; "
           "look up on-hand with `onhand[retailerIndex][MODELS[mi].model]` — no normalization needed.")

st.divider()
tabs = st.tabs(["Diagnostics", "Quarantine", "Exceptions to review", "Feed preview"])
with tabs[0]:
    st.json(diag)
with tabs[1]:
    if quar:
        st.caption(f"{len(quar)} position(s) held OUT of the feed — largest single row exceeded the threshold. "
                   "Almost always mis-attributed subtotals or dirty source rows, not real inventory.")
        st.dataframe(quar, use_container_width=True)
    else:
        st.success("No positions quarantined — no implausibly large single rows detected.")
with tabs[2]:
    st.subheader("Unmatched retailers")
    st.write(ex["retailer"] or "None")
    st.subheader("Unmatched models (no current PY27 line or approved bridge)")
    st.write(ex["model"] or "None")
    st.subheader("Cross-line models (bridge maps to >1 line — not auto-split)")
    st.write(ex["ambiguous"] or "None")
    st.info("Unmatched and cross-line on-hand is **never** emitted or guessed. Resolve these "
            "through the bridge (add an approved mapping or allocation split) and re-run.")
with tabs[3]:
    preview = {r: feed["onhand"][r] for r in list(feed["onhand"])[:20]}
    st.caption(f"Showing up to 20 of {len(feed['onhand'])} retailers. Keys are retailer index → model-line name.")
    st.json(preview)
