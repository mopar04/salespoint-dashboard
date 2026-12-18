"""
Data Intake Studio — NPI / Promo calendar normalizer
====================================================

Turns the manually-maintained `NPI and Promo Calendar.xlsx` into a compact,
shared runtime asset every retailer analysis cross-references.

Two naming decisions matter here:

  * **`launchTier` — never `tier`.** In this calendar "Tier" is a product
    LAUNCH-IMPORTANCE rating (Tier 1 = major launch/network promo, Tier 5 =
    minor colour drop). That is unrelated to the retailer partnership tier
    (Standard / Pro / Ultra), and the two run in OPPOSITE directions: retailer
    Ultra is the top, launch Tier 1 is the top. Carrying both as `tier` would
    be a live misread.

  * **`domain`** is derived so bikes and equipment events can be shown on
    their own tabs, matching the domain separation used everywhere else.
    Network-wide events (promotions, markdowns, pricing updates) belong to
    both and are marked `"ALL"`.

The calendar is a single global asset — all retailers share it. It never
multiplies per account.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import datetime, timezone

CALENDAR_VERSION = "npi-calendar-v1"

# Launch-importance labels. Tier 1 is the biggest.
LAUNCH_TIER_LABEL = {
    1: "Major launch / network promotion",
    2: "Significant launch",
    3: "Standard launch",
    4: "Minor launch",
    5: "Small drop (colourway / accessory)",
}

# Category strings in the sheet -> (domain, tidy category)
_EQUIP_ALIASES = {
    "helmet": "Helmets",
    "helmets": "Helmets",
    "roval": "Roval",
    "wheels": "Wheels",
    "tires": "Tires",
    "shoes": "Shoes",
    "saddles": "Saddles",
    "apparel": "Apparel",
    "components": "Components",
    "storage & apparel": "Storage & Apparel",
    "turbo accessories": "Turbo Accessories",
}

NETWORK_KINDS = {"promotion": "Promotion",
                 "markdown": "Markdown",
                 "pricing update": "Pricing Update"}


def parse_launch_tier(raw):
    """'Tier 2 ' / 'Tier3' / 'N/A' -> 2 / 3 / None.

    The sheet is hand-maintained, so whitespace and missing-space variants
    are expected. Normalising here keeps every downstream grouping honest.
    """
    if raw is None:
        return None
    m = re.search(r"(\d+)", str(raw))
    if not m:
        return None
    n = int(m.group(1))
    return n if 1 <= n <= 5 else None


def classify_category(raw):
    """Map a sheet category to (domain, category, kind).

    domain: 'B' bikes | 'E' equipment | 'ALL' network-wide
    """
    s = (str(raw) if raw is not None else "").strip()
    low = s.lower()

    if low in NETWORK_KINDS:
        return "ALL", NETWORK_KINDS[low], NETWORK_KINDS[low]
    if low.startswith("bike"):
        return "B", "Bikes", "Launch"
    if low.startswith("equipment"):
        tail = s.split(",", 1)[1].strip().lower() if "," in s else ""
        return "E", _EQUIP_ALIASES.get(tail, tail.title() or "Equipment"), "Launch"
    return "ALL", s or "Uncategorised", "Other"


def _month_label(dt):
    return dt.strftime("%B %Y")


def normalize_calendar(xlsx_path):
    """Read the workbook and emit the runtime calendar asset."""
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    ws = wb[wb.sheetnames[0]]

    # Row 1 carries a maintenance note: "This calendar updated on 18-Jun-25…"
    first = next(ws.iter_rows(max_row=1, values_only=True))
    note = next((str(c) for c in first if c), "")
    updated = None
    m = re.search(r"updated on\s+(\d{1,2})-([A-Za-z]{3})-(\d{2,4})", note)
    if m:
        d, mon, y = m.groups()
        y = int(y)
        y = y + 2000 if y < 100 else y
        try:
            updated = datetime.strptime(f"{d} {mon} {y}", "%d %b %Y").date().isoformat()
        except ValueError:
            updated = None

    events = []
    skipped = 0
    for row in ws.iter_rows(min_row=3, values_only=True):
        if not row or not row[0]:
            continue
        cat_raw, product, tier_raw, when, notes = (list(row) + [None] * 5)[:5]
        if not isinstance(when, datetime):
            skipped += 1
            continue
        domain, category, kind = classify_category(cat_raw)
        tier = parse_launch_tier(tier_raw)
        events.append({
            "date": when.date().isoformat(),
            "month": _month_label(when),
            "domain": domain,
            "category": category,
            "kind": kind,
            "product": (str(product).strip() if product else ""),
            # NOT 'tier' — see module docstring.
            "launchTier": tier,
            "launchTierLabel": LAUNCH_TIER_LABEL.get(tier),
            "notes": (str(notes).strip() if notes else ""),
        })

    events.sort(key=lambda e: e["date"])
    by_month = {}
    for e in events:
        by_month.setdefault(e["month"], []).append(e)

    return {
        "version": CALENDAR_VERSION,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": os.path.basename(xlsx_path),
        "calendarUpdated": updated,
        "maintenanceNote": note,
        "eventCount": len(events),
        "undatedRowsSkipped": skipped,
        "dateRange": {"first": events[0]["date"] if events else None,
                      "last": events[-1]["date"] if events else None},
        "byDomain": dict(Counter(e["domain"] for e in events)),
        "byLaunchTier": dict(Counter(str(e["launchTier"]) for e in events)),
        "launchTierLabels": {str(k): v for k, v in LAUNCH_TIER_LABEL.items()},
        "tierNote": ("launchTier is product launch importance (1 = major, "
                     "5 = minor). It is unrelated to retailer partnership "
                     "tier and runs in the opposite direction."),
        "events": events,
        "byMonth": {k: len(v) for k, v in by_month.items()},
    }


def events_for(calendar, month_label, domain=None, window=1):
    """Events near a month, optionally limited to one domain.

    `window` widens the search by N months either side: a launch dated the
    28th often shows its effect in the following month, so an exact-month
    match alone would miss real attributions.
    """
    if not calendar:
        return []
    months = _month_window(month_label, window)
    out = []
    for e in calendar.get("events", []):
        if e["month"] not in months:
            continue
        if domain and e["domain"] not in (domain, "ALL"):
            continue
        out.append(e)
    return out


_MONTHS = ("January February March April May June July August September "
           "October November December").split()


def _month_window(label, window):
    try:
        name, year = label.split()
        idx = _MONTHS.index(name)
        year = int(year)
    except (ValueError, AttributeError):
        return {label}
    out = set()
    for delta in range(-window, window + 1):
        i = idx + delta
        y = year + (i // 12)
        out.add(f"{_MONTHS[i % 12]} {y}")
    return out
