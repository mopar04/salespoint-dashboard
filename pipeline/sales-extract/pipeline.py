"""
Data Intake Studio — pipeline orchestrator
==========================================

One drop, one run: point this at a folder of raw exports and it classifies
them, extracts each, merges markets, runs the legacy->PY27 bridge, builds every
downstream feed, and places them in the dashboard.

The whole chain that used to be three apps and a dozen remembered steps:

    classify -> extract -> merge -> bridge -> build feeds -> place -> verify

Two gates stay human, by design:

  1. **Review queue.** If the bridge can't confidently resolve a historical
     identity to a current PY27 SKU, the run stops. An unbridged bike identity
     may be stored and analyzed but must never become a recommendation or an
     export SKU, so this cannot be auto-passed.

  2. **Promotion.** Nothing overwrites a live feed until you say so. The
     pipeline stages everything and shows you what changed; promotion is one
     explicit confirmation.

Everything between those two gates is automatic.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime

import sales_extract as sx
import analysis as an
import build_sales_json as bsj
import npi_calendar as npi
import premium as pm
import quadrant as qd
from destinations import (ANALYSIS_DIR, EQ_BUILDER, EQUIP_DIR,
                          EQUIP_SOURCE_DIR, PREBOOK_DATA, SECURED)

PIPELINE_VERSION = "pipeline v1.1 (patched)"
VERSION_QUADRANT_INDEX = "quadrant-index-v1"

# Stage outcomes
OK = "ok"
BLOCKED = "blocked"
FAILED = "failed"
SKIPPED = "skipped"
# Needs attention but must not stop the run: holding a refresh over a review
# item only teaches people to skip the stage.
WARN = "warn"


class Stage:
    """One step of the run, with a result the UI can render."""

    def __init__(self, key, title):
        self.key = key
        self.title = title
        self.status = "pending"
        self.detail = ""
        self.data = {}
        self.seconds = 0.0

    def as_dict(self):
        return {"key": self.key, "title": self.title, "status": self.status,
                "detail": self.detail, "data": self.data,
                "seconds": round(self.seconds, 1)}


# ---------------------------------------------------------------------------
# Classification — identify each dropped file by its CONTENT
# ---------------------------------------------------------------------------

XLSX_ROLES = {
    "pricelist": ("northam", "pricelist"),
    "orderform": ("pre", "book"),
}


def _safe_key(value):
    """Filename-safe scope key.

    Territory codes carry commas and spaces ("T11, 21, 26"), which are legal
    in a display label and awkward in a filename and a URL. Both the writer
    and the reader run the same transform, so the two always agree.
    """
    out = []
    for ch in str(value or "").strip():
        out.append(ch if (ch.isalnum() or ch in "-_") else "_")
    key = "".join(out)
    while "__" in key:
        key = key.replace("__", "_")
    return key.strip("_")


def _xlsx_header(path):
    """Upper-cased header names from the first sheet, or None."""
    try:
        rows = pm._read_xlsx(path)
    except Exception:
        return None
    if not rows:
        return None
    return {str(k).strip().upper() for k in rows[0]}


def _xlsx_item_lines(path):
    """Which item lines a price list covers: B (bikes), E (equipment)."""
    try:
        rows = pm._read_xlsx(path)
    except Exception:
        return set()
    return {str(r.get("Item Line", "")).strip().upper() for r in rows}


def classify_file(path):
    """Identify a dropped file.

    Filenames are a hint only — the file's own header and rows decide. Returns
    a dict with kind/domain/horizon/markets, or an `error` when unreadable.
    """
    name = os.path.basename(path)
    low = name.lower()
    info = {"path": path, "name": name, "size": os.path.getsize(path),
            "kind": "unknown", "domain": None, "horizon": None,
            "markets": [], "error": None, "note": ""}

    if low.endswith((".xlsx", ".xls")):
        info["kind"] = "reference"
        # Header first, filename second. A price list is identifiable by its
        # own columns, and the names vary in the wild ("Bike Price List
        # 9.1.26", "Full NA Bike and Component Price list") in ways a
        # substring rule keeps missing.
        header = _xlsx_header(path)

        # A workbook can serve TWO independent purposes and they must not be
        # confused. The bridge needs the NorthAm pricelist, identified by its
        # own `Item Max Model Year` column. Premium classification needs any
        # workbook carrying MSRP per model. Some files do both; most do one.
        # Treating them as a single role let a helmet price list take the
        # bridge's slot and broke the bridge.
        is_bridge_pricelist = bool(header and "ITEM MAX MODEL YEAR" in header)
        info["isPremiumPriceList"] = bool(
            header and {"MSRP", "ITEM MODEL"} <= header)
        if info["isPremiumPriceList"]:
            info["pricedLines"] = sorted(
                l for l in ("B", "E") if l in _xlsx_item_lines(path))

        if "order" in low or "booking" in low or "prebook" in low:
            info["role"] = "orderform"
            info["note"] = "PY27 order form — bridge input"
        elif is_bridge_pricelist:
            info["role"] = "pricelist"
            info["bridgeCandidate"] = 1        # the definitive signature
            info["note"] = ("NorthAm pricelist — bridge input"
                            + (" and premium classification"
                               if info["isPremiumPriceList"] else ""))
        elif info["isPremiumPriceList"]:
            info["role"] = "premiumprices"
            lines = ", ".join(info.get("pricedLines") or []) or "none"
            info["note"] = f"Price list — premium classification ({lines})"
            # A bike price list named like the bridge input can still stand in
            # for it if no better candidate turns up. Ranked, not assigned —
            # build_plan picks the best one it sees.
            if "northam" in low and "B" in (info.get("pricedLines") or []):
                info["bridgeCandidate"] = 2
        elif "pricelist" in low or "northam" in low:
            # Header unreadable or unfamiliar: fall back to the name so an
            # unusual workbook is not silently ignored.
            info["role"] = "pricelist"
            info["bridgeCandidate"] = 3
            info["note"] = "Pricelist by name — header not recognised"
        else:
            info["role"] = None
            info["note"] = "Unrecognised workbook — will be ignored"
        return info

    if not low.endswith((".csv", ".tsv", ".txt")):
        info["error"] = "Not a recognised export type."
        return info

    # Read the header + a sample of rows to determine domain and horizon.
    try:
        months, warnings = sx.read_header(path)
    except sx.ContractError as e:
        info["error"] = str(e)
        return info
    except Exception as e:  # noqa: BLE001
        info["error"] = f"Could not read: {e}"
        return info

    info["kind"] = "export"
    info["horizon"] = len(months)
    info["months"] = months
    info["headerWarnings"] = warnings

    # Sample from several points in the file, not just the head. These exports
    # are sorted by territory, so a head-only sample would miss whole markets
    # (a CA+MX file looks CA-only if you stop after the first 40k rows).
    lines = Counter()
    markets = Counter()
    channels = Counter()
    scanned = 0
    try:
        size = info["size"]
        order = sx.read_order(path)
        with sx.open_source(path) as fh:
            fh.readline()

            def take(limit):
                # readline() rather than `for line in fh` — iterating a text
                # stream disables seek(), which we need for multi-point sampling.
                nonlocal scanned
                n = 0
                while True:
                    line = fh.readline()
                    if not line:
                        return
                    source = line.rstrip("\r\n").split("\t")
                    parts = sx.contract_row(source, order)
                    if len(parts) < sx.FIRST_MONTH_COL:
                        continue
                    if sx.is_total_row(parts):
                        continue
                    if sx.other_channel(source, order):
                        channels[sx.other_channel(source, order)] += 1
                        n += 1
                        if n >= limit:
                            return
                        continue
                    lines[parts[5].strip()] += 1
                    markets[parts[0].strip()] += 1
                    scanned += 1
                    n += 1
                    if n >= limit:
                        return

            take(8000)
            for frac in (0.2, 0.4, 0.6, 0.8, 0.95):
                # Align to an even byte: landing mid-character in UTF-16
                # raises a decode error. Skip a bad landing rather than
                # abandoning the remaining sample points.
                offset = (int(size * frac) // 2) * 2
                for attempt in (offset, offset + 2, offset - 2):
                    try:
                        fh.seek(max(0, attempt))
                        fh.readline()      # discard the partial line
                        take(4000)
                        break
                    except (OSError, ValueError, UnicodeError):
                        continue
    except Exception as e:  # noqa: BLE001
        info["error"] = f"Could not scan rows: {e}"
        return info

    if not lines:
        info["error"] = "No data rows found."
        return info

    dominant, count = lines.most_common(1)[0]
    info["domain"] = dominant if dominant in ("B", "E") else None
    info["domainMix"] = dict(lines)
    info["markets"] = sorted(m for m in markets if m)
    info["rowsSampled"] = scanned

    if info["domain"] is None:
        info["error"] = f"Could not determine domain (Item Line = {dominant!r})."
        return info

    minority = sum(v for k, v in lines.items() if k != dominant)
    if minority:
        info["note"] = (f"{minority:,} off-domain rows present — they will be "
                        "excluded automatically.")
    if channels:
        info["note"] = " ".join(filter(None, [info["note"], (
            "Left out, not independent retailers: "
            + ", ".join(sorted(c.title() for c in channels)) + ".")]))
    return info


def classify_folder(folder):
    """Classify every file in a dropped folder.

    Notes, zip bundles, Excel lock files and schema samples ("format reference") are
    skipped: the shared Sales Data folder documents that they are ignored.
    """
    out = []
    for entry in sorted(os.listdir(folder)):
        p = os.path.join(folder, entry)
        low = entry.lower()
        if (entry.startswith((".", "~$")) or low.endswith((".md", ".zip"))
                or "format reference" in low):
            continue
        if os.path.isfile(p):
            out.append(classify_file(p))
    return out


def newest_exports(exports):
    """Split exports into (kept, superseded): newest pull per domain + markets.

    Only files covering exactly the same markets replace each other. Two files
    with the same pull date, or partly overlapping markets, are all kept so the
    duplicate check still stops the run instead of picking one silently.
    """
    groups = OrderedDict()
    for c in exports:
        groups.setdefault((c["domain"], tuple(c["markets"])), []).append(c)
    kept, superseded = [], []
    for files in groups.values():
        dated = [(sx.resolve_pull_date(c["path"])["pullDate"], c) for c in files]
        newest = max(d for d, _ in dated)
        for d, c in dated:
            (kept if d == newest else superseded).append(c)
    return kept, superseded


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

def build_plan(classified):
    """Group classified files into an executable plan."""
    exports = [c for c in classified if c["kind"] == "export" and not c["error"]]
    exports, superseded = newest_exports(exports)
    refs = {}
    price_lists = []
    for c in classified:
        if c["kind"] != "reference" or not c.get("role"):
            continue
        # Premium classification takes EVERY workbook carrying MSRP, including
        # the bridge's own pricelist when it has one.
        if c.get("isPremiumPriceList"):
            price_lists.append(c)
        if c["role"] == "orderform":
            refs.setdefault("orderform", c)
    # The bridge gets the STRONGEST candidate: the definitive column
    # signature first, a NorthAm-named bike price list second, a name-only
    # match last. Picking by iteration order let whichever price list
    # happened to be last take the slot and break the bridge.
    bridge_candidates = sorted(
        (c for c in classified if c.get("bridgeCandidate")),
        key=lambda c: c["bridgeCandidate"])
    if bridge_candidates:
        refs["pricelist"] = bridge_candidates[0]

    problems = [c for c in classified if c["error"]]

    by_domain = {"B": [], "E": []}
    for c in exports:
        by_domain[c["domain"]].append(c)

    issues = []
    for dom, files in by_domain.items():
        horizons = {f["horizon"] for f in files}
        if len(horizons) > 1:
            issues.append(
                f"{sx.DOMAIN_LABEL[dom]} files have different horizons "
                f"({sorted(horizons)}). They cannot be merged — re-pull so all "
                "markets share one horizon.")
        seen = Counter()
        for f in files:
            for m in f["markets"]:
                seen[m] += 1
        dupes = [m for m, n in seen.items() if n > 1]
        if dupes:
            issues.append(
                f"{sx.DOMAIN_LABEL[dom]}: market(s) {', '.join(dupes)} appear "
                "in more than one file. Remove the duplicate before running.")

    return {
        "bikes": by_domain["B"],
        "equipment": by_domain["E"],
        "references": refs,
        "priceLists": price_lists,
        "problems": problems,
        "issues": issues,
        "superseded": superseded,
        "allFiles": classified,
        "canRunBridge": "pricelist" in refs and "orderform" in refs,
        "markets": sorted({m for c in exports for m in c["markets"]}),
    }


def describe_plan(plan):
    """Human-readable summary of what the run will do."""
    lines = []
    for label, files in (("Bikes", plan["bikes"]), ("Equipment", plan["equipment"])):
        if not files:
            continue
        h = files[0]["horizon"]
        mk = sorted({m for f in files for m in f["markets"]})
        lines.append(f"**{label}** — {len(files)} file(s), {h} months, "
                     f"markets {', '.join(mk)}")
    if plan["canRunBridge"]:
        lines.append("**Bridge** — pricelist + order form present, will rebuild")
    else:
        lines.append("**Bridge** — reference workbooks not supplied, will reuse "
                     "the existing bridge")
    return lines


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def run_pipeline(plan, runtime_root, staging_dir, promote=False,
                 quarantine=500, jump_pct=25.0, progress=None,
                 allow_bridge_exceptions=False, calendar_path=None):
    """Execute the pipeline. Returns a list of Stage dicts.

    `promote=False` (the default) stages everything and stops short of
    touching any live feed.
    """
    stages = []

    def emit(stage):
        stages.append(stage)
        if progress:
            progress([s.as_dict() for s in stages])
        return stage

    def run(stage_key, title, fn):
        st_ = Stage(stage_key, title)
        stages.append(st_)
        if progress:
            progress([s.as_dict() for s in stages])
        st_.status = "running"
        if progress:
            progress([s.as_dict() for s in stages])
        t0 = time.time()
        try:
            fn(st_)
        except sx.ContractError as e:
            st_.status = BLOCKED
            st_.detail = str(e)
        except Exception as e:  # noqa: BLE001
            st_.status = FAILED
            st_.detail = f"{type(e).__name__}: {e}"
        st_.seconds = time.time() - t0
        if progress:
            progress([s.as_dict() for s in stages])
        return st_

    os.makedirs(staging_dir, exist_ok=True)
    ctx = {"feeds": {}, "onhand": {}, "diags": {}}

    # -- 0. plan sanity ----------------------------------------------------
    def _check(st_):
        if plan["issues"]:
            st_.status = BLOCKED
            st_.detail = " ".join(plan["issues"])
            return
        if not plan["bikes"] and not plan["equipment"]:
            st_.status = BLOCKED
            st_.detail = "No usable export files were found."
            return
        st_.status = OK
        st_.detail = " · ".join(describe_plan(plan))
        st_.data = {"markets": plan["markets"]}

    if run("plan", "Check the dropped files", _check).status != OK:
        return [s.as_dict() for s in stages]

    # -- 1. extract + merge, per domain ------------------------------------
    for dom, files, label in (("B", plan["bikes"], "Bikes"),
                              ("E", plan["equipment"], "Equipment")):
        if not files:
            continue

        def _extract(st_, dom=dom, files=files, label=label):
            feeds = []
            per_file = []
            for c in files:
                recs, diag = sx.extract(c["path"], dom)
                feed = (sx.build_eqsales(recs, diag) if dom == "E"
                        else sx.build_bike_staging(recs, diag))
                feeds.append(feed)
                ctx.setdefault("freshness", []).append({
                    "domain": dom,
                    "months": diag["months"],
                    "sourceFile": c["name"],
                    "markets": sorted(diag["markets"]),
                    "pull": sx.resolve_pull_date(c["path"]),
                })
                ctx["onhand"].setdefault(dom, []).append(
                    sx.build_onhand(recs, diag, quarantine))
                ctx["diags"].setdefault(dom, []).append(diag)
                ctx.setdefault("records", {}).setdefault(dom, []).extend(recs)
                ctx.setdefault("months", {})[dom] = diag["months"]
                per_file.append({
                    "file": c["name"], "records": diag["recordCount"],
                    "markets": sorted(diag["markets"]),
                    "offDomainExcluded": diag["offDomainRowsSkipped"],
                    "totalsExcluded": diag["totalRowsSkipped"],
                })
            merged = sx.merge_feeds(feeds) if len(feeds) > 1 else feeds[0]
            ctx["feeds"][dom] = merged
            st_.status = OK
            st_.detail = (f"{merged['meta']['rawRecords']:,} records across "
                          f"{len(files)} file(s) · markets "
                          f"{', '.join(merged['meta'].get('markets') or [])}")
            st_.data = {"perFile": per_file,
                        "merged": merged["meta"].get("rawRecords"),
                        "collisionsSummed":
                            merged["meta"].get("identityCollisionsSummed", 0)}

        s = run(f"extract_{dom}", f"Extract & merge — {label}", _extract)
        if s.status in (BLOCKED, FAILED):
            return [st_.as_dict() for st_ in stages]

    # -- 2. merge on-hand across markets -----------------------------------
    def _onhand(st_):
        combined = {}
        quarantined = []
        as_of = None
        for dom, snaps in ctx["onhand"].items():
            for snap in snaps:
                as_of = as_of or snap.get("asOfLatest")
                quarantined.extend(snap.get("quarantine", []))
                for acct, models in snap.get("onhand", {}).items():
                    bucket = combined.setdefault(acct, {})
                    for model, entry in models.items():
                        prev = bucket.get(model)
                        if prev is None:
                            bucket[model] = dict(entry)
                        else:
                            prev["qty"] += entry["qty"]
        pairs = sum(len(v) for v in combined.values())
        ctx["onhandCombined"] = {
            "version": "PY27-onhand-v2",
            "grain": "retailer-account x model-line",
            "asOfLatest": as_of,
            "generatedAt": datetime.utcnow().isoformat(),
            "tool": f"{sx.VERSION} / {PIPELINE_VERSION}",
            "stats": {"retailers": len(combined), "pairs": pairs,
                      "quarantined": len(quarantined)},
            "quarantine": quarantined,
            "onhand": combined,
        }
        st_.status = OK
        st_.detail = (f"{pairs:,} retailer×model pairs across "
                      f"{len(combined):,} retailers · as-of {as_of}")
        if quarantined:
            st_.detail += f" · {len(quarantined)} quarantined for review"
        st_.data = ctx["onhandCombined"]["stats"]

    run("onhand", "Build on-hand snapshot", _onhand)

    # -- 2b. phantom-inventory review ---------------------------------------
    def _phantom(st_):
        """Flag on-hand rises that nothing was shipped in to explain.

        Detection only — nothing is suppressed here. Candidates go to a review
        queue for a human to approve into data_overrides.json. `Available
        Quantity` is evidence, and a heuristic does not get to discard it.
        """
        all_c = []
        for dom, recs in ctx.get("records", {}).items():
            months = ctx["months"][dom]
            for c in sx.detect_phantom_onhand(recs, months):
                c["domain"] = dom
                all_c.append(c)

        # Already-approved suppressions are not re-raised every run.
        rules = sx.load_overrides()
        pending = [c for c in all_c
                   if not sx.match_override(rules, c["account"],
                                            c["category"], c["model"])]
        known = len(all_c) - len(pending)
        faults = [c for c in pending if not c["possibleTransfer"]]
        transfers = [c for c in pending if c["possibleTransfer"]]

        ctx["phantom"] = pending
        st_.data = {"candidates": len(pending), "faults": len(faults),
                    "possibleTransfers": len(transfers),
                    "alreadySuppressed": known}

        if not pending:
            st_.status = OK
            st_.detail = ("No unexplained on-hand increases"
                          + (f" · {known} already suppressed" if known else ""))
            return

        # A warning, never a block: these need judgement, and holding up a
        # refresh over them would only teach people to skip the stage.
        st_.status = WARN
        bits = [f"{len(faults)} unexplained on-hand rise"
                f"{'' if len(faults) == 1 else 's'} for review"]
        if transfers:
            bits.append(f"{len(transfers)} look like transfers")
        if known:
            bits.append(f"{known} already suppressed")
        st_.detail = " · ".join(bits) + " — nothing was changed"

    run("phantom", "Check for phantom inventory", _phantom)

    # -- 3. bridge ----------------------------------------------------------
    def _bridge(st_):
        if not plan["canRunBridge"]:
            st_.status = SKIPPED
            st_.detail = ("No pricelist / order-form workbooks supplied — "
                          "keeping the existing bridge. Bikes still promote.")
            return
        if not plan["bikes"]:
            st_.status = SKIPPED
            st_.detail = "No bike export in this run — bridge not needed."
            return
        result = run_bridge(plan, staging_dir)
        ctx["bridge"] = result
        st_.data = result["counts"]
        if result["reviewRows"] and not allow_bridge_exceptions:
            st_.status = BLOCKED
            st_.detail = (
                f"{result['reviewRows']:,} identities need review before they "
                "can be bridged. An unbridged bike identity may be stored and "
                "analyzed but must not become a recommendation or export SKU — "
                "resolve the review queue, then re-run.")
        else:
            st_.status = OK
            st_.detail = (f"Bridge rebuilt · "
                          f"{result['counts'].get('history_model_to_py27', 0):,} "
                          "history models mapped, review queue clear")


    # -- 3b. deterministic retailer analysis --------------------------------
    def _analysis(st_):
        if not ctx.get("records"):
            st_.status = SKIPPED
            st_.detail = "No records to analyse."
            return

        calendar = None
        cal_path = _find_npi_calendar(plan, calendar_path)
        if cal_path:
            try:
                calendar = npi.normalize_calendar(cal_path)
                ctx["calendar"] = calendar
                ctx["calendarPath"] = cal_path
                st_.data["calendarFile"] = os.path.basename(cal_path)
            except Exception as e:  # noqa: BLE001
                st_.data["calendarError"] = f"{os.path.basename(cal_path)}: {e}"
        else:
            st_.data["calendarError"] = (
                "No NPI / Promo calendar found. NPI attribution will be "
                "skipped. Set its path in the sidebar, or drop the workbook "
                "in with the exports.")

        # Territory / region rollups need the org hierarchy, resolved from the
        # same runtime feeds the equipment builder uses so every level agrees.
        hierarchy, hier_note = an.hierarchy_from_files(
            os.path.join(runtime_root, SECURED, "sales.json"),
            os.path.join(runtime_root, SECURED, "roster.json"))
        st_.data["hierarchy"] = hier_note
        # Shared with the quadrant stage, which groups retailers by the
        # ROSTER's territory rather than the export's. Held only as a local
        # here previously, so that stage silently received an empty map and
        # fell back to export territories for every record.
        ctx["hierarchy"] = hierarchy

        built = {}
        index_rows = []
        scope_rows = []
        for dom, recs in ctx["records"].items():
            months = ctx["months"][dom]
            packs, index = an.build_all_packs(recs, months, dom,
                                              calendar=calendar)
            if hierarchy:
                spacks, sindex, unmapped = an.build_scope_packs(
                    recs, months, dom, hierarchy, calendar=calendar)
                packs.update(spacks)
                scope_rows.extend(sindex)
                if unmapped:
                    st_.data.setdefault("unmappedRecords", {})[dom] = unmapped
            built[dom] = packs
            index_rows.extend(index)

        ctx["analysisPacks"] = built
        ctx["analysisIndex"] = index_rows
        ctx["analysisScopes"] = scope_rows

        retailers = len({r["account"] for r in index_rows})
        st_.status = OK
        st_.detail = (f"{len(index_rows):,} retailer packs across "
                      f"{retailers:,} retailers"
                      + (f" · {len(scope_rows):,} territory/region rollups"
                         if scope_rows else " · no hierarchy, rollups skipped")
                      + (f" · calendar: {calendar['eventCount']} events"
                         if calendar else " · no NPI calendar supplied"))
        st_.data.update({
            "packs": len(index_rows) + len(scope_rows),
            "retailers": retailers,
            "rollups": len(scope_rows),
            "domains": {d: len(p) for d, p in built.items()},
            "calendarEvents": calendar["eventCount"] if calendar else 0,
        })

    run("analysis", "Build retailer analysis packs", _analysis)

    # -- 3c. growth vs premiumization quadrant ------------------------------
    def _quadrant(st_):
        """Build the quadrant payloads for both lenses and both surfaces.

        Both lenses are precomputed rather than derived in the browser: the
        classification needs the price list and the tier rules, and doing it
        client-side would let the network and Trailhead views disagree about
        what "premium" means.
        """
        if not ctx.get("records"):
            st_.status = SKIPPED
            st_.detail = "No records to analyse."
            return

        price_paths = [c["path"] for c in plan.get("priceLists", [])]
        prices = pm.load_price_lists(price_paths) if price_paths else None
        if not prices or not prices["modelCount"]:
            # Lens 2 cannot be computed without MSRP, and a Lens 1 result must
            # never be served under a Lens 2 label. Skip rather than degrade
            # silently.
            st_.status = SKIPPED
            st_.detail = ("No bike price list supplied — premium "
                          "classification needs one. Drop the price list "
                          "workbook alongside the exports to enable this.")
            return

        recs = ctx["records"].get("B")
        months = ctx["months"].get("B")
        if not recs or not months:
            st_.status = SKIPPED
            st_.detail = "Quadrant is bikes-only; no bike export in this run."
            return

        # A missing hierarchy is degraded, not fatal. Blocking here left the
        # previous run's files in place and the pages loading stale data with
        # no indication why — worse than writing what we can and labelling it.
        hierarchy = ctx.get("hierarchy") or {}

        hierarchy_note = None
        if not hierarchy:
            hierarchy_note = (
                "No roster hierarchy: retailer payloads are keyed by export "
                "territory and region payloads cannot be built. Check that "
                "data/secured/sales.json carries accountNumber and "
                "territoryId on its retailers.")

        hierarchy = ctx.get("hierarchy") or {}
        payloads = {}
        warnings = []

        # Group retailers by the ROSTER's territory, not the export's.
        #
        # A dashboard territory is often a GROUP of export territories — the
        # roster carries `ca-e-11-21-26` ("T11, 21, 26") covering three of
        # them. Writing one file per export territory produced keys no page
        # could ask for, and would have been wrong even if it had: a page
        # covering three territories needs its retailers plotted together,
        # against dividers computed over the combined set. Splitting them
        # would give three different "network premium share" lines for one
        # page.
        #
        # The hierarchy (account -> territoryId) is the authoritative map, so
        # grouping runs through it. Records whose account is unmapped fall
        # back to their export territory so nothing is silently dropped.
        by_terr = defaultdict(list)
        by_market = defaultdict(list)
        by_region = defaultdict(list)
        terr_label = {}
        region_label = {}
        unmapped_accounts = set()
        for r in recs:
            acct = r.get("account")
            h = hierarchy.get(acct) if acct else None
            if h and h.get("territoryId"):
                key = h["territoryId"]
                if h.get("territoryLabel"):
                    terr_label[key] = h["territoryLabel"]
            else:
                key = (r.get("territory") or "").strip()
                if acct:
                    unmapped_accounts.add(acct)
            if key:
                by_terr[key].append(r)
            # A region page must plot only ITS OWN territories. Serving the
            # whole market put Southwest bubbles on the Central page, and —
            # worse — computed the premium divider across every territory in
            # the country, so a region was being measured against a line that
            # was not its own.
            if h and h.get("regionId"):
                by_region[h["regionId"]].append(r)
                if h.get("regionLabel"):
                    region_label[h["regionId"]] = h["regionLabel"]
            m = (r.get("market") or "").strip()
            if m:
                by_market[m].append(r)

        for lens in ("lens1", "lens2"):
            net = qd.build_quadrant(recs, months, hierarchy=hierarchy,
                                    prices=prices, level="territory",
                                    lens=lens)
            payloads[f"network-territory-{lens}"] = net
            if net["gates"]["unclassifiedWarning"]:
                warnings.append(
                    f"{lens}: {net['gates']['unclassifiedSharePct']}% of "
                    "revenue unclassified")
            if not net["reconciliation"]["balances"]:
                warnings.append(f"{lens}: network revenue does not reconcile")

            # One payload per market. Without these every market tab served
            # the same all-markets chart, and the premium divider was a
            # NorAm-wide figure being read as a national one — the dividers
            # must recompute to whatever set is on screen.
            for market, mrecs in by_market.items():
                q = qd.build_quadrant(mrecs, months, hierarchy=hierarchy,
                                      prices=prices, level="territory",
                                      lens=lens)
                if q["entities"]:
                    payloads[f"market-{market}-territory-{lens}"] = q

            # One per region, for the same reason one level down.
            for region, rrecs in by_region.items():
                q = qd.build_quadrant(rrecs, months, hierarchy=hierarchy,
                                      prices=prices, level="territory",
                                      lens=lens)
                if not q["entities"]:
                    continue
                payloads[f"region-{_safe_key(region)}-territory-{lens}"] = q
                label = region_label.get(region)
                if label and _safe_key(label) != _safe_key(region):
                    payloads[f"region-{_safe_key(label)}-territory-{lens}"] = q

            # One retailer payload per territory — the Trailhead peer set,
            # and the same file for every door in that territory.
            for terr, trecs in by_terr.items():
                q = qd.build_quadrant(trecs, months, hierarchy=hierarchy,
                                      prices=prices, level="retailer",
                                      lens=lens)
                if not q["entities"]:
                    continue
                payloads[f"{_safe_key(terr)}-retailer-{lens}"] = q
                # A page may hold either the roster id or the display code, so
                # both resolve to the same payload. Codes like "T11, 21, 26"
                # carry commas and spaces, hence the filename sanitising.
                label = terr_label.get(terr)
                if label and _safe_key(label) != _safe_key(terr):
                    payloads[f"{_safe_key(label)}-retailer-{lens}"] = q

        # Every key that was written, so the loader can resolve a scope
        # against reality instead of guessing at a filename, and so a page
        # that finds nothing can show what IS available. Diagnosing this by
        # hand cost days; the manifest makes it a glance.
        payloads["_index"] = {
            "version": VERSION_QUADRANT_INDEX,
            "generatedAt": datetime.utcnow().isoformat(),
            "keys": sorted(k for k in payloads),
            "hierarchyMapped": len(hierarchy),
            "hierarchyNote": hierarchy_note,
            "territoryKeys": sorted({_safe_key(t) for t in by_terr}),
            "territoryLabels": {_safe_key(k): v for k, v in terr_label.items()},
            "regionKeys": sorted({_safe_key(r) for r in by_region}),
            "regionLabels": {_safe_key(k): v for k, v in region_label.items()},
            "markets": sorted(by_market),
            "unmappedAccounts": len(unmapped_accounts),
        }
        ctx["quadrant"] = payloads
        if hierarchy_note:
            warnings.append(hierarchy_note)
        st_.status = WARN if warnings else OK
        st_.data = {
            "payloads": len(payloads),
            "regions": len(by_region),
            "territories": len(by_terr),
            "unmappedAccounts": len(unmapped_accounts),
            "pricedModels": prices["modelCount"],
            "priceSources": prices["sources"],
            "territories": len(payloads.get(
                "network-territory-lens1", {}).get("entities", [])),
        }
        st_.detail = (f"{len(payloads):,} payloads · "
                      f"{len(by_market)} market(s) · {len(by_region)} region(s) · "
                      f"{len(by_terr)} territories · "
                      f"{prices['modelCount']:,} priced models · both lenses")
        if unmapped_accounts:
            # Grouped by export territory instead of the roster's. Reported
            # rather than hidden: those pages may still miss their chart.
            st_.detail += (f" · {len(unmapped_accounts)} account(s) not in the "
                           "roster hierarchy")
        if warnings:
            st_.detail += " · " + "; ".join(warnings)

    run("quadrant", "Build growth vs premium quadrant", _quadrant)

    bridge_stage = run("bridge", "Rebuild legacy→PY27 bridge", _bridge)
    bike_blocked = bridge_stage.status in (BLOCKED, FAILED)

    # -- 4. write staged artefacts -----------------------------------------
    def _stage_files(st_):
        written = {}
        for dom, feed in ctx["feeds"].items():
            stem = "eqsales" if dom == "E" else "bikesales"
            written[stem] = sx.write_staged(feed, staging_dir, f"{stem}.json")
        if ctx.get("onhandCombined"):
            written["onhand_feed.js"] = sx.write_staged(
                ctx["onhandCombined"], staging_dir, "onhand_feed.js",
                as_js_global="PREBOOK_ONHAND")
        if ctx.get("analysisIndex") is not None:
            written["analysis_index.json"] = sx.write_staged(
                {"version": an.ANALYSIS_VERSION,
                 "generatedAt": datetime.utcnow().isoformat(),
                 "retailers": ctx["analysisIndex"],
                 "scopes": ctx.get("analysisScopes") or []},
                staging_dir, "analysis_index.json")
            adir = os.path.join(staging_dir, "analysis_details")
            os.makedirs(adir, exist_ok=True)
            for dom, packs in ctx.get("analysisPacks", {}).items():
                for acct, pack in packs.items():
                    sx.write_staged(pack, adir, f"{dom}-{acct}.json")
            written["analysis_details"] = adir
        if ctx.get("quadrant"):
            qdir = os.path.join(staging_dir, "analysis_quadrant")
            os.makedirs(qdir, exist_ok=True)
            for key, payload in ctx["quadrant"].items():
                sx.write_staged(payload, qdir, f"{key}.json")
            written["analysis_quadrant"] = qdir

        if ctx.get("phantom"):
            # CSV so it can be opened, sorted and annotated in Excel — this is
            # a worklist for a person, not a machine-read feed.
            ph_path = os.path.join(staging_dir, "phantom_inventory_review.csv")
            cols = ["domain", "retailer", "account", "territory", "category",
                    "model", "priorMonth", "month", "priorOnHand", "onHand",
                    "rise", "multiple", "sellInUnits", "sellInRevenueUSD",
                    "sellThroughUnits", "latestOnHand", "possibleTransfer",
                    "transferNote"]
            with open(ph_path, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                for c in ctx["phantom"]:
                    w.writerow(c)
            written["phantom_inventory_review.csv"] = ph_path

        if ctx.get("calendar"):
            written["npi_calendar.json"] = sx.write_staged(
                ctx["calendar"], staging_dir, "npi_calendar.json")
        if ctx.get("freshness"):
            ctx["freshnessDoc"] = sx.build_freshness(ctx["freshness"])
            written["data_freshness.json"] = sx.write_staged(
                ctx["freshnessDoc"], staging_dir, "data_freshness.json")
        written["diagnostics.json"] = sx.write_staged(
            {"tool": PIPELINE_VERSION,
             "generatedAt": datetime.utcnow().isoformat(),
             "byDomain": {d: [x for x in v] for d, v in ctx["diags"].items()}},
            staging_dir, "diagnostics.json")
        ctx["written"] = written
        st_.status = OK
        st_.detail = f"{len(written)} files staged in {staging_dir}"
        st_.data = {k: os.path.basename(v) for k, v in written.items()}

    run("stage", "Write staged files", _stage_files)

    # -- 5. reconcile against what is live ---------------------------------
    def _reconcile(st_):
        reports = {}
        eq_cur = os.path.join(runtime_root, EQUIP_DIR, "eqsales.json")
        if "E" in ctx["feeds"] and os.path.exists(eq_cur):
            try:
                cur = json.load(open(eq_cur, encoding="utf-8"))
                reports["equipment"] = {
                    "diff": sx.reconcile(ctx["feeds"]["E"], cur, jump_pct),
                    "history": sx.history_stability(ctx["feeds"]["E"], cur),
                }
            except Exception as e:  # noqa: BLE001
                reports["equipment"] = {"error": str(e)}
        ctx["reconcile"] = reports
        flags = []
        for dom, rep in reports.items():
            d = rep.get("diff", {})
            h = rep.get("history", {})
            if d.get("flaggedMetrics"):
                flags.append(f"{dom}: large jump in "
                             f"{', '.join(d['flaggedMetrics'])}")
            if h.get("changedCells"):
                flags.append(f"{dom}: {h['changedCells']:,} closed-month values "
                             "changed")
        if not reports:
            st_.status = SKIPPED
            st_.detail = "No current feed to compare against — first load."
        elif flags:
            st_.status = "warn"
            st_.detail = " · ".join(flags)
            st_.data = reports
        else:
            st_.status = OK
            st_.detail = "History stable, no large jumps."
            st_.data = reports

    run("reconcile", "Reconcile against the live feed", _reconcile)

    # -- 6. promote ---------------------------------------------------------
    def _promote(st_):
        if not promote:
            st_.status = SKIPPED
            st_.detail = ("Staged only. Review above, then re-run with "
                          "**Promote** to place these into the dashboard.")
            return
        placed = []
        written = ctx.get("written", {})

        if "eqsales" in written:
            # Goes in equipment-source/, NOT equipment/ — the builder replaces
            # the equipment folder wholesale and would destroy its own input.
            dest = os.path.join(runtime_root, EQUIP_SOURCE_DIR, "eqsales.json")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            _backup(dest)
            shutil.copy2(written["eqsales"], dest)
            placed.append(dest)
            ctx["eqSourcePath"] = dest

        if "analysis_index.json" in written:
            adest = os.path.join(runtime_root, ANALYSIS_DIR)
            os.makedirs(os.path.join(adest, "details"), exist_ok=True)
            _backup(os.path.join(adest, "index.json"))
            shutil.copy2(written["analysis_index.json"],
                         os.path.join(adest, "index.json"))
            placed.append(os.path.join(adest, "index.json"))
            src_details = written.get("analysis_details")
            if src_details and os.path.isdir(src_details):
                dst_details = os.path.join(adest, "details")
                # Replace wholesale so a retailer that dropped out of the feed
                # cannot leave a stale pack behind.
                shutil.rmtree(dst_details, ignore_errors=True)
                shutil.copytree(src_details, dst_details)
                placed.append(dst_details)

            src_quad = written.get("analysis_quadrant")
            if src_quad and os.path.isdir(src_quad):
                dst_quad = os.path.join(adest, "quadrant")
                # Same wholesale replace: a territory that dropped out of the
                # feed must not keep serving a stale quadrant.
                shutil.rmtree(dst_quad, ignore_errors=True)
                shutil.copytree(src_quad, dst_quad)
                placed.append(dst_quad)

        if "npi_calendar.json" in written:
            dest = os.path.join(runtime_root, SECURED, "npi_calendar.json")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            _backup(dest)
            shutil.copy2(written["npi_calendar.json"], dest)
            placed.append(dest)

        if "data_freshness.json" in written:
            dest = os.path.join(runtime_root, SECURED, "data_freshness.json")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            _backup(dest)
            shutil.copy2(written["data_freshness.json"], dest)
            placed.append(dest)

        if "onhand_feed.js" in written:
            dest = os.path.join(runtime_root, PREBOOK_DATA, "onhand_feed.js")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            _backup(dest)
            shutil.copy2(written["onhand_feed.js"], dest)
            placed.append(dest)

        if "bikesales" in written:
            if bike_blocked:
                st_.data["bikesHeld"] = (
                    "Bike feed staged but NOT promoted — the bridge review "
                    "queue is unresolved.")
            else:
                dest = os.path.join(runtime_root, SECURED, "bikesales.json")
                _backup(dest)
                shutil.copy2(written["bikesales"], dest)
                placed.append(dest)
                # The app reads sales.json, not bikesales.json: rebuild it
                # from the feed just placed, using the current sales.json as
                # the structure template (retailers, stores, territories).
                sales_dest = os.path.join(runtime_root, SECURED, "sales.json")
                with open(written["bikesales"], encoding="utf-8") as f:
                    bikes_feed = json.load(f)
                template = {}
                if os.path.exists(sales_dest):
                    with open(sales_dest, encoding="utf-8") as f:
                        template = json.load(f)
                built, summary = bsj.build(bikes_feed, template)
                _backup(sales_dest)
                bsj.write_atomic(sales_dest, built)
                placed.append(sales_dest)
                st_.data["salesJson"] = summary

        st_.status = OK
        st_.detail = f"Placed {len(placed)} file(s)."
        st_.data["placed"] = placed

    run("promote", "Place files into the dashboard", _promote)

    # -- 7. run the equipment builder --------------------------------------
    def _build_eq(st_):
        if not promote or "E" not in ctx["feeds"]:
            st_.status = SKIPPED
            st_.detail = "Runs on promotion of an equipment feed."
            return
        script = os.path.join(runtime_root, EQ_BUILDER)
        if not os.path.exists(script):
            st_.status = FAILED
            st_.detail = f"Builder not found at {script}"
            return
        eq_src = ctx.get("eqSourcePath") or os.path.join(
            runtime_root, EQUIP_SOURCE_DIR, "eqsales.json")
        # Explicit argument rather than an environment variable: what the
        # pipeline runs is exactly what you'd run by hand, and it shows up
        # in the log.
        proc = subprocess.run(
            ["node", EQ_BUILDER, eq_src],
            cwd=runtime_root, capture_output=True, text=True, timeout=1800,
        )
        if proc.returncode != 0:
            st_.status = FAILED
            st_.detail = (proc.stderr or proc.stdout or "builder failed")[-800:]
            return
        try:
            out = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception:  # noqa: BLE001
            out = {"raw": proc.stdout[-400:]}
        st_.status = OK
        st_.data = out
        if isinstance(out, dict) and "unmatchedRecords" in out:
            st_.detail = (f"{out.get('mappedRetailers', '?')} retailers mapped · "
                          f"{out.get('unmatchedRecords', '?')} unmatched records")
        else:
            st_.detail = "Equipment feed rebuilt."

    run("eqbuild", "Rebuild the equipment feed", _build_eq)

    # -- 8. verify ----------------------------------------------------------
    def _verify(st_):
        if not promote:
            st_.status = SKIPPED
            st_.detail = "Nothing placed yet."
            return
        checks = []
        idx = os.path.join(runtime_root, EQUIP_DIR, "index.json")
        if "E" in ctx["feeds"]:
            checks.append(("equipment/index.json", os.path.exists(idx),
                           os.path.getsize(idx) if os.path.exists(idx) else 0))
        if "B" in ctx["feeds"] and not bike_blocked:
            sj = os.path.join(runtime_root, SECURED, "sales.json")
            checks.append(("data/secured/sales.json", os.path.exists(sj),
                           os.path.getsize(sj) if os.path.exists(sj) else 0))
        oh = os.path.join(runtime_root, PREBOOK_DATA, "onhand_feed.js")
        if ctx.get("onhandCombined"):
            checks.append(("data/secured/prebook/onhand_feed.js", os.path.exists(oh),
                           os.path.getsize(oh) if os.path.exists(oh) else 0))
        missing = [c[0] for c in checks if not c[1]]
        st_.data = {"checks": [{"file": c[0], "present": c[1], "bytes": c[2]}
                               for c in checks]}
        if missing:
            st_.status = FAILED
            st_.detail = "Missing after promotion: " + ", ".join(missing)
        else:
            st_.status = OK
            st_.detail = ("All expected files present. Restart the dev server "
                          "and hard-refresh (Cmd+Shift+R).")

    run("verify", "Verify the dashboard files", _verify)

    return [s.as_dict() for s in stages]



def _find_npi_calendar(plan, explicit=None):
    """Locate the NPI / Promo calendar workbook.

    Order: an explicit path from the UI, then a workbook dropped in this run's
    folder, then the standing copy. The calendar is a single shared asset —
    all retailers reference the same events — so the standing copy is the
    normal case and dropping one in is the override.

    An earlier version walked the filesystem here. Over OneDrive that was slow
    and silently found nothing, so the run reported "no NPI calendar supplied"
    with no way to tell why. Resolution is now explicit.
    """
    if explicit:
        explicit = os.path.expanduser(str(explicit))
        if os.path.isfile(explicit):
            return explicit
    for c in plan.get("allFiles", []):
        low = c["name"].lower()
        if low.endswith((".xlsx", ".xls")) and "npi" in low:
            return c["path"]
    return find_npi_calendar() or None


def _backup(path):
    """Keep one rollback copy beside any file we're about to replace."""
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")


