#!/usr/bin/env python3
"""
generate_data.py  —  canonical synthetic roster source for the
SalesPoint Retailer Network Compliance Dashboard.

Emits JSON fixtures into src/data/:
    scoringConfig.json   the PY27 scoring rubric (workbook-canonical)
    market.json          NorAm
    regions.json         7 regions (5 US, 2 Canada)
    territories.json     one rep each
    retailers.json       accounts (credit / direct-debit flags)
    stores.json          per-door locations (the scored leaf)
    audits.json          sample audits with 1/5/10 criterion scores

HARD DATA BOUNDARY: every name and identifier here is fabricated.
No real retailer, rep, customer, or store-sensitive data. Synthetic only.

Run:  python3 generate_data.py
"""
import json
import os
import random

random.seed(2027)  # deterministic output

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "src", "data")
os.makedirs(OUT, exist_ok=True)


def w(name, obj):
    with open(os.path.join(OUT, name), "w") as f:
        json.dump(obj, f, indent=2)
    print(f"  wrote src/data/{name}  ({len(obj) if isinstance(obj, list) else 'object'})")


# ---------------------------------------------------------------------------
# 1. SCORING CONFIG  —  PY27 Scorecard (the workbook is the source of truth)
# ---------------------------------------------------------------------------
# Tiers: Ultra >= 8.0, Pro 6.0-7.9, Standard < 6.0
# Eligibility floor (not scored): credit good standing + Direct Debit active.
# Ultra gates: criteria flagged gate=True must score a 10 to qualify Ultra.
SCORING_CONFIG = {
    "programYear": "PY27",
    "title": "PY27 Retailer Tier Scorecard — Tailwind Aligned",
    "tiers": {"ultra": 8.0, "pro": 6.0},
    "premiumBikeCutoff": 4000,
    "mixBands": {"ultra": 80, "pro": 60},
    "bookingClose": "2026-08-31",
    "presenceRebate": {"fullAt": 7.0, "zeroAt": 5.0, "maxPct": 5},
    "eligibilityFloor": [
        "Credit account in good standing",
        "Direct Debit enrolled and active",
    ],
    "scale": {"1": "None / Significantly Below", "5": "Pro Partner Threshold",
              "10": "Ultra Partner Standard"},
    "categories": [
        {
            "id": "mix", "name": "Brand & Premium Mix", "weight": 0.30,
            "blurb": "The clearest signal a store is built to sell Specialized at its best.",
            "criteria": [
                {"id": "mix_overall", "name": "Overall Specialized Representation", "weight": 0.25, "gate": True,
                 "anchors": {"1": "25% floor share — minimum to be a Specialized retailer.",
                             "5": "60% floor share — Pro Partner threshold.",
                             "10": "80%+ floor share — Ultra Partner threshold."}},
                {"id": "mix_bike", "name": "Premium Bike Floor Share ($4,000+)", "weight": 0.20, "gate": True,
                 "anchors": {"1": "<25% of premium ($4k+) bikes are Specialized.",
                             "5": "60% Specialized share — Pro threshold (2.5% Premium Mix).",
                             "10": "80%+ Specialized share — Ultra threshold (full 5% Premium Mix)."}},
                {"id": "mix_equip", "name": "Equipment Category Share", "weight": 0.15, "gate": True,
                 "anchors": {"1": "25% Specialized share across equipment categories.",
                             "5": "60% Specialized share across equipment — Pro threshold.",
                             "10": "80%+ across each premium equipment category; matches bike share."}},
                {"id": "mix_npi", "name": "NPI Representation", "weight": 0.15, "gate": True,
                 "anchors": {"1": "<50% of NPI launches booked in trailing 12 months.",
                             "5": "75%+ of NPI launches booked and on floor at launch.",
                             "10": "100% of NPI booked, delivered pre-launch, on floor launch day."}},
                {"id": "mix_turbo", "name": "Turbo Representation", "weight": 0.15, "gate": True,
                 "anchors": {"1": "Little to no representation of the Turbo line.",
                             "5": "50% Turbo representation; leads ebike floor share with Turbo.",
                             "10": "80%+ Turbo floor share, full Turbo education + Turbo 3 class."}},
                {"id": "mix_sworks", "name": "S-Works Participation", "weight": 0.10, "gate": True,
                 "anchors": {"1": "Not participating in the S-Works Program.",
                             "5": "Enrolled with full 4-bike floorset; not fully meeting stocking.",
                             "10": "Enrolled, educated team, full inventory per current Sales Program."}},
            ],
        },
        {
            "id": "presence", "name": "Premium Presence", "weight": 0.25,
            "blurb": "The in-store experience a rider walks into — scored on the four Tailwind pillars.",
            "criteria": [
                {"id": "pp_interior", "name": "Dealer Interior Environment", "weight": 0.25, "gate": True,
                 "anchors": {"1": "Worn finishes, disorganized layout, Specialized not at entry.",
                             "5": "Functional but not refreshed in 10+ years; no clear hierarchy.",
                             "10": "Refreshed <5 yrs, premium finishes, Specialized featured; community hub."}},
                {"id": "pp_threshold", "name": "Threshold / Entry Curation", "weight": 0.25, "gate": True,
                 "anchors": {"1": "No premium product in first 10 ft; mismatched/worn fixtures.",
                             "5": "Specialized in entry zone but not hero; dated fixtures, heavy slatwall.",
                             "10": "Specialized hero in first 10 ft; launch story; minimal slatwall."}},
                {"id": "pp_merch", "name": "Merchandising Storytelling", "weight": 0.25, "gate": False,
                 "anchors": {"1": "High-density bikes 70%+ of floor; no category stories.",
                             "5": "High-density bikes 40-69%; some inconsistent category stories.",
                             "10": "High-density bikes <40%; clear Road/MTB/eMTB/Equipment stories."}},
                {"id": "pp_service", "name": "Service Center", "weight": 0.25, "gate": True,
                 "anchors": {"1": "Disorganized/unclean; no plans; no Turbo service capability.",
                             "5": "Clean, published plans, appointments; partial Turbo parts.",
                             "10": "Premium center: full Turbo cert, suspension service, stocked parts."}},
            ],
        },
        {
            "id": "rider", "name": "Rider Experience", "weight": 0.17,
            "blurb": "What turns a sale into a rider for life — after the bike leaves the floor.",
            "criteria": [
                {"id": "rx_turbo", "name": "Turbo Handover & Activation", "weight": 0.35, "gate": False,
                 "anchors": {"1": "<50% Turbo rider activation rate (trailing 90 days).",
                             "5": "50-89% activation; handover process exists, inconsistent.",
                             "10": "90%+ activation, documented handover, bike registered."}},
                {"id": "rx_su", "name": "Specialized University", "weight": 0.30, "gate": True,
                 "anchors": {"1": "<25% of staff completed any SU courses (trailing 12 mo).",
                             "5": "25-74% completed required SU online courses.",
                             "10": "75%+ completed SU online + required in-person (OTR/SLC/regional)."}},
                {"id": "rx_demo", "name": "Demo Center", "weight": 0.25, "gate": True,
                 "anchors": {"1": "Not enrolled, or enrolled with no demo bikes available.",
                             "5": "Demo bikes available; no online booking/routes/follow-up.",
                             "10": "Online booking, suggested routes, post-ride follow-up workflow."}},
                {"id": "rx_events", "name": "Rider Outreach Events", "weight": 0.10, "gate": False,
                 "anchors": {"1": "Zero clinics/rides/community events (trailing 12 mo).",
                             "5": "1-12 events in trailing 12 months.",
                             "10": "12+ events/yr with Outride promotion + community partnerships."}},
            ],
        },
        {
            "id": "financial", "name": "Financial Health", "weight": 0.15,
            "blurb": "Whether the account is run in a way that lets the relationship grow.",
            "criteria": [
                {"id": "fh_credit", "name": "Credit Health / Solvency", "weight": 0.60, "gate": False,
                 "anchors": {"1": "Past due 6+ months, or hit 90+ days past due (trailing 12).",
                             "5": "Past due 1-5 months; not exceeding 60 days past due.",
                             "10": "Zero past-due months in trailing 12; reliably pays on time."}},
                {"id": "fh_turns", "name": "Credit Line Turns (TTM)", "weight": 0.40, "gate": False,
                 "anchors": {"1": "Sell-in (TTM) is less than 1x credit line.",
                             "5": "Sell-in (TTM) is 1-2x credit line.",
                             "10": "Sell-in (TTM) is 2x+ credit line."}},
            ],
        },
        {
            "id": "booking", "name": "Booking Behavior", "weight": 0.08,
            "blurb": "Only 8% of the score — but it opens the entire downstream stack.",
            "criteria": [
                {"id": "bb_qualified", "name": "Qualified Booking", "weight": 0.60, "gate": True,
                 "anchors": {"1": "Did not book by Aug 31 close, or below qualifying milestone.",
                             "5": "Booked by deadline at >=50% of milestone, equipment alongside.",
                             "10": "Booked by deadline at 100% of milestone, equipment matched."}},
                {"id": "bb_cancel", "name": "Cancellation Discipline", "weight": 0.40, "gate": False,
                 "anchors": {"1": "Cancelled >10% of booking — forfeits accelerator eligibility.",
                             "5": "Cancellations 5-10% — within tolerance, trending up.",
                             "10": "Cancellations <=5%; equipment held alongside bikes."}},
            ],
        },
        {
            "id": "digital", "name": "Digital Presence", "weight": 0.05,
            "blurb": "The smallest weight — but how a premium store shows up before the rider walks in.",
            "criteria": [
                {"id": "dp_sconnect", "name": "S-Connect", "weight": 0.40, "gate": True,
                 "anchors": {"1": "Not enrolled, or no data flowing in trailing 90 days.",
                             "5": "Enrolled (S-Connect 2.0) sending data, but gaps/quality issues.",
                             "10": "Enrolled with complete, reliable data across all categories."}},
                {"id": "dp_website", "name": "Website", "weight": 0.20, "gate": False,
                 "anchors": {"1": "Specialized poorly represented; outdated/broken; inconsistent.",
                             "5": "Well represented, current; execution inconsistent; mobile functional.",
                             "10": "Total package: featured, mobile-optimized, inventory + booking integrated."}},
                {"id": "dp_social", "name": "Social", "weight": 0.20, "gate": False,
                 "anchors": {"1": "Inactive/inconsistent (<1 post/wk); Specialized rarely featured.",
                             "5": "2-4 posts/wk; Specialized in 25-50%; replies within 48h.",
                             "10": "4+ posts/wk across channels; 50%+ bike content; growing followers."}},
                {"id": "dp_crm", "name": "Digital Outreach (CRM)", "weight": 0.13, "gate": False,
                 "anchors": {"1": "No database, or list exists but unused; no email/SMS.",
                             "5": "Active DB (1,000+), monthly email, POS capture, some segmentation.",
                             "10": "Robust CRM, POS integration, weekly targeted email/SMS, triggers."}},
                {"id": "dp_marketing", "name": "Digital Marketing", "weight": 0.07, "gate": False,
                 "anchors": {"1": "No paid digital; stale Google Business Profile; no local ranking.",
                             "5": "GBP 4.0+, occasional paid social/Google Ads, basic analytics.",
                             "10": "Always-on paid across Google + Meta, GBP 4.5+, conversion tracking."}},
            ],
        },
    ],
}

