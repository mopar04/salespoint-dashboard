"""
Tests for the deterministic retailer analysis layer.

    python3 -m unittest test_analysis -v

These lock down the interpretation rules that a retailer-facing document
must never get wrong: like-for-like growth windows, undefined-vs-infinite
months of supply, on-hand as a stock, partial-month exclusion, and the
launch-tier / retailer-tier naming separation.
"""

import unittest

import analysis as an
import npi_calendar as npi

MONTHS = ("January February March April May June July August September "
          "October November December").split()


def months_ending(n, end_year=2026, end_month=7):
    out, y, m = [], end_year, end_month
    for _ in range(n):
        out.append(f"{MONTHS[m - 1]} {y}")
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    return list(reversed(out))


def rec(model="M", category="HELMET", family="ON BODY", account="1",
        customer="SHOP - 1", n=18, sellin=None, thru=None, rev=None,
        onhand=None, location=""):
    def series(v):
        if v is None:
            return [None] * n
        if isinstance(v, list):
            return v + [None] * (n - len(v))
        return [v] * n
    return {
        "customer": customer, "account": account, "model": model,
        "category": category, "family": family, "market": "US",
        "territory": "US-01", "locationFull": location, "locationState": "",
        "metrics": {"sellInQty": series(sellin),
                    "sellThroughQty": series(thru),
                    "sellInRevenueUSD": series(rev),
                    "availableQty": series(onhand)},
    }


class TestWindows(unittest.TestCase):
    def test_36mo_supports_full_year_comparison(self):
        w = an.build_windows(months_ending(36))
        self.assertEqual(w["cmpMonths"], 12)
        self.assertTrue(w["cmpIsFullYear"])
        self.assertTrue(w["cmpSeasonallyComparable"])
        self.assertEqual(w["cmpShortLabel"], "YoY")

    def test_18mo_falls_back_to_symmetric_six(self):
        """Regression: an 18mo export must NOT compare 12 months to 6."""
        w = an.build_windows(months_ending(18))
        self.assertEqual(len(w["ttm"]), 12)
        self.assertEqual(w["cmpMonths"], 6)
        self.assertEqual(len(w["cmpCurrent"]), len(w["cmpPrior"]))
        self.assertFalse(w["cmpIsFullYear"])
        self.assertFalse(w["cmpSeasonallyComparable"])
        self.assertNotIn("YoY", w["cmpShortLabel"])

    def test_comparison_windows_never_overlap(self):
        for n in (12, 18, 24, 36):
            w = an.build_windows(months_ending(n))
            self.assertFalse(set(w["cmpCurrent"]) & set(w["cmpPrior"]),
                             f"{n}mo: comparison windows overlap")

    def test_12mo_has_no_comparison(self):
        w = an.build_windows(months_ending(12))
        self.assertEqual(w["cmpMonths"], 0)
        self.assertEqual(w["cmpShortLabel"], "n/a")

    def test_partial_month_excluded_from_windows(self):
        from datetime import datetime
        months = months_ending(18, 2026, 8)
        w = an.build_windows(months, as_of=datetime(2026, 8, 18))
        self.assertEqual(w["partialMonths"], ["August 2026"])
        self.assertNotIn(len(months) - 1, w["ttm"])


class TestGrowthIsLikeForLike(unittest.TestCase):
    def test_flat_business_shows_zero_growth_on_18mo(self):
        """A flat business must not appear to grow because of window skew."""
        months = months_ending(18)
        recs = [rec(n=18, rev=100, thru=10, sellin=10)]
        p = an.build_pack(recs, months, "E", "SHOP", "1")
        self.assertEqual(p["kpis"]["revenueYoYPct"], 0.0)
        self.assertEqual(p["kpis"]["sellThroughYoYPct"], 0.0)

    def test_declining_business_is_not_reported_as_growth(self):
        months = months_ending(18)
        # Older 6 months strong, recent 6 months weak.
        rev = [200] * 12 + [50] * 6
        recs = [rec(n=18, rev=rev, thru=1, sellin=1)]
        p = an.build_pack(recs, months, "E", "SHOP", "1")
        self.assertLess(p["kpis"]["revenueYoYPct"], 0)

    def test_pack_labels_short_window_honestly(self):
        p = an.build_pack([rec(n=18, rev=10, thru=1)], months_ending(18),
                          "E", "SHOP", "1")
        self.assertFalse(p["kpis"]["compareIsFullYear"])
        self.assertIn("not a year-over-year",
                      p["methodology"]["growthComparison"].lower())


