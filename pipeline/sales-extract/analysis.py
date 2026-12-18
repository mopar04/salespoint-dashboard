"""
Data Intake Studio — deterministic retailer analysis
====================================================

Computes the arithmetic layer of the Retailer Business Review for EVERY
retailer, in both domains, straight from the extracted records.

This is the ~80% of the master prompt that is pure computation: trailing
windows, category and model performance, inventory segmentation, seasonality,
and NPI attribution candidates. No AI is involved and none is needed — the
same input always produces the same numbers.

The judgment layer (insight-led narrative, the "is one outlying year driving
this average?" call, the prioritized action table) stays a separate, on-demand
step. This module deliberately produces the FACTS that layer reasons over,
plus the flags that tell it where to look.

Domain separation is absolute: a pack is computed per (retailer, domain), and
bikes and equipment are never combined into one figure.

Key conventions
---------------
* **Blank vs zero.** The feed preserves a blank month as ``None`` (not
  reported) — that distinction matters for data integrity. For ANALYSIS of a
  sparse product x month matrix, an unreported month means no activity, so
  aggregation treats ``None`` as 0. Both statements are true at once; the
  difference is stated in the methodology block of every pack.
* **On-hand is a stock.** Latest reported month only, never summed across
  time.
* **Partial months are excluded** from every trailing window and growth
  comparison, but retained for charting so the trend line isn't truncated.
* **Undefined is not infinite.** A model with stock but zero trailing
  sell-through has NO months-of-supply ratio; it is listed separately rather
  than ranked at the top of an "excess" list.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import npi_calendar as npi

ANALYSIS_VERSION = "retailer-analysis-v1"

MONTHS = ("January February March April May June July August September "
          "October November December").split()
MONTH_INDEX = {m: i + 1 for i, m in enumerate(MONTHS)}

# Model-level ranking thresholds. A model must clear at least one to be ranked;
# below this the numbers are too thin to read as signal.
MIN_TTM_SELLTHRU_UNITS = 4
MIN_ONHAND_UNITS = 4
MIN_TTM_REVENUE = 50_000

# Inventory buckets, in estimated months of supply.
BUCKET_LEAN = 2.0
BUCKET_HEALTHY = 6.0
BUCKET_WATCH = 12.0


def _n(v):
    """Blank month -> 0 for aggregation (sparse matrix), per module docstring."""
    return 0 if v is None else v


def month_key(label):
    try:
        name, year = label.split()
        return (int(year), MONTH_INDEX[name])
    except (ValueError, KeyError, AttributeError):
        return (0, 0)


def is_partial_month(label, as_of=None):
    """True when a month column covers a month that hasn't finished yet."""
    as_of = as_of or datetime.now()
    y, m = month_key(label)
    if not y:
        return False
    return (y, m) >= (as_of.year, as_of.month)


def build_windows(months, as_of=None):
    """Define the standard reporting windows over a month list.

    Returns index lists so every downstream figure slices the same way.
    """
    n = len(months)
    partial = []
    if months and is_partial_month(months[-1], as_of):
        partial = [n - 1]
    complete = [i for i in range(n) if i not in partial]

    ttm = complete[-12:] if len(complete) >= 12 else complete[:]
    remaining = complete[:-len(ttm)] if ttm else complete
    prior = remaining[-12:] if len(remaining) >= 12 else remaining

    # Like-for-like guard. An 18-month export leaves only 6 prior months, so
    # comparing a 12-month TTM against it would overstate growth by roughly
    # 2x. Growth is therefore measured over a SYMMETRIC window: the most
    # recent N complete months against the N before them, where N is
    # whatever both sides can support.
    span = min(len(ttm), len(prior))
    if span:
        cur_cmp = complete[-span:]
        prev_cmp = complete[-2 * span:-span]
    else:
        cur_cmp, prev_cmp = [], []

    return {
        "all": list(range(n)),
        "complete": complete,
        "partialIndexes": partial,
        "partialMonths": [months[i] for i in partial],
        "ttm": ttm,
        "ttmMonths": [months[i] for i in ttm],
        "prior": prior,
        "priorMonths": [months[i] for i in prior],
        # Symmetric growth-comparison windows
        "cmpCurrent": cur_cmp,
        "cmpPrior": prev_cmp,
        "cmpMonths": span,
        "cmpIsFullYear": span == 12,
        # A window that isn't a whole number of years compares different
        # parts of the calendar (e.g. Feb-Jul against Aug-Jan). In a highly
        # seasonal category that is not a like-for-like read.
        "cmpSeasonallyComparable": bool(span) and span % 12 == 0,
        # What this comparison may HONESTLY be called. An 18-month export
        # (the practical EQ ceiling — too many SKUs to pull 36) supports a
        # full 12-month TTM but only 6 prior months, so its growth figure is
        # momentum across different seasons, never year-over-year.
        "cmpLabel": ("Year over year" if span == 12
                     else (f"{span}-month momentum" if span
                           else "No prior period available")),
        "cmpShortLabel": ("YoY" if span == 12
                          else (f"{span}mo vs prior {span}mo" if span
                                else "n/a")),
        "cmpCurrentMonths": [months[i] for i in cur_cmp],
        "cmpPriorMonths": [months[i] for i in prev_cmp],
        "last3": complete[-3:],
        "last6": complete[-6:],
        "fullMonths": months,
    }


def _sum(series, idxs):
    if not series:
        return 0
    return sum(_n(series[i]) for i in idxs if i < len(series))


# How stale a retailer's on-hand report may be and still count as current
# stock. Not a smoothing window — a tolerance for reporting lag, since a pull
# taken early in the month may precede that month's feed. Measured on live
# data 82% of reporting retailers land in the latest month and the next
# non-empty bucket is two months back, so this is a narrow allowance.
ONHAND_MAX_AGE_MONTHS = 1


