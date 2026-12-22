"""
Runtime destinations + promotion instructions.

Everything the UI needs to tell you *exactly* where a generated file goes to
refresh the dashboard. Paths are relative to a "Network Dashboard V1.6 —
Version N" folder, verified against the live V3 layout:

    <version root>/
      app/
        public/prebook/index.html     <- PreBook code shell (in git; no data)
        public/prebook/data/
          supply_month_logic.js       <- PreBook code (in git)
        vite.config.ts                <- serves /local/* from ../data/secured
                                         (or $SALESPOINT_DATA_DIR)
      data/
        secured/                      <- runtime feeds, never in git
          prebook/                    <- PreBook runtime feeds (.js globals)
            appdata.js                   window.APPDATA (moved byte-for-byte)
            onhand_feed.js
            monthly_model_sellthrough_profiles.js
          sales.json
          roster.json
          equipment/
            index.json
            details/<scope>.json
      tools/
        build-equipment-feed.mjs      <- eqsales.json -> equipment/index.json + details/

Design rule: this module never copies anything. It only *describes* the move
so a human performs the promotion deliberately.
"""

import os
import shlex

# ---------------------------------------------------------------------------
# Where the dashboard lives
# ---------------------------------------------------------------------------
# The active development copy. This is a fixed location, so it is resolved
# for you rather than typed in every run. It is still editable in the UI —
# point it at the frozen build or a future version when you need to.
#
# Resolution is glob-based rather than one hardcoded string: the OneDrive
# folder carries the tenant name and the project folder contains em-dashes,
# so an exact literal is brittle. Each candidate is verified by checking for
# app/vite.config.ts before it is accepted.

VERSION_FOLDER_NAME = "Network Dashboard V1.6 — Version 3 — Bikes + Equipment"
FROZEN_FOLDER_NAME = "Network Dashboard V1.6 — Version 2"


def _looks_like_dashboard(path):
    """A real version folder has the app and its secured data beside it."""
    return (os.path.isfile(os.path.join(path, "app", "vite.config.ts"))
            and os.path.isdir(os.path.join(path, "data", "secured")))


def find_version_folder(folder_name=VERSION_FOLDER_NAME):
    """Locate a dashboard version folder on this machine.

    Returns the verified path, or the best-guess literal when nothing
    verifies (so the UI still shows something sensible to correct).
    """
    import glob

    home = os.path.expanduser("~")
    patterns = [
        # The consolidated Cowork repository (2026-10-30) comes first, so the
        # retired Documents/Cowork 1 copy is only used when this one is missing.
        os.path.join(home, "Library", "CloudStorage", "OneDrive-*",
                     "Cowork", "Project Prime", folder_name),
        os.path.join(home, "Library", "CloudStorage", "OneDrive-*",
                     "Documents", "Cowork *", "Project Prime", folder_name),
        os.path.join(home, "Library", "CloudStorage", "OneDrive-*",
                     "Documents", "*", "Cowork *", "Project Prime", folder_name),
        os.path.join(home, "OneDrive*", "Documents", "Cowork *",
                     "Project Prime", folder_name),
        os.path.join(home, "Documents", "Cowork *", "Project Prime", folder_name),
    ]
    for pattern in patterns:
        for hit in sorted(glob.glob(pattern)):
            if _looks_like_dashboard(hit):
                return hit
    # Nothing verified — hand back a plausible path for the user to fix.
    return os.path.join(
        home, "Library", "CloudStorage",
        "OneDrive-SpecializedBicycleComponents", "Cowork",
        "Project Prime", folder_name)


RUNTIME_ROOT_DEFAULT = find_version_folder()


# Paths inside a version root
SECURED = os.path.join("data", "secured")
EQUIP_DIR = os.path.join(SECURED, "equipment")
# The builder REPLACES EQUIP_DIR wholesale, so its input must live outside it.
EQUIP_SOURCE_DIR = os.path.join(SECURED, "equipment-source")
# Deterministic retailer analysis packs: compact index + lazy per-retailer
# detail files, mirroring the equipment feed's shape.
ANALYSIS_DIR = os.path.join(SECURED, "analysis")
# PreBook runtime feeds live with the other secured data (outside git) and are
# served to PreBook at /local/prebook/* by the app's dev server.
PREBOOK_DATA = os.path.join(SECURED, "prebook")
EQ_BUILDER = os.path.join("tools", "build-equipment-feed.mjs")


def _q(p):
    return shlex.quote(p)


