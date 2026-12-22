"""Tests for build_sales_json (synthetic data only)."""
import unittest

import build_sales_json as B

MONTHS = ["January 2026", "February 2026", "March 2026", "April 2026"]


def rec(acct, cat, model, si, st, rev):
    return {"customer": f"SAMPLE BIKE SHOP - {acct}", "account": acct, "market": "US",
            "territory": "T1", "locationState": "CA", "locationFull": "100 EXAMPLE ST",
            "category": cat, "family": "PERFORMANCE", "model": model,
            "metrics": {"sellInQty": si, "sellThroughQty": st, "sellInRevenueUSD": rev}}


def template(months=3):
    return {"meta": {"months": MONTHS[:months], "source": "old"},
            "territories": [{"id": "T1"}], "regions": [],
            "retailers": [{"id": "R-9000001", "name": "SAMPLE BIKE SHOP", "territoryId": "T1",
                           "accountNumber": "9000001"}],
            "stores": [{"id": "S-9000001", "retailerId": "R-9000001"}],
            "audits": [], "sales": {"R-9000001": {}, "R-9000009": {}}, "aggregate": {}}


class BuildSalesJson(unittest.TestCase):
    def setUp(self):
        self.bikes = {"meta": {"months": MONTHS, "generatedAt": "2026-11-10", "source": "x.csv"},
                      "records": [
                          rec("9000001", "TARMAC", "TARMAC SL8 EXPERT", [1, 2, 3, 4], [0, 1, 1, 2], [10, 20, 30, 40.5]),
                          rec("9000001", "LEVO", "LEVO COMP ALLOY", [0, 1, 0, 1], [0, 0, 1, 1], [0, 50, 0, 50]),
                          rec("9000002", "ROLL", "ROLL 2.0", [5, None, 0, 1], [1, 1, 1, 1], [5, 0, 0, 5]),
                          rec("9000003", "ROLL", "ROLL SPORT", [9, 0, 0, 0], [9, 0, 0, 0], [9, 0, 0, 0]),
                      ]}

    def test_window_defaults_to_template_length_and_ends_at_latest(self):
        out, summary = B.build(self.bikes, template(3))
        self.assertEqual(out["meta"]["months"], MONTHS[1:])
        self.assertEqual(summary["lastMonth"], "April 2026")

    def test_retailer_totals_and_breakdowns(self):
        out, _ = B.build(self.bikes, template(3))
        s = out["sales"]["R-9000001"]
        self.assertEqual(s["sellInQtyByMonth"], [3, 3, 5])
        self.assertEqual(s["sellThruByMonth"], [1, 2, 3])
        self.assertEqual(s["sellInUSDByMonth"], [70.0, 30.0, 90.5])
        self.assertEqual(s["sellInQty"], 11)
        self.assertEqual(s["sellInUSD"], 190.5)
        self.assertEqual(s["byCategoryIn"], {"LEVO": 2, "TARMAC": 9})
        self.assertEqual(s["byCategory"], {"LEVO": 2, "TARMAC": 4})
        self.assertEqual(s["byLineRev"], {"LEVO": 100.0, "TARMAC": 90.5})
        self.assertEqual(s["byTier"]["Performance"]["Expert"], {"in": 9, "thru": 4, "rev": 90.5})
        self.assertEqual(s["byTier"]["Turbo Active"]["Comp Alloy"], {"in": 2, "thru": 2, "rev": 100.0})

    def test_aggregate_is_sum_of_retailers(self):
        out, _ = B.build(self.bikes, template(3))
        agg = out["aggregate"]
        for key in ("sellInQty", "sellThruQty", "sellInUSD"):
            self.assertAlmostEqual(agg[key], sum(v[key] for v in out["sales"].values()))

    def test_template_retailer_without_sales_is_kept_zeroed(self):
        out, _ = B.build(self.bikes, template(3))
        self.assertEqual(out["sales"]["R-9000009"]["sellInQty"], 0)

    def test_new_account_in_window_gets_retailer_and_store(self):
        out, summary = B.build(self.bikes, template(3))
        self.assertIn("R-9000002", out["sales"])
        ids = {r["id"] for r in out["retailers"]}
        self.assertIn("R-9000002", ids)
        self.assertIn("S-9000002", {s["id"] for s in out["stores"]})
        self.assertEqual(next(r for r in out["retailers"] if r["id"] == "R-9000002")["name"], "SAMPLE BIKE SHOP")
        self.assertEqual(summary["retailersAdded"], 1)

    def test_new_account_gets_territory_by_number(self):
        t = template(3)
        t["stores"][0].update(territoryId="us-xx-12", regionId="us-xx")
        self.bikes["records"][2]["territory"] = "US-12"
        out, summary = B.build(self.bikes, t)
        store = next(s for s in out["stores"] if s["id"] == "S-9000002")
        self.assertEqual((store["territoryId"], store["regionId"]), ("us-xx-12", "us-xx"))
        self.assertEqual(summary["addedWithoutTerritory"], 0)

    def _move(self, *rows):
        t = template(3)
        t["retailers"][0]["territoryId"] = "us-xx-12"
        t["stores"] = [
            {"id": "S-9000001", "retailerId": "R-9000001", "territoryId": "us-xx-12", "regionId": "us-xx"},
            {"id": "S-9000009", "retailerId": "R-9000009", "territoryId": "us-yy-13", "regionId": "us-yy"}]
        self.bikes["records"] = []
        for code, si in rows:
            r = rec("9000001", "TARMAC", "TARMAC", si, [0] * 4, [0] * 4)
            r["territory"] = code
            self.bikes["records"].append(r)
        out, summary = B.build(self.bikes, t)
        self.assertEqual(t["retailers"][0]["territoryId"], "us-xx-12")  # template untouched
        store = out["stores"][0]
        return out["retailers"][0]["territoryId"], store["territoryId"], store["regionId"], summary

    def test_existing_retailer_moves_with_its_store(self):
        r, st, reg, summary = self._move(("US-13", [1, 1, 1, 1]))
        self.assertEqual((r, st, reg), ("us-yy-13", "us-yy-13", "us-yy"))
        self.assertEqual(summary["retailersMoved"], 1)

    def test_latest_activity_wins_when_history_spans_territories(self):
        self.assertEqual(self._move(("US-12", [9, 9, 9, 0]), ("US-13", [0, 0, 0, 1]))[0], "us-yy-13")
        self.assertEqual(self._move(("US-13", [9, 9, 9, 0]), ("US-12", [0, 0, 0, 1]))[0], "us-xx-12")

    def test_tie_or_unknown_territory_does_not_move(self):
        r, _, _, summary = self._move(("US-12", [0, 0, 0, 1]), ("US-13", [0, 0, 0, 1]))
        self.assertEqual((r, summary["territoryTiesLeftAlone"]), ("us-xx-12", 1))
        self.assertEqual(self._move(("US-99", [1, 1, 1, 1]))[0], "us-xx-12")

    def test_ambiguous_or_unknown_territory_is_left_blank(self):
        idx = B.territory_index({"stores": [
            {"territoryId": "us-xx-12", "regionId": "us-xx"},
            {"territoryId": "us-yy-12", "regionId": "us-yy"},
            {"territoryId": "ca-e-10-11", "regionId": "ca-e"}]})
        self.assertEqual(B.resolve_territory("US-12", idx), ("", ""))
        self.assertEqual(B.resolve_territory("US-99", idx), ("", ""))
        self.assertEqual(B.resolve_territory("CA-11", idx), ("ca-e-10-11", "ca-e"))

    def test_account_only_outside_window_is_dropped(self):
        out, _ = B.build(self.bikes, template(3))
        self.assertNotIn("R-9000003", out["sales"])
        self.assertNotIn("R-9000003", {r["id"] for r in out["retailers"]})

    def test_explicit_month_count(self):
        out, _ = B.build(self.bikes, template(3), months=4)
        self.assertEqual(out["meta"]["months"], MONTHS)
        self.assertIn("R-9000003", out["sales"])

    def test_template_sections_preserved(self):
        t = template(3)
        out, _ = B.build(self.bikes, t)
        self.assertEqual(out["territories"], t["territories"])
        self.assertEqual(out["retailers"][0], t["retailers"][0])

    def test_no_months_is_an_error(self):
        with self.assertRaises(ValueError):
            B.build({"meta": {}, "records": []}, template(3))


if __name__ == "__main__":
    unittest.main()