class TestMonthsOfSupply(unittest.TestCase):
    def test_zero_sellthrough_is_undefined_not_infinite(self):
        self.assertIsNone(an._months_of_supply(50, 0))

    def test_no_stock_is_zero(self):
        self.assertEqual(an._months_of_supply(0, 100), 0.0)

    def test_normal_ratio(self):
        self.assertEqual(an._months_of_supply(12, 12), 12.0)

    def test_stagnant_models_listed_separately(self):
        months = months_ending(18)
        recs = [rec(model="DEAD", onhand=[None] * 17 + [40], thru=None),
                rec(model="LIVE", onhand=[None] * 17 + [10], thru=5)]
        p = an.build_pack(recs, months, "E", "SHOP", "1")
        names = [m["model"] for m in p["models"]["stagnant"]]
        self.assertIn("DEAD", names)
        self.assertNotIn("DEAD", [m["model"] for m in p["models"]["watchList"]])
        for m in p["models"]["watchList"]:
            self.assertIsNotNone(m["estMonthsOfSupply"])


class TestOnHandIsAStock(unittest.TestCase):
    def test_uses_latest_month_not_sum(self):
        months = months_ending(18)
        series = [None] * 18
        series[3], series[9], series[17] = 5, 3, 4
        p = an.build_pack([rec(onhand=series)], months, "E", "SHOP", "1")
        self.assertEqual(p["kpis"]["currentOnHandUnits"], 4)
        self.assertEqual(p["kpis"]["onHandAsOf"], months[17])

    def test_stale_report_is_unknown_not_current_stock(self):
        """A figure from seven months ago is not stock on the floor.

        Available Quantity is a monthly snapshot, not a running balance. A
        retailer who stopped reporting has UNKNOWN stock — it is excluded
        from cover and surfaced separately, never carried forward.
        """
        months = months_ending(18)
        series = [None] * 18
        series[10] = 7
        p = an.build_pack([rec(onhand=series)], months, "E", "SHOP", "1")
        self.assertEqual(p["kpis"]["currentOnHandUnits"], 0)
        self.assertEqual(p["kpis"]["onHandUnknownUnits"], 7)
        self.assertEqual(p["kpis"]["silentRetailers"], 1)
        # The evidence is kept: what they last said, and when.
        silent = p["onHandReporting"]["silent"][0]
        self.assertEqual(silent["lastReported"], months[10])
        self.assertEqual(silent["unitsLastReported"], 7)

    def test_blank_at_a_reporting_retailer_means_sold_out(self):
        """Reported this month, model row blank -> they hold none of it."""
        months = months_ending(18)
        sold_out = [None] * 18
        sold_out[14] = 6                       # had six, gone by the latest
        still_held = [None] * 18
        still_held[17] = 3
        p = an.build_pack(
            [rec(onhand=sold_out, model="GONE"),
             rec(onhand=still_held, model="HELD")],
            months, "E", "SHOP", "1")
        # Only the model actually present in the latest report counts.
        self.assertEqual(p["kpis"]["currentOnHandUnits"], 3)
        self.assertEqual(p["kpis"]["onHandUnknownUnits"], 0)

    def test_one_month_reporting_lag_still_counts(self):
        # A pull taken early in the month can precede that month's feed.
        months = months_ending(18)
        series = [None] * 18
        series[16] = 9
        p = an.build_pack([rec(onhand=series)], months, "E", "SHOP", "1")
        self.assertEqual(p["kpis"]["currentOnHandUnits"], 9)

    def test_silent_retailer_does_not_inflate_a_rollup(self):
        """The rollup leak: one silent shop must not raise everyone's cover."""
        months = months_ending(18)
        current = [None] * 18
        current[17] = 10
        frozen = [None] * 18
        frozen[2] = 900                        # stopped reporting long ago
        p = an.build_pack(
            [rec(onhand=current, thru=5, account="1", customer="LIVE - 1"),
             rec(onhand=frozen, thru=0, account="2", customer="SILENT - 2")],
            months, "E", "TERRITORY", "T1")
        self.assertEqual(p["kpis"]["currentOnHandUnits"], 10)
        self.assertEqual(p["kpis"]["onHandUnknownUnits"], 900)


