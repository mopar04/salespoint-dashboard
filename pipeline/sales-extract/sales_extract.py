"""
Data Intake Studio — sales-extract
==================================

Converts standardized Tableau wide reports (UTF-16 TSV) into the runtime JSON
feeds consumed by the Network Dashboard + PreBook.

Design rules (from Data Intake Studio CHARTER.md / DATA_CONTRACT.md):
  * Heavy parsing runs here in the script layer, never in a browser tab.
  * Bikes and Equipment are separate domains. Never merge. Mixed files are
    split by `Item Line` with the off-domain rows reported, not silently kept.
  * A blank month cell is missing/not-reported (null) — NOT zero. A reported
    `0` stays a numeric zero.
  * Total / Grand Total rows are excluded before aggregating.
  * Horizons must be one of {12, 18, 24, 36} contiguous months. Never silently
    truncate.
  * No raw import overwrites an active runtime feed. This module only ever
    writes to a staging directory; promotion is a separate, explicit step.

Pure standard library. No third-party imports, no network, no AI in the data
path — the same input always produces the same output.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime, timezone

VERSION = "sales-extract v1.1"

# ---------------------------------------------------------------------------
# Contract constants
# ---------------------------------------------------------------------------

VALID_HORIZONS = (12, 18, 24, 36)

STRUCT_COLUMNS = [
    "Terr Division",
    "Territory",
    "Customer",
    "Location State",
    "Location Full",
    "Item Line",
    "Rider Exp / Alt Prod",
    "Item Category Map",
    "Item Model",
]
N_STRUCT = len(STRUCT_COLUMNS)          # 9 structural columns
METRIC_COL = N_STRUCT                   # index 9 — the blank-header metric column
FIRST_MONTH_COL = N_STRUCT + 1          # index 10 — first month column

# Exports from November 2026 on also cover Specialized's own stores and
# e-commerce, in a Channel column. The dashboard is about independent retailers
# and earlier exports held only those, so other channels are left out (and
# counted). Without this, US totals jump by a quarter or more.
CHANNEL_COLUMN = "Channel"
IN_SCOPE_CHANNELS = {"INDEPENDENT RETAIL"}

# Source metric label -> canonical feed key
METRIC_KEYS = OrderedDict([
    ("Sell In Revenue USD", "sellInRevenueUSD"),
    ("Sell In Quantity",    "sellInQty"),
    ("Sell Through Qty",    "sellThroughQty"),
    ("Available Quantity",  "availableQty"),
])

DOMAIN_BIKE = "B"
DOMAIN_EQUIP = "E"
DOMAIN_LABEL = {DOMAIN_BIKE: "Bikes", DOMAIN_EQUIP: "Equipment"}

MONTH_NAMES = ("January February March April May June July "
               "August September October November December").split()
MONTH_INDEX = {m: i + 1 for i, m in enumerate(MONTH_NAMES)}

_TOTAL_TOKENS = {"total", "grand total"}

# Large exports (300 MB+) repeat the same identity strings across millions of
# rows. Interning keeps one copy of each instead of one per row.
_intern_cache = {}


def intern_(s):
    """Intern a string, tolerating the non-identifier values in these files."""
    try:
        return sys.intern(s)
    except TypeError:
        return s


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class ContractError(Exception):
    """Raised when an input file violates the source-data contract."""


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

def clean_path(raw: str) -> str:
    """Normalize a path pasted from Finder or dragged into Terminal.

    macOS drag-to-terminal backslash-escapes spaces and other characters;
    pasting that into a text box would otherwise fail to open.
    """
    if raw is None:
        return ""
    p = raw.strip()
    if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'":
        p = p[1:-1]
    p = re.sub(r"\\(.)", r"\1", p)          # un-escape \  \& \( etc.
    return os.path.expanduser(p.strip())


def open_source(path: str) -> io.TextIOBase:
    """Open a source export, auto-detecting UTF-16 (BOM) vs UTF-8.

    The standard is UTF-16 TSV, but we detect rather than assume so a
    re-saved file still parses instead of failing cryptically.
    """
    with open(path, "rb") as fh:
        bom = fh.read(4)
    if bom[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encoding = "utf-16"
    elif bom[:3] == b"\xef\xbb\xbf":
        encoding = "utf-8-sig"
    else:
        encoding = "utf-8"
    return open(path, "r", encoding=encoding, newline="")


_NUM_RE = re.compile(r"^-?[\d,]+(?:\.\d+)?$")


def parse_number(cell: str):
    """Parse a month cell.

    Returns None for a blank (missing / not reported) and a number for a
    reported value. This distinction is load-bearing: a blank must never
    silently become a zero.
    """
    if cell is None:
        return None
    s = cell.strip()
    if s == "":
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):   # accounting negative
        neg, s = True, s[1:-1].strip()
    s = s.replace(",", "").replace("$", "").strip()
    if s in ("", "-"):
        return None
    if not _NUM_RE.match(s):
        return None
    val = float(s)
    if neg:
        val = -val
    return int(val) if val == int(val) else val


def is_total_row(parts) -> bool:
    """True when a row is a Tableau Total / Grand Total subtotal.

    Checked across the identity columns because Tableau emits subtotals at
    several levels, not just the first row.
    """
    for idx in (0, 1, 2, 8):
        if idx < len(parts) and parts[idx].strip().lower() in _TOTAL_TOKENS:
            return True
    return False


def parse_month_label(label: str):
    """'August 2025' -> (2025, 8). Returns None when unparseable."""
    parts = label.strip().split()
    if len(parts) != 2:
        return None
    name, year = parts
    if name not in MONTH_INDEX or not year.isdigit():
        return None
    return int(year), MONTH_INDEX[name]


def months_are_contiguous(labels):
    """Verify the month columns step forward exactly one month at a time."""
    seq = [parse_month_label(m) for m in labels]
    if any(s is None for s in seq):
        bad = [m for m, s in zip(labels, seq) if s is None]
        return False, f"unparseable month header(s): {bad[:4]}"
    for prev, cur in zip(seq, seq[1:]):
        py, pm = prev
        expected = (py + 1, 1) if pm == 12 else (py, pm + 1)
        if cur != expected:
            return False, (f"non-contiguous months: {MONTH_NAMES[pm-1]} {py} "
                           f"-> {MONTH_NAMES[cur[1]-1]} {cur[0]}")
    return True, ""


def detect_meta_from_filename(path: str):
    """Best-effort horizon/domain/market hints from the filename.

    Used only to cross-check what the file itself says — the file contents
    always win. A mismatch is surfaced as a warning, never auto-corrected.
    """
    name = os.path.basename(path)
    upper = name.upper()
    horizon = None
    m = re.search(r"(\d{2})\s*MO", upper)
    if m and int(m.group(1)) in VALID_HORIZONS:
        horizon = int(m.group(1))
    domain = None
    if re.search(r"[_\s-](EQ|EQUIP\w*)[_\s.-]", upper):
        domain = DOMAIN_EQUIP
    elif re.search(r"[_\s-](BIKE|BIKES)[_\s.-]", upper):
        domain = DOMAIN_BIKE
    markets = [t for t in ("US", "CA", "MX") if re.search(rf"[_\s-]{t}[_\s.-]", upper)]
    return {"horizon": horizon, "domain": domain, "markets": markets, "filename": name}


def pull_date_from_filename(path):
    """Extract the pull date a user stamped onto the filename.

    Recognises the common shapes: `_8.18`, `_08.18.26`, `_2026-08-18`,
    `_081826`. Returns (iso_date, source_label) or (None, None).

    The export itself carries NO pull date — no header or footer metadata —
    so a stamped filename is the most trustworthy signal available.
    """
    stem = os.path.splitext(os.path.basename(path))[0]

    # ISO first: 2026-08-18 / 2026_08_18
    m = re.search(r"(20\d{2})[-_](\d{1,2})[-_](\d{1,2})", stem)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", "filename"

    # M.D.YY or M.D  (8.18.26 / 8.18)
    m = re.search(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?(?![\d.])", stem)
    if m:
        mo, d, y = m.group(1), m.group(2), m.group(3)
        mo, d = int(mo), int(d)
        if 1 <= mo <= 12 and 1 <= d <= 31:
            if y:
                y = int(y)
                y = y + 2000 if y < 100 else y
            else:
                # No year stamped: a pull can't be in the future, so a
                # "12.20" file read in January belongs to last year.
                today = datetime.now()
                y = today.year - ((mo, d) > (today.month, today.day))
            return f"{y:04d}-{mo:02d}-{d:02d}", "filename"

    # MMDDYY as a trailing token
    m = re.search(r"[_\-](\d{6})(?!\d)", stem)
    if m:
        tok = m.group(1)
        mo, d, y = int(tok[:2]), int(tok[2:4]), int(tok[4:]) + 2000
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", "filename"

    return None, None


def file_dates(path):
    """Created / modified dates for a source file, as ISO dates.

    On macOS `st_birthtime` is the true creation date; elsewhere we fall back
    to mtime. Used to corroborate — or stand in for — a filename stamp.
    """
    st = os.stat(path)
    created = getattr(st, "st_birthtime", None) or st.st_mtime
    return {
        "created": datetime.fromtimestamp(created).strftime("%Y-%m-%d"),
        "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"),
    }


def resolve_pull_date(path):
    """Best available pull date for a source file.

    Prefers an explicit filename stamp; falls back to the file's creation
    date. Always reports which was used, and flags a disagreement rather
    than hiding it.
    """
    stamped, _ = pull_date_from_filename(path)
    dates = file_dates(path)
    if stamped:
        return {"pullDate": stamped, "source": "filename",
                "fileCreated": dates["created"],
                "fileModified": dates["modified"],
                "agrees": stamped == dates["created"]}
    return {"pullDate": dates["created"], "source": "file-created",
            "fileCreated": dates["created"],
            "fileModified": dates["modified"], "agrees": None}


def account_from_customer(customer: str):
    """Extract the trailing account number: 'EXAMPLE CYCLES - 9000001' -> '9000001'.

    This is the join key to the dashboard's retailers and to the equipment
    feed's `R-<id>` scopes.
    """
    m = re.search(r"-\s*(\d+)\s*$", customer or "")
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Internal bike taxonomy
# ---------------------------------------------------------------------------
#
# The source's `Rider Exp / Alt Prod` column does not match the families Sales
# Operations actually uses. Two corrections are applied, both keyed on
# `Item Category Map` because that layer is stable while model names churn:
#
#   1. FITNESS is called ACTIVE internally.
#   2. Vado, Como and Haul are Active bikes, not Turbo. The source files them
#      under TURBO because they carry motors, but internally Turbo means the
#      performance e-bike line (Levo, Kenevo, Creo) and these are commuter and
#      utility bikes. Leaving them in Turbo overstates that family materially.
#
# The original value is always preserved on the record as `sourceFamily`, so a
# reclassification can be audited or reversed without a re-extract. Nothing is
# silently replaced.

ACTIVE_CATEGORIES = {
    # Turbo Active e-bikes: commuter and utility, not the performance line.
    "VADO", "VADO SL", "VADO EVO",
    "COMO", "COMO SL",
    "TERO", "TERO X",
    "PORTO",
    "HAUL",
    # Sequoia is Active and long discontinued. The source files it under both
    # ROAD and ACTIVE; forcing it here resolves that split one way. Expect
    # only trace volume — a material Sequoia number is worth questioning.
    "SEQUOIA",
}

FAMILY_RENAME = {"FITNESS": "ACTIVE"}

# Non-product lines: revenue that carries no bike. `BIKE FEE` under the
# `BIKES BELONG` category is an advocacy contribution — it has revenue but
# never units, cover, or on-hand, so it cannot be analysed as a product or
# restocked. It is excluded from product analysis and reported separately
# rather than dropped, so the revenue stays visible and reconcilable.
NON_PRODUCT_MODELS = {"BIKE FEE"}

# ---------------------------------------------------------------------------
# Commodity equipment
# ---------------------------------------------------------------------------
#
# Consumables that are restocked on reflex rather than decided on. They are
# real product with real revenue, unlike the fee lines above — the reason to
# hold them out is that they overwhelm every unit-based measure without
# informing a single decision. Measured on the 18-month equipment export they
# are 3.7% of revenue but 35% of units sold and 42% of units on hand, and
# nearly 60% of all ON BIKE units. Average revenue per unit sold reads $56
# with them and $83 without.
#
# Matching is by CATEGORY where the whole category is commodity, and by MODEL
# term only where it is not. Tubes are the first case: SV and PV are valve
# standards and every SV/PV record in the export sits inside the TUBE
# category, so the category alone catches all three. CO2 canisters are the
# second: they live in PUMP alongside the Air Tool floor pumps, so excluding
# that category would wrongly drop ~$230K of real pumps.
#
# Deliberately NOT a loose name search. A bare "TUBE" match also hits a carbon
# steerer tube plug, a torque tube, and tube sealant — none of which are
# commodity tubes. Category-first keeps genuine components in the analysis.
COMMODITY_CATEGORIES = {
    "TUBE",
}

COMMODITY_MODEL_TERMS = {
    "CANISTER",
}

# Both sets can be extended without editing this file by dropping a
# `commodity_rules.json` beside it:
#
#     {"categories": ["TUBE", "SEALANT"], "modelTerms": ["CANISTER"]}
#
# The file REPLACES the defaults above rather than merging, so what is in it
# is the whole rule and can be read at a glance. A malformed or unreadable
# file is ignored and the defaults stand — a typo must never silently widen
# what gets excluded from analysis.
COMMODITY_RULES_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "commodity_rules.json")


def load_commodity_rules(path: str = None):
    """Load category/model-term overrides. Returns (categories, terms, source)."""
    path = path or COMMODITY_RULES_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        cats = {str(c).strip().upper() for c in raw.get("categories", [])
                if str(c).strip()}
        terms = {str(t).strip().upper() for t in raw.get("modelTerms", [])
                 if str(t).strip()}
        if not cats and not terms:
            return set(COMMODITY_CATEGORIES), set(COMMODITY_MODEL_TERMS), "default"
        return cats, terms, path
    except (OSError, ValueError, AttributeError):
        return set(COMMODITY_CATEGORIES), set(COMMODITY_MODEL_TERMS), "default"


def is_commodity(category: str, model: str, rules=None) -> bool:
    """True when a row is a consumable held out of product analysis.

    Revenue is retained and reported separately — held out is not dropped.
    """
    cats, terms = (rules[0], rules[1]) if rules else (
        COMMODITY_CATEGORIES, COMMODITY_MODEL_TERMS)
    cat = (category or "").strip().upper()
    if cat in cats:
        return True
    mod = (model or "").strip().upper()
    return any(term in mod for term in terms)


# ---------------------------------------------------------------------------
# Data-quality overrides
# ---------------------------------------------------------------------------
#
# Governed suppression of values known to be wrong at source. A retailer's
# inventory system occasionally reports a figure that is not physically
# possible — a helmet SKU jumping from 12 units to 294,817 in one month — and
# because on-hand feeds cover and inventory health, one bad row can distort a
# whole category network-wide.
#
# This is deliberately NOT automatic. `Available Quantity` is evidence, and
# suppressing evidence requires a named approver and a stated reason, not a
# heuristic that quietly decides what looks wrong. Every suppression is
# recorded in diagnostics with its reason so any run can be explained.
#
# Scope is `onHand` by default: the defect is in inventory reporting, and the
# retailer's sell-in and sell-through are usually still valid. Use `all` only
# when the entire record is untrustworthy.
#
# File format (`data_overrides.json`, beside this module):
#
#   {"onHandSuppressions": [
#      {"account": "9000003",
#       "model": "CHAMONIX",
#       "matchModel": "startswith",
#       "scope": "onHand",
#       "reason": "294,817 units reported vs 12 the prior month",
#       "approvedBy": "Zac Weggeland", "date": "2026-08-24"}
#   ]}
#
# Every rule must name EITHER an account or a retailer, so a bad row at one
# shop can never silently remove a model network-wide. `location` narrows
# further to a single store: a chain's other branches may be reporting
# correctly, and suppressing all of them because one is broken would destroy
# good data. Where a location is given, it is matched as a substring of the
# full address, so a street name is enough.
OVERRIDES_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data_overrides.json")


# ---------------------------------------------------------------------------
# Phantom-inventory detection
# ---------------------------------------------------------------------------
#
# Finds on-hand increases that cannot be explained by anything arriving.
#
# The signal is NOT the size of the jump. A shop taking delivery of a
# container genuinely goes from 4 units to 400, and a threshold on magnitude
# alone flags every seasonal preload in the network — which trains people to
# ignore the queue. What cannot happen is inventory APPEARING WITHOUT BEING
# SHIPPED: on-hand rising materially while sell-in units and sell-in revenue
# are both zero for that month. That is a reporting fault, not a restock.
#
# Two further conditions keep the queue honest:
#
#   * Transfers between locations are real and legitimate, so a rise matched
#     by a fall in the SAME model at ANOTHER location of the same retailer is
#     not flagged. That check happens in the pipeline where all accounts are
#     visible, not here.
#   * A small absolute rise is noise — a miscount, a return, a demo bike
#     coming back on the books. `min_units` keeps those out.
#
# Nothing here suppresses anything. Detection produces a REVIEW QUEUE; a
# human decides, and the decision is recorded in data_overrides.json. This
# separation is deliberate: `Available Quantity` is evidence, and evidence is
# not discarded by a heuristic.
PHANTOM_MIN_UNITS = 50          # absolute rise below this is noise
PHANTOM_MIN_MULTIPLE = 10.0     # rise must also be this many times the prior


def detect_phantom_onhand(records, months, min_units=PHANTOM_MIN_UNITS,
                          min_multiple=PHANTOM_MIN_MULTIPLE):
    """Flag on-hand rises unexplained by sell-in. Returns candidate dicts.

    A candidate is evidence for review, never a suppression. Each carries the
    month, the before/after figures, and the sell-in that was absent, so a
    reviewer can judge it without going back to the source file.
    """
    out = []
    for r in records:
        avail = r["metrics"].get("availableQty") or []
        if not avail:
            continue
        in_q = r["metrics"].get("sellInQty") or []
        in_r = r["metrics"].get("sellInRevenueUSD") or []
        thru = r["metrics"].get("sellThroughQty") or []

        prev = None
        prev_i = None
        for i, cur in enumerate(avail):
            if cur is None:
                continue                    # not reported: no comparison
            if prev is None:
                prev, prev_i = cur, i
                continue

            rise = cur - prev
            shipped_u = _at(in_q, i)
            shipped_r = _at(in_r, i)

            # The whole test: a large rise with nothing shipped in.
            if (rise >= min_units
                    and cur >= prev * min_multiple
                    and not shipped_u
                    and not shipped_r):
                sold = _at(thru, i)
                out.append({
                    "retailer": r.get("customer"),
                    "account": r.get("account"),
                    "territory": r.get("territory"),
                    "category": r.get("category"),
                    "model": r.get("model"),
                    "family": r.get("family"),
                    "month": months[i] if i < len(months) else str(i),
                    "priorMonth": (months[prev_i] if prev_i is not None
                                   and prev_i < len(months) else None),
                    "priorOnHand": prev,
                    "onHand": cur,
                    "rise": rise,
                    "multiple": (round(cur / prev, 1) if prev
                                 else None),
                    "sellInUnits": shipped_u,
                    "sellInRevenueUSD": shipped_r,
                    "sellThroughUnits": sold,
                    "latestOnHand": _last_reported_value(avail),
                })
            prev, prev_i = cur, i
    _mark_transfers(out, records, months)
    # Worst first by unexplained rise, with probable transfers demoted: they
    # are explainable, so they should not sit above genuine faults.
    out.sort(key=lambda c: (c["possibleTransfer"], -c["rise"]))
    return out


def _mark_transfers(candidates, records, months):
    """Annotate candidates whose rise is offset by a fall elsewhere.

    Stock physically moving between locations is legitimate and must not be
    reported as a fault. A rise at one location in the same model and month,
    matched by a comparable fall at another, is the signature of a transfer.
    Flagged rather than dropped — the reviewer still sees it, just lower down.
    """
    if not candidates:
        return
    # Falls indexed by (category, model, month index).
    falls = defaultdict(list)
    idx = {m: i for i, m in enumerate(months)}
    for r in records:
        avail = r["metrics"].get("availableQty") or []
        prev = None
        for i, cur in enumerate(avail):
            if cur is None:
                continue
            if prev is not None and cur < prev:
                falls[(r.get("category"), r.get("model"), i)].append({
                    "account": r.get("account"),
                    "location": r.get("locationFull"),
                    "drop": prev - cur,
                })
            prev = cur

    for c in candidates:
        i = idx.get(c["month"])
        c["possibleTransfer"] = False
        c["transferNote"] = None
        if i is None:
            continue
        for f in falls.get((c["category"], c["model"], i), []):
            if f["account"] == c["account"]:
                continue                     # same shop: not a transfer in
            # Within half the rise is close enough — stock can move in parts.
            if f["drop"] >= c["rise"] * 0.5:
                c["possibleTransfer"] = True
                c["transferNote"] = (
                    f"{f['drop']:,} units fell at {f['location'] or f['account']} "
                    f"the same month — may be a transfer, not a fault")
                break
    return


def _at(series, i):
    """Value at index i, treating missing/blank as zero."""
    if i < len(series):
        v = series[i]
        return v or 0
    return 0


def _last_reported_value(series):
    for v in reversed(series):
        if v is not None:
            return v
    return None


def find_overrides_file():
    """Where the governed suppressions live.

    They name real retailers, so they are never in git. A copy beside this
    module wins, then $SALESPOINT_OVERRIDES, then the Cowork original, so a
    run from a repo clone applies the same approved rules.
    """
    import glob

    if os.path.isfile(OVERRIDES_FILE):
        return OVERRIDES_FILE
    configured = os.environ.get("SALESPOINT_OVERRIDES")
    if configured:
        return os.path.expanduser(configured)
    hits = sorted(glob.glob(os.path.join(
        os.path.expanduser("~"), "Library", "CloudStorage", "OneDrive-*",
        "Cowork", "Data Intake Studio", "tools", "sales-extract",
        "data_overrides.json")))
    return hits[0] if hits else OVERRIDES_FILE


def load_overrides(path: str = None):
    """Load governed data-quality suppressions.

    Returns a list of normalised rules. A missing or malformed file yields no
    suppressions — failing open here is correct, because the failure mode of
    a bad parse must be "show the real data", never "silently hide rows".
    """
    path = path or find_overrides_file()
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        out = []
        for r in raw.get("onHandSuppressions", []):
            acct = str(r.get("account", "")).strip()
            retailer = str(r.get("retailer", "")).strip().upper()
            if not acct and not retailer:
                continue        # never allow an unscoped suppression
            out.append({
                "account": acct,
                "retailer": retailer,
                "location": str(r.get("location", "")).strip().upper(),
                "model": str(r.get("model", "")).strip().upper(),
                "category": str(r.get("category", "")).strip().upper(),
                "matchModel": str(r.get("matchModel", "exact")).strip().lower(),
                "scope": str(r.get("scope", "onHand")).strip(),
                "reason": str(r.get("reason", "")).strip(),
                "approvedBy": str(r.get("approvedBy", "")).strip(),
                "date": str(r.get("date", "")).strip(),
            })
        return out
    except (OSError, ValueError, AttributeError):
        return []


def match_override(rules, account, category, model,
                   customer=None, location=None):
    """Return the first matching suppression rule, or None.

    A rule matches on account or retailer name, optionally narrowed to one
    store by `location`. Passing the customer and location is what allows a
    single branch of a chain to be suppressed while its siblings are left
    alone.
    """
    if not rules:
        return None
    if not account and not customer:
        return None
    cat = (category or "").strip().upper()
    mod = (model or "").strip().upper()
    cust = (customer or "").strip().upper()
    loc = (location or "").strip().upper()
    for r in rules:
        if r["account"]:
            if r["account"] != str(account or "").strip():
                continue
        elif r["retailer"]:
            if r["retailer"] not in cust:
                continue
        else:
            continue
        # Address scoping: only suppress the branch that is actually broken.
        if r["location"]:
            if not loc or r["location"] not in loc:
                continue
        if r["category"] and r["category"] != cat:
            continue
        if r["model"]:
            how = r["matchModel"]
            if how == "startswith":
                if not mod.startswith(r["model"]):
                    continue
            elif how == "contains":
                if r["model"] not in mod:
                    continue
            elif mod != r["model"]:
                continue
        return r
    return None


def classify_family(family: str, category: str, model: str):
    """Map a source row to the internal taxonomy.

    Returns ``(family, is_non_product)``. `family` is the corrected family
    name; `is_non_product` marks fee and contribution lines that must not
    enter product analysis.
    """
    fam = (family or "").strip().upper()
    cat = (category or "").strip().upper()
    mod = (model or "").strip().upper()

    if mod in NON_PRODUCT_MODELS:
        return fam or "UNSPECIFIED", True

    if cat in ACTIVE_CATEGORIES:
        return "ACTIVE", False

    return FAMILY_RENAME.get(fam, fam or "UNSPECIFIED"), False


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

def column_order(cols):
    """Source positions of the contract columns, or None for the plain layout.

    Since November 2026 the exports carry extra columns (Channel, Terr Region,
    Location City) between the ones we use. When every contract column is
    present by name, rows are put back in contract order; extra columns are
    dropped. Returns (positions, first_month, channel) with positions covering
    the nine structural columns plus the blank metric column, and channel the
    position of the Channel column or None.
    """
    names = [c.strip().lstrip("\ufeff") for c in cols]
    if names[:N_STRUCT] == STRUCT_COLUMNS:
        return None
    if any(names.count(c) != 1 for c in STRUCT_COLUMNS) or "" not in names:
        return None                       # unknown layout: read_header reports it
    metric = names.index("")
    positions = [names.index(c) for c in STRUCT_COLUMNS]
    if max(positions) > metric:
        return None
    channel = names.index(CHANNEL_COLUMN) if CHANNEL_COLUMN in names else None
    return positions + [metric], metric + 1, channel


def contract_row(parts, order):
    """Reorder one split row (or header) to the contract layout."""
    if order is None:
        return parts
    positions, first_month, _ = order
    if len(parts) < first_month:
        return []                         # short row: counted and skipped
    return [parts[i] for i in positions] + parts[first_month:]


def other_channel(parts, order):
    """The channel of a source row when it is out of scope, else None."""
    if order is None or order[2] is None or len(parts) <= order[2]:
        return None
    channel = parts[order[2]].strip().upper()
    return None if channel in IN_SCOPE_CHANNELS else channel or "(blank)"


def read_order(path: str):
    """Column order of an export, for contract_row()."""
    with open_source(path) as fh:
        return column_order(fh.readline().rstrip("\r\n").split("\t"))


def read_header(path: str):
    """Read + validate the header row. Returns (months, warnings)."""
    with open_source(path) as fh:
        line = fh.readline()
    if not line:
        raise ContractError("File is empty.")
    cols = line.rstrip("\r\n").split("\t")
    cols = contract_row(cols, column_order(cols))
    if len(cols) < FIRST_MONTH_COL + 1:
        raise ContractError(
            f"Expected at least {FIRST_MONTH_COL + 1} tab-separated columns, "
            f"found {len(cols)}. Is this a UTF-16 tab-delimited export?")

    warnings = []
    for i, expected in enumerate(STRUCT_COLUMNS):
        actual = cols[i].strip().lstrip("\ufeff")
        if actual != expected:
            warnings.append(f"column {i} header is {actual!r}, expected {expected!r}")

    if cols[METRIC_COL].strip() != "":
        warnings.append(
            f"column {METRIC_COL} should be the blank metric header, "
            f"found {cols[METRIC_COL]!r}")

    months = [c.strip() for c in cols[FIRST_MONTH_COL:]]
    months = [m for m in months if m != ""]
    if len(months) not in VALID_HORIZONS:
        raise ContractError(
            f"Horizon is {len(months)} months; contract allows only "
            f"{VALID_HORIZONS}. Refusing to continue — never silently truncate.")

    ok, why = months_are_contiguous(months)
    if not ok:
        raise ContractError(f"Month columns must be contiguous. {why}")

    return months, warnings


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def extract(path: str, domain: str, progress=None,
            commodity_rules_path=None, overrides_path=None):
    """Parse a source export into per-identity records for one domain.

    Rows are grouped by their 9-column identity; the 4 metric rows for that
    identity collapse into one record with parallel month arrays.

    Returns (records, diagnostics).
    """
    if domain not in (DOMAIN_BIKE, DOMAIN_EQUIP):
        raise ValueError(f"domain must be {DOMAIN_BIKE!r} or {DOMAIN_EQUIP!r}")

    months, header_warnings = read_header(path)
    n = len(months)
    file_meta = detect_meta_from_filename(path)

    records = OrderedDict()
    # Loaded once per extract: the file is read at most one time, never
    # per row, and the resolved rule is recorded in diagnostics so a run can
    # always be traced back to the rules that produced it.
    # Config paths are injectable so a caller — a test, or a run against an
    # alternate rule set — is never coupled to whatever happens to sit beside
    # this module. Defaults to the files next to it.
    _rules = load_commodity_rules(commodity_rules_path)
    _overrides = load_overrides(overrides_path)

    diag = {
        "rowsRead": 0,
        "totalRowsSkipped": 0,
        "shortRowsSkipped": 0,
        "offDomainRowsSkipped": 0,
        "offDomainBreakdown": Counter(),
        "otherChannelRows": Counter(),
        "unknownMetricRowsSkipped": 0,
        "unknownMetrics": Counter(),
        "blankCells": 0,
        "reportedZeroCells": 0,
        "valueCells": 0,
        "negativeCells": 0,
        "customersMissingAccount": Counter(),
        "markets": Counter(),
        "territories": Counter(),
        "categories": Counter(),
        "familyReclassified": Counter(),
        "nonProductRows": Counter(),
        "commodityRows": Counter(),
        "suppressedRows": [],
        "overrideRuleCount": len(_overrides),
        "commodityRulesSource": _rules[2],
        "commodityCategories": sorted(_rules[0]),
        "commodityModelTerms": sorted(_rules[1]),
    }

    order = read_order(path)
    with open_source(path) as fh:
        fh.readline()  # header
        for lineno, line in enumerate(fh, start=2):
            if not line.strip():
                continue
            source = line.rstrip("\r\n").split("\t")
            parts = contract_row(source, order)
            diag["rowsRead"] += 1
            if progress and diag["rowsRead"] % 25000 == 0:
                progress(diag["rowsRead"])

            if len(parts) < FIRST_MONTH_COL:
                diag["shortRowsSkipped"] += 1
                continue
            if is_total_row(parts):
                diag["totalRowsSkipped"] += 1
                continue
            channel = other_channel(source, order)
            if channel:
                diag["otherChannelRows"][channel] += 1
                continue

            line_code = parts[5].strip()
            if line_code != domain:
                diag["offDomainRowsSkipped"] += 1
                diag["offDomainBreakdown"][
                    f"{line_code or '(blank)'} | {parts[7].strip()} | {parts[8].strip()}"] += 1
                continue

            metric_label = parts[METRIC_COL].strip()
            key = METRIC_KEYS.get(metric_label)
            if key is None:
                diag["unknownMetricRowsSkipped"] += 1
                diag["unknownMetrics"][metric_label] += 1
                continue

            # sys.intern collapses the millions of repeated identity strings
            # (a retailer name recurs on every one of its rows) down to one
            # shared object each. On a 325 MB export this is a large win.
            identity = (
                intern_(parts[0].strip()), intern_(parts[1].strip()),
                intern_(parts[2].strip()), intern_(parts[3].strip()),
                intern_(parts[4].strip()), intern_(parts[6].strip()),
                intern_(parts[7].strip()), intern_(parts[8].strip()),
            )
            rec = records.get(identity)
            if rec is None:
                customer = identity[2]
                account = account_from_customer(customer)
                if account is None:
                    diag["customersMissingAccount"][customer] += 1
                source_family = identity[5]  # Rider Exp / Alt Prod
                family, non_product = classify_family(
                    source_family, identity[6], identity[7])
                commodity = is_commodity(identity[6], identity[7], _rules)
                override = match_override(_overrides, account,
                                          identity[6], identity[7],
                                          customer=customer,
                                          location=identity[4])
                rec = {
                    "market": identity[0],
                    "territory": identity[1],
                    "customer": customer,
                    "account": account,
                    "locationState": identity[3],
                    "locationFull": identity[4],
                    "family": family,           # internal taxonomy
                    "sourceFamily": source_family,
                    "nonProduct": non_product,
                    "commodity": commodity,
                    "suppressed": override["scope"] if override else None,
                    "suppressReason": override["reason"] if override else None,
                    "category": identity[6],    # Item Category Map
                    "model": identity[7],       # Item Model
                    "metrics": {},
                }
                records[identity] = rec
                diag["markets"][rec["market"]] += 1
                diag["territories"][rec["territory"]] += 1
                diag["categories"][rec["category"]] += 1
                if family != source_family:
                    diag["familyReclassified"][
                        f"{source_family} -> {family}"] += 1
                if non_product:
                    diag["nonProductRows"][identity[7]] += 1
                if commodity:
                    diag["commodityRows"][f"{identity[6]} / {identity[7]}"] += 1
                if override:
                    diag["suppressedRows"].append({
                        "retailer": customer,
                        "account": account,
                        "location": identity[4],
                        "category": identity[6],
                        "model": identity[7],
                        "scope": override["scope"],
                        "reason": override["reason"],
                        "approvedBy": override["approvedBy"],
                        "date": override["date"],
                    })

            cells = parts[FIRST_MONTH_COL:FIRST_MONTH_COL + n]
            if len(cells) < n:
                cells = cells + [""] * (n - len(cells))
            series = []
            for c in cells:
                v = parse_number(c)
                if v is None:
                    diag["blankCells"] += 1
                else:
                    diag["valueCells"] += 1
                    if v == 0:
                        diag["reportedZeroCells"] += 1
                    elif v < 0:
                        diag["negativeCells"] += 1
                series.append(v)

            if key in rec["metrics"]:
                # Same identity + metric appearing twice: sum, preserving nulls.
                prev = rec["metrics"][key]
                merged = []
                for a, b in zip(prev, series):
                    if a is None and b is None:
                        merged.append(None)
                    else:
                        merged.append((a or 0) + (b or 0))
                rec["metrics"][key] = merged
            else:
                rec["metrics"][key] = series

    out = list(records.values())

    diag["months"] = months
    diag["monthCount"] = n
    diag["domain"] = domain
    diag["domainLabel"] = DOMAIN_LABEL[domain]
    diag["recordCount"] = len(out)
    diag["headerWarnings"] = header_warnings
    diag["fileMeta"] = file_meta
    diag["sourceFile"] = os.path.basename(path)
    diag["generatedAt"] = datetime.now(timezone.utc).isoformat()
    diag["tool"] = VERSION

    # Cross-check filename hints against file contents (never auto-correct).
    if file_meta["horizon"] and file_meta["horizon"] != n:
        diag["headerWarnings"].append(
            f"filename says {file_meta['horizon']}mo but the file contains "
            f"{n} month columns — trusting the file")
    if file_meta["domain"] and file_meta["domain"] != domain:
        diag["headerWarnings"].append(
            f"filename looks like {DOMAIN_LABEL.get(file_meta['domain'])} but "
            f"you selected {DOMAIN_LABEL[domain]} — verify this is intended")

    # Records missing any metric (incomplete identity blocks).
    incomplete = [r for r in out if len(r["metrics"]) != len(METRIC_KEYS)]
    diag["incompleteRecords"] = len(incomplete)
    diag["incompleteSamples"] = [
        {"customer": r["customer"], "model": r["model"],
         "present": sorted(r["metrics"].keys())}
        for r in incomplete[:5]
    ]

    # Totals per metric — the headline reconciliation numbers.
    totals = {}
    for mk in METRIC_KEYS.values():
        s = 0
        for r in out:
            for v in r["metrics"].get(mk, ()):
                if v:
                    s += v
        totals[mk] = round(s, 2)
    diag["metricTotals"] = totals

    # Counters -> plain dicts, trimmed for display.
    for k in ("offDomainBreakdown", "unknownMetrics", "customersMissingAccount"):
        diag[k] = dict(Counter(diag[k]).most_common(25))
    for k in ("markets", "territories", "categories"):
        diag[k] = dict(Counter(diag[k]).most_common(50))
    for k in ("familyReclassified", "nonProductRows", "otherChannelRows"):
        diag[k] = dict(Counter(diag[k]).most_common())
    diag["commodityRowCount"] = sum(Counter(diag["commodityRows"]).values())
    diag["commodityRows"] = dict(Counter(diag["commodityRows"]).most_common(30))

    # Non-product revenue is excluded from product analysis, so state the
    # amount here — excluded is not the same as missing.
    np_rev = 0.0
    for r in out:
        if r.get("nonProduct"):
            np_rev += sum(v for v in (r["metrics"].get("sellInRevenueUSD") or [])
                          if v)
    diag["nonProductRevenueUSD"] = round(np_rev, 2)

    # Same disclosure for commodity: excluded from analysis, never lost.
    c_rev = 0.0
    c_units = 0
    for r in out:
        if r.get("commodity"):
            c_rev += sum(v for v in (r["metrics"].get("sellInRevenueUSD") or [])
                         if v)
            c_units += sum(v for v in (r["metrics"].get("sellThroughQty") or [])
                           if v)
    diag["commodityRevenueUSD"] = round(c_rev, 2)
    diag["commodityUnitsSold"] = c_units

    diag["uniqueCustomers"] = len({r["customer"] for r in out})
    diag["uniqueAccounts"] = len({r["account"] for r in out if r["account"]})
    diag["uniqueModels"] = len({r["model"] for r in out})

    return out, diag


# ---------------------------------------------------------------------------
# Feed builders
# ---------------------------------------------------------------------------

def build_eqsales(records, diag):
    """Equipment records in the shape `build-equipment-feed.mjs` expects.

    That script reads `raw.meta.months` and `raw.records[]` with
    `customer`, `category`, `family`, `model`, and
    `metrics.{sellInQty,sellThroughQty,sellInRevenueUSD}`.
    """
    out_records = []
    for r in records:
        out_records.append({
            "customer": r["customer"],
            "account": r["account"],
            "market": r["market"],
            "territory": r["territory"],
            "category": r["category"],
            "family": r["family"],
            "model": r["model"],
            "metrics": {
                "sellInQty": r["metrics"].get("sellInQty", []),
                "sellThroughQty": r["metrics"].get("sellThroughQty", []),
                "sellInRevenueUSD": r["metrics"].get("sellInRevenueUSD", []),
            },
        })
    return {
        "meta": {
            "months": diag["months"],
            "domain": "E",
            "source": diag["sourceFile"],
            "generatedAt": diag["generatedAt"],
            "tool": diag["tool"],
            "markets": sorted(diag["markets"].keys()),
            "rawRecords": len(out_records),
        },
        "records": out_records,
    }


def build_bike_staging(records, diag):
    """Normalized bike records (same record shape, bikes domain).

    This is a *staged* artifact. Bike history only becomes a PY27
    recommendation or export SKU through the governed bridge, so this file
    deliberately stops short of writing `sales.json`.
    """
    out_records = []
    for r in records:
        out_records.append({
            "customer": r["customer"],
            "account": r["account"],
            "market": r["market"],
            "territory": r["territory"],
            "locationState": r["locationState"],
            "locationFull": r["locationFull"],
            "category": r["category"],
            "family": r["family"],
            "model": r["model"],
            "metrics": {
                "sellInQty": r["metrics"].get("sellInQty", []),
                "sellThroughQty": r["metrics"].get("sellThroughQty", []),
                "sellInRevenueUSD": r["metrics"].get("sellInRevenueUSD", []),
            },
        })
    return {
        "meta": {
            "months": diag["months"],
            "domain": "B",
            "source": diag["sourceFile"],
            "generatedAt": diag["generatedAt"],
            "tool": diag["tool"],
            "markets": sorted(diag["markets"].keys()),
            "rawRecords": len(out_records),
            "note": ("Staged bike history. Requires the governed legacy->PY27 "
                     "bridge before any record can become a recommendation or "
                     "export SKU."),
        },
        "records": out_records,
    }


def build_onhand(records, diag, quarantine_threshold=500):
    """Latest-month on-hand snapshot per retailer x model line.

    On-hand is a STOCK, not a flow: it persists month to month, so we take the
    latest reported month only and never sum across time. Summing across size
    variants within one model line at a single snapshot is legitimate.
    """
    months = diag["months"]
    n = len(months)
    onhand = {}
    quarantined = []
    stale = Counter()

    suppressed_out = []
    for r in records:
        # An approved suppression removes the figure from the PreBook feed as
        # well as from analysis. The generic quarantine threshold below would
        # usually catch a glitch this large anyway, but relying on that is
        # accidental: a bad figure UNDER the threshold would sail through, and
        # a suppression the reviewer explicitly approved must be honoured
        # everywhere on-hand is consumed rather than in one layer only.
        if r.get("suppressed"):
            suppressed_out.append({
                "customer": r.get("customer"), "account": r.get("account"),
                "model": r.get("model"), "category": r.get("category"),
                "location": r.get("locationFull"),
                "reason": r.get("suppressReason") or "approved suppression",
            })
            continue
        series = r["metrics"].get("availableQty")
        if not series:
            continue
        idx = None
        for i in range(n - 1, -1, -1):
            if series[i] is not None:
                idx = i
                break
        if idx is None:
            continue
        qty = series[idx]
        if not qty or qty <= 0:
            continue
        if qty > quarantine_threshold:
            quarantined.append({
                "customer": r["customer"], "account": r["account"],
                "model": r["model"], "category": r["category"],
                "qty": qty, "asOf": months[idx],
                "reason": f"single-row on-hand exceeds {quarantine_threshold}",
            })
            continue
        acct = r["account"]
        if not acct:
            continue
        bucket = onhand.setdefault(acct, {})
        entry = bucket.get(r["model"])
        if entry is None:
            bucket[r["model"]] = {"qty": qty, "asOf": months[idx], "via": "sum-to-line"}
        else:
            entry["qty"] += qty
            if months.index(entry["asOf"]) < idx:
                entry["asOf"] = months[idx]
        if idx < n - 1:
            stale[months[idx]] += 1

    pairs = sum(len(v) for v in onhand.values())
    return {
        "version": "PY27-onhand-v2",
        "domain": diag["domain"],
        "grain": "retailer-account x model-line",
        "asOfLatest": months[-1] if months else None,
        "months_detected": n,
        "source": diag["sourceFile"],
        "generatedAt": diag["generatedAt"],
        "tool": diag["tool"],
        "stats": {
            "retailers": len(onhand),
            "pairs": pairs,
            "quarantined": len(quarantined),
            "suppressed": len(suppressed_out),
            "staleAsOfCounts": dict(stale),
        },
        "quarantine": quarantined,
        "suppressed": suppressed_out,
        "onhand": onhand,
    }


# ---------------------------------------------------------------------------
# Merge across markets
# ---------------------------------------------------------------------------

def build_freshness(entries):
    """Assemble the dashboard's data-freshness stamp.

    `entries` is a list of dicts: domain, months, sourceFile, pull (from
    resolve_pull_date). Produces the header line plus the per-domain detail
    behind it.
    """
    by_domain = {}
    for e in entries:
        dom = e["domain"]
        months = e["months"]
        slot = by_domain.setdefault(dom, {
            "domain": dom,
            "label": DOMAIN_LABEL.get(dom, dom),
            "latestMonth": None,
            "monthCount": len(months),
            "firstMonth": months[0] if months else None,
            "sources": [],
        })
        if months:
            cur = slot["latestMonth"]
            new = months[-1]
            if cur is None or _month_key(new) > _month_key(cur):
                slot["latestMonth"] = new
        slot["sources"].append({
            "file": e["sourceFile"],
            "pullDate": e["pull"]["pullDate"],
            "pullDateSource": e["pull"]["source"],
            "fileCreated": e["pull"]["fileCreated"],
            "markets": e.get("markets", []),
        })

    pulls = [s["pullDate"] for d in by_domain.values() for s in d["sources"]
             if s["pullDate"]]
    latest_pull = max(pulls) if pulls else None
    mixed_pull = len(set(pulls)) > 1

    latest_months = [d["latestMonth"] for d in by_domain.values()
                     if d["latestMonth"]]
    latest_month = (max(latest_months, key=_month_key)
                    if latest_months else None)
    mixed_month = len(set(latest_months)) > 1

    return {
        "version": "freshness-v1",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "tool": VERSION,
        "latestMonth": latest_month,
        "pullDate": latest_pull,
        "mixedPullDates": mixed_pull,
        "mixedLatestMonths": mixed_month,
        "domains": list(by_domain.values()),
    }


def _month_key(label):
    parsed = parse_month_label(label or "")
    return parsed or (0, 0)


def merge_feeds(feeds):
    """Merge per-market staged feeds (US + CA + MX) into one network feed.

    Exports arrive one market at a time but the runtime feeds are
    network-wide. Merging refuses to combine mismatched domains or horizons
    rather than producing a silently wrong blend.
    """
    feeds = [f for f in feeds if f]
    if not feeds:
        raise ContractError("Nothing to merge.")
    base = feeds[0]
    months = base["meta"]["months"]
    domain = base["meta"]["domain"]
    for f in feeds[1:]:
        if f["meta"]["months"] != months:
            raise ContractError(
                "Refusing to merge: month horizons differ.\n"
                f"  {base['meta']['source']}: {len(months)}mo "
                f"({months[0]} .. {months[-1]})\n"
                f"  {f['meta']['source']}: {len(f['meta']['months'])}mo "
                f"({f['meta']['months'][0]} .. {f['meta']['months'][-1]})")
        if f["meta"]["domain"] != domain:
            raise ContractError(
                "Refusing to merge: domains differ "
                f"({domain} vs {f['meta']['domain']}). Bikes and Equipment "
                "must never be merged.")

    seen = {}
    order = []
    collisions = 0
    for f in feeds:
        for r in f["records"]:
            k = (r.get("customer"), r.get("category"), r.get("family"), r.get("model"))
            if k in seen:
                collisions += 1
                prev = seen[k]
                for mk, series in r["metrics"].items():
                    tgt = prev["metrics"].setdefault(mk, [None] * len(months))
                    for i, v in enumerate(series):
                        if v is None and tgt[i] is None:
                            continue
                        tgt[i] = (tgt[i] or 0) + (v or 0)
            else:
                seen[k] = r
                order.append(k)

    markets = sorted({m for f in feeds for m in f["meta"].get("markets", [])})
    return {
        "meta": {
            "months": months,
            "domain": domain,
            "source": " + ".join(f["meta"]["source"] for f in feeds),
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "tool": VERSION,
            "markets": markets,
            "mergedFrom": [f["meta"]["source"] for f in feeds],
            "rawRecords": len(order),
            "identityCollisionsSummed": collisions,
        },
        "records": [seen[k] for k in order],
    }


# ---------------------------------------------------------------------------
# Reconciliation
# ---------------------------------------------------------------------------

def reconcile(new_feed, current_feed, jump_pct=25.0):
    """Diff a staged feed against the current runtime feed.

    Surfaces coverage changes and large metric swings for review before
    promotion. Returns a report; it never modifies anything.
    """
    if not current_feed:
        return {"status": "no-baseline",
                "note": "No current feed supplied — nothing to compare."}

    def totals(feed):
        acc = Counter()
        for r in feed.get("records", []):
            for mk, series in r.get("metrics", {}).items():
                acc[mk] += sum(v for v in series if v)
        return acc

    tn, tc = totals(new_feed), totals(current_feed)
    metric_rows = []
    for mk in sorted(set(tn) | set(tc)):
        old, new = tc.get(mk, 0), tn.get(mk, 0)
        delta = new - old
        pct = (delta / old * 100.0) if old else (100.0 if new else 0.0)
        metric_rows.append({
            "metric": mk, "current": round(old, 2), "new": round(new, 2),
            "delta": round(delta, 2), "pctChange": round(pct, 2),
            "flag": abs(pct) > jump_pct,
        })

    cust_new = {r.get("customer") for r in new_feed.get("records", [])}
    cust_cur = {r.get("customer") for r in current_feed.get("records", [])}
    model_new = {r.get("model") for r in new_feed.get("records", [])}
    model_cur = {r.get("model") for r in current_feed.get("records", [])}

    return {
        "status": "compared",
        "metrics": metric_rows,
        "flaggedMetrics": [m["metric"] for m in metric_rows if m["flag"]],
        "jumpThresholdPct": jump_pct,
        "coverage": {
            "customersCurrent": len(cust_cur),
            "customersNew": len(cust_new),
            "customersAdded": sorted(cust_new - cust_cur)[:50],
            "customersAddedCount": len(cust_new - cust_cur),
            "customersDropped": sorted(cust_cur - cust_new)[:50],
            "customersDroppedCount": len(cust_cur - cust_new),
            "modelsCurrent": len(model_cur),
            "modelsNew": len(model_new),
            "modelsAddedCount": len(model_new - model_cur),
            "modelsAdded": sorted(model_new - model_cur)[:50],
            "modelsDroppedCount": len(model_cur - model_new),
            "modelsDropped": sorted(model_cur - model_new)[:50],
        },
        "note": ("New product names may be valid input — novelty is not schema "
                 "failure. Dropped identities are the ones that warrant review."),
    }


# ---------------------------------------------------------------------------
# Staging I/O
# ---------------------------------------------------------------------------

def write_staged(obj, out_dir, filename, as_js_global=None):
    """Write a staged artifact. Never writes to an active runtime location.

    Feeds with a `records` list are streamed record-by-record so a 300 MB+
    export doesn't need a second full copy of the data held as one giant
    serialized string.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, filename)
    dump = json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).encode

    with open(path, "w", encoding="utf-8") as fh:
        if as_js_global:
            fh.write(f"window.{as_js_global} = ")
        if isinstance(obj, dict) and isinstance(obj.get("records"), list):
            fh.write('{"meta":')
            fh.write(dump(obj["meta"]))
            fh.write(',"records":[')
            for i, rec in enumerate(obj["records"]):
                if i:
                    fh.write(",")
                fh.write(dump(rec))
            fh.write("]}")
        else:
            fh.write(dump(obj))
        if as_js_global:
            fh.write(";\n")
    return path


