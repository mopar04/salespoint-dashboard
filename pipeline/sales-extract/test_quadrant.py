"""Tests for premium classification and the Growth vs Premiumization quadrant."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import premium as pm
import quadrant as qd


def months_ending(n):
    names = ("January February March April May June July August September "
             "October November December").split()
    out = []
    y, m = 2024, 0
    for _ in range(n):
        out.append(f"{names[m]} {y}")
        m += 1
        if m == 12:
            m = 0
            y += 1
    return out


def rec(model="TARMAC SL8 EXPERT", category="TARMAC", account="1",
        customer="SHOP - 1", territory="US-01", n=36,
        rev=None, qty=None):
    def series(v):
        if v is None:
            return [None] * n
        if isinstance(v, list):
            return v + [None] * (n - len(v))
        return [v] * n
    return {
        "customer": customer, "account": account, "model": model,
        "category": category, "family": "ROAD", "market": "US",
        "territory": territory, "locationFull": "", "locationState": "",
        "nonProduct": False, "commodity": False, "suppressed": None,
        "metrics": {
            "sellInRevenueUSD": series(rev),
            "sellInQty": series(qty),
            "sellThroughQty": series(None),
            "availableQty": series(None),
        },
    }


class TestTierLadder(unittest.TestCase):
    """The naming rule: alloy explicit, carbon implied."""

    def test_comp_is_carbon_and_outranks_comp_alloy(self):
        self.assertEqual(pm.classify_tier("TARMAC COMP", "TARMAC")[0], "COMP")
        self.assertEqual(pm.classify_tier("ALLEZ E5 COMP", "ALLEZ")[0],
                         "COMP ALLOY")
        self.assertEqual(pm.classify_tier("LEVO COMP ALLOY G4", "LEVO")[0],
                         "COMP ALLOY")
        self.assertGreater(pm.TIER_RANK["COMP"], pm.TIER_RANK["COMP ALLOY"])

    def test_s_level_is_pro(self):
        self.assertEqual(pm.classify_tier("CRUX 5 S-LEVEL AXS", "CRUX")[0],
                         "PRO")

    def test_sworks_variants(self):
        for m in ("TARMAC SL8 SW DI2", "S-WORKS EPIC", "EPIC 9 SW"):
            self.assertEqual(pm.classify_tier(m, "EPIC")[0], "S-WORKS", m)

    def test_premium_floor_is_expert(self):
        self.assertEqual(pm.lens1("TARMAC SL8 EXPERT", "TARMAC"), "premium")
        self.assertEqual(pm.lens1("TARMAC SL8 COMP", "TARMAC"), "core")

    def test_turbo_is_premium_at_any_tier(self):
        # A Vado 3.0 is an entry Turbo and still premium under Lens 1.
        self.assertEqual(pm.lens1("VADO 3.0", "VADO"), "premium")
        self.assertEqual(pm.lens1("LEVO ALLOY G4", "LEVO"), "premium")

    def test_price_list_flags_beat_the_string(self):
        # Supplier data wins over inference.
        self.assertEqual(
            pm.lens1("MYSTERY MODEL", "UNKNOWN", ebike_flag="Y"), "premium")
        self.assertEqual(
            pm.classify_tier("MYSTERY", "X", sw_flag="Y")[0], "S-WORKS")

    def test_numeric_tier_families_are_core_not_unclassified(self):
        """Sirrus and Roll are standard — confirmed by Sales Ops.

        They must stay in the DENOMINATOR. Excluding them as unparseable
        would inflate premium share at every fitness-heavy door.
        """
        for m, c in (("SIRRUS X 3.0", "SIRRUS X"), ("ROLL 2.0 LOW ENTRY", "ROLL"),
                     ("RIPROCK 24", "RIPROCK"), ("CHISEL HT", "CHISEL")):
            self.assertEqual(pm.lens1(m, c), "core", m)

    def test_genuinely_unknown_stays_unclassified(self):
        self.assertEqual(pm.lens1("ZZZ WIDGET", "ZZZ"), "unclassified")


class TestMsrpLens(unittest.TestCase):
    def test_threshold(self):
        self.assertEqual(pm.lens2(4000), "premium")
        self.assertEqual(pm.lens2(3999), "core")

    def test_no_price_is_unclassified_never_a_fallback(self):
        # Falling back to Lens 1 here would make the figure ambiguous about
        # which lens produced it.
        self.assertEqual(pm.lens2(None), "unclassified")
        self.assertEqual(pm.lens2(0), "unclassified")


class TestEquipment(unittest.TestCase):
    def test_roval_and_sworks_are_premium(self):
        self.assertEqual(
            pm.classify_equipment("ROVAL WHEELS", "RAPIDE CLX II"), "premium")
        self.assertEqual(
            pm.classify_equipment("HELMET", "PREVAIL", sw_flag="Y"), "premium")

    def test_tire_threshold(self):
        self.assertEqual(pm.classify_equipment("TIRE", "T", msrp=80), "premium")
        self.assertEqual(pm.classify_equipment("TIRE", "T", msrp=60), "core")

    def test_peripherals_are_out_of_scope_not_core(self):
        """Not benchmarked, so out of BOTH sides of the ratio."""
        for cat in ("CAGE", "GLOVE", "PUMP", "LIGHT", "WATER BOTTLE"):
            self.assertEqual(pm.classify_equipment(cat, "X"), "out-of-scope",
                             cat)

    def test_benchmark_categories_are_measured(self):
        for cat in ("HELMET", "SHOE", "TIRE", "SADDLE"):
            self.assertNotEqual(pm.classify_equipment(cat, "X"),
                                "out-of-scope", cat)


class TestDividers(unittest.TestCase):
    def test_y_divider_is_revenue_weighted_not_a_mean_of_percentages(self):
        """A small door must not move the divider like a large one."""
        months = months_ending(36)
        big_core = [
            rec(model="ROCKHOPPER SPORT", category="ROCKHOPPER", account="1",
                customer="BIG - 1", territory="US-01", rev=10000, qty=10),
        ]
        small_premium = [
            rec(model="TARMAC SL8 SW", category="TARMAC", account="2",
                customer="SMALL - 2", territory="US-02", rev=100, qty=1),
        ]
        q = qd.build_quadrant(big_core + small_premium, months,
                              level="territory", min_revenue=0, min_units=0)
        # Mean of the two entity percentages would be ~50%. Revenue-weighted
        # is ~1%, because the premium entity is 1% of the money.
        self.assertLess(q["dividers"]["y"], 5.0)


class TestGates(unittest.TestCase):
    def test_materiality_floor_excludes_and_reports(self):
        months = months_ending(36)
        tiny = rec(account="9", customer="TINY - 9", territory="US-09",
                   rev=10, qty=1)
        big = rec(account="1", customer="BIG - 1", territory="US-01",
                  rev=20000, qty=5)
        q = qd.build_quadrant([tiny, big], months, level="retailer")
        keys = {e["key"] for e in q["entities"]}
        self.assertIn("1", keys)
        self.assertNotIn("9", keys)
        self.assertEqual(q["gates"]["materialityFloor"]["excluded"], 1)

    def test_excluded_territories_are_out(self):
        months = months_ending(36)
        recs = [rec(territory=t, account=str(i), customer=f"S - {i}",
                    rev=20000, qty=5)
                for i, t in enumerate(["US-01", "US-14", "US-18", "US-59",
                                       "US-05", "CA-07"])]
        q = qd.build_quadrant(recs, months, level="territory")
        plotted = {e["key"] for e in q["entities"]}
        self.assertEqual(plotted, {"US-01"})
        self.assertEqual(len(q["gates"]["excludedTerritories"]), 5)

    def test_key_accounts_are_separated_not_mixed(self):
        months = months_ending(36)
        recs = [rec(territory="US-01", account="1", customer="A - 1",
                    rev=20000, qty=5),
                rec(territory="US-04S", account="2", customer="KEY - 2",
                    rev=900000, qty=200)]
        q = qd.build_quadrant(recs, months, level="territory")
        self.assertEqual({e["key"] for e in q["entities"]}, {"US-01"})
        self.assertEqual({e["key"] for e in q["keyAccounts"]}, {"US-04S"})

    def test_zero_revenue_units_audited_per_entity(self):
        """Market-level immateriality does not imply entity-level."""
        months = months_ending(36)
        # Ships units every month but books revenue in none: all $0.
        r = rec(account="1", customer="FREE - 1", rev=None, qty=5)
        r["metrics"]["sellInRevenueUSD"] = [1000] * 12 + [None] * 24
        q = qd.build_quadrant([r], months, level="retailer",
                              min_revenue=0, min_units=0)
        buckets = (q["entities"] + q["immaterial"] + q["unmeasurable"]
                   + q["insufficientHistory"])
        # It must land SOMEWHERE — an entity that falls through every bucket
        # disappears from the page with no trace.
        self.assertEqual(len(buckets), 1)
        self.assertGreater(buckets[0]["zeroRevenueUnitSharePct"], 50)

    def test_entity_with_no_classifiable_revenue_is_not_silently_dropped(self):
        months = months_ending(36)
        r = rec(account="1", customer="FREE - 1", rev=None, qty=5)
        r["metrics"]["sellInRevenueUSD"] = [1000] * 12 + [None] * 24
        q = qd.build_quadrant([r], months, level="retailer",
                              min_revenue=0, min_units=0)
        self.assertEqual(len(q["unmeasurable"]), 1)
        self.assertTrue(q["unmeasurable"][0]["unmeasurableReason"])
        self.assertTrue(q["reconciliation"]["balances"])

    def test_liquidation_detected_only_on_price_AND_volume(self):
        months = months_ending(36)
        window = list(range(12))
        # Steady price, then a month at half price carrying most volume.
        r = rec(model="CLEARANCE ME")
        r["metrics"]["sellInQty"] = [2] * 8 + [60] + [0] * 27
        r["metrics"]["sellInRevenueUSD"] = [2000] * 8 + [30000] + [0] * 27
        flags = qd.scan_liquidation([r], months, window)
        self.assertTrue(flags)
        self.assertEqual(flags[0]["model"], "CLEARANCE ME")

    def test_price_drop_alone_is_a_promotion_not_a_clearance(self):
        months = months_ending(36)
        window = list(range(12))
        r = rec(model="ON PROMO")
        # Half price for one month but ordinary volume.
        r["metrics"]["sellInQty"] = [10] * 12 + [0] * 24
        r["metrics"]["sellInRevenueUSD"] = [10000] * 8 + [5000] + [10000] * 3 + [0] * 24
        self.assertEqual(qd.scan_liquidation([r], months, window), [])

    def test_volume_spike_alone_is_a_good_month(self):
        months = months_ending(36)
        window = list(range(12))
        r = rec(model="BIG MONTH")
        r["metrics"]["sellInQty"] = [2] * 8 + [60] + [0] * 27
        # Same unit price throughout — just sold a lot of them.
        r["metrics"]["sellInRevenueUSD"] = [2000] * 8 + [60000] + [0] * 27
        self.assertEqual(qd.scan_liquidation([r], months, window), [])


class TestQuadrantAssignment(unittest.TestCase):
    def test_four_quadrants_and_direction(self):
        months = months_ending(36)
        # Two territories: one premium+growing, one core+shrinking.
        grow = rec(model="TARMAC SL8 SW", category="TARMAC", territory="US-01",
                   account="1", customer="A - 1",
                   rev=[1000] * 24 + [3000] * 12, qty=[1] * 36)
        shrink = rec(model="ROCKHOPPER SPORT", category="ROCKHOPPER",
                     territory="US-02", account="2", customer="B - 2",
                     rev=[3000] * 24 + [1000] * 12, qty=[1] * 36)
        q = qd.build_quadrant([grow, shrink], months, level="territory",
                              min_revenue=0, min_units=0)
        by = {e["key"]: e for e in q["entities"]}
        self.assertEqual(by["US-01"]["quadrant"], "compounding")
        self.assertEqual(by["US-02"]["quadrant"], "structural-risk")

    def test_no_prior_window_is_insufficient_history_never_imputed(self):
        months = months_ending(36)
        r = rec(account="1", customer="NEW - 1",
                rev=[0] * 24 + [5000] * 12, qty=[0] * 24 + [2] * 12)
        q = qd.build_quadrant([r], months, level="retailer",
                              min_revenue=0, min_units=0)
        self.assertTrue(q["insufficientHistory"])
        self.assertIsNone(q["insufficientHistory"][0]["growthPct"])


class TestReconciliation(unittest.TestCase):
    def test_every_dollar_is_accounted_for(self):
        months = months_ending(36)
        recs = [
            rec(territory="US-01", account="1", customer="A - 1",
                rev=20000, qty=5),
            rec(territory="US-14", account="2", customer="EXCL - 2",
                rev=5000, qty=2),
            rec(territory="US-04S", account="3", customer="KEY - 3",
                rev=90000, qty=20),
            rec(territory="US-03", account="4", customer="TINY - 4",
                rev=10, qty=1),
        ]
        q = qd.build_quadrant(recs, months, level="territory")
        self.assertTrue(q["reconciliation"]["balances"])

    def test_clamped_points_keep_their_true_value(self):
        months = months_ending(36)
        recs = [rec(territory=f"US-{i:02d}", account=str(i),
                    customer=f"S - {i}",
                    rev=[1000] * 12 + [1000 * (1 + i * 5)] * 12 + [0] * 12,
                    qty=[2] * 24 + [0] * 12)
                for i in range(1, 12)]
        q = qd.build_quadrant(recs, months, level="territory",
                              min_revenue=0, min_units=0)
        clamped = [e for e in q["entities"] if e.get("growthClamped")]
        for e in clamped:
            # True value retained; only the plotted position moves.
            self.assertNotEqual(e["growthPct"], e["growthPlotted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
