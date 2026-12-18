"""Premium classification for the Growth vs Premiumization quadrant.

Two lenses, both computed, never blended:

  Lens 1 — MODEL TIER LADDER (the market lens, default)
      Sport/Alloy/Base < Comp Alloy < Comp (= Comp Carbon)
          < Expert < Pro (aka S-Level) < S-Works
      PREMIUM = Expert and above, PLUS all Turbo e-bikes at any tier.

  Lens 2 — MSRP >= $4,000 (the Tailwind program lens)

The governing naming rule: ALLOY IS ALWAYS STATED EXPLICITLY IN THE MODEL
NAME; CARBON IS IMPLIED WHEN ALLOY IS ABSENT. So `Comp` is carbon and sits a
rung above `Comp Alloy` / `E5 Comp` / `Elite Alloy`. Classification therefore
reads the model string structurally — a plain `contains "COMP"` match gets
this exactly backwards on the alloy variants.

Where the price list supplies `Ebike?` and `SW?` flags those are AUTHORITATIVE
and beat any string parse. They are supplier data; the string is inference.

Equipment is classified separately and NEVER merged into the bike premium
figure. Its rules are its own (Roval / S-Works / tyres over $60) and are
scoped to the categories retailer performance is actually benchmarked on.

Nothing here silently guesses. Every model resolves to one of:
    "premium" | "core" | "unclassified"
and the unclassified share of revenue is reported so a caller can judge
whether the ratio is trustworthy.
"""

import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict

VERSION = "premium-v1"

# ---------------------------------------------------------------------------
# Bike tier ladder
# ---------------------------------------------------------------------------

TIER_ORDER = [
    "SPORT/ALLOY",      # Sport, Base, Alloy, E5, Elite Alloy
    "COMP ALLOY",
    "COMP",             # carbon, by the naming rule
    "EXPERT",
    "PRO",              # aka S-Level
    "S-WORKS",
]
TIER_RANK = {t: i for i, t in enumerate(TIER_ORDER)}

# Expert and above.
PREMIUM_TIER_FLOOR = TIER_RANK["EXPERT"]

# Turbo e-bike families. Premium at ANY tier — a Vado 3.0 is still a Turbo.
# The price list's `Ebike?` flag is preferred where available; this set is the
# fallback for models absent from the list.
TURBO_FAMILIES = {
    "LEVO", "VADO", "COMO", "TERO", "KENEVO", "CREO", "PORTO", "HAUL",
}

# Families whose tier is expressed as a NUMBER rather than a ladder word
# (Sirrus X 3.0, Roll 2.0, Riprock 24, Status 170). Confirmed by Sales Ops:
# all Sirrus and Roll are standard. These are CONFIDENTLY CORE — they are not
# unparseable, they are simply not premium, and they must stay in the
# denominator or premium share inflates for every fitness-heavy door.
NUMERIC_TIER_FAMILIES = {
    "SIRRUS", "SIRRUS X", "ROLL", "RIPROCK", "STATUS", "HOTWALK", "HOTROCK",
    "JETT", "ALIBI", "CROSSROADS", "CROSSTRAIL", "EXPEDITION", "SOURCE",
    "DAILY", "WORK", "LIVE", "MYKA", "P SERIES", "FATBOY", "CHISEL",
}

_SW = re.compile(r"\bS-?WORKS\b|\bSW\b")
_PRO = re.compile(r"\bPRO\b|\bS-?LEVEL\b")
_EXPERT = re.compile(r"\bEXPERT\b")
_COMP = re.compile(r"\bCOMP\b")
_ALLOY = re.compile(r"\bALLOY\b|\bE5\b|\bELITE\b")
_BASE = re.compile(r"\bSPORT\b|\bBASE\b")


def _norm(s):
    return f" {(s or '').strip().upper()} "