# ---------------------------------------------------------------------------
# 2. ROSTER
# ---------------------------------------------------------------------------
MARKET = {"id": "noram", "name": "NorAm", "countries": ["US", "Canada"]}

REGIONS = [
    {"id": "us-nw", "name": "US Northwest", "country": "US", "marketId": "noram"},
    {"id": "us-sw", "name": "US Southwest", "country": "US", "marketId": "noram"},
    {"id": "us-ce", "name": "US Central", "country": "US", "marketId": "noram"},
    {"id": "us-ne", "name": "US Northeast", "country": "US", "marketId": "noram"},
    {"id": "us-se", "name": "US Southeast", "country": "US", "marketId": "noram"},
    {"id": "ca-w", "name": "Canada West", "country": "Canada", "marketId": "noram"},
    {"id": "ca-e", "name": "Canada East", "country": "Canada", "marketId": "noram"},
]

REP_FIRST = ["Paul", "Dana", "Marcus", "Priya", "Devon", "Sofia", "Liam", "Nina",
             "Owen", "Renee", "Cole", "Tara", "Hugo", "Beth", "Andre", "Kira"]
REP_LAST = ["Connoly", "Reyes", "Whitaker", "Banerjee", "Okafor", "Marchetti",
            "Nguyen", "Holloway", "Vasquez", "Lindgren", "Park", "Mboya", "Sato"]