# ---------------------------------------------------------------------------
# Incremental / delta support
# ---------------------------------------------------------------------------

def file_fingerprint(path, sample_bytes=1 << 20):
    """Cheap identity for a source file: size + hash of head/tail.

    Avoids re-reading 325 MB to recognise a file already processed. Head+tail
    sampling catches the realistic change cases (appended months, edited rows)
    without a full-file digest.
    """
    size = os.path.getsize(path)
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(path, "rb") as fh:
        h.update(fh.read(sample_bytes))
        if size > sample_bytes * 2:
            fh.seek(-sample_bytes, os.SEEK_END)
            h.update(fh.read(sample_bytes))
    return {"size": size, "digest": h.hexdigest()[:32],
            "name": os.path.basename(path)}


def history_stability(new_feed, current_feed, tolerance=0.0):
    """Verify that months present in BOTH feeds did not change.

    Closed history should be immutable: a month already reported shouldn't
    move on a later pull. When it does, it means a restatement, a changed
    report filter, or a bad export — all of which need a human, not a silent
    overwrite. This is the check that makes a 325 MB re-pull safe to trust
    even though only the newest months are genuinely new.
    """
    if not current_feed:
        return {"status": "no-baseline"}

    new_months = new_feed["meta"]["months"]
    cur_months = current_feed["meta"]["months"]
    overlap = [m for m in new_months if m in cur_months]
    if not overlap:
        return {"status": "no-overlap",
                "note": "No months in common — cannot check history stability."}

    ni = {m: new_months.index(m) for m in overlap}
    ci = {m: cur_months.index(m) for m in overlap}

    def key(r):
        return (r.get("customer"), r.get("category"), r.get("family"),
                r.get("model"))

    def aggregate(feed, index):
        """Collapse duplicate identities by summing, before comparing.

        A model line can appear on several rows (size / spec variants). Keying
        a dict on identity would silently keep only the last of those and
        report every sibling as 'changed'. Summing first compares like with
        like.
        """
        acc = {}
        for r in feed.get("records", []):
            k = key(r)
            slot = acc.setdefault(k, {})
            for mk, series in r.get("metrics", {}).items():
                tgt = slot.setdefault(mk, {})
                for month, pos in index.items():
                    if pos >= len(series):
                        continue
                    v = series[pos]
                    if v is None:
                        tgt.setdefault(month, None)
                    else:
                        tgt[month] = (tgt.get(month) or 0) + v
        return acc

    new_agg = aggregate(new_feed, ni)
    cur_agg = aggregate(current_feed, ci)

    changes = []
    checked = 0
    for k, metrics in new_agg.items():
        base = cur_agg.get(k)
        if base is None:
            continue
        for mk, months_map in metrics.items():
            bmap = base.get(mk)
            if bmap is None:
                continue
            for m, nv in months_map.items():
                if m not in bmap:
                    continue
                ov = bmap[m]
                checked += 1
                if nv is None and ov is None:
                    continue
                if abs((nv or 0) - (ov or 0)) > tolerance:
                    changes.append({
                        "customer": k[0], "model": k[3],
                        "metric": mk, "month": m,
                        "was": ov, "now": nv,
                        "delta": round((nv or 0) - (ov or 0), 2),
                    })

    by_month = Counter(c["month"] for c in changes)
    by_metric = Counter(c["metric"] for c in changes)
    newest = new_months[-1] if new_months else None
    return {
        "status": "checked",
        "overlapMonths": overlap,
        "cellsChecked": checked,
        "changedCells": len(changes),
        "changedByMonth": dict(by_month.most_common()),
        "changedByMetric": dict(by_metric),
        "samples": changes[:50],
        "newMonths": [m for m in new_months if m not in cur_months],
        "note": ("Closed months should not move between pulls. Changes here "
                 "are restatements or an export problem — review before "
                 "promoting. On-hand (availableQty) is the expected exception: "
                 "it is a live snapshot, not a closed ledger."),
        "newestMonth": newest,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli():
    import argparse
    ap = argparse.ArgumentParser(
        description="sales-extract — convert a standardized UTF-16 TSV export "
                    "into staged runtime JSON feeds.")
    ap.add_argument("source", help="path to the export (.csv, UTF-16 TSV)")
    ap.add_argument("--domain", choices=["B", "E"], required=True,
                    help="B = Bikes, E = Equipment")
    ap.add_argument("--out", default="./staged", help="staging output directory")
    ap.add_argument("--onhand-threshold", type=int, default=500)
    args = ap.parse_args()

    src = clean_path(args.source)
    records, diag = extract(src, args.domain)

    print(f"{diag['domainLabel']}: {diag['recordCount']:,} records / "
          f"{diag['monthCount']} months "
          f"({diag['months'][0]} .. {diag['months'][-1]})")
    print(f"  off-domain rows skipped : {diag['offDomainRowsSkipped']:,}")
    print(f"  total rows skipped      : {diag['totalRowsSkipped']:,}")
    print(f"  blank cells (null)      : {diag['blankCells']:,}")
    print(f"  reported zero cells     : {diag['reportedZeroCells']:,}")

    stem = "eqsales" if args.domain == DOMAIN_EQUIP else "bikesales"
    feed = (build_eqsales(records, diag) if args.domain == DOMAIN_EQUIP
            else build_bike_staging(records, diag))
    paths = [write_staged(feed, args.out, f"{stem}.json"),
             write_staged(build_onhand(records, diag, args.onhand_threshold),
                          args.out, f"onhand_{stem}.json"),
             write_staged(diag, args.out, f"diagnostics_{stem}.json")]
    for p in paths:
        print("  wrote", p)


if __name__ == "__main__":
    _cli()