def resolve_onhand(records, months, max_age=ONHAND_MAX_AGE_MONTHS):
    """Resolve current on-hand per record, honouring what a blank means.

    `Available Quantity` is a SNAPSHOT: the cell at row x month is the stock
    physically held that month. It is not cumulative and does not carry
    forward. Two consequences, both of which the previous "walk back to the
    last non-blank value" read got wrong:

      * If a retailer reported that month and a model row is blank, the
        retailer does not hold that model. Blank means zero, not "still has
        whatever it had in March". Measured on live data this alone was
        inflating on-hand by 11,479 units — models that had sold out but were
        being carried indefinitely.

      * If a retailer did not report at all recently, their stock is UNKNOWN.
        Not zero, and not the last figure they happened to send. Their units
        are held out of cover entirely and reported separately, because an
        unknown numerator over a known denominator is not a ratio anyone
        should act on.

    Reporting is judged per RETAILER, not per row: a shop either sent a stock
    file for a month or it did not, and every one of its models shares that
    fact. This matters most in rollups, where one silent retailer's frozen
    units were previously inflating cover for an entire territory.

    Returns (onhand_by_record_id, reporting) where `reporting` describes who
    is current, who is silent, and how many units that leaves unknown.
    """
    n = len(months)
    if not n:
        return {}, {"asOf": None, "current": [], "silent": [], "unknownUnits": 0}

    # Which months did each account report ANY stock in?
    reported = defaultdict(set)
    label = {}
    for r in records:
        acct = r.get("account") or r.get("customer")
        label[acct] = r.get("customer") or acct
        series = r["metrics"].get("availableQty") or []
        for i, v in enumerate(series):
            if v is not None:
                reported[acct].add(i)

    fresh_idx = {}          # account -> month index to read stock from
    silent = []
    for acct, idxs in reported.items():
        if not idxs:
            continue
        newest = max(idxs)
        if (n - 1) - newest <= max_age:
            fresh_idx[acct] = newest
        else:
            silent.append({"account": acct, "retailer": label.get(acct),
                           "lastReported": months[newest],
                           "monthsStale": (n - 1) - newest,
                           "lastReportedIndex": newest})

    onhand = {}
    unknown_units = 0
    for r in records:
        acct = r.get("account") or r.get("customer")
        series = r["metrics"].get("availableQty") or []
        i = fresh_idx.get(acct)
        if i is None:
            # Silent retailer: stock unknown. Record what they last said so
            # it can be shown as evidence, but keep it out of every ratio.
            v, j = _latest_reported(series)
            if v and v > 0:
                unknown_units += v
            onhand[id(r)] = (0, None)
            continue
        v = series[i] if i < len(series) else None
        onhand[id(r)] = ((v if v and v > 0 else 0), i)

    for s in silent:
        s["unitsLastReported"] = sum(
            _latest_reported(r["metrics"].get("availableQty") or [])[0] or 0
            for r in records
            if (r.get("account") or r.get("customer")) == s["account"])

    silent.sort(key=lambda s: -s["unitsLastReported"])
    as_of = months[max(fresh_idx.values())] if fresh_idx else None
    return onhand, {
        "asOf": as_of,
        "maxAgeMonths": max_age,
        "currentRetailers": len(fresh_idx),
        "silentRetailers": len(silent),
        "unknownUnits": unknown_units,
        "silent": silent[:50],
    }


def _capital(onhand, rev, thru):
    """Approximate capital tied up: units on hand x realised value per unit.

    Unit value is IMPLIED — trailing sell-in revenue divided by units sold —
    not a price list. Within a wide-mix category it is an approximation, and
    it is undefined where nothing has sold. It exists because raw unit counts
    misrepresent where money sits: measured on live data a Levo R is ~$38,700
    a unit against a Sirrus X at ~$770, so weighting a chart by units makes
    the cheapest inventory look like the biggest problem. Returns None rather
    than guessing when there is no basis for a unit value.
    """
    if not onhand or not thru or rev <= 0:
        return None
    return round(onhand * (rev / thru), 2)


def _latest_reported(series):
    """(value, index) of the most recent non-blank entry, else (0, None)."""
    if not series:
        return 0, None
    for i in range(len(series) - 1, -1, -1):
        if series[i] is not None:
            return series[i], i
    return 0, None


def _yoy(now, before):
    if before:
        return round((now - before) / before * 100.0, 1)
    return None if not now else 100.0


def _months_of_supply(onhand, ttm_units):
    """Estimated months of supply.

    Returns None when there is no trailing sell-through — undefined, NOT
    infinite. Callers must surface those separately rather than sorting them
    to the top of an excess list.
    """
    if not onhand:
        return 0.0
    if not ttm_units:
        return None
    return round(onhand / (ttm_units / 12.0), 1)


def _bucket(mos, onhand, ttm_units):
    if not onhand:
        return None
    if not ttm_units:
        return "Stagnant"
    if mos < BUCKET_LEAN:
        return "Lean"
    if mos < BUCKET_HEALTHY:
        return "Healthy"
    if mos < BUCKET_WATCH:
        return "Watch"
    return "Excess"


# ---------------------------------------------------------------------------
# Core builder
# ---------------------------------------------------------------------------