# ---------------------------------------------------------------------------
# Bridge integration
# ---------------------------------------------------------------------------

def run_bridge(plan, staging_dir):
    """Run legacy-sku-map's engine headlessly.

    Imports `bridge_engine.build_excel_bytes` from the sibling tool folder so
    there is exactly one implementation of the bridge logic — this never
    reimplements the matching rules.
    """
    import pandas as pd

    engine_dir = _find_bridge_engine()
    if engine_dir is None:
        raise sx.ContractError(
            "Couldn't find legacy-sku-map/bridge_engine.py. Expected it "
            "beside this tool under Data Intake Studio/tools/.")
    if engine_dir not in sys.path:
        sys.path.insert(0, engine_dir)
    from bridge_engine import build_excel_bytes  # noqa: WPS433

    refs = plan["references"]
    pricelist = refs["pricelist"]["path"]
    orderform = refs["orderform"]["path"]

    # The engine reads its sell-through source with pd.read_excel(), so it
    # needs a workbook — it predates the move to UTF-16 TSV exports. Rather
    # than change the engine (one implementation of the bridge rules, kept
    # intact), the export is read with the correct encoding here and written
    # to a temporary .xlsx for the engine to consume.
    bike_files = plan["bikes"]
    if not bike_files:
        raise sx.ContractError("Bridge needs a bike sell-through export.")
    sell = pd.read_csv(bike_files[0]["path"], sep="\t", encoding="utf-16",
                       dtype=str, keep_default_na=False)

    # The engine reads fixed column POSITIONS: metric at index 8, months from
    # index 9. It was written against an older export that had no `Item Line`
    # column, so today's standard layout shifts every field by one and the
    # engine finds no metric at all — surfacing later as KeyError:
    # 'metric_name' on an empty frame.
    #
    # Reshaped here rather than in the engine so the bridge matching rules
    # stay untouched: drop `Item Line` (already used to select bikes before
    # this point, so no information is lost) to restore the 9-column layout.
    cols = list(sell.columns)
    if len(cols) > 9 and str(cols[5]).strip().lower() == "item line":
        sell = sell.drop(columns=[cols[5]])

    # Bikes only — the engine has no domain guard of its own.
    line_col = next((c for c in cols if str(c).strip().lower() == "item line"), None)
    if line_col is not None:
        raw = pd.read_csv(bike_files[0]["path"], sep="\t", encoding="utf-16",
                          dtype=str, keep_default_na=False)
        keep = raw[line_col].astype(str).str.strip() == "B"
        sell = sell[keep.values]

    # The engine calls float() straight on each month cell. An .xlsx export
    # delivered real numbers; the TSV standard delivers formatted strings
    # ('1,234', '(56)'), which raises ValueError. Convert the month columns to
    # numerics here so the engine receives what it was written to expect.
    month_cols = list(sell.columns)[9:]
    for c in month_cols:
        sell[c] = pd.to_numeric(
            sell[c].astype(str)
                   .str.replace(r"[,$\s]", "", regex=True)
                   .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
                   .replace({"": None, "-": None}),
            errors="coerce")

    sell_xlsx = os.path.join(staging_dir, "_bridge_sellthrough.xlsx")
    os.makedirs(staging_dir, exist_ok=True)
    sell.to_excel(sell_xlsx, index=False, engine="openpyxl")

    direct_cols = ["source_type", "source_key", "target_py27_model_name",
                   "target_py27_sku", "notes"]
    alloc_cols = ["source_type", "source_key", "target_py27_sku",
                  "allocation_pct", "notes"]
    direct_df = _load_overrides(engine_dir, "manual_overrides_template.csv",
                                direct_cols)
    alloc_df = _load_overrides(engine_dir, "allocation_overrides_template.csv",
                               alloc_cols)

    excel_bytes, outputs = build_excel_bytes(pricelist, orderform, sell_xlsx,
                                             direct_df, alloc_df)

    out_path = os.path.join(staging_dir, "Prebook_Bridge_Output.xlsx")
    with open(out_path, "wb") as fh:
        fh.write(excel_bytes.getvalue()
                 if hasattr(excel_bytes, "getvalue") else excel_bytes)

    counts = {k: int(len(v)) for k, v in outputs.items()}
    review = outputs.get("review_queue")
    review_rows = int(len(review)) if review is not None else 0
    review_path = None
    if review_rows:
        review_path = os.path.join(staging_dir, "bridge_review_queue.csv")
        review.to_csv(review_path, index=False)

    return {"workbook": out_path, "counts": counts,
            "reviewRows": review_rows, "reviewPath": review_path}


def _find_bridge_engine():
    """Locate the legacy-sku-map tool folder next to this one."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(os.path.dirname(here), "legacy-sku-map"),
        os.path.join(here, "legacy-sku-map"),
    ]
    for c in candidates:
        if os.path.exists(os.path.join(c, "bridge_engine.py")):
            return c
    return None


def _load_overrides(engine_dir, filename, columns):
    import pandas as pd
    path = os.path.join(engine_dir, "overrides", filename)
    if os.path.exists(path):
        try:
            df = pd.read_csv(path)
        except Exception:  # noqa: BLE001
            df = pd.DataFrame(columns=columns)
    else:
        df = pd.DataFrame(columns=columns)
    for c in columns:
        if c not in df.columns:
            df[c] = None
    return df[columns]