SHOP_A = ["Summit", "Cascade", "Granite", "Harbor", "Prairie", "Maple", "Coastal",
          "Ridgeline", "Aurora", "Delta", "Sierra", "Birch", "Copper", "Lakeshore"]
SHOP_B = ["Cyclery", "Bike Co.", "Wheelworks", "Velo", "Cycles", "Bicycle Studio",
          "Bike Lab", "Pedal House", "Ride Shop", "Bike Collective"]
CITIES = {
    "us-nw": [("Portland", "OR"), ("Seattle", "WA"), ("Boise", "ID"), ("Bend", "OR")],
    "us-sw": [("Phoenix", "AZ"), ("San Diego", "CA"), ("Las Vegas", "NV"), ("Tucson", "AZ")],
    "us-ce": [("Denver", "CO"), ("Austin", "TX"), ("Minneapolis", "MN"), ("Chicago", "IL")],
    "us-ne": [("Boston", "MA"), ("Brooklyn", "NY"), ("Philadelphia", "PA"), ("Burlington", "VT")],
    "us-se": [("Atlanta", "GA"), ("Asheville", "NC"), ("Tampa", "FL"), ("Nashville", "TN")],
    "ca-w": [("Vancouver", "BC"), ("Calgary", "AB"), ("Victoria", "BC"), ("Kelowna", "BC")],
    "ca-e": [("Toronto", "ON"), ("Montreal", "QC"), ("Ottawa", "ON"), ("Halifax", "NS")],
}

