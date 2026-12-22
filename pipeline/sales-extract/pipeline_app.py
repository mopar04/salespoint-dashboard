"""
Refresh Dashboard — one-drop pipeline UI
========================================

Drop a folder of raw exports, press Run, review, press Promote.

    streamlit run pipeline_app.py --server.maxUploadSize 1000
"""

import json
import os

import streamlit as st

import sales_extract as sx
import pipeline as pl
from destinations import (RUNTIME_ROOT_DEFAULT, FROZEN_FOLDER_NAME,
                          VERSION_FOLDER_NAME, find_version_folder,
                          find_npi_calendar, DROP_FOLDER_DEFAULT,
                          _looks_like_dashboard)

st.set_page_config(page_title="Refresh Dashboard", page_icon="🔄",
                   layout="wide")

STAGING_DEFAULT = os.path.expanduser("~/Desktop/dashboard-refresh")

ICON = {"ok": "✅", "blocked": "🛑", "failed": "❌", "skipped": "⏭️",
        "warn": "⚠️", "running": "⏳", "pending": "·"}

for k, v in [("classified", None), ("plan", None), ("stages", None),
             ("ran_promote", False)]:
    if k not in st.session_state:
        st.session_state[k] = v

st.title("🔄 Refresh Dashboard")
st.caption(f"{pl.PIPELINE_VERSION} · drop the raw exports, everything "
           "downstream is automatic")

with st.expander("What this does — and the two things it won't decide for you"):
    st.markdown("""
Point it at a folder of raw exports. It then:

1. **Identifies every file by its contents** — domain, horizon, market. The
   filename is only a hint.
2. **Extracts** each one, excluding Total rows and off-domain rows.
3. **Merges** markets (US + CA + MX) per domain.
4. **Rebuilds the legacy→PY27 bridge** if you include the pricelist and order
   form workbooks.
5. **Builds** every downstream feed, including the on-hand snapshot.
6. **Reconciles** against what's live — large jumps and closed-month changes.
7. **Places** the files in the dashboard and **runs the equipment builder**.
8. **Verifies** the files landed.

**Two gates stay yours:**

- 🛑 **The bridge review queue.** If a historical bike identity can't be
  confidently resolved to a current PY27 SKU, the run stops. Such an identity
  may be stored and analyzed but must never become a recommendation or an
  export SKU — so it can't be auto-passed.
- 🛑 **Promotion.** Nothing overwrites a live feed until you tick *Promote*.
  A `.bak` copy is kept of anything replaced.
    """)

# ---------------------------------------------------------------------------
# Folders
# ---------------------------------------------------------------------------

with st.sidebar:
    st.header("Folders")
    drop_dir = sx.clean_path(st.text_input(
        "Folder holding this month's exports",
        value=DROP_FOLDER_DEFAULT,
        help="Fixed drop location. Put every export for this refresh here — "
             "bikes and equipment, all markets — plus the pricelist and order "
             "form workbooks if you want the bridge rebuilt."))
    if drop_dir and os.path.isdir(drop_dir):
        try:
            _n = len([f for f in os.listdir(drop_dir)
                      if not f.startswith(".")
                      and os.path.isfile(os.path.join(drop_dir, f))])
            st.caption(f"{_n} file{'' if _n == 1 else 's'} waiting in this folder")
        except OSError:
            pass
    elif drop_dir:
        st.error("That folder isn't there — check the path or create it.",
                 icon="⚠️")
    # The dashboard location is fixed, so it is resolved rather than typed.
    target = st.radio(
        "Dashboard to refresh",
        ["Version 3 — Bikes + Equipment (active)",
         "Version 2 — frozen bikes build",
         "Other…"],
        index=0,
        help="Version 3 is the active development copy and runs on port 5200. "
             "Version 2 is the frozen build kept for demos.")

    if target.startswith("Version 3"):
        resolved = find_version_folder(VERSION_FOLDER_NAME)
    elif target.startswith("Version 2"):
        resolved = find_version_folder(FROZEN_FOLDER_NAME)
    else:
        resolved = ""

    if target == "Other…":
        runtime_root = sx.clean_path(st.text_input(
            "Path to the version folder", value=""))
    else:
        runtime_root = resolved
        st.caption(f"`{resolved}`")

    if runtime_root and _looks_like_dashboard(runtime_root):
        st.success("Folder verified", icon="✅")
    elif runtime_root:
        st.error("That folder doesn't look like a dashboard version folder — "
                 "app/vite.config.ts and data/secured are missing. Pick "
                 "**Other…** and correct the path.", icon="⚠️")

    if target.startswith("Version 2"):
        st.warning("Version 2 is the frozen rollback build kept for demos. "
                   "Promoting into it will change what your demo shows.",
                   icon="❄️")
    staging_dir = sx.clean_path(st.text_input(
        "Staging folder", value=STAGING_DEFAULT))

    st.divider()
    st.header("NPI / Promo calendar")
    st.caption("One shared asset — every retailer references the same events. "
               "Used to suggest causes for unusual months.")
    calendar_path = sx.clean_path(st.text_input(
        "Calendar workbook", value=find_npi_calendar(),
        help="Leave as-is unless you keep it somewhere else. Dropping a "
             "workbook in with the exports overrides this."))
    if calendar_path and os.path.isfile(calendar_path):
        st.success("Calendar found", icon="✅")
    else:
        st.warning("No calendar at that path — NPI attribution will be "
                   "skipped.", icon="⚠️")

    st.divider()
    st.header("Options")
    quarantine = st.number_input("On-hand quarantine threshold", 0, value=500,
                                 step=50)
    jump_pct = st.number_input("Large-jump flag (%)", 1.0, value=25.0, step=5.0)