def build_pack(records, months, domain, retailer_label, account,
               calendar=None, as_of=None):
    """Compute one retailer x domain analysis pack.

    `records` are the extracted records for this retailer and domain only.
    """
    win = build_windows(months, as_of)
    ttm, prior = win["ttm"], win["prior"]
    # Growth is always measured over the symmetric windows so a short export
    # (18mo EQ leaves only 6 prior months) can never overstate YoY.
    cur_c, prev_c = win["cmpCurrent"], win["cmpPrior"]

    def metric(r, key):
        return r["metrics"].get(key) or []

    # Fee lines (BIKE FEE / Bikes Belong) carry revenue but never units, cover
    # or on-hand. They are held out of every product-level calculation —
    # families, models, cover, quadrant — because they cannot be restocked or
    # cleared, and a family with revenue and no units distorts each of those.
    # The revenue is not discarded: it stays in headline revenue and is
    # reported separately below so the pack still reconciles to the source.
    # Governed data-quality suppressions, applied before anything is measured.
    # `scope="all"` drops the record; `scope="onHand"` keeps the sales history
    # and blanks only the inventory figure, which is the usual case — a
    # retailer's stock feed can be broken while its sell-through is fine.
    #
    # Done here rather than in the extractor so the raw feed keeps every value
    # it was given. Analysis suppresses; the source of record does not.
    suppressed_notes = []
    if any(r.get("suppressed") for r in records):
        kept = []
        for r in records:
            scope = r.get("suppressed")
            if not scope:
                kept.append(r)
                continue
            suppressed_notes.append({
                "model": r.get("model"),
                "category": r.get("category"),
                "scope": scope,
                "reason": r.get("suppressReason") or "",
            })
            if scope == "all":
                continue
            # Shallow-copy so the caller's record is never mutated: the same
            # record object is reused across territory and region rollups.
            r = dict(r)
            r["metrics"] = dict(r["metrics"])
            r["metrics"]["availableQty"] = []
            kept.append(r)
        records = kept

    # On-hand is resolved once, up front, and every figure below reads from
    # it. See resolve_onhand: a blank at a reporting retailer means sold out,
    # and a silent retailer's stock is unknown rather than frozen at its last
    # value.
    onhand_map, reporting = resolve_onhand(records, months)

    def onhand_of(r):
        return onhand_map.get(id(r), (0, None))

    all_records = records
    records = [r for r in all_records if not r.get("nonProduct")]
    nonproduct = [r for r in all_records if r.get("nonProduct")]
    nonproduct_rev_ttm = sum(
        _sum(metric(r, "sellInRevenueUSD"), ttm) for r in nonproduct)

    # Commodity consumables (tubes, CO2 canisters) are real product but are
    # restocked on reflex, not decided on. They are held out of the product
    # analysis for the same reason a mean is never used for cover: they
    # dominate the unit counts without informing a decision. On live data they
    # are a third of units sold and over 40% of units on hand while being
    # under 4% of revenue, so leaving them in makes every cover figure, bubble
    # size and inventory-health split read as a story about tubes.
    #
    # Their revenue and units are retained and reported below. Held out is
    # not dropped, and the pack still reconciles to the source.
    commodity = [r for r in records if r.get("commodity")]
    records = [r for r in records if not r.get("commodity")]
    commodity_rev_ttm = sum(
        _sum(metric(r, "sellInRevenueUSD"), ttm) for r in commodity)
    commodity_units_ttm = sum(
        _sum(metric(r, "sellThroughQty"), ttm) for r in commodity)
    commodity_onhand = 0
    for r in commodity:
        v, _i = onhand_of(r)
        if v > 0:
            commodity_onhand += v

    # ---- executive KPIs ---------------------------------------------------
    # Headline revenue is everything the retailer was billed, fees included.
    # Per-unit and share maths below use product revenue only.
    rev_ttm = sum(_sum(metric(r, "sellInRevenueUSD"), ttm) for r in records)
    rev_cur_c = sum(_sum(metric(r, "sellInRevenueUSD"), cur_c) for r in records)
    rev_prev_c = sum(_sum(metric(r, "sellInRevenueUSD"), prev_c) for r in records)
    inq_ttm = sum(_sum(metric(r, "sellInQty"), ttm) for r in records)
    inq_cur_c = sum(_sum(metric(r, "sellInQty"), cur_c) for r in records)
    inq_prev_c = sum(_sum(metric(r, "sellInQty"), prev_c) for r in records)
    thru_ttm = sum(_sum(metric(r, "sellThroughQty"), ttm) for r in records)
    thru_cur_c = sum(_sum(metric(r, "sellThroughQty"), cur_c) for r in records)
    thru_prev_c = sum(_sum(metric(r, "sellThroughQty"), prev_c) for r in records)
    rev_all = sum(_sum(metric(r, "sellInRevenueUSD"), win["all"]) for r in records)
    thru_l3 = sum(_sum(metric(r, "sellThroughQty"), win["last3"]) for r in records)
    thru_l6 = sum(_sum(metric(r, "sellThroughQty"), win["last6"]) for r in records)

    onhand_total = 0
    onhand_asof = None
    for r in records:
        v, i = onhand_of(r)
        if v > 0:
            onhand_total += v
            if i is not None and (onhand_asof is None or i > onhand_asof):
                onhand_asof = i

    active = {r["model"] for r in records
              if _sum(metric(r, "sellInQty"), ttm) or _sum(metric(r, "sellThroughQty"), ttm)}
    active_prior = {r["model"] for r in records
                    if _sum(metric(r, "sellInQty"), prev_c) or _sum(metric(r, "sellThroughQty"), prev_c)}

    kpis = {
        "ttmRevenue": round(rev_ttm + nonproduct_rev_ttm + commodity_rev_ttm, 2),
        "ttmProductRevenue": round(rev_ttm, 2),
        "ttmNonProductRevenue": round(nonproduct_rev_ttm, 2),
        "ttmCommodityRevenue": round(commodity_rev_ttm, 2),
        "commodityUnitsSold": commodity_units_ttm,
        "commodityOnHandUnits": commodity_onhand,
        "excludesCommodity": bool(commodity),
        "suppressedRecords": len(suppressed_notes),
        # Stock at retailers who have stopped reporting. Held out of cover
        # because the numerator is unknown, surfaced here so it is visible
        # rather than quietly missing.
        "onHandUnknownUnits": reporting["unknownUnits"],
        "silentRetailers": reporting["silentRetailers"],
        "reportingAsOf": reporting["asOf"],
        "comparePeriodMonths": win["cmpMonths"],
        "compareIsFullYear": win["cmpIsFullYear"],
        "compareSeasonallyComparable": win["cmpSeasonallyComparable"],
        "compareLabel": win["cmpLabel"],
        "compareShortLabel": win["cmpShortLabel"],
        "compareCurrentRevenue": round(rev_cur_c, 2),
        "comparePriorRevenue": round(rev_prev_c, 2),
        "revenueYoYPct": _yoy(rev_cur_c, rev_prev_c),
        "lifetimeRevenue": round(rev_all, 2),
        "ttmSellInUnits": inq_ttm,
        "compareCurrentSellInUnits": inq_cur_c,
        "comparePriorSellInUnits": inq_prev_c,
        "sellInUnitsYoYPct": _yoy(inq_cur_c, inq_prev_c),
        "ttmSellThroughUnits": thru_ttm,
        "compareCurrentSellThroughUnits": thru_cur_c,
        "comparePriorSellThroughUnits": thru_prev_c,
        "sellThroughYoYPct": _yoy(thru_cur_c, thru_prev_c),
        "avgSellInValuePerUnit": round(rev_ttm / inq_ttm, 2) if inq_ttm else None,
        "currentOnHandUnits": onhand_total,
        "onHandAsOf": months[onhand_asof] if onhand_asof is not None else None,
        "estMonthsOfSupply": _months_of_supply(onhand_total, thru_ttm),
        "activeModels": len(active),
        "newModels": len(active - active_prior),
        "exitedModels": len(active_prior - active),
        "sellThroughRate3mo": round(thru_l3 / 3.0, 1) if win["last3"] else None,
        "sellThroughRate6mo": round(thru_l6 / 6.0, 1) if win["last6"] else None,
        "sellThroughRate12mo": round(thru_ttm / 12.0, 1) if ttm else None,
    }

    # ---- category performance --------------------------------------------
    cats = defaultdict(lambda: {"rev": 0.0, "revCur": 0.0, "revPrior": 0.0,
                                "thru": 0, "thruCur": 0, "thruPrior": 0,
                                "onhand": 0})
    for r in records:
        c = cats[r["category"] or "Uncategorised"]
        c["rev"] += _sum(metric(r, "sellInRevenueUSD"), ttm)
        c["revCur"] += _sum(metric(r, "sellInRevenueUSD"), cur_c)
        c["revPrior"] += _sum(metric(r, "sellInRevenueUSD"), prev_c)
        c["thru"] += _sum(metric(r, "sellThroughQty"), ttm)
        c["thruCur"] += _sum(metric(r, "sellThroughQty"), cur_c)
        c["thruPrior"] += _sum(metric(r, "sellThroughQty"), prev_c)
        v, _ = onhand_of(r)
        if v > 0:
            c["onhand"] += v

    categories = []
    for name, c in cats.items():
        mos = _months_of_supply(c["onhand"], c["thru"])
        categories.append({
            "category": name,
            "ttmRevenue": round(c["rev"], 2),
            "comparePriorRevenue": round(c["revPrior"], 2),
            "revenueYoYPct": _yoy(c["revCur"], c["revPrior"]),
            "ttmSellThroughUnits": c["thru"],
            "sellThroughYoYPct": _yoy(c["thruCur"], c["thruPrior"]),
            "revenueSharePct": round(c["rev"] / rev_ttm * 100, 1) if rev_ttm else 0.0,
            "onHandUnits": c["onhand"],
            "estMonthsOfSupply": mos,
        })
    categories.sort(key=lambda x: -x["ttmRevenue"])

    # ---- rider experience / alt product mix ------------------------------
    fams = defaultdict(lambda: {"rev": 0.0, "revCur": 0.0, "revPrior": 0.0})
    for r in records:
        f = fams[r.get("family") or "Unspecified"]
        f["rev"] += _sum(metric(r, "sellInRevenueUSD"), ttm)
        f["revCur"] += _sum(metric(r, "sellInRevenueUSD"), cur_c)
        f["revPrior"] += _sum(metric(r, "sellInRevenueUSD"), prev_c)
    experience = sorted(
        [{"family": k,
          "ttmRevenue": round(v["rev"], 2),
          "sharePct": round(v["rev"] / rev_ttm * 100, 1) if rev_ttm else 0.0,
          "priorSharePct": round(v["revPrior"] / rev_prev_c * 100, 1) if rev_prev_c else 0.0,
          "revenueYoYPct": _yoy(v["revCur"], v["revPrior"])}
         for k, v in fams.items()],
        key=lambda x: -x["ttmRevenue"])

    # ---- model diagnostics ------------------------------------------------
    models = defaultdict(lambda: {"rev": 0.0, "thru": 0, "thruCur": 0,
                                  "thruPrior": 0, "onhand": 0, "cat": "",
                                  "fam": ""})
    for r in records:
        m = models[r["model"] or "Unspecified"]
        m["rev"] += _sum(metric(r, "sellInRevenueUSD"), ttm)
        m["thru"] += _sum(metric(r, "sellThroughQty"), ttm)
        m["thruCur"] += _sum(metric(r, "sellThroughQty"), cur_c)
        m["thruPrior"] += _sum(metric(r, "sellThroughQty"), prev_c)
        v, _ = onhand_of(r)
        if v > 0:
            m["onhand"] += v
        m["cat"] = m["cat"] or r["category"]
        m["fam"] = m["fam"] or r.get("family", "")

    qualified, stagnant = [], []
    for name, m in models.items():
        qualifies = (m["thru"] >= MIN_TTM_SELLTHRU_UNITS
                     or m["onhand"] >= MIN_ONHAND_UNITS
                     or m["rev"] >= MIN_TTM_REVENUE)
        mos = _months_of_supply(m["onhand"], m["thru"])
        row = {
            "model": name, "category": m["cat"], "family": m["fam"],
            "ttmRevenue": round(m["rev"], 2),
            "ttmSellThroughUnits": m["thru"],
            "sellThroughYoYPct": _yoy(m["thruCur"], m["thruPrior"]),
            "onHandUnits": m["onhand"],
            "estMonthsOfSupply": mos,
            "bucket": _bucket(mos, m["onhand"], m["thru"]),
            "qualifies": qualifies,
            "capitalTiedUp": _capital(m["onhand"], m["rev"], m["thru"]),
            "impliedUnitValue": (round(m["rev"] / m["thru"], 2)
                                 if m["thru"] and m["rev"] > 0 else None),
        }
        # Stock but no trailing sell-through: ratio undefined, listed apart.
        if m["onhand"] > 0 and m["thru"] == 0:
            stagnant.append(row)
        elif qualifies:
            qualified.append(row)

    # ---- two-layer quadrant data -----------------------------------------
    # Layer 1 is the family (Item Category Map: TARMAC, LEVO, ROCKHOPPER…),
    # because buying conversations happen at that level — "restock Tarmac,
    # but not these three sub-models". Layer 2 is the sub-models inside one
    # family, drilled into on click.
    #
    # CRITICAL: a family's months of supply is computed from SUMMED units —
    # total on-hand divided by total sell-through — and never by averaging
    # the sub-models' own ratios. A long tail of low-volume sub-models each
    # showing a small ratio drags an unweighted mean far below the truth.
    # Measured on a real account: SJ reads 24.4 months summed correctly but
    # only 4.6 months as an average of ratios — the difference between
    # "clear this" and "restock this". Do not "simplify" this to a mean.

    fam_agg = {}
    for name, m in models.items():
        key = m["cat"] or "Uncategorised"
        f = fam_agg.setdefault(key, {
            "onhand": 0, "thru": 0, "thruPrior": 0, "rev": 0.0,
            "models": 0, "stocked": 0, "riskModels": 0, "riskUnits": 0,
        })
        f["onhand"] += m["onhand"]
        f["thru"] += m["thru"]
        f["thruPrior"] += m["thruPrior"]
        f["rev"] += m["rev"]
        f["models"] += 1
        if m["onhand"] > 0:
            f["stocked"] += 1
            mos = _months_of_supply(m["onhand"], m["thru"])
            # High risk = no trailing sell-through at all, or cover beyond
            # the plot ceiling. Same rule the chart uses to hold models off
            # the scatter, so the two counts always agree.
            if mos is None or mos > 18:
                f["riskModels"] += 1
                f["riskUnits"] += m["onhand"]

    families = []
    for key, f in fam_agg.items():
        if not f["onhand"] and not f["thru"]:
            continue
        mos = _months_of_supply(f["onhand"], f["thru"])
        families.append({
            "family": key,
            "ttmSellThroughUnits": f["thru"],
            "sellThroughYoYPct": _yoy(f["thru"], f["thruPrior"]),
            "onHandUnits": f["onhand"],
            "ttmRevenue": round(f["rev"], 2),
            "estMonthsOfSupply": mos,
            "bucket": _bucket(mos, f["onhand"], f["thru"]),
            "modelCount": f["models"],
            "stockedModelCount": f["stocked"],
            "highRiskModels": f["riskModels"],
            "highRiskUnits": f["riskUnits"],
            "capitalTiedUp": _capital(f["onhand"], f["rev"], f["thru"]),
            "impliedUnitValue": (round(f["rev"] / f["thru"], 2)
                                 if f["thru"] and f["rev"] > 0 else None),
        })
    families.sort(key=lambda x: -(x["onHandUnits"] or 0))

    # Sub-models grouped by family, so a drill-down is a lookup rather than a
    # scan. Capped per family to keep the pack a sensible size.
    scatter_by_family = {}
    for name, m in models.items():
        if not m["onhand"] and not m["thru"]:
            continue
        key = m["cat"] or "Uncategorised"
        mos = _months_of_supply(m["onhand"], m["thru"])
        scatter_by_family.setdefault(key, []).append({
            "model": name,
            "category": key,
            "family": m["fam"],
            "ttmRevenue": round(m["rev"], 2),
            "ttmSellThroughUnits": m["thru"],
            "sellThroughYoYPct": _yoy(m["thruCur"], m["thruPrior"]),
            "onHandUnits": m["onhand"],
            "estMonthsOfSupply": mos,
            "bucket": _bucket(mos, m["onhand"], m["thru"]),
            "capitalTiedUp": _capital(m["onhand"], m["rev"], m["thru"]),
            "impliedUnitValue": (round(m["rev"] / m["thru"], 2)
                                 if m["thru"] and m["rev"] > 0 else None),
        })
    for key in scatter_by_family:
        scatter_by_family[key].sort(key=lambda x: -(x["onHandUnits"] or 0))
        del scatter_by_family[key][300:]

    # Flat list retained for the high-risk overlay and any consumer that
    # wants every model regardless of family.
    scatter = sorted(qualified + stagnant,
                     key=lambda x: -(x["onHandUnits"] or 0))[:400]

    winners = sorted(qualified, key=lambda x: -x["ttmSellThroughUnits"])[:15]
    watch = sorted([r for r in qualified
                    if r["estMonthsOfSupply"] and r["estMonthsOfSupply"] > BUCKET_WATCH],
                   key=lambda x: -(x["estMonthsOfSupply"] or 0))[:15]
    stagnant.sort(key=lambda x: -x["onHandUnits"])

    # ---- inventory segmentation ------------------------------------------
    seg = Counter()
    seg_units = Counter()
    for name, m in models.items():
        if not m["onhand"]:
            continue
        b = _bucket(_months_of_supply(m["onhand"], m["thru"]), m["onhand"], m["thru"])
        seg[b] += 1
        seg_units[b] += m["onhand"]
    inventory = {
        "buckets": [
            {"bucket": b,
             "models": seg.get(b, 0),
             "units": seg_units.get(b, 0),
             "unitSharePct": round(seg_units.get(b, 0) / onhand_total * 100, 1)
                             if onhand_total else 0.0}
            for b in ("Lean", "Healthy", "Watch", "Excess", "Stagnant")
        ],
        "definitions": {
            "Lean": f"< {BUCKET_LEAN:g} months of supply",
            "Healthy": f"{BUCKET_LEAN:g}–{BUCKET_HEALTHY:g} months",
            "Watch": f"{BUCKET_HEALTHY:g}–{BUCKET_WATCH:g} months",
            "Excess": f"> {BUCKET_WATCH:g} months",
            "Stagnant": "on hand with zero trailing sell-through — "
                        "months of supply is undefined, not infinite",
        },
        "sensitivity": {
            "sellThroughPerMonth3mo": kpis["sellThroughRate3mo"],
            "sellThroughPerMonth6mo": kpis["sellThroughRate6mo"],
            "sellThroughPerMonth12mo": kpis["sellThroughRate12mo"],
            "note": ("Months-of-supply uses the 12-month rate. The 3- and "
                     "6-month rates show how sensitive that estimate is to "
                     "recent momentum."),
        },
    }

    # ---- monthly trend + seasonality -------------------------------------
    # Revenue and units per family, per month, accumulated in one pass. This
    # drives the hover detail on the trend charts: seeing that a strong month
    # was carried by Turbo rather than spread across the portfolio changes
    # what the month means. Bikes carry five families and equipment three, so
    # the breakdown stays readable rather than becoming a wall of numbers.
    fam_rev = {}
    fam_units = {}
    for r in records:
        fam = r.get("family") or "Unspecified"
        rev_acc = fam_rev.setdefault(fam, [0.0] * len(months))
        unit_acc = fam_units.setdefault(fam, [0] * len(months))
        rev = metric(r, "sellInRevenueUSD")
        thru = metric(r, "sellThroughQty")
        for i in range(min(len(rev), len(months))):
            if rev[i]:
                rev_acc[i] += rev[i]
        for i in range(min(len(thru), len(months))):
            if thru[i]:
                unit_acc[i] += thru[i]

    trend = []
    for i, label in enumerate(months):
        # Only families with activity that month — an empty entry says
        # nothing and would pad every tooltip.
        by_family = {f: round(v[i], 2) for f, v in fam_rev.items() if v[i]}
        units_family = {f: v[i] for f, v in fam_units.items() if v[i]}
        trend.append({
            "month": label,
            "revenue": round(sum(_n(metric(r, "sellInRevenueUSD")[i])
                                 for r in records
                                 if i < len(metric(r, "sellInRevenueUSD"))), 2),
            "sellInUnits": sum(_n(metric(r, "sellInQty")[i]) for r in records
                               if i < len(metric(r, "sellInQty"))),
            "sellThroughUnits": sum(_n(metric(r, "sellThroughQty")[i])
                                    for r in records
                                    if i < len(metric(r, "sellThroughQty"))),
            "partial": i in win["partialIndexes"],
            "byFamily": dict(sorted(by_family.items(), key=lambda kv: -kv[1])),
            "unitsByFamily": dict(sorted(units_family.items(), key=lambda kv: -kv[1])),
        })

    by_cal_month = defaultdict(list)
    for i, label in enumerate(months):
        if i in win["partialIndexes"]:
            continue
        name = label.split()[0]
        by_cal_month[name].append(trend[i]["sellThroughUnits"])
    seasonality = []
    for name in MONTHS:
        vals = by_cal_month.get(name, [])
        if not vals:
            continue
        avg = sum(vals) / len(vals)
        spread = (max(vals) - min(vals)) if len(vals) > 1 else 0
        seasonality.append({
            "month": name,
            "years": len(vals),
            "avgSellThroughUnits": round(avg, 1),
            "values": vals,
            # A single outlying year can carry an average; flag it rather
            # than letting the mean speak for a pattern that isn't there.
            "singleYearDriven": bool(len(vals) > 1 and avg and spread > avg),
        })

    # ---- NPI attribution candidates --------------------------------------
    npi_flags = []
    if calendar:
        complete_trend = [t for t in trend if not t["partial"]]
        vals = [t["sellThroughUnits"] for t in complete_trend]
        if len(vals) >= 6:
            mean = sum(vals) / len(vals)
            var = sum((v - mean) ** 2 for v in vals) / len(vals)
            sd = var ** 0.5
            for t in complete_trend:
                if sd <= 0:
                    continue
                z = (t["sellThroughUnits"] - mean) / sd
                if abs(z) < 1.5:
                    continue
                near = npi.events_for(calendar, t["month"], domain=domain, window=1)
                npi_flags.append({
                    "month": t["month"],
                    "sellThroughUnits": t["sellThroughUnits"],
                    "vsAveragePct": round((t["sellThroughUnits"] - mean) / mean * 100, 1)
                                    if mean else None,
                    "direction": "spike" if z > 0 else "trough",
                    "zScore": round(z, 2),
                    "candidateEvents": [
                        {"date": e["date"], "product": e["product"],
                         "category": e["category"], "kind": e["kind"],
                         "launchTier": e["launchTier"],
                         "launchTierLabel": e["launchTierLabel"]}
                        for e in near
                    ],
                    "note": ("Candidate NPI/promo attribution only. A launch "
                             "often also clears the outgoing generation, so "
                             "confirm both sides before calling a spike "
                             "organic demand."),
                })

    # ---- doors ------------------------------------------------------------
    doors = defaultdict(lambda: {"onhand": 0, "thru": 0, "thruCur": 0,
                                 "thruPrior": 0})
    for r in records:
        key = r.get("locationFull") or r.get("locationState") or ""
        if not key:
            continue
        d = doors[key]
        d["thru"] += _sum(metric(r, "sellThroughQty"), ttm)
        d["thruCur"] += _sum(metric(r, "sellThroughQty"), cur_c)
        d["thruPrior"] += _sum(metric(r, "sellThroughQty"), prev_c)
        v, _ = onhand_of(r)
        if v > 0:
            d["onhand"] += v
    locations = sorted(
        [{"location": k, "onHandUnits": v["onhand"],
          "ttmSellThroughUnits": v["thru"],
          "sellThroughYoYPct": _yoy(v["thruCur"], v["thruPrior"]),
          "estMonthsOfSupply": _months_of_supply(v["onhand"], v["thru"])}
         for k, v in doors.items()],
        key=lambda x: -x["onHandUnits"])

    years_covered = len({int(m.split()[1]) for m in months if m.split()[-1].isdigit()})
    seasonality_reliable = any(sn["years"] >= 2 for sn in seasonality)

    return {
        "version": ANALYSIS_VERSION,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "retailer": retailer_label,
        "account": account,
        "domain": domain,
        "domainLabel": "Bikes" if domain == "B" else "Equipment",
        "months": months,
        "windows": {
            "ttm": win["ttmMonths"],
            "prior": win["priorMonths"],
            "partialExcluded": win["partialMonths"],
            "compareCurrent": win["cmpCurrentMonths"],
            "comparePrior": win["cmpPriorMonths"],
            "compareMonths": win["cmpMonths"],
            "compareIsFullYear": win["cmpIsFullYear"],
            "compareSeasonallyComparable": win["cmpSeasonallyComparable"],
            "compareLabel": win["cmpLabel"],
            "compareShortLabel": win["cmpShortLabel"],
        },
        "kpis": kpis,
        "categories": categories,
        "experienceMix": experience,
        "models": {
            "qualifyingCount": len(qualified),
            "totalActive": len(active),
            "thresholds": {
                "minTtmSellThroughUnits": MIN_TTM_SELLTHRU_UNITS,
                "minOnHandUnits": MIN_ONHAND_UNITS,
                "minTtmRevenue": MIN_TTM_REVENUE,
                "note": "A model must clear at least one threshold to be ranked.",
            },
            "winners": winners,
            "watchList": watch,
            "stagnant": stagnant[:15],
            "stagnantCount": len(stagnant),
            "scatter": scatter,
            "families": families,
            "scatterByFamily": scatter_by_family,
        },
        "inventory": inventory,
        "trend": trend,
        "seasonality": seasonality,
        "seasonalityMeta": {
            "calendarYearsCovered": years_covered,
            "reliable": seasonality_reliable,
            "note": ("Each calendar month is observed only once in this "
                     "export, so this is a single-year shape, not a "
                     "seasonal average." if not seasonality_reliable else
                     "Averages span multiple observations of each calendar "
                     "month; months flagged singleYearDriven are carried by "
                     "one outlying year."),
        },
        "npiFlags": npi_flags,
        "locations": locations if len(locations) > 1 else [],
        "onHandReporting": reporting,
        "methodology": {
            "blankVsZero": ("A blank month is preserved as null in the source "
                            "feed (not reported). For analysis of a sparse "
                            "product x month matrix it is treated as zero "
                            "activity."),
            "onHand": (
                "Available Quantity is a snapshot of stock held that month, "
                "not a running balance. Where a retailer reported that month, "
                "a blank model row means they hold none of it. Where a "
                "retailer has not reported within "
                f"{reporting['maxAgeMonths'] + 1} month(s), their stock is "
                "UNKNOWN: it is excluded from cover and listed separately "
                "rather than carried forward at its last value. On-hand is "
                "never summed across months."
                + (f" {reporting['silentRetailers']} retailer(s) are not "
                   f"currently reporting, holding "
                   f"{reporting['unknownUnits']:,} units when last seen."
                   if reporting["silentRetailers"] else "")),
            "suppressions": (
                "; ".join(
                    f"{n['model']} ({n['category']}): inventory figure "
                    f"withheld — {n['reason']}" if n["scope"] == "onHand"
                    else f"{n['model']} ({n['category']}): excluded — "
                         f"{n['reason']}"
                    for n in suppressed_notes)
                if suppressed_notes else "No data-quality suppressions in scope."),
            "commodity": (
                "Commodity consumables (tubes and CO2 canisters) are excluded "
                "from model, family, cover and inventory analysis. They are "
                "restocked on reflex rather than decided on, and they "
                "dominate unit counts without informing a decision. Their "
                "revenue remains in total revenue and is reported separately."
                if commodity else
                "No commodity consumables in scope."),
            "partialMonth": ("Partial months are excluded from every trailing "
                             "window and growth comparison, but retained on "
                             "trend charts and marked."),
            "monthsOfSupply": ("On-hand divided by the average monthly "
                               "trailing-12 sell-through. Undefined — not "
                               "infinite — where trailing sell-through is "
                               "zero."),
            "growthComparison": (
                f"Growth percentages compare the most recent "
                f"{win['cmpMonths']} complete months against the "
                f"{win['cmpMonths']} months before them — a symmetric, "
                "like-for-like window. "
                + ("This is a full 12-vs-12 year." if win["cmpIsFullYear"]
                   else f"The export is too short for a 12-vs-12 comparison, "
                        f"so growth is measured over {win['cmpMonths']} months "
                        "on each side and is NOT a year-over-year figure. "
                        "Because the two halves cover different parts of the "
                        "calendar, seasonality alone can move this number — "
                        "read it as momentum, not growth.")),
            "domainSeparation": ("Bikes and Equipment are computed and "
                                 "presented separately and are never combined "
                                 "into a single figure."),
            "npi": ("Flags are candidate attributions from the shared NPI and "
                    "promo calendar, not confirmed causes."),
        },
    }