CRIT_IDS = [c["id"] for cat in SCORING_CONFIG["categories"] for c in cat["criteria"]]
# Synthetic auditor labels only — no real employee names in fixtures.
AUDITORS = ["A. Rivera (BDM)", "M. Chen (BSS)", "Field BDM", "Regional Auditor"]


def rep_name(i):
    return f"{REP_FIRST[i % len(REP_FIRST)]} {REP_LAST[(i * 3) % len(REP_LAST)]}"


def make_scores(profile):
    """profile in {ultra, pro, standard, atrisk, gatefail, mixed}"""
    s = {}
    for cid in CRIT_IDS:
        if profile == "ultra":
            s[cid] = 10
        elif profile == "pro":
            s[cid] = random.choice([5, 10, 10])
        elif profile == "standard":
            s[cid] = random.choice([1, 5, 5])
        elif profile == "atrisk":
            s[cid] = random.choice([1, 1, 5])
        elif profile == "gatefail":
            s[cid] = 10  # high everywhere...
        else:  # mixed
            s[cid] = random.choice([1, 5, 10])
    if profile == "gatefail":
        # ...but knock one gated criterion to a 5 so the weighted score stays
        # high while Ultra qualification is blocked by the gate.
        s["mix_sworks"] = 5
    return s


territories, retailers, stores, audits = [], [], [], []
tnum = 0
rnum = 0
snum = 0
anum = 0