def classify_tier(model, category="", ebike_flag=None, sw_flag=None):
    """Return (tier, is_turbo). `tier` is a TIER_ORDER member or None.

    `ebike_flag` / `sw_flag` are the price list's `Ebike?` / `SW?` values
    ('Y'/'N') and take precedence over the model string when supplied.
    """
    m = _norm(model)
    cat = (category or "").strip().upper()

    is_turbo = (ebike_flag == "Y") if ebike_flag in ("Y", "N") else (
        cat in TURBO_FAMILIES or any(f" {t} " in m for t in TURBO_FAMILIES))

    if sw_flag == "Y" or _SW.search(m):
        return "S-WORKS", is_turbo
    if _PRO.search(m):
        return "PRO", is_turbo
    if _EXPERT.search(m):
        return "EXPERT", is_turbo
    if _COMP.search(m):
        # The naming rule: alloy stated explicitly, carbon implied.
        return ("COMP ALLOY" if _ALLOY.search(m) else "COMP"), is_turbo
    if _ALLOY.search(m) or _BASE.search(m):
        return "SPORT/ALLOY", is_turbo
    # A numeric-tier family is a known ladder expressed in numbers.
    if cat in NUMERIC_TIER_FAMILIES or any(
            f" {fam} " in m for fam in NUMERIC_TIER_FAMILIES):
        return "SPORT/ALLOY", is_turbo
    return None, is_turbo


def lens1(model, category="", ebike_flag=None, sw_flag=None):
    """Model tier ladder. Returns 'premium' | 'core' | 'unclassified'."""
    tier, is_turbo = classify_tier(model, category, ebike_flag, sw_flag)
    if is_turbo:
        return "premium"                    # Turbo at any tier
    if tier is None:
        return "unclassified"
    return "premium" if TIER_RANK[tier] >= PREMIUM_TIER_FLOOR else "core"


MSRP_PREMIUM_FLOOR = 4000.0


def lens2(msrp):
    """MSRP band. Returns 'premium' | 'core' | 'unclassified'.

    Undefined without a price — never fall back to Lens 1 under a Lens 2
    label, which would make the headline figure ambiguous about its source.
    """
    if msrp is None or msrp <= 0:
        return "unclassified"
    return "premium" if msrp >= MSRP_PREMIUM_FLOOR else "core"


# ---------------------------------------------------------------------------
# Equipment
# ---------------------------------------------------------------------------
#
# Scoped to what retailer performance is actually benchmarked on. Tailwind
# judges doors on saddles, shoes, helmets and Roval component floorshare, so
# those plus tyres are the measured set. Cages, gloves, pumps, lights and
# bottles are peripherals: real revenue, but not what a retailer is assessed
# against, and including them would dilute the signal with items nobody is
# having a conversation about.
EQ_BENCHMARK_CATEGORIES = {
    "HELMET", "SHOE", "TIRE", "SADDLE", "ROVAL WHEELS", "ROVAL COMPONENTS",
}

EQ_TIRE_PREMIUM_FLOOR = 60.0


def classify_equipment(category, model, description="", msrp=None,
                       sw_flag=None):
    """Premium equipment within the benchmark set.

    Returns 'premium' | 'core' | 'out-of-scope'. Out-of-scope categories are
    excluded from BOTH sides of the ratio — they are not being measured, so
    counting them either way would misstate the share.
    """
    cat = (category or "").strip().upper()
    if cat not in EQ_BENCHMARK_CATEGORIES:
        return "out-of-scope"

    blob = f"{_norm(model)}{_norm(description)}{_norm(category)}"
    if "ROVAL" in blob:
        return "premium"
    if sw_flag == "Y" or _SW.search(blob):
        return "premium"
    if cat == "TIRE":
        # Undefined without a price rather than assumed core: a tyre with no
        # MSRP could sit either side of the line.
        if msrp is None or msrp <= 0:
            return "core"
        return "premium" if msrp > EQ_TIRE_PREMIUM_FLOOR else "core"
    return "core"


# ---------------------------------------------------------------------------
# Price list
# ---------------------------------------------------------------------------

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NSMAP = {"m": _NS[1:-1]}


def _read_xlsx(path):
    """Minimal xlsx reader — no pandas, returns a list of dicts."""
    z = zipfile.ZipFile(path)
    try:
        shared = [
            "".join(t.text or "" for t in si.iter(_NS + "t"))
            for si in ET.fromstring(
                z.read("xl/sharedStrings.xml")).findall("m:si", _NSMAP)
        ]
    except KeyError:
        shared = []
    sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    rows = sheet.findall(".//m:sheetData/m:row", _NSMAP)
    if not rows:
        return []

    def cell(c):
        v = c.find("m:v", _NSMAP)
        if v is None:
            t = c.find("m:is/m:t", _NSMAP)
            return t.text if t is not None else ""
        return shared[int(v.text)] if c.get("t") == "s" else (v.text or "")

    def by_col(row):
        return {"".join(ch for ch in c.get("r") if ch.isalpha()): cell(c)
                for c in row.findall("m:c", _NSMAP)}

    header = by_col(rows[0])
    cols = {name: ref for ref, name in header.items()}
    out = []
    for r in rows[1:]:
        cells = by_col(r)
        out.append({name: cells.get(ref, "") for name, ref in cols.items()})
    return out