def describe_targets(domain, runtime_root, written):
    """Describe where each generated file belongs.

    `written` maps logical name -> staged path (from the extract step).
    Returns a list of target dicts the UI renders as cards:
        file, dest, state (ready|script|blocked), why, command, note
    """
    root = runtime_root.rstrip("/")
    targets = []

    feed_path = written.get("feed")
    onhand_js = written.get("onhand_js")
    diag_path = written.get("diag")

    if domain == "E":
        # --- equipment feed: staged JSON -> node builder -> runtime feed -----
        staged_dest = os.path.join(root, EQUIP_SOURCE_DIR, "eqsales.json")
        targets.append({
            "file": os.path.basename(feed_path) if feed_path else "eqsales.json",
            "dest": staged_dest,
            "state": "ready",
            "why": ("The equipment source feed — the INPUT to the builder. The "
                    "dashboard never reads it directly. It sits beside the "
                    "equipment folder rather than inside it, because the "
                    "builder replaces that folder wholesale."),
            "command": (f"mkdir -p {_q(os.path.join(root, EQUIP_SOURCE_DIR))}\n"
                        f"cp {_q(feed_path)} {_q(staged_dest)}")
                       if feed_path else "",
            "note": ("Keeping the source here preserves the audit trail: the "
                     "file that produced the current feed stays on disk."),
        })
        targets.append({
            "file": "build-equipment-feed.mjs  (run it)",
            "dest": os.path.join(root, EQUIP_DIR, "index.json")
                    + "  +  details/*.json",
            "state": "script",
            "why": ("Converts eqsales.json into the compact index the dashboard "
                    "loads plus the lazy per-scope detail files. This is what "
                    "actually refreshes Equipment."),
            "command": (f"cd {_q(root)}\n"
                        f"node {_q(EQ_BUILDER)}"),
            "note": ("No arguments needed — it defaults to the source location "
                     "above. Pass a path as the first argument to build from "
                     "somewhere else. It reads sales.json and roster.json to "
                     "resolve retailer → territory → region, so refresh those "
                     "first if retailers changed. The build happens in a temp "
                     "folder and is swapped in at the end, so a failure leaves "
                     "the current feed untouched."),
        })
    else:
        # --- bikes: staged only, blocked behind the governed bridge ---------
        targets.append({
            "file": os.path.basename(feed_path) if feed_path else "bikesales.json",
            "dest": os.path.join(root, SECURED, "sales.json"),
            "state": "blocked",
            "why": ("this is staged bike history, not a finished sales.json. "
                    "Bike identities must pass the governed legacy→PY27 bridge "
                    "before they can become recommendations or export SKUs. "
                    "Promoting it directly would replace the runtime feed with "
                    "unbridged data."),
            "note": ("Do not copy this file over sales.json. Run legacy-sku-map "
                     "first and clear its review queue. The Refresh pipeline then "
                     "rebuilds sales.json from it automatically (build_sales_json.py). "
                     "By hand: python3 build_sales_json.py --bikesales <this file> "
                     "--template data/secured/sales.json --out data/secured/sales.json"),
        })

    # --- on-hand side-car: same for both domains ----------------------------
    if onhand_js:
        oh_dest = os.path.join(root, PREBOOK_DATA, "onhand_feed.js")
        targets.append({
            "file": os.path.basename(onhand_js),
            "dest": oh_dest,
            "state": "ready",
            "why": ("PreBook's on-hand offset slider reads this as the global "
                    "window.PREBOOK_ONHAND. It is a side-car file — it never "
                    "touches window.APPDATA."),
            "command": f"cp {_q(onhand_js)} {_q(oh_dest)}",
            "note": ("Back up the existing file first if you want a one-step "
                     "rollback: "
                     f"cp {_q(oh_dest)} {_q(oh_dest + '.bak')}"),
        })

    # --- diagnostics: keep with the run, never in runtime -------------------
    if diag_path:
        targets.append({
            "file": os.path.basename(diag_path),
            "dest": "(keep in staging — do not copy into the app)",
            "state": "ready",
            "why": ("The audit trail for this run: row counts, exclusions, "
                    "totals, warnings. Keep it beside the feed you promoted so "
                    "the numbers can be re-explained later."),
        })

    return targets


def build_copy_commands(targets):
    """One pasteable block of the copy/run commands, in order."""
    lines = ["# Review each destination above before running.",
             "# These overwrite live feeds.", ""]
    for t in targets:
        if t["state"] == "blocked":
            lines += [f"# SKIPPED — {t['file']}: {t['why']}", ""]
            continue
        if t.get("command"):
            lines += [f"# {t['file']}", t["command"], ""]
    return "\n".join(lines).strip() or "# nothing to copy"


