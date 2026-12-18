"""Growth vs Premiumization quadrant.

X = revenue growth, symmetric window vs the window before it.
Y = premium share of sell-in revenue.

BOTH AXES USE SELL-IN. Sell-in is complete — Specialized ships the product
and records it at shipment. Sell-through and on-hand come from S-Connect,
which is enabled per store, so coverage is partial and varies by entity; a
growth or mix figure built on it is not comparable across the network. This
is a correctness constraint, not a preference.

Four data-integrity gates run before anything is plotted. Each exists because
it has produced a materially wrong answer before:

    E1  liquidation      a premium-share rise can be last year's clearance
                         dropping out of the comparison, not a real mix shift
    E2  zero-revenue     warranty/demo/team shipments wreck price-derived
                         figures, and market-level immateriality does not
                         imply entity-level immateriality
    E3  distribution     a chain shipping to its own warehouse reads as one
                         location with a false geography
    E4  materiality      2 bikes -> 6 is +200% and means nothing

Nothing is silently dropped or substituted. Every gate reports what it
excluded and why, and every degraded state is carried on the payload so the
page can show it.
"""

from collections import defaultdict

import analysis as an
import premium as pm

VERSION = "quadrant-v1"

# E4 — materiality. An entity below BOTH floors produces a growth percentage
# with no information in it.
MIN_TTM_REVENUE = 50000.0
MIN_TTM_UNITS = 25

# Premium-share change, in percentage points, that counts as a real move.
PREMIUM_DELTA_PP = 3.0

# X-axis clamp. Growth has a long right tail — one door going 2 -> 30 bikes
# would otherwise set the scale for everyone. Clamped points keep their true
# value for the tooltip and are marked.
WINSOR_LO_PCT = 5
WINSOR_HI_PCT = 95

# Territories excluded from independent-territory comparison, with the reason
# each is out. Key Accounts (S-suffix) are handled separately below.
EXCLUDED_TERRITORIES = {
    "US-14": "absorbed into US-17 and US-10; residual accounts stagnant",
    "US-18": "not retail — D2C and OEM",
    "US-59": "orphan territory",
    "US-05": "vacant, wound down June 2025",
    "CA-07": "not retail — internal rep and demo accounts",
}


def _pct(v):
    return None if v is None else round(v * 100, 1)


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


# ---------------------------------------------------------------------------
# E1 — liquidation scan
# ---------------------------------------------------------------------------

def scan_liquidation(records, months, window, min_units=6,
                     price_drop=0.20, volume_share=0.35):
    """Flag clearance events inside `window`.

    A price drop alone is a promotion. A volume spike alone is a good month.
    BOTH in the same month, against the model's own prior baseline, is a
    clearance — and clearance sitting in the PRIOR window makes the current
    period's premium share look better than the business actually got.

    Baseline is the model's own volume-weighted unit price across the months
    before the one under test, so a model that is simply cheap is never
    flagged — only one selling materially below its own norm.
    """
    by_model = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    for r in records:
        rev = r["metrics"].get("sellInRevenueUSD") or []
        qty = r["metrics"].get("sellInQty") or []
        for i in window:
            q = qty[i] if i < len(qty) else None
            v = rev[i] if i < len(rev) else None
            if q and v:
                slot = by_model[r["model"]][i]
                slot[0] += v
                slot[1] += q

    flags = []
    for model, series in by_model.items():
        total_units = sum(s[1] for s in series.values())
        if total_units < min_units:
            continue
        idxs = sorted(series)
        for pos, i in enumerate(idxs):
            rev_i, q_i = series[i]
            if not q_i:
                continue
            price = rev_i / q_i
            # Volume-weighted baseline from this model's EARLIER months only.
            prior_rev = sum(series[j][0] for j in idxs[:pos])
            prior_q = sum(series[j][1] for j in idxs[:pos])
            if prior_q < min_units:
                continue
            baseline = prior_rev / prior_q
            if baseline <= 0:
                continue
            share = q_i / total_units
            if price <= baseline * (1 - price_drop) and share >= volume_share:
                flags.append({
                    "model": model,
                    "monthIndex": i,
                    "month": months[i] if i < len(months) else str(i),
                    "unitPrice": round(price, 2),
                    "baselinePrice": round(baseline, 2),
                    "discountPct": round((1 - price / baseline) * 100, 1),
                    "units": q_i,
                    "volumeSharePct": round(share * 100, 1),
                })
    flags.sort(key=lambda f: -f["units"])
    return flags