def _num(x):
    try:
        return float(str(x).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0.0


def load_price_lists(paths):
    """Build the model -> pricing/flags lookup from one or more price lists.

    Keyed on `Item Model`, which is the grain the sell-in export reports at.
    A model spans many SKUs and often several model years, so MSRP is
    VOLUME-UNWEIGHTED here (the export carries no SKU) and taken as the median
    of its SKUs — a mean would be dragged by one outlier size or colourway.
    The full observed range is retained so a caller can flag any model whose
    prices straddle the $4,000 line, where the choice actually changes the
    answer.
    """
    by_model = defaultdict(lambda: {
        "msrps": [], "ebike": set(), "sw": set(),
        "group": set(), "category": set(), "line": set(),
        "descriptions": [],
    })
    files = []
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        files.append(os.path.basename(p))
        for row in _read_xlsx(p):
            model = (row.get("Item Model") or "").strip().upper()
            if not model:
                continue
            e = by_model[model]
            msrp = _num(row.get("MSRP"))
            if msrp > 0:
                e["msrps"].append(msrp)
            if row.get("Ebike?"):
                e["ebike"].add(row["Ebike?"].strip().upper())
            if row.get("SW?"):
                e["sw"].add(row["SW?"].strip().upper())
            if row.get("Item Group Code"):
                e["group"].add(row["Item Group Code"].strip().upper())
            if row.get("Item Category"):
                e["category"].add(row["Item Category"].strip().upper())
            if row.get("Item Line"):
                e["line"].add(row["Item Line"].strip().upper())
            desc = (row.get("Item Description") or "").strip()
            if desc and len(e["descriptions"]) < 3:
                e["descriptions"].append(desc)

    lookup = {}
    for model, e in by_model.items():
        prices = sorted(e["msrps"])
        median = prices[len(prices) // 2] if prices else None
        lookup[model] = {
            "msrp": median,
            "msrpMin": prices[0] if prices else None,
            "msrpMax": prices[-1] if prices else None,
            # A model whose SKUs straddle the premium line cannot be resolved
            # to one side by price alone. Surfaced, not hidden.
            "msrpStraddles": bool(
                prices and prices[0] < MSRP_PREMIUM_FLOOR <= prices[-1]),
            "skuCount": len(prices),
            # 'Y' only when every SKU agrees; a mixed model falls back to the
            # string parse rather than taking one SKU's word for the family.
            "ebike": "Y" if e["ebike"] == {"Y"} else (
                "N" if e["ebike"] == {"N"} else None),
            "sw": "Y" if e["sw"] == {"Y"} else (
                "N" if e["sw"] == {"N"} else None),
            "group": sorted(e["group"])[0] if e["group"] else None,
            "category": sorted(e["category"])[0] if e["category"] else None,
            "line": sorted(e["line"])[0] if e["line"] else None,
            "description": e["descriptions"][0] if e["descriptions"] else "",
        }
    return {"models": lookup, "sources": files, "modelCount": len(lookup)}


def classify_model(model, category, domain, prices=None):
    """Classify one model under every lens at once.

    Returns a dict with `lens1`, `lens2`, `equipment`, the tier, and the
    pricing evidence behind it. Computing both lenses together is deliberate:
    a stored figure must never be ambiguous about which lens produced it.
    """
    key = (model or "").strip().upper()
    info = (prices or {}).get("models", {}).get(key, {})
    msrp = info.get("msrp")
    tier, is_turbo = classify_tier(
        model, category, info.get("ebike"), info.get("sw"))

    if domain == "E":
        return {
            "tier": None,
            "isTurbo": False,
            "msrp": msrp,
            "priced": msrp is not None,
            "lens1": None,
            "lens2": None,
            "equipment": classify_equipment(
                category, model, info.get("description", ""), msrp,
                info.get("sw")),
        }

    return {
        "tier": tier,
        "isTurbo": is_turbo,
        "msrp": msrp,
        "msrpStraddles": info.get("msrpStraddles", False),
        "priced": msrp is not None,
        "lens1": lens1(model, category, info.get("ebike"), info.get("sw")),
        "lens2": lens2(msrp),
        "equipment": None,
    }