def build_all_packs(records, months, domain, calendar=None, as_of=None,
                    progress=None):
    """Build one pack per retailer account for a domain.

    Returns (packs_by_account, index_rows). The index is the compact summary
    the dashboard loads up front; packs are fetched lazily per retailer,
    mirroring the equipment index/details pattern.
    """
    by_account = defaultdict(list)
    labels = {}
    for r in records:
        acct = r.get("account")
        if not acct:
            continue
        by_account[acct].append(r)
        labels.setdefault(acct, r.get("customer") or acct)

    packs, index = {}, []
    for n, (acct, recs) in enumerate(by_account.items(), start=1):
        pack = build_pack(recs, months, domain, labels[acct], acct,
                          calendar=calendar, as_of=as_of)
        packs[acct] = pack
        k = pack["kpis"]
        index.append({
            "account": acct,
            "retailer": labels[acct],
            "domain": domain,
            "ttmRevenue": k["ttmRevenue"],
            "revenueYoYPct": k["revenueYoYPct"],
            "ttmSellThroughUnits": k["ttmSellThroughUnits"],
            "currentOnHandUnits": k["currentOnHandUnits"],
            "estMonthsOfSupply": k["estMonthsOfSupply"],
            "activeModels": k["activeModels"],
            "excessUnits": next((b["units"] for b in pack["inventory"]["buckets"]
                                 if b["bucket"] == "Excess"), 0),
            "stagnantUnits": next((b["units"] for b in pack["inventory"]["buckets"]
                                   if b["bucket"] == "Stagnant"), 0),
        })
        if progress and n % 100 == 0:
            progress(n, len(by_account))

    index.sort(key=lambda x: -(x["ttmRevenue"] or 0))
    return packs, index