# ---------------------------------------------------------------------------
# 1 · Inspect
# ---------------------------------------------------------------------------

st.header("1 · What's in the folder")

st.caption("Nothing is read until you push — so a folder that's still being "
           "filled can't be processed by accident.")

if st.button("⬆️  Push files", type="primary", disabled=not drop_dir,
             use_container_width=True):
    if not os.path.isdir(drop_dir):
        st.error("That isn't a folder I can open.")
    else:
        with st.spinner("Reading each file's contents…"):
            cls = pl.classify_folder(drop_dir)
        st.session_state.classified = cls
        st.session_state.plan = pl.build_plan(cls)
        st.session_state.stages = None

cls = st.session_state.classified
if cls:
    rows = []
    for c in cls:
        rows.append({
            "file": c["name"],
            "MB": round(c["size"] / 1024 / 1024, 1),
            "type": c["kind"],
            "domain": sx.DOMAIN_LABEL.get(c["domain"], c.get("role") or "—"),
            "months": c["horizon"] or "—",
            "markets": ", ".join(c["markets"]) or "—",
            "status": "error" if c["error"] else "ok",
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)

    for c in cls:
        if c["error"]:
            st.error(f"**{c['name']}** — {c['error']}")
        elif c["note"]:
            st.caption(f"{c['name']} — {c['note']}")

    plan = st.session_state.plan
    st.subheader("Plan")
    for line in pl.describe_plan(plan):
        st.markdown(f"- {line}")
    for old in plan["superseded"]:
        st.markdown(f"- Ignoring older pull: {old['name']}")
    for issue in plan["issues"]:
        st.error(issue)

    if plan["bikes"] or plan["equipment"]:
        if not os.path.isfile(sx.find_overrides_file()):
            st.warning("data_overrides.json not found, so approved on-hand "
                       "suppressions won't be applied. Set SALESPOINT_OVERRIDES "
                       "to its path.")

    if not plan["canRunBridge"] and plan["bikes"]:
        st.info(
            "No pricelist / order-form workbooks in the folder, so the existing "
            "SKU bridge is kept. Bike data still updates when you promote. Add "
            "both workbooks only when you want to rebuild the bridge.")

# ---------------------------------------------------------------------------
# 2 · Run
# ---------------------------------------------------------------------------

st.header("2 · Run")

plan = st.session_state.plan
can_run = bool(plan and not plan["issues"]
               and (plan["bikes"] or plan["equipment"]))

c1, c2 = st.columns([1, 2])
with c1:
    promote = st.toggle("Promote to the dashboard", value=False,
                        help="Off = stage and review only. On = also place the "
                             "files, rebuild the equipment feed, and verify.")
with c2:
    if promote:
        st.warning(f"Will overwrite live feeds in **{os.path.basename(runtime_root)}**. "
                   "A `.bak` copy is kept of each replaced file.")

if st.button("▶ Run pipeline", type="primary", disabled=not can_run):
    holder = st.empty()

    def progress(stages):
        with holder.container():
            for s in stages:
                st.markdown(f"{ICON.get(s['status'], '·')} **{s['title']}** "
                            f"{'· ' + s['detail'][:110] if s['detail'] else ''}")

    with st.spinner("Running…"):
        st.session_state.stages = pl.run_pipeline(
            plan, runtime_root, staging_dir, promote=promote,
            quarantine=quarantine, jump_pct=jump_pct, progress=progress,
            calendar_path=calendar_path)
    st.session_state.ran_promote = promote
    holder.empty()

# ---------------------------------------------------------------------------
# 3 · Results
# ---------------------------------------------------------------------------

stages = st.session_state.stages
if stages:
    st.header("3 · Results")

    blocked = [s for s in stages if s["status"] == "blocked"]
    failed = [s for s in stages if s["status"] == "failed"]
    if failed:
        st.error(f"{len(failed)} step(s) failed — see below.")
    elif blocked:
        st.warning(f"Stopped at a governance gate: {blocked[0]['title']}.")
    elif st.session_state.ran_promote:
        st.success("Refresh complete. Restart the dev server and hard-refresh "
                   "the browser (Cmd+Shift+R).")
    else:
        st.success("Staged. Review below, then re-run with **Promote** on.")

    for s in stages:
        icon = ICON.get(s["status"], "·")
        with st.container(border=True):
            st.markdown(f"### {icon} {s['title']}"
                        + (f"  ·  _{s['seconds']}s_" if s["seconds"] else ""))
            if s["detail"]:
                if s["status"] == "blocked":
                    st.error(s["detail"])
                elif s["status"] == "failed":
                    st.error(s["detail"])
                elif s["status"] == "warn":
                    st.warning(s["detail"])
                else:
                    st.write(s["detail"])

            d = s.get("data") or {}

            if s["key"].startswith("extract_") and d.get("perFile"):
                st.dataframe(d["perFile"], hide_index=True,
                             use_container_width=True)
                if d.get("collisionsSummed"):
                    st.caption(
                        f"{d['collisionsSummed']:,} identities appeared in more "
                        "than one market file and were summed.")

            if s["key"] == "analysis":
                if d.get("calendarError"):
                    st.warning(d["calendarError"], icon="⚠️")
                elif d.get("calendarFile"):
                    st.caption(f"NPI calendar: {d['calendarFile']} · "
                               f"{d.get('calendarEvents', 0)} events")

            if s["key"] == "bridge" and d:
                st.json(d)

            if s["key"] == "reconcile" and d:
                for dom, rep in d.items():
                    diff = rep.get("diff", {})
                    hist = rep.get("history", {})
                    if diff.get("metrics"):
                        st.markdown(f"**{dom} — totals vs live**")
                        st.dataframe(diff["metrics"], hide_index=True,
                                     use_container_width=True)
                    if hist.get("status") == "checked":
                        a, b, c = st.columns(3)
                        a.metric("Overlapping months",
                                 len(hist["overlapMonths"]))
                        b.metric("Cells checked", f"{hist['cellsChecked']:,}")
                        c.metric("Changed", f"{hist['changedCells']:,}")
                        if hist["newMonths"]:
                            st.success("New months: "
                                       + ", ".join(hist["newMonths"]))
                        if hist["changedCells"]:
                            st.warning(
                                "Previously-reported values changed — a "
                                "restatement, a changed filter, or a bad "
                                "export. Review before promoting.")
                            with st.expander("What changed"):
                                st.write(hist["changedByMonth"])
                                st.dataframe(hist["samples"], hide_index=True,
                                             use_container_width=True)
                        else:
                            st.success("History stable — only new months "
                                       "differ.")

            if s["key"] == "promote" and d.get("placed"):
                for p in d["placed"]:
                    st.code(p)
                if d.get("bikesHeld"):
                    st.warning(d["bikesHeld"])

            if s["key"] == "verify" and d.get("checks"):
                st.dataframe(d["checks"], hide_index=True,
                             use_container_width=True)

    if blocked and blocked[0]["key"] == "bridge":
        st.subheader("Clearing the review queue")
        st.markdown("""
1. Open `bridge_review_queue.csv` in the staging folder.
2. For each row, decide the correct PY27 target.
3. Add those decisions to `legacy-sku-map/overrides/manual_overrides_template.csv`
   (or the allocation overrides file for a one-to-many split).
4. Re-run this pipeline — resolved rows drop out of the queue.
        """)

    if st.session_state.ran_promote and not failed and not blocked:
        st.subheader("Last steps")
        st.markdown("""
1. **Stop** the dev server (Ctrl+C in its window).
2. **Restart** `npm run dev` from the version folder — open the URL it prints.
3. **Hard-refresh** the browser (Cmd+Shift+R).
4. **Smoke-test** a retailer you know well.
        """)