class TestSeasonality(unittest.TestCase):
    def test_flags_single_year_shape(self):
        p = an.build_pack([rec(n=12, thru=5)], months_ending(12),
                          "E", "SHOP", "1")
        self.assertFalse(p["seasonalityMeta"]["reliable"])
        self.assertIn("single-year", p["seasonalityMeta"]["note"].lower())

    def test_multi_year_is_reliable(self):
        p = an.build_pack([rec(n=36, thru=5)], months_ending(36),
                          "B", "SHOP", "1")
        self.assertTrue(p["seasonalityMeta"]["reliable"])

    def test_flags_outlier_driven_average(self):
        months = months_ending(36)
        thru = [0] * 36
        thru[11] = 1000          # one December carries the whole average
        p = an.build_pack([rec(n=36, thru=thru)], months, "B", "SHOP", "1")
        flagged = [s["month"] for s in p["seasonality"] if s["singleYearDriven"]]
        self.assertTrue(flagged)


class TestDomainSeparation(unittest.TestCase):
    def test_pack_is_single_domain(self):
        p = an.build_pack([rec()], months_ending(18), "E", "SHOP", "1")
        self.assertEqual(p["domain"], "E")
        self.assertEqual(p["domainLabel"], "Equipment")
        self.assertIn("never combined",
                      p["methodology"]["domainSeparation"].lower())


class TestCalendarTierNaming(unittest.TestCase):
    def test_parses_messy_tier_values(self):
        self.assertEqual(npi.parse_launch_tier("Tier 2 "), 2)
        self.assertEqual(npi.parse_launch_tier("Tier3"), 3)
        self.assertIsNone(npi.parse_launch_tier("N/A"))
        self.assertIsNone(npi.parse_launch_tier(None))

    def test_domain_classification(self):
        self.assertEqual(npi.classify_category("Bikes")[0], "B")
        self.assertEqual(npi.classify_category("Equipment, Helmets")[0], "E")
        self.assertEqual(npi.classify_category("Promotion")[0], "ALL")

    def test_event_window_catches_adjacent_month(self):
        cal = {"events": [{"month": "June 2026", "domain": "B", "date": "2026-06-30",
                           "product": "X", "category": "Bikes", "kind": "Launch",
                           "launchTier": 1, "launchTierLabel": "major"}]}
        # A launch on the 30th shows its effect the following month.
        self.assertEqual(len(npi.events_for(cal, "July 2026", "B", window=1)), 1)
        self.assertEqual(len(npi.events_for(cal, "July 2026", "B", window=0)), 0)

    def test_network_events_apply_to_both_domains(self):
        cal = {"events": [{"month": "July 2026", "domain": "ALL", "date": "2026-07-01",
                           "product": "Promo", "category": "Promotion",
                           "kind": "Promotion", "launchTier": 1,
                           "launchTierLabel": "major"}]}
        self.assertEqual(len(npi.events_for(cal, "July 2026", "B", 0)), 1)
        self.assertEqual(len(npi.events_for(cal, "July 2026", "E", 0)), 1)


class TestModelThresholds(unittest.TestCase):
    def test_thin_models_excluded_from_ranking(self):
        months = months_ending(18)
        recs = [rec(model="THIN", thru=[1] + [None] * 17, rev=10),
                rec(model="REAL", thru=5, rev=100)]
        p = an.build_pack(recs, months, "E", "SHOP", "1")
        winners = [m["model"] for m in p["models"]["winners"]]
        self.assertIn("REAL", winners)
        self.assertNotIn("THIN", winners)

    def test_thresholds_are_disclosed(self):
        p = an.build_pack([rec()], months_ending(18), "E", "SHOP", "1")
        t = p["models"]["thresholds"]
        self.assertEqual(t["minTtmSellThroughUnits"], an.MIN_TTM_SELLTHRU_UNITS)
        self.assertEqual(t["minTtmRevenue"], an.MIN_TTM_REVENUE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