# ---------------------------------------------------------------------------
# Territory / region / country rollups
# ---------------------------------------------------------------------------

def build_distribution(records, months, as_of=None, cover_threshold=6.0,
                       risk_threshold=12.0):
    """Where a rollup's stock actually sits, by the holder's own sell-through.

    The headline months-of-supply figure is units-weighted — total on-hand
    over total sell-through — which correctly answers "how long will this
    stock last at this rate?" and reconciles to the source totals. It cannot,
    however, show DISTRIBUTION: a territory can read a healthy six months
    while most of its units sit with retailers who barely sell, offset by a
    few fast movers who are nearly out.

    This computes each retailer's own cover for the scope, then reports what
    share of the scope's units sits in each health band. It is a second,
    complementary signal — never a replacement for the headline figure, and
    deliberately not blended into it.
    """
    win = build_windows(months, as_of)
    ttm = win["ttm"]

    per_retailer = {}
    for r in records:
        acct = r.get("account")
        if not acct:
            continue
        slot = per_retailer.setdefault(acct, {
            "label": r.get("customer") or acct, "onhand": 0, "thru": 0,
        })
        series = r["metrics"].get("availableQty") or []
        v, _ = _latest_reported(series)
        if v and v > 0:
            slot["onhand"] += v
        slot["thru"] += _sum(r["metrics"].get("sellThroughQty") or [], ttm)

    holders = [v for v in per_retailer.values() if v["onhand"] > 0]
    total_units = sum(h["onhand"] for h in holders)
    if not total_units:
        return {"totalUnits": 0, "holders": 0, "bands": [], "concentration": None,
                "note": "No on-hand units to distribute."}

    bands = {"Healthy": 0, "Watch": 0, "Over a year": 0, "No sales": 0}
    band_holders = Counter()
    rows = []
    for h in holders:
        mos = _months_of_supply(h["onhand"], h["thru"])
        if mos is None:
            band = "No sales"
        elif mos > risk_threshold:
            band = "Over a year"
        elif mos > cover_threshold:
            band = "Watch"
        else:
            band = "Healthy"
        bands[band] += h["onhand"]
        band_holders[band] += 1
        rows.append({"retailer": h["label"], "onHandUnits": h["onhand"],
                     "ttmSellThroughUnits": h["thru"],
                     "estMonthsOfSupply": mos, "band": band})

    rows.sort(key=lambda x: -x["onHandUnits"])
    at_risk = bands["Over a year"] + bands["No sales"]

    # How concentrated the stock is: share held by the top fifth of holders.
    ranked = sorted(holders, key=lambda h: -h["onhand"])
    top_n = max(1, round(len(ranked) * 0.2))
    top_share = sum(h["onhand"] for h in ranked[:top_n]) / total_units

    return {
        "totalUnits": total_units,
        "holders": len(holders),
        "bands": [
            {"band": b, "units": bands[b], "holders": band_holders.get(b, 0),
             "unitSharePct": round(bands[b] / total_units * 100, 1)}
            for b in ("Healthy", "Watch", "Over a year", "No sales")
        ],
        "atRiskUnits": at_risk,
        "atRiskSharePct": round(at_risk / total_units * 100, 1),
        "top20PctHolderShare": round(top_share * 100, 1),
        "worstHolders": [r for r in rows
                         if r["band"] in ("Over a year", "No sales")][:15],
        "note": ("Share of this scope's on-hand units by the cover of the "
                 "retailer holding them. Complements the headline months-of-"
                 "supply figure — that is units-weighted and answers how long "
                 "the stock lasts overall; this shows whether it sits with "
                 "retailers who can move it."),
    }


