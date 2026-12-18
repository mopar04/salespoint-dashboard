#!/usr/bin/env python3
"""Build the compact PreBook retailer × model sell-through month feed.

The archived UTF-16 TSV is authoritative for monthly PY26 sell-through.  This
script emits only rows that can be deterministically attached to an existing
V1 annual fact: exact retailer identity plus either an exact runtime model name
or an approved legacy-to-PY27 bridge model name.  It deliberately emits no
retailer-wide profile; UI code uses an explicit even-month fallback only for an
annual model fact without a emitted profile.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path

MONTHS = ["Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"]
METRIC = "SELL THROUGH QTY"


def norm(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", (value or "").upper()).strip()


def amount(value: str) -> float:
    value = (value or "").strip().replace(",", "")
    try:
        return float(value) if value else 0.0
    except ValueError:
        return 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--catalog", default=Path("py27_catalog_runtime.json"), type=Path)
    parser.add_argument("--bridge", default=Path("py27_history_bridge_repaired.csv"), type=Path)
    parser.add_argument("--json-out", default=Path("monthly_model_sellthrough_profiles.json"), type=Path)
    parser.add_argument("--js-out", default=Path("monthly_model_sellthrough_profiles.js"), type=Path)
    args = parser.parse_args()

    catalog = json.loads(args.catalog.read_text())
    retailers = catalog["retailers"]
    models = catalog["models"]
    annual_fact_pairs = {(int(ri), int(mi)) for ri, mi, *_ in catalog["facts"]}
    retailer_index = {norm(r["name"]): int(r["i"]) for r in retailers}

    # Runtime target model -> all existing annual fact model indices.  These
    # indices, not arbitrary TSV names, are the only output grain.
    runtime_by_name: dict[str, set[int]] = defaultdict(set)
    for ri, mi in annual_fact_pairs:
        runtime_by_name[norm(models[mi]["model"])].add(mi)

    # Approved bridge preserves model lineage where a PY26 name differs from
    # the PY27 recommendable successor.  Source rows may map to more than one
    # target model group only when the reviewed bridge explicitly says so.
    source_to_target_names: dict[str, set[str]] = defaultdict(set)
    with args.bridge.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            target = norm(row["py27_model"])
            for source in (row.get("source_history_models") or "").split("|"):
                if norm(source) and target in runtime_by_name:
                    source_to_target_names[norm(source)].add(target)

    # Exact runtime name is also deterministic and takes precedence alongside
    # any reviewed bridge target (sets make duplicate evidence harmless).
    for target in runtime_by_name:
        source_to_target_names[target].add(target)

    with zipfile.ZipFile(args.archive) as archive:
        tsv_name = next(name for name in archive.namelist() if name.lower().endswith(".csv"))
        text = archive.read(tsv_name).decode("utf-16")
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    if reader.fieldnames is None:
        raise RuntimeError("Monthly source has no header")
    headers = {norm(name): name for name in reader.fieldnames}
    month_fields = []
    for label in ["September 2025", "October 2025", "November 2025", "December 2025", "January 2026", "February 2026", "March 2026", "April 2026", "May 2026", "June 2026", "July 2026", "August 2025"]:
        key = norm(label)
        if key not in headers:
            raise RuntimeError(f"Monthly source is missing {label}")
        month_fields.append(headers[key])

    profiles: dict[int, dict[int, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0] * 12))
    source_rows = matched_rows = ambiguous_rows = 0
    for row in reader:
        if norm(row.get(headers.get("", ""), "")) != METRIC:
            # The metric column is intentionally blank in the source header.
            # Locate it by the first unnamed field following Item Model.
            metric = row.get(reader.fieldnames[8], "")
            if norm(metric) != METRIC:
                continue
        source_rows += 1
        retailer = retailer_index.get(norm(row.get("Customer", "")))
        source_model = norm(row.get("Item Model", ""))
        targets = source_to_target_names.get(source_model, set())
        if retailer is None or not targets:
            continue
        quantities = [amount(row.get(field, "")) for field in month_fields]
        # No row is invented: each monthly total is the TSV's Sell Through Qty.
        for target in targets:
            model_indices = runtime_by_name[target]
            if not model_indices:
                continue
            for mi in model_indices:
                if (retailer, mi) not in annual_fact_pairs:
                    continue
                profiles[retailer][mi] = [profiles[retailer][mi][i] + quantities[i] for i in range(12)]
                matched_rows += 1

    compact_profiles = {
        str(ri): {str(mi): values for mi, values in sorted(by_model.items()) if sum(values) > 0}
        for ri, by_model in sorted(profiles.items())
    }
    compact_profiles = {ri: values for ri, values in compact_profiles.items() if values}
    mapped_pairs = sum(len(value) for value in compact_profiles.values())
    payload = {
        "version": "PY26-retailer-model-sell-through-v1",
        "source": "Retailers Sell-in & Sell-through-12mo-US.csv (UTF-16 TSV); exact retailer identity plus exact runtime model or approved PY26-to-PY27 bridge model mapping",
        "months": MONTHS,
        "profiles": compact_profiles,
        "coverage": {
            "annual_fact_pairs": len(annual_fact_pairs),
            "mapped_retailer_model_pairs": mapped_pairs,
            "retailers_with_profiles": len(compact_profiles),
            "sell_through_rows_read": source_rows,
            "matched_source_rows": matched_rows,
            "ambiguous_rows_skipped": ambiguous_rows,
        },
    }
    rendered = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    args.json_out.write_text(rendered + "\n")
    args.js_out.write_text(f"window.PREBOOK_MONTHLY_MODEL_SELLTHROUGH={rendered};\n")
    print(json.dumps(payload["coverage"], indent=2))


if __name__ == "__main__":
    main()