for ri, region in enumerate(REGIONS):
    n_terr = random.randint(2, 4)
    for t in range(n_terr):
        tnum += 1
        tid = f"T{tnum:02d}"
        territories.append({
            "id": tid, "code": tid, "regionId": region["id"],
            "rep": {"name": rep_name(tnum), "email": f"rep{tnum}@example-specialized.test"},
        })

        # Edge case: one territory left with zero retailers (empty book).
        empty_book = (region["id"] == "ca-e" and t == 0)
        if empty_book:
            continue

        n_ret = random.randint(3, 7)
        for _ in range(n_ret):
            rnum += 1
            rid = f"R{rnum:03d}"
            name = f"{random.choice(SHOP_A)} {random.choice(SHOP_B)}"
            credit_good = random.random() > 0.12
            direct_debit = random.random() > 0.15
            retailers.append({
                "id": rid, "name": name, "territoryId": tid,
                "accountNumber": f"SBC-{100000 + rnum}",
                "creditGood": credit_good, "directDebit": direct_debit,
            })

            # Most retailers single-door; ~1 in 7 multi-door.
            n_doors = random.choice([1, 1, 1, 1, 1, 1, 2, 3])
            for d in range(n_doors):
                snum += 1
                sid = f"S{snum:04d}"
                city, state = random.choice(CITIES[region["id"]])
                door_name = name if n_doors == 1 else f"{name} — {city}"
                # Edge case: occasional missing demographics / floor plan.
                missing = random.random() < 0.12
                stores.append({
                    "id": sid, "retailerId": rid, "regionId": region["id"],
                    "territoryId": tid, "name": door_name,
                    "address": None if missing else f"{random.randint(100, 9899)} Main St",
                    "city": city, "state": state, "country": region["country"],
                    "demographics": None if missing else {
                        "marketPopulation": random.randint(40_000, 1_200_000),
                        "medianIncome": random.randint(48_000, 140_000),
                    },
                    "floorPlanUrl": None,  # slot for future floor-plan asset
                    "status": "active",
                })

                # Pick a performance profile (with deliberate outliers).
                roll = random.random()
                if roll < 0.10:
                    profile = "ultra"
                elif roll < 0.40:
                    profile = "pro"
                elif roll < 0.70:
                    profile = "standard"
                elif roll < 0.85:
                    profile = "atrisk"
                elif roll < 0.93:
                    profile = "gatefail"
                else:
                    profile = "mixed"

                # Edge case: a brand-new door with zero audits.
                n_aud = 0 if random.random() < 0.12 else random.randint(1, 3)
                base_year = 2026
                for k in range(n_aud):
                    anum += 1
                    month = random.choice([2, 5, 8, 11])  # quarterly cadence
                    audits.append({
                        "id": f"A{anum:04d}", "storeId": sid,
                        "date": f"{base_year}-{month:02d}-{random.randint(1,28):02d}",
                        "auditor": random.choice(AUDITORS),
                        "criterionScores": make_scores(profile),
                        "notes": "" if k else f"Quarterly review — {profile} profile.",
                        "photos": [],  # photo-evidence slot (4 Presence pillars)
                    })

print("Generating SalesPoint Retailer Network fixtures (synthetic only)...")
w("scoringConfig.json", SCORING_CONFIG)
w("market.json", MARKET)
w("regions.json", REGIONS)
w("territories.json", territories)
w("retailers.json", retailers)
w("stores.json", stores)
w("audits.json", audits)
print(f"Done. {len(REGIONS)} regions, {len(territories)} territories, "
      f"{len(retailers)} retailers, {len(stores)} doors, {len(audits)} audits.")