def build_scope_packs(records, months, domain, hierarchy, calendar=None,
                      as_of=None, progress=None):
    """Build the same analysis pack for territories, regions, country, network.

    `hierarchy` maps an account number to its place in the org:
        {account: {"territoryId", "territoryLabel",
                   "regionId", "regionLabel", "country"}}

    Resolution follows the authoritative path the equipment feed already
    uses — account -> sales.json retailer -> territoryId -> roster territory
    -> regionId — so a rollup here always agrees with what the dashboard's
    own territory and region pages show.

    Every rollup runs through the same `build_pack` as a single retailer, so
    the maths cannot drift between levels. In particular months of supply is
    recomputed from SUMMED units at each level and never averaged from the
    level below: averaging a territory's retailers would understate cover for
    exactly the same reason averaging a family's sub-models does.

    Aggregating on-hand across retailers is legitimate here — it is a single
    snapshot in time, not a sum across months.
    """
    buckets = {}          # scope key -> (label, kind, [records])
    unmapped = 0

    def add(key, label, kind, rec):
        slot = buckets.setdefault(key, {"label": label, "kind": kind,
                                        "records": []})
        slot["records"].append(rec)

    for r in records:
        acct = r.get("account")
        add("network", "Network", "network", r)
        h = hierarchy.get(acct) if acct else None
        if not h:
            unmapped += 1
            continue
        if h.get("territoryId"):
            add(f"territory-{h['territoryId']}",
                h.get("territoryLabel") or h["territoryId"], "territory", r)
        if h.get("regionId"):
            add(f"region-{h['regionId']}",
                h.get("regionLabel") or h["regionId"], "region", r)
        if h.get("country"):
            add(f"country-{h['country']}", h["country"], "country", r)

    packs, index = {}, []
    for n, (key, slot) in enumerate(buckets.items(), start=1):
        pack = build_pack(slot["records"], months, domain, slot["label"], key,
                          calendar=calendar, as_of=as_of)
        pack["scopeKind"] = slot["kind"]
        pack["retailerCount"] = len({r.get("account") for r in slot["records"]
                                     if r.get("account")})
        # Only meaningful above retailer level — a single retailer has no
        # distribution across holders to describe.
        if slot["kind"] != "retailer":
            pack["distribution"] = build_distribution(slot["records"], months,
                                                      as_of=as_of)
            # Transfers only make sense inside a scope where moving stock is
            # practical. Network-wide matches would cross the continent.
            if slot["kind"] in ("territory", "region"):
                pack["transfers"] = build_transfer_candidates(
                    slot["records"], months, as_of=as_of)
        packs[key] = pack
        k = pack["kpis"]
        index.append({
            "account": key,
            "retailer": slot["label"],
            "scopeKind": slot["kind"],
            "domain": domain,
            "retailerCount": pack["retailerCount"],
            "ttmRevenue": k["ttmRevenue"],
            "revenueYoYPct": k["revenueYoYPct"],
            "ttmSellThroughUnits": k["ttmSellThroughUnits"],
            "currentOnHandUnits": k["currentOnHandUnits"],
            "estMonthsOfSupply": k["estMonthsOfSupply"],
            "activeModels": k["activeModels"],
            "excessUnits": next((b["units"] for b in pack["inventory"]["buckets"]
                                 if b["bucket"] == "Excess"), 0),
            "stagnantUnits": next((b["units"] for b in pack["inventory"]["buckets"]
                                   if b["bucket"] == "Stagnant"), 0),
        })
        if progress:
            progress(n, len(buckets))

    index.sort(key=lambda x: -(x["ttmRevenue"] or 0))
    return packs, index, unmapped