def promotion_checklist(domain):
    """The steps after copying, in order."""
    steps = [
        "**Stop the dev server** (Ctrl+C in the window running it) so nothing "
        "is served from a half-updated folder.",
    ]
    if domain == "E":
        steps.append(
            "**Run the equipment builder** (the command above) and check its "
            "output line — `mappedRetailers` and `unmatchedRecords` should look "
            "sane. A spike in unmatched means the retailer join broke.")
    steps += [
        "**Restart the dev server** from the version folder you just updated — "
        "`npm run dev` — and open the URL it prints (don't assume the old port).",
        "**Hard-refresh the browser** — Cmd+Shift+R — so the cached feed is "
        "discarded.",
        "**Smoke-test**: pick a retailer you know and confirm the numbers moved "
        "in the direction the reconciliation predicted.",
        "**Keep the diagnostics file** with the run. If a number is questioned "
        "later, it is the evidence for what was loaded and what was excluded.",
    ]
    return steps


# ---------------------------------------------------------------------------
# NPI / Promo calendar — a single shared asset all retailers reference
# ---------------------------------------------------------------------------

CALENDAR_FILE_NAME = "NPI and Promo Calendar.xlsx"

# ---------------------------------------------------------------------------
# Where this month's raw exports land
# ---------------------------------------------------------------------------
# One shared folder feeds the dashboard and the other consumers of sales data
# (Product Owner decision, Dec 2026), so exports are dropped once. Old pulls may
# stay in it; the newest one per domain and market set wins (pipeline.build_plan).
# Files are never pulled automatically — you press Push files when the folder is
# complete, so a half-populated drop can't be processed by accident.
#
# A Finder alias to this folder works for dragging files in, but code can't
# follow one: an alias is a small file, not a folder. Always use the real path.
#
# The real folder sits at the top of OneDrive, OUTSIDE Cowork. Cowork holds an
# older copy with the same name (October 2026 exports only). It is deliberately
# not a fallback for exports: reading it would refresh from stale data silently.

SALES_DATA_FOLDER_NAME = "1 - Sales Data (linked to Refresh Dashboard App)"
AUTOMATION_FOLDER = os.path.join(
    "Library", "CloudStorage", "OneDrive-*", "Retailer Analysis Automation")
COWORK_AUTOMATION_COPY = os.path.join(
    "Library", "CloudStorage", "OneDrive-*", "Cowork",
    "Retailer Analysis and Compliance", "imported",
    "Retailer Analysis Automation")


def find_exports_folder():
    """$SALESPOINT_EXPORTS_DIR, else the shared Sales Data folder, else the
    old Desktop drop folder."""
    import glob

    configured = os.environ.get("SALESPOINT_EXPORTS_DIR")
    if configured:
        return os.path.expanduser(configured)
    home = os.path.expanduser("~")
    for hit in sorted(glob.glob(os.path.join(home, AUTOMATION_FOLDER))):
        folder = os.path.join(hit, SALES_DATA_FOLDER_NAME)
        if os.path.isdir(folder):
            return folder
    return os.path.join(home, "Desktop", "Refresh Drop")


DROP_FOLDER_DEFAULT = find_exports_folder()


def find_npi_calendar():
    """Locate the standing NPI / Promo calendar workbook.

    Checks a short list of known locations directly. An earlier version walked
    the filesystem, which was slow over OneDrive and silently found nothing —
    the run then just reported "no NPI calendar supplied" with no way to tell
    why. Explicit candidates fail visibly instead.
    """
    import glob

    home = os.path.expanduser("~")
    patterns = [
        os.path.join(home, AUTOMATION_FOLDER, "2 - Reference Files",
                     CALENDAR_FILE_NAME),
        os.path.join(home, COWORK_AUTOMATION_COPY, "2 - Reference Files",
                     CALENDAR_FILE_NAME),
        os.path.join(home, "Library", "CloudStorage", "OneDrive-*",
                     "Documents", "Retailer Analysis Master Prompt",
                     CALENDAR_FILE_NAME),
        os.path.join(home, "Library", "CloudStorage", "OneDrive-*",
                     "Documents", "*", "Retailer Analysis Master Prompt",
                     CALENDAR_FILE_NAME),
        os.path.join(home, "Library", "CloudStorage", "OneDrive-*",
                     "Documents", "Cowork *", "Retailer Analysis Master Prompt",
                     CALENDAR_FILE_NAME),
        os.path.join(home, "OneDrive*", "Documents",
                     "Retailer Analysis Master Prompt", CALENDAR_FILE_NAME),
        os.path.join(home, "Documents", "Retailer Analysis Master Prompt",
                     CALENDAR_FILE_NAME),
    ]
    for pattern in patterns:
        for hit in sorted(glob.glob(pattern)):
            if os.path.isfile(hit):
                return hit
    return ""
