#!/usr/bin/env python3
"""Extract current on-hand (Available Quantity) into a compact PreBook feed.

First job of the Data Intake Studio. Mirrors the proven
`build_monthly_demand_profiles.py` pattern: same UTF-16 TSV parsing and the same
retailer/model identity resolution (exact runtime model name OR an approved
PY26->PY27 bridge model name).

On-hand is reported in the source at MODEL-LINE grain (Item Model, no size), but
the runtime catalog carries a separate index per size/spec SKU. So a single
historical model line legitimately resolves to several catalog indices that are
all the SAME model line. This tool therefore emits on-hand keyed by the model
line's exact display name and SUMS across a retailer's variants. It only skips a
row when the resolution spans genuinely DIFFERENT model lines (e.g. a legacy
name a reviewed bridge maps to a complete bike AND a frameset) -- that needs a
governed allocation decision and is surfaced, never guessed.

Output:  feed.onhand[retailerIdx][modelLineName] = {qty, asOf, via}
so a downstream BDM control can apply a governed, partial offset to the
recommended buy. It NEVER 1:1 subtracts and NEVER emits an unmatched or
cross-line-ambiguous identity.

Pure standard library -> unit-testable and runnable anywhere. `app.py` is only a
thin UI over `extract_onhand()`.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

METRIC = "AVAILABLE QUANTITY"
ALLOWED_HORIZONS = {12, 18, 24, 36}
# Item Line domain routing (contract): B -> Bikes, E -> Equipment.
DOMAIN_LINE = {"bike": "B", "equipment": "E"}


def norm(value: str) -> str:
    """Uppercase + collapse non-alphanumerics to single spaces (matches the
    profile builder's join key)."""
    return re.sub(r"[^A-Z0-9]+", " ", (value or "").upper()).strip()


def amount(value: str):
    """Return a float, or None for a blank/unparseable cell. A blank month cell
    is missing/not-reported (None) -- NOT zero. A reported '0' stays 0.0."""
    s = (value or "").strip().replace(",", "")
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _month_key(label: str):
    for fmt in ("%B %Y", "%b %Y"):
        try:
            return datetime.strptime(label.strip(), fmt)
        except ValueError:
            continue
    return None


def load_catalog(catalog_path_or_obj) -> dict:
    """Return retailer + model-line lookups keyed the way the recommendation is.

    - retailer_index:        norm(name) -> retailer index
    - model_name_to_indices: norm(model) -> set of fact-present catalog indices
    - model_name_to_display: norm(model) -> exact display string of that line
      (all variants of a line share one exact string, so the app can look up
      on-hand with `onhand[curRet][MODELS[mi].model]` -- no normalization needed)
    """
    cat = catalog_path_or_obj
    if not isinstance(cat, dict):
        cat = json.loads(Path(catalog_path_or_obj).read_text())

    retailers = cat["retailers"]
    models = cat["models"]
    fact_model_indices = {int(mi) for _ri, mi, *_ in cat["facts"]}

    retailer_index = {norm(r["name"]): int(r["i"]) for r in retailers}

    name_to_indices: dict[str, set[int]] = defaultdict(set)
    name_to_display: dict[str, str] = {}
    for mi in fact_model_indices:
        nm = norm(models[mi]["model"])
        name_to_indices[nm].add(mi)
        # variants share one display string; keep the first seen deterministically
        name_to_display.setdefault(nm, models[mi]["model"])

    return {
        "retailer_index": retailer_index,
        "model_name_to_indices": name_to_indices,
        "model_name_to_display": name_to_display,
    }


def load_bridge(bridge_text, model_name_to_indices) -> dict:
    """Return norm(source model) -> set of target norm PY27 model names, using
    ONLY approved bridge rows whose target exists in the runtime catalog.
    `bridge_text` is the CSV *contents* (str) or None. Exact runtime names also
    self-map (harmless -- targets are a set)."""
    source_to_targets: dict[str, set[str]] = defaultdict(set)

    if bridge_text:
        for row in csv.DictReader(io.StringIO(bridge_text)):
            target = norm(row.get("py27_model", ""))
            if target not in model_name_to_indices:
                continue
            for source in (row.get("source_history_models") or "").split("|"):
                if norm(source):
                    source_to_targets[norm(source)].add(target)

    for target in model_name_to_indices:
        source_to_targets[target].add(target)
    return source_to_targets


def _find_metric_column(fieldnames):
    for name in fieldnames:
        if name is None or norm(name) == "":
            return name
    return None


def detect_month_columns(fieldnames):
    months = [c for c in fieldnames if isinstance(c, str) and re.match(r"^[A-Za-z]+\s+\d{4}$", c.strip())]
    dated = [(c, _month_key(c)) for c in months]
    dated = [(c, k) for c, k in dated if k is not None]
    dated.sort(key=lambda x: x[1])
    ordered = [c for c, _k in dated]
    return ordered, len(ordered) in ALLOWED_HORIZONS


def extract_onhand(tsv_text: str, catalog: dict, bridge, domain: str = "bike",
                   max_single_row: int = 500) -> dict:
    """Parse a decoded UTF-16 TSV string and return {feed, diagnostics, quarantine}.

    feed.onhand: { retailerIdx(str): { modelLineName(str): {qty, asOf, via} } }
    On-hand is summed across a retailer's size/spec variants of one model line.
    Unmatched and genuinely cross-line rows are surfaced, never emitted.

    Quarantine: a legitimate model-line position is many small size-variant rows.
    A single contributing row above `max_single_row` almost always means a
    subtotal/rollup row mis-attributed by carry-forward, or dirty source data.
    Such positions are HELD OUT of the feed and surfaced for review -- never
    silently summed into a value that would poison the offset math.
    """
    retailer_index = catalog["retailer_index"]
    name_to_indices = catalog["model_name_to_indices"]
    name_to_display = catalog["model_name_to_display"]
    expected_line = DOMAIN_LINE.get(domain)

    rows = list(csv.reader(io.StringIO(tsv_text), delimiter="\t"))
    if not rows:
        raise RuntimeError("Source file is empty.")
    fieldnames = rows[0]
    metric_col = _find_metric_column(fieldnames)
    metric_idx = fieldnames.index(metric_col) if metric_col in fieldnames else None
    month_cols, horizon_ok = detect_month_columns(fieldnames)
    month_pos = {c: fieldnames.index(c) for c in month_cols}

    def col(name):
        for i, h in enumerate(fieldnames):
            if isinstance(h, str) and norm(h) == norm(name):
                return i
        return None

    pos = {k: col(k) for k in ("Territory", "Customer", "Item Line", "Item Category Map", "Item Model")}

    state = {"customer": None, "line": None, "model": None}
    # (ri, lineName) -> {"qty": float, "asOf": date, "asOfLabel": str, "via": str}
    agg: dict[tuple, dict] = {}
    diag = {
        "domain": domain,
        "horizon_months": len(month_cols),
        "horizon_valid": horizon_ok,
        "available_quantity_rows_read": 0,
        "emitted_pairs": 0,
        "mapped_pairs": 0,
        "bridged_pairs": 0,
        "skipped_wrong_domain_rows": 0,
        "unmatched_retailer_rows": 0,
        "unmatched_model_rows": 0,
        "ambiguous_cross_line_rows": 0,
        "negative_value_rows": 0,
        "zero_or_blank_rows": 0,
        "skipped_total_rows": 0,
        "quarantined_pairs": 0,
        "max_single_row_threshold": max_single_row,
    }
    ex = {"retailer": set(), "model": set(), "ambiguous": set()}

    for raw in rows[1:]:
        def cell(i):
            return raw[i].strip() if (i is not None and i < len(raw) and raw[i] is not None) else ""

        # Hard-skip explicit Total / Grand Total rollup rows. Their aggregate
        # value must NEVER be attributed to the last real retailer via
        # carry-forward -- that is the classic subtotal mis-attribution that
        # produces impossible per-retailer on-hand.
        if norm(cell(pos["Territory"])) in ("TOTAL", "GRAND TOTAL") or \
           norm(cell(pos["Customer"])) in ("TOTAL", "GRAND TOTAL") or \
           norm(cell(pos["Item Model"])) in ("TOTAL", "GRAND TOTAL"):
            diag["skipped_total_rows"] += 1
            continue

        cust = cell(pos["Customer"])
        if cust and cust not in ("Total", "Grand Total"):
            state["customer"] = cust
        line = cell(pos["Item Line"])
        if line and line not in ("Total", "Grand Total"):
            state["line"] = line
        model = cell(pos["Item Model"])
        if model and model not in ("Total", "Grand Total"):
            state["model"] = model

        metric_val = cell(metric_idx) if metric_idx is not None else ""
        if norm(metric_val) != METRIC:
            found = any(norm(cell(i)) == METRIC for i in range(min(len(raw), len(fieldnames))) if i not in month_pos.values())
            if not found:
                continue

        diag["available_quantity_rows_read"] += 1

        if expected_line and state["line"] and state["line"].upper() != expected_line:
            diag["skipped_wrong_domain_rows"] += 1
            continue

        ri = retailer_index.get(norm(state["customer"] or ""))
        if ri is None:
            diag["unmatched_retailer_rows"] += 1
            if state["customer"]:
                ex["retailer"].add(state["customer"])
            continue

        source_norm = norm(state["model"] or "")
        target_names = bridge.get(source_norm, set())
        resolved_lines = {t for t in target_names if t in name_to_indices}
        if not resolved_lines:
            diag["unmatched_model_rows"] += 1
            if state["model"]:
                ex["model"].add(state["model"])
            continue
        if len(resolved_lines) > 1:
            # legacy name -> multiple DIFFERENT PY27 lines: needs governed
            # allocation, never summed to one line.
            diag["ambiguous_cross_line_rows"] += 1
            if state["model"]:
                ex["ambiguous"].add(state["model"])
            continue

        line_norm = next(iter(resolved_lines))
        line_key = name_to_display[line_norm]
        via = "mapped" if source_norm in name_to_indices else "bridged"

        latest = None
        for c in month_cols:
            v = amount(raw[month_pos[c]] if month_pos[c] < len(raw) else "")
            if v is None:
                continue
            k = _month_key(c)
            if latest is None or k > latest[1]:
                latest = (v, k, c)
        if latest is None:
            diag["zero_or_blank_rows"] += 1
            continue
        qty, asof_date, asof_label = latest
        if qty < 0:
            diag["negative_value_rows"] += 1
            continue
        if qty == 0:
            diag["zero_or_blank_rows"] += 1
            continue

        key = (ri, line_key)
        cur = agg.get(key)
        if cur is None:
            agg[key] = {"qty": qty, "asOf": asof_date, "asOfLabel": asof_label,
                        "via": via, "rows": 1, "maxRow": qty}
        else:
            cur["qty"] += qty
            cur["rows"] += 1
            cur["maxRow"] = max(cur["maxRow"], qty)
            if asof_date > cur["asOf"]:
                cur["asOf"], cur["asOfLabel"] = asof_date, asof_label
            if via == "mapped":
                cur["via"] = "mapped"  # prefer exact provenance if any variant was exact

    onhand: dict[str, dict[str, dict]] = {}
    quarantine: list[dict] = []
    latest_overall = None
    for (ri, line_key), v in sorted(agg.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        if v["maxRow"] > max_single_row:
            # implausible single row -> hold out, surface for review, never emit
            quarantine.append({
                "retailerIndex": ri,
                "model": line_key,
                "qty": int(round(v["qty"])),
                "maxSingleRow": int(round(v["maxRow"])),
                "contributingRows": v["rows"],
                "asOf": v["asOfLabel"],
                "via": v["via"],
            })
            diag["quarantined_pairs"] += 1
            continue
        onhand.setdefault(str(ri), {})[line_key] = {
            "qty": int(round(v["qty"])),
            "asOf": v["asOfLabel"],
            "via": v["via"],
        }
        diag["emitted_pairs"] += 1
        diag["mapped_pairs" if v["via"] == "mapped" else "bridged_pairs"] += 1
        if latest_overall is None or v["asOf"] > latest_overall[0]:
            latest_overall = (v["asOf"], v["asOfLabel"])

    quarantine.sort(key=lambda q: q["maxSingleRow"], reverse=True)
    diag["retailers_with_onhand"] = len(onhand)
    for k in ex:
        ex[k] = sorted(ex[k])[:25]

    feed = {
        "version": "PY27-onhand-v2",
        "domain": domain,
        "grain": "model-line (on-hand summed across size/spec variants)",
        "asOfLatest": latest_overall[1] if latest_overall else None,
        "months_detected": len(month_cols),
        "onhand": onhand,
    }
    return {"feed": feed, "diagnostics": diag, "unmatched_examples": ex, "quarantine": quarantine}


def decode_source(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-16")
    except UnicodeError:
        return data.decode("utf-8-sig")


CATALOG_NAME = "py27_catalog_runtime.json"
BRIDGE_NAME = "py27_history_bridge_repaired.csv"


def resolve_reference_files():
    """Locate the static catalog + bridge so the user doesn't re-select them.

    Priority: (1) explicit paths in an optional `onhand_config.json` next to the
    tool; (2) a local `reference/` folder next to the tool; (3) the canonical
    `source-authority/prebook/` folder under the same `Cowork 1` root. Returns
    (catalog_path | None, bridge_path | None)."""
    here = Path(__file__).resolve().parent
    cat = bri = None

    cfg = here / "onhand_config.json"
    if cfg.exists():
        try:
            d = json.loads(cfg.read_text())
            if d.get("catalog_path"):
                cat = Path(d["catalog_path"]).expanduser()
            if d.get("bridge_path"):
                bri = Path(d["bridge_path"]).expanduser()
        except Exception:
            pass

    candidate_dirs = [here / "reference"]
    for anc in [here] + list(here.parents):
        if anc.name in ("Cowork", "Cowork 1"):
            candidate_dirs.append(
                anc / "Project Prime" / "Network Dashboard V1.6 — Version 3 — Bikes + Equipment"
                / "source-authority" / "prebook"
            )
            candidate_dirs.append(
                anc / "Project Prime" / "Network Dashboard V1.6 — Version 2"
                / "source-authority" / "prebook"
            )
            break

    for d in candidate_dirs:
        try:
            if cat is None and (d / CATALOG_NAME).exists():
                cat = d / CATALOG_NAME
            if bri is None and (d / BRIDGE_NAME).exists():
                bri = d / BRIDGE_NAME
        except OSError:
            pass
    return cat, bri


def run(source_bytes: bytes, catalog_obj, bridge_text, domain: str = "bike",
        max_single_row: int = 500) -> dict:
    catalog = load_catalog(catalog_obj)
    bridge = load_bridge(bridge_text, catalog["model_name_to_indices"])
    return extract_onhand(decode_source(source_bytes), catalog, bridge, domain, max_single_row)


def main() -> None:
    p = argparse.ArgumentParser(description="Extract on-hand (Available Quantity) into a compact PreBook feed.")
    p.add_argument("--source", required=True, type=Path, help="Raw UTF-16 TSV .csv (Bike or EQ)")
    p.add_argument("--catalog", type=Path, help="py27_catalog_runtime.json (default: auto-resolved)")
    p.add_argument("--bridge", type=Path, help="py27_history_bridge_repaired.csv (default: auto-resolved)")
    p.add_argument("--domain", default="bike", choices=["bike", "equipment"])
    p.add_argument("--max-row", type=int, default=500,
                   help="Quarantine any model-line whose largest single contributing row exceeds this (default 500).")
    p.add_argument("--json-out", default=Path("onhand_feed.json"), type=Path)
    p.add_argument("--js-out", default=Path("onhand_feed.js"), type=Path)
    p.add_argument("--quarantine-out", default=Path("onhand_quarantine.json"), type=Path)
    args = p.parse_args()

    def_cat, def_bri = resolve_reference_files()
    catalog_path = args.catalog or def_cat
    bridge_path = args.bridge or def_bri
    if catalog_path is None:
        p.error(f"No catalog found. Pass --catalog, or place {CATALOG_NAME} in ./reference/ "
                f"or the source-authority/prebook folder under Cowork 1.")
    print(f"Catalog: {catalog_path}")
    print(f"Bridge:  {bridge_path if bridge_path else '(none — exact matches only)'}")
    bridge_text = bridge_path.read_text(encoding="utf-8-sig") if bridge_path else None
    result = run(args.source.read_bytes(), json.loads(catalog_path.read_text()),
                 bridge_text, args.domain, args.max_row)

    rendered = json.dumps(result["feed"], separators=(",", ":"), ensure_ascii=False)
    args.json_out.write_text(rendered + "\n")
    args.js_out.write_text(f"window.PREBOOK_ONHAND={rendered};\n")
    args.quarantine_out.write_text(json.dumps(result["quarantine"], indent=2) + "\n")
    print(json.dumps(result["diagnostics"], indent=2))
    if result["quarantine"]:
        print(f"\nQUARANTINED {len(result['quarantine'])} implausible position(s) (held OUT of feed) -- "
              f"see {args.quarantine_out}. Top offenders:")
        for q in result["quarantine"][:10]:
            print(f"  retailer_idx={q['retailerIndex']}  {q['model']}  "
                  f"qty={q['qty']} maxSingleRow={q['maxSingleRow']} rows={q['contributingRows']} ({q['asOf']}, {q['via']})")
    if not result["diagnostics"]["horizon_valid"]:
        print("WARNING: detected month count is not one of 12/18/24/36 -- verify the source export.")


if __name__ == "__main__":
    main()