def hierarchy_from_files(sales_path, roster_path):
    """Build the account -> org-position map from the runtime feeds.

    Mirrors build-equipment-feed.mjs so both produce the same hierarchy from
    the same source of truth. Returns ({} , note) when the files are absent,
    so a run without them degrades to retailer-level packs rather than failing.
    """
    try:
        with open(sales_path, encoding="utf-8") as fh:
            sales = json.load(fh)
    except (OSError, ValueError) as e:
        return {}, f"sales.json unavailable ({e})"
    try:
        with open(roster_path, encoding="utf-8") as fh:
            roster = json.load(fh)
    except (OSError, ValueError) as e:
        return {}, f"roster.json unavailable ({e})"

    territories = {t["id"]: t for t in (roster.get("territories") or [])
                   if t.get("id")}
    for t in (sales.get("territories") or []):
        if t.get("id"):
            territories.setdefault(t["id"], t)
    regions = {r["id"]: r for r in (roster.get("regions") or []) if r.get("id")}

    out = {}
    for r in (sales.get("retailers") or []):
        acct = re.sub(r"\D", "", str(r.get("accountNumber") or ""))
        if not acct:
            continue
        terr = territories.get(r.get("territoryId"))
        region = regions.get(terr.get("regionId")) if terr else None
        out[acct] = {
            "territoryId": terr.get("id") if terr else None,
            "territoryLabel": (terr.get("code") or terr.get("name")) if terr else None,
            "regionId": region.get("id") if region else None,
            "regionLabel": region.get("name") if region else None,
            "country": region.get("country") if region else None,
        }
    return out, f"{len(out)} retailers mapped"