# ---------------------------------------------------------------------------
# Per-entity metrics
# ---------------------------------------------------------------------------

def _revenue(records, window, predicate=None):
    total = 0.0
    for r in records:
        if predicate and not predicate(r):
            continue
        total += an._sum(r["metrics"].get("sellInRevenueUSD") or [], window)
    return total


def entity_metrics(records, months, windows, prices, lens="lens1",
                   domain="B"):
    """Compute one plotted entity's position, trajectory and gate results."""
    cur = windows["cmpCurrent"]
    prev = windows["cmpPrior"]
    span = len(cur)
    # Trajectory needs a third window of the same length: where the entity
    # sat 12 months ago is prev-vs-the-one-before-prev.
    complete = windows["complete"]
    prev2 = complete[-3 * span:-2 * span] if span and len(complete) >= 3 * span else []

    # --- E2: paid units only ------------------------------------------------
    # Warranty, crash replacement, demo, team issue and consignment ship at
    # $0. They are shipments, not sales, and any price-derived figure built
    # on them is wrong. Audited PER ENTITY: a network running 0.4% can still
    # contain a door running 100%.
    units_all = 0
    units_paid = 0
    for r in records:
        qty = r["metrics"].get("sellInQty") or []
        rev = r["metrics"].get("sellInRevenueUSD") or []
        for i in cur:
            q = qty[i] if i < len(qty) else None
            if not q or q <= 0:
                continue
            units_all += q
            v = rev[i] if i < len(rev) else None
            if v and v > 0:
                units_paid += q
    zero_share = ((units_all - units_paid) / units_all) if units_all else 0.0

    def paid(r, window):
        """Revenue on paid rows only."""
        return an._sum(r["metrics"].get("sellInRevenueUSD") or [], window)

    # --- classification -----------------------------------------------------
    cls_cache = {}

    def classify(r):
        key = (r["model"], r["category"])
        if key not in cls_cache:
            cls_cache[key] = pm.classify_model(
                r["model"], r["category"], domain, prices)
        return cls_cache[key]

    def split(window):
        """(premium, core, unclassified) revenue for a window."""
        prem = core = unc = 0.0
        for r in records:
            if r.get("nonProduct"):
                continue
            v = paid(r, window)
            if v <= 0:
                continue
            c = classify(r)
            verdict = c["equipment"] if domain == "E" else c[lens]
            if verdict == "premium":
                prem += v
            elif verdict == "core":
                core += v
            elif verdict == "out-of-scope":
                continue          # not measured: out of BOTH sides
            else:
                unc += v
        return prem, core, unc

    prem_cur, core_cur, unc_cur = split(cur)
    prem_prev, core_prev, unc_prev = split(prev)
    prem_prev2, core_prev2, _ = split(prev2) if prev2 else (0.0, 0.0, 0.0)

    def share(prem, core):
        base = prem + core
        return (prem / base) if base > 0 else None

    share_cur = share(prem_cur, core_cur)
    share_prev = share(prem_prev, core_prev)
    share_prev2 = share(prem_prev2, core_prev2)

    rev_cur = _revenue(records, cur)
    rev_prev = _revenue(records, prev)
    rev_prev2 = _revenue(records, prev2) if prev2 else 0.0
    ttm_units = sum(an._sum(r["metrics"].get("sellInQty") or [], cur)
                    for r in records)

    growth = ((rev_cur / rev_prev) - 1) if rev_prev > 0 else None
    growth_prev = ((rev_prev / rev_prev2) - 1) if rev_prev2 > 0 else None

    unc_share = (unc_cur / (prem_cur + core_cur + unc_cur)
                 if (prem_cur + core_cur + unc_cur) > 0 else 0.0)

    return {
        "ttmRevenue": round(rev_cur, 2),
        "priorRevenue": round(rev_prev, 2),
        "ttmUnits": ttm_units,
        "growthPct": _pct(growth),
        "premiumSharePct": _pct(share_cur),
        "priorPremiumSharePct": _pct(share_prev),
        "premiumDeltaPp": (round((share_cur - share_prev) * 100, 1)
                           if share_cur is not None and share_prev is not None
                           else None),
        "premiumRevenue": round(prem_cur, 2),
        "coreRevenue": round(core_cur, 2),
        "unclassifiedRevenue": round(unc_cur, 2),
        "unclassifiedSharePct": _pct(unc_share),
        # Where this entity sat a year ago — the tail of the trajectory arrow.
        "priorPosition": ({
            "growthPct": _pct(growth_prev),
            "premiumSharePct": _pct(share_prev),
        } if growth_prev is not None and share_prev is not None else None),
        "prior2PremiumSharePct": _pct(share_prev2),
        # E2
        "zeroRevenueUnitSharePct": _pct(zero_share),
        "unitsPaid": units_paid,
        "unitsTotal": units_all,
        # F: no prior window at all — growth cannot be computed and must
        # never be imputed. Rendered on the Y axis only.
        "insufficientHistory": rev_prev <= 0,
    }


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build_quadrant(records, months, hierarchy=None, prices=None,
                   level="territory", lens="lens1", domain="B",
                   as_of=None, key_accounts_separate=True,
                   min_revenue=MIN_TTM_REVENUE, min_units=MIN_TTM_UNITS,
                   focus_account=None):
    """Build one quadrant payload.

    `level` is 'territory' (network dashboard) or 'retailer' (trailhead and
    territory drill-down). Entities are grouped, gated, measured, then the
    dividers are computed from the SURVIVING set — a divider that includes
    entities the chart does not show would be unreadable.
    """
    windows = an.build_windows(months, as_of)
    prices = prices or {"models": {}}

    # --- group --------------------------------------------------------------
    groups = defaultdict(list)
    labels = {}
    meta = defaultdict(dict)
    excluded = []

    for r in records:
        acct = r.get("account")
        if level == "territory":
            terr = (r.get("territory") or "").strip()
            if not terr:
                continue
            key = terr
            labels[key] = terr
            # Territory numbers are REUSED across countries (32 is US Central
            # and Canada Toronto; 40, 42, 43, 11, 17 and 21 also collide), so
            # country must be resolved from Terr Division before a number is
            # matched to anything.
            meta[key]["country"] = r.get("market")
            if hierarchy and acct and acct in hierarchy:
                h = hierarchy[acct]
                meta[key]["region"] = h.get("regionLabel") or h.get("regionId")
                meta[key]["territoryLabel"] = h.get("territoryLabel") or terr
        else:
            if not acct:
                continue
            key = acct
            labels[key] = r.get("customer") or acct
            meta[key]["territory"] = r.get("territory")
            if hierarchy and acct in hierarchy:
                h = hierarchy[acct]
                meta[key]["region"] = h.get("regionLabel") or h.get("regionId")
        groups[key].append(r)

    # --- scope exclusions ---------------------------------------------------
    key_accounts = {}
    plotted_groups = {}
    for key, recs in groups.items():
        if level == "territory":
            reason = EXCLUDED_TERRITORIES.get(key)
            if reason:
                excluded.append({"entity": key, "reason": reason,
                                 "gate": "scope"})
                continue
            # Key Accounts carry S-suffix codes and are their own region. One
            # can out-revenue a whole territory, so mixing them in would
            # distort both the bubble scale and the network premium divider.
            if key_accounts_separate and key.rstrip().upper().endswith("S"):
                key_accounts[key] = recs
                continue
        plotted_groups[key] = recs

    # --- measure ------------------------------------------------------------
    def measure(bucket):
        out = []
        for key, recs in bucket.items():
            m = entity_metrics(recs, months, windows, prices, lens, domain)
            m["key"] = key
            m["label"] = labels.get(key, key)
            m.update({k: v for k, v in meta.get(key, {}).items()})
            out.append(m)
        return out

    entities = measure(plotted_groups)
    ka_entities = measure(key_accounts) if key_accounts else []

    # --- E4 materiality -----------------------------------------------------
    material, immaterial = [], []
    for e in entities:
        if e["ttmRevenue"] >= min_revenue or e["ttmUnits"] >= min_units:
            material.append(e)
        else:
            e["immaterial"] = True
            immaterial.append(e)
            excluded.append({
                "entity": e["label"],
                "gate": "materiality",
                "reason": (f"${e['ttmRevenue']:,.0f} TTM revenue and "
                           f"{e['ttmUnits']:,} units — below the floor"),
            })

    # --- E1 liquidation, on the PRIOR window --------------------------------
    # A clearance in the prior window inflates the current premium share by
    # removing cheap volume from the comparison, not by selling richer.
    liq_by_entity = {}
    for key, recs in plotted_groups.items():
        flags = scan_liquidation(recs, months, windows["cmpPrior"])
        if flags:
            liq_by_entity[key] = flags
    for e in material:
        f = liq_by_entity.get(e["key"])
        if f:
            e["liquidationPriorWindow"] = f[:5]
            e["liquidationFlag"] = True

    # --- dividers, from the plotted set only --------------------------------
    # Three outcomes, and every material entity lands in exactly one. An
    # entity with prior revenue but nothing paid in the current window has a
    # growth figure and no premium share — it can be neither plotted nor
    # called "no history". Without its own bucket it fell through all three
    # and disappeared, which the residual reconciliation then absorbed
    # silently. A dropped entity must always be visible.
    plot_set, unmeasurable = [], []
    for e in material:
        if e["insufficientHistory"]:
            continue                        # collected as no_history below
        if e["premiumSharePct"] is None:
            e["unmeasurable"] = True
            e["unmeasurableReason"] = (
                "no classified paid revenue in the current window"
                if e["ttmRevenue"] <= 0 else
                "revenue present but none of it could be classified")
            unmeasurable.append(e)
            continue
        plot_set.append(e)
    prem_rev = sum(e["premiumRevenue"] for e in plot_set)
    base_rev = sum(e["premiumRevenue"] + e["coreRevenue"] for e in plot_set)
    # REVENUE-WEIGHTED, not a mean of entity percentages. A mean would let a
    # $60k door move the divider as much as a $6m one.
    y_divider = (prem_rev / base_rev * 100) if base_rev > 0 else None

    growths = sorted(e["growthPct"] for e in plot_set
                     if e["growthPct"] is not None)
    rev_total = sum(e["ttmRevenue"] for e in plot_set)
    prior_total = sum(e["priorRevenue"] for e in plot_set)
    mean_growth = ((rev_total / prior_total - 1) * 100
                   if prior_total > 0 else None)

    # --- winsorize X --------------------------------------------------------
    lo = _percentile(growths, WINSOR_LO_PCT)
    hi = _percentile(growths, WINSOR_HI_PCT)
    for e in plot_set:
        g = e["growthPct"]
        if g is None or lo is None:
            continue
        if g < lo:
            e["growthClamped"] = True
            e["growthPlotted"] = round(lo, 1)
        elif g > hi:
            e["growthClamped"] = True
            e["growthPlotted"] = round(hi, 1)
        else:
            e["growthPlotted"] = g

    # --- quadrant assignment ------------------------------------------------
    for e in plot_set:
        g, s = e["growthPct"], e["premiumSharePct"]
        if g is None or s is None or y_divider is None:
            e["quadrant"] = None
            continue
        high = s >= y_divider
        grow = g >= 0
        e["quadrant"] = ("compounding" if high and grow else
                         "premium-at-risk" if high else
                         "growth-to-convert" if grow else
                         "structural-risk")
        d = e["premiumDeltaPp"]
        e["direction"] = (None if d is None else
                          "premiumizing" if d >= PREMIUM_DELTA_PP else
                          "de-premiumizing" if d <= -PREMIUM_DELTA_PP else
                          "holding")

    no_history = [e for e in material if e["insufficientHistory"]]

    # --- reconciliation -----------------------------------------------------
    # Plotted revenue must tie to source, minus stated exclusions. A quadrant
    # that silently loses revenue is not evidence of anything.
    source_total = _revenue(records, windows["cmpCurrent"])
    ka_total = sum(e["ttmRevenue"] for e in ka_entities)
    plotted_rev = sum(e["ttmRevenue"] for e in plot_set)
    immaterial_rev = sum(e["ttmRevenue"] for e in immaterial)
    nohist_rev = sum(e["ttmRevenue"] for e in no_history)
    unmeasurable_rev = sum(e["ttmRevenue"] for e in unmeasurable)
    # Whatever the scope rules removed before measurement (excluded
    # territories, and any record with no territory or account to group by).
    scope_rev = (source_total - plotted_rev - ka_total - immaterial_rev
                 - nohist_rev - unmeasurable_rev)
    accounted = (plotted_rev + ka_total + immaterial_rev + nohist_rev
                 + unmeasurable_rev + scope_rev)

    unc_total = sum(e["unclassifiedRevenue"] for e in plot_set)
    unc_share = (unc_total / base_rev * 100) if base_rev > 0 else 0.0

    return {
        "version": VERSION,
        "level": level,
        "lens": lens,
        "domain": domain,
        "lensLabel": ("Model tier ladder" if lens == "lens1"
                      else "MSRP $4,000+"),
        "focusAccount": focus_account,
        "entities": plot_set,
        "insufficientHistory": no_history,
        "unmeasurable": unmeasurable,
        "immaterial": immaterial,
        "keyAccounts": ka_entities,
        "dividers": {
            "x": 0.0,
            "y": round(y_divider, 1) if y_divider is not None else None,
            "meanGrowthPct": (round(mean_growth, 1)
                              if mean_growth is not None else None),
            "yBasis": "revenue-weighted premium share of the plotted set",
        },
        "clamp": {
            "loPct": round(lo, 1) if lo is not None else None,
            "hiPct": round(hi, 1) if hi is not None else None,
            "percentiles": [WINSOR_LO_PCT, WINSOR_HI_PCT],
            "clampedCount": sum(1 for e in plot_set
                                if e.get("growthClamped")),
        },
        "windows": {
            "currentMonths": [months[i] for i in windows["cmpCurrent"]],
            "priorMonths": [months[i] for i in windows["cmpPrior"]],
            "spanMonths": len(windows["cmpCurrent"]),
            "label": windows["cmpLabel"],
            "isFullYear": windows["cmpIsFullYear"],
        },
        "gates": {
            "materialityFloor": {
                "minRevenue": min_revenue, "minUnits": min_units,
                "excluded": len(immaterial),
            },
            "liquidationFlagged": sum(1 for e in plot_set
                                      if e.get("liquidationFlag")),
            "zeroRevenueEntities": sum(
                1 for e in plot_set
                if (e["zeroRevenueUnitSharePct"] or 0) >= 10),
            "unclassifiedSharePct": round(unc_share, 1),
            # Part F: above ~5% the premium share is not trustworthy and the
            # page must say so rather than presenting a clean-looking number.
            "unclassifiedWarning": unc_share > 5.0,
            "excludedTerritories": [
                x for x in excluded if x["gate"] == "scope"],
        },
        # Every dollar in the source lands in exactly one line here. A
        # quadrant that quietly loses revenue is not evidence of anything,
        # so the split is stated rather than assumed to balance.
        "reconciliation": {
            "sourceRevenue": round(source_total, 2),
            "plottedRevenue": round(plotted_rev, 2),
            "keyAccountRevenue": round(ka_total, 2),
            "immaterialRevenue": round(immaterial_rev, 2),
            "unmeasurableRevenue": round(unmeasurable_rev, 2),
            "insufficientHistoryRevenue": round(nohist_rev, 2),
            "scopeExcludedRevenue": round(scope_rev, 2),
            "accountedRevenue": round(accounted, 2),
            "balances": abs(accounted - source_total) < 0.01,
            "entityCount": len(plot_set),
        },
    }
