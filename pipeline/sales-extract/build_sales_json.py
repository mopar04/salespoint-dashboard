"""
Build the dashboard's bike feed (data/secured/sales.json) from the staged,
normalized bike history (bikesales.json) that sales-extract produces.

Why this exists: the pipeline promoted bikes only to bikesales.json, which the
app never reads, so the dashboard kept showing whatever sales.json last held
while the header (data_freshness.json) reported the newer month.

What it does:
  * takes a trailing window of months from bikesales.json (default: the same
    number of months the current sales.json carries, so totals keep meaning
    what the UI labels them as);
  * rebuilds the `sales` (per retailer, "R-<account>") and `aggregate`
    sections with the exact shape the app reads: totals, month arrays,
    byCategory (sell-through units), byCategoryIn (sell-in units),
    byLineRev (sell-in revenue by category) and byTier;
  * keeps every other section of the current sales.json (retailers, stores,
    territories, regions, audits) as the template, moves retailers whose
    territory number changed in the export, and adds a minimal
    retailer + store entry for any account with sales in the window that the
    template does not know yet;
  * never emits SKUs or recommendations: this is history aggregated by
    category / tier only. The legacy->PY27 bridge gate stays with the caller
    (pipeline.py builds this only when bikes are cleared to promote).

Tier rules are carried over unchanged from bike-sales-build's
salespoint_builder.py so the numbers stay comparable with the old builder.

Pure standard library; deterministic.

    python3 build_sales_json.py --bikesales data/secured/bikesales.json \
        --template data/secured/sales.json --out /tmp/sales.json [--months 13]

Prints counts only, never retailer names or figures.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from copy import deepcopy

# --- carried over from bike-sales-build/salespoint_builder.py ---------------
CANONICAL_TIER_TEMPLATE = {
    "Fitness": ["Core Model", "1.0", "2.0", "3.0", "4.0", "5.0", "6.0", "Sport", "Comp", "Elite", "Expert", "Pro"],
    "Performance": ["Alloy (no comp)", "Base", "Sport", "Comp", "Comp Alloy", "Elite", "Expert", "Pro", "S-Level", "SW", "4.0"],
    "Turbo Active": ["Base", "1.0", "2.0", "3.0", "4.0", "5.0", "6.0", "S-Level"],
}
FITNESS_CATEGORIES = {
    "ROLL", "SIRRUS X", "HOTWALK", "JETT", "RIPROCK", "CROSSROADS", "HOTROCK", "CROSSTRAIL",
    "ALIBI", "EXPEDITION", "DAILY", "PORTO",
}
TURBO_ACTIVE_CATEGORIES = {
    "COMO", "COMO SL", "CREO SL", "HAUL", "LEVO", "LEVO SL", "LEVO R", "LEVO SL HT", "LEVO HT",
    "TERO", "TERO X", "VADO", "VADO SL", "VADO EVO", "KENEVO", "KENEVO SL",
}


def classify_tier_group(category: str) -> str:
    cat = (category or "").upper()
    if cat in TURBO_ACTIVE_CATEGORIES:
        return "Turbo Active"
    if cat in FITNESS_CATEGORIES:
        return "Fitness"
    return "Performance"


def classify_tier_name(model: str, category: str) -> str:
    text = f"{category or ''} {model or ''}".upper()
    if "S-WORKS" in text or re.search(r"\bSW\b", text):
        return "SW"
    if "S-LEVEL" in text:
        return "S-Level"
    if "COMP ALLOY" in text:
        return "Comp Alloy"
    if re.search(r"\bBASE\b", text):
        return "Base"
    if re.search(r"\bSPORT\b", text):
        return "Sport"
    if re.search(r"\bCOMP\b", text):
        return "Comp"
    if re.search(r"\bELITE\b", text):
        return "Elite"
    if re.search(r"\bEXPERT\b", text):
        return "Expert"
    if re.search(r"\bPRO\b", text):
        return "Pro"
    m = re.search(r"\b([1-6]\.0)\b", text)
    if m:
        return m.group(1)
    if "ALLOY" in text:
        return "Alloy (no comp)"
    return "Core Model"


def empty_by_tier():
    return {g: {t: {"in": 0, "thru": 0, "rev": 0.0} for t in tiers}
            for g, tiers in CANONICAL_TIER_TEMPLATE.items()}
# ---------------------------------------------------------------------------


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _empty_sales(n):
    return {
        "sellInUSD": 0.0, "sellInQty": 0, "sellThruQty": 0,
        "sellInUSDByMonth": [0.0] * n, "sellInQtyByMonth": [0] * n,
        "sellThruByMonth": [0] * n,
        "byCategory": {}, "byCategoryIn": {}, "byLineRev": {},
        "byTier": empty_by_tier(),
    }


def _finish(obj):
    obj["sellInUSDByMonth"] = [round(x, 2) for x in obj["sellInUSDByMonth"]]
    obj["sellInQtyByMonth"] = [int(round(x)) for x in obj["sellInQtyByMonth"]]
    obj["sellThruByMonth"] = [int(round(x)) for x in obj["sellThruByMonth"]]
    obj["sellInUSD"] = round(sum(obj["sellInUSDByMonth"]), 2)
    obj["sellInQty"] = int(sum(obj["sellInQtyByMonth"]))
    obj["sellThruQty"] = int(sum(obj["sellThruByMonth"]))
    obj["byCategory"] = {k: int(round(v)) for k, v in sorted(obj["byCategory"].items())}
    obj["byCategoryIn"] = {k: int(round(v)) for k, v in sorted(obj["byCategoryIn"].items())}
    obj["byLineRev"] = {k: round(v, 2) for k, v in sorted(obj["byLineRev"].items())}
    for tiers in obj["byTier"].values():
        for vals in tiers.values():
            vals["in"] = int(round(vals["in"]))
            vals["thru"] = int(round(vals["thru"]))
            vals["rev"] = round(vals["rev"], 2)
    return obj


def _add(obj, rec, start, n):
    m = rec.get("metrics") or {}
    si = (m.get("sellInQty") or [])[start:start + n]
    st = (m.get("sellThroughQty") or [])[start:start + n]
    sr = (m.get("sellInRevenueUSD") or [])[start:start + n]
    tin = tthru = trev = 0.0
    for i in range(n):
        a = _num(si[i]) if i < len(si) else 0
        b = _num(st[i]) if i < len(st) else 0
        c = _num(sr[i]) if i < len(sr) else 0
        obj["sellInQtyByMonth"][i] += a
        obj["sellThruByMonth"][i] += b
        obj["sellInUSDByMonth"][i] += c
        tin += a; tthru += b; trev += c
    if not (tin or tthru or trev):
        return False
    cat = str(rec.get("category") or "")
    obj["byCategoryIn"][cat] = obj["byCategoryIn"].get(cat, 0) + tin
    obj["byCategory"][cat] = obj["byCategory"].get(cat, 0) + tthru
    obj["byLineRev"][cat] = obj["byLineRev"].get(cat, 0.0) + trev
    group = classify_tier_group(cat)
    tier = classify_tier_name(rec.get("model"), cat)
    slot = obj["byTier"][group].setdefault(tier, {"in": 0, "thru": 0, "rev": 0.0})
    slot["in"] += tin; slot["thru"] += tthru; slot["rev"] += trev
    return True


COUNTRY_LABEL = {"US": "US", "CA": "Canada", "MX": "Mexico"}


def territory_index(template: dict):
    """{(country, "12") or (country, "12A"): {(territoryId, regionId), ...}}.

    Built from the ids the template's stores already use ("us-xx-12",
    "ca-x-10-11"), so the lookup follows territory NUMBER, not name.
    """
    index = {}
    for s in template.get("stores", []):
        tid = str(s.get("territoryId") or "")
        parts = tid.split("-")
        for token in parts[1:]:
            if re.fullmatch(r"\d+[A-Za-z]?", token):
                key = (parts[0].upper(), token.lstrip("0").upper())
                index.setdefault(key, set()).add((tid, s.get("regionId") or ""))
    return index


def resolve_territory(code, index):
    """(territoryId, regionId) for a source code like "US-12"; blank if the
    number is unknown or ambiguous (never guessed)."""
    m = re.match(r"^([A-Z]{2})-0*(\d+[A-Z]?)$", str(code or "").strip().upper())
    hits = index.get((m.group(1), m.group(2)), set()) if m else set()
    return next(iter(hits)) if len(hits) == 1 else ("", "")


def current_territories(records, index):
    """{account: (territoryId, regionId) or None} from the latest activity.

    An export can list one account under several territories when it moved
    during the history. The one with the most recent non-zero month is where
    it sits now. None means a tie between territories, which the caller must
    not guess. Accounts whose code can't be resolved are left out.
    """
    latest = {}
    for rec in records:
        acct = str(rec.get("account") or "").strip()
        place = resolve_territory(rec.get("territory"), index)
        if not acct or not place[0]:
            continue
        last = -1
        for series in (rec.get("metrics") or {}).values():
            for i in range(len(series) - 1, last, -1):
                if _num(series[i]):
                    last = i
                    break
        slot = latest.setdefault(acct, {})
        slot[place] = max(slot.get(place, -1), last)
    out = {}
    for acct, places in latest.items():
        top = max(places.values())
        winners = [p for p, i in places.items() if i == top]
        out[acct] = winners[0] if len(winners) == 1 else None
    return out


def build(bikesales: dict, template: dict, months: int | None = None):
    """Return (sales_json, summary). `summary` holds counts only."""
    all_months = list(bikesales.get("meta", {}).get("months") or [])
    if not all_months:
        raise ValueError("bikesales.json has no meta.months")
    if months is None:
        months = len((template.get("meta") or {}).get("months") or []) or 13
    n = min(months, len(all_months))
    start = len(all_months) - n
    window = all_months[start:]

    result = deepcopy(template)
    known = {r.get("id") for r in result.get("retailers", [])}
    stores = {s.get("retailerId") for s in result.get("stores", [])}

    sales = {rid: _empty_sales(n) for rid in (template.get("sales") or {})}
    agg = _empty_sales(n)
    first_rec = {}
    contributing = 0
    for rec in bikesales.get("records", []):
        acct = str(rec.get("account") or "").strip()
        if not acct:
            continue
        rid = f"R-{acct}"
        obj = sales.setdefault(rid, _empty_sales(n))
        if _add(obj, rec, start, n):
            contributing += 1
            first_rec.setdefault(rid, rec)
            _add(agg, rec, start, n)

    # Accounts only seen outside the window add nothing; drop them unless the
    # template already lists them (keeps the template's retailer set stable).
    template_ids = set((template.get("sales") or {}).keys())
    sales = {rid: _finish(o) for rid, o in sales.items()
             if rid in template_ids or rid in first_rec}

    added_retailers = unassigned = 0
    territories = territory_index(template)
    placed = current_territories(bikesales.get("records", []), territories)

    # Existing retailers follow the export: a changed territory number moves
    # the retailer and its store(s). Ties and unknown numbers change nothing.
    moved = set()
    ties = 0
    for r in result.get("retailers", []):
        acct = str(r.get("id") or "")[2:]
        if acct not in placed:
            continue
        if placed[acct] is None:
            ties += 1
        elif placed[acct][0] != r.get("territoryId"):
            r["territoryId"] = placed[acct][0]
            moved.add(r["id"])
    for s in result.get("stores", []):
        if s.get("retailerId") in moved:
            s["territoryId"], s["regionId"] = placed[s["retailerId"][2:]]
    for rid in sorted(first_rec):
        if rid in known:
            continue
        rec = first_rec[rid]
        acct = rid[2:]
        tid, region = placed.get(acct) or ("", "")
        unassigned += not tid
        result.setdefault("retailers", []).append({
            "id": rid, "name": _retailer_name(rec.get("customer"), acct),
            "territoryId": tid, "accountNumber": acct,
            "creditGood": True, "directDebit": True,
        })
        if rid not in stores:
            result.setdefault("stores", []).append({
                "id": f"S-{acct}", "retailerId": rid, "regionId": region,
                "territoryId": tid, "name": _retailer_name(rec.get("customer"), acct),
                "address": "", "city": "", "state": rec.get("locationState") or "",
                "country": COUNTRY_LABEL.get(rec.get("market"), rec.get("market") or ""), "demographics": {},
                "floorPlanUrl": "", "status": "Active",
            })
        added_retailers += 1

    result["sales"] = dict(sorted(sales.items()))
    result["aggregate"] = _finish(agg)
    meta = result.setdefault("meta", {})
    meta["months"] = window
    meta["source"] = f"bikesales.json ({(bikesales.get('meta') or {}).get('source', 'sales-extract')})"
    meta["builtFrom"] = {
        "tool": "build_sales_json.py",
        "bikesalesGeneratedAt": (bikesales.get("meta") or {}).get("generatedAt"),
        "windowMonths": n,
    }
    summary = {
        "months": n, "firstMonth": window[0], "lastMonth": window[-1],
        "retailers": len(result["sales"]), "retailersAdded": added_retailers,
        "addedWithoutTerritory": unassigned,
        "retailersMoved": len(moved), "territoryTiesLeftAlone": ties,
        "recordsContributing": contributing,
    }
    return result, summary


def _retailer_name(customer, acct):
    c = str(customer or "").strip()
    suffix = f" - {acct}"
    return c[: -len(suffix)].strip() if c.endswith(suffix) else (c or acct)


def latest_month(sales_json: dict):
    months = (sales_json.get("meta") or {}).get("months") or []
    return months[-1] if months else None


def write_atomic(path, obj):
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--bikesales", required=True)
    ap.add_argument("--template", required=True, help="current sales.json (structure source)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--months", type=int, default=None)
    a = ap.parse_args(argv)
    with open(a.bikesales, encoding="utf-8") as f:
        bikes = json.load(f)
    with open(a.template, encoding="utf-8") as f:
        tmpl = json.load(f)
    out, summary = build(bikes, tmpl, a.months)
    write_atomic(a.out, out)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