def build_transfer_candidates(records, months, as_of=None, min_units=2,
                              surplus_cover=12.0, demand_cover=3.0,
                              limit=40):
    """Same model overstocked at one retailer and running short at another.

    A rollup that only reports its own totals hides an obvious opportunity:
    within one territory the same model can be sitting for over a year at one
    door while another door is nearly out. Matching those two is a
    redistribution conversation rather than a new order.

    Matching is exact — same model, same domain, same scope — and nothing is
    proposed for a model with no demand anywhere: a unit no one is selling is
    an assortment problem, not a transfer.

    This surfaces CANDIDATES only. Real transfers depend on policy, freight,
    dating and the relationship between the two accounts, none of which is in
    this data — so the output is deliberately framed as a discussion list.
    """
    win = build_windows(months, as_of)
    ttm = win["ttm"]

    by_model = {}
    for r in records:
        acct = r.get("account")
        model = r.get("model")
        if not acct or not model:
            continue
        slot = by_model.setdefault(model, {})
        holder = slot.setdefault(acct, {
            "retailer": r.get("customer") or acct,
            "territory": r.get("territory") or "",
            "onhand": 0, "thru": 0,
        })
        v, _ = _latest_reported(r["metrics"].get("availableQty") or [])
        if v and v > 0:
            holder["onhand"] += v
        holder["thru"] += _sum(r["metrics"].get("sellThroughQty") or [], ttm)

    out = []
    for model, holders in by_model.items():
        surplus, short = [], []
        for acct, h in holders.items():
            mos = _months_of_supply(h["onhand"], h["thru"])
            if h["onhand"] >= min_units and (mos is None or mos > surplus_cover):
                surplus.append((acct, h, mos))
            elif h["thru"] > 0 and mos is not None and mos < demand_cover:
                short.append((acct, h, mos))
        # Both sides must exist. A short holder by definition has trailing
        # sell-through, so requiring one also guarantees the model has real
        # demand somewhere — a unit nobody sells is an assortment problem,
        # not a transfer.
        if not surplus or not short:
            continue
        surplus.sort(key=lambda t: -t[1]["onhand"])
        short.sort(key=lambda t: (t[2] if t[2] is not None else 99))
        movable = sum(h["onhand"] for _, h, _ in surplus)
        out.append({
            "model": model,
            "category": next((r.get("category") for r in records
                              if r.get("model") == model), ""),
            "movableUnits": movable,
            "surplusHolders": [
                {"retailer": h["retailer"], "territory": h["territory"],
                 "onHandUnits": h["onhand"], "ttmSellThroughUnits": h["thru"],
                 "estMonthsOfSupply": mos}
                for _, h, mos in surplus[:6]
            ],
            "shortHolders": [
                {"retailer": h["retailer"], "territory": h["territory"],
                 "onHandUnits": h["onhand"], "ttmSellThroughUnits": h["thru"],
                 "estMonthsOfSupply": mos}
                for _, h, mos in short[:6]
            ],
        })

    out.sort(key=lambda x: -x["movableUnits"])
    return {
        "candidates": out[:limit],
        "candidateCount": len(out),
        "thresholds": {
            "surplusOverMonths": surplus_cover,
            "demandUnderMonths": demand_cover,
            "minSurplusUnits": min_units,
        },
        "note": ("Same model carrying more than "
                 f"{surplus_cover:g} months of cover at one retailer while "
                 f"another is under {demand_cover:g} months. Candidates for "
                 "discussion only — freight, dating, policy and the account "
                 "relationship are not in this data."),
    }
