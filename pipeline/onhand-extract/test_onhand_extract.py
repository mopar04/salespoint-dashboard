#!/usr/bin/env python3
"""Self-test for onhand_extract using SYNTHETIC fixtures only (fake retailers,
fake models -- no real business data). Proves parse + identity join + sum-to-line
+ quarantine + output shape without needing the real 60-300 MB files.
Run: python3 test_onhand_extract.py
"""
import unittest

import onhand_extract as oe

CATALOG = {
    "retailers": [
        {"i": 0, "name": "TREK TOWN CYCLES - 1000001"},
        {"i": 1, "name": "BOBS BIKES - 1000002"},
    ],
    "models": [
        {"i": 0, "model": "LEVO EXPERT"},
        {"i": 1, "model": "TARMAC SL8 PRO"},
        {"i": 2, "model": "DEMO 11 FRAMESET"},
        {"i": 3, "model": "LEVO EXPERT"},   # second size variant, same exact name
    ],
    "facts": [[0, 0, 5, 1, 5], [0, 1, 3, 1, 3], [0, 2, 1, 1, 1], [0, 3, 2, 1, 2], [1, 0, 2, 1, 2]],
}

BRIDGE = (
    "py27_model,source_history_models\n"
    "LEVO EXPERT,LEVO COMP\n"
    "TARMAC SL8 PRO,DEMO 11\n"
    "DEMO 11 FRAMESET,DEMO 11\n"
)


def _utf16_tsv(rows):
    return ("\ufeff" + "\r\n".join("\t".join(r) for r in rows)).encode("utf-16")


class OnHandTests(unittest.TestCase):
    def setUp(self):
        self.catalog = oe.load_catalog(CATALOG)
        self.bridge = oe.load_bridge(BRIDGE, self.catalog["model_name_to_indices"])

    def _run(self, rows, domain="bike", max_single_row=500):
        header = ["Customer", "Item Line", "Item Category Map", "Item Model", "",
                  "January 2026", "February 2026"]
        return oe.extract_onhand(oe.decode_source(_utf16_tsv([header] + rows)),
                                 self.catalog, self.bridge, domain, max_single_row)

    def test_exact_match_latest_month_keyed_by_name(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "8", "10"]]
        r = self._run(rows)
        cell = r["feed"]["onhand"]["0"]["LEVO EXPERT"]
        self.assertEqual(cell["qty"], 10)
        self.assertEqual(cell["asOf"], "February 2026")
        self.assertEqual(cell["via"], "mapped")

    def test_size_variants_sum_to_one_line(self):
        rows = [
            ["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "6"],
            ["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "4"],
        ]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"]["0"]["LEVO EXPERT"]["qty"], 10)
        self.assertEqual(r["diagnostics"]["emitted_pairs"], 1)

    def test_bridged_legacy_single_line(self):
        rows = [["BOBS BIKES - 1000002", "B", "LEVO", "LEVO COMP", "Available Quantity", "", "5"]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"]["1"]["LEVO EXPERT"]["qty"], 5)
        self.assertEqual(r["feed"]["onhand"]["1"]["LEVO EXPERT"]["via"], "bridged")

    def test_cross_line_bridge_not_summed(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "X", "DEMO 11", "Available Quantity", "7", "7"]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"], {})
        self.assertEqual(r["diagnostics"]["ambiguous_cross_line_rows"], 1)

    def test_quarantine_single_giant_row(self):
        # one absurd row (a mis-attributed subtotal) -> held OUT, surfaced
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "96120"]]
        r = self._run(rows, max_single_row=500)
        self.assertEqual(r["feed"]["onhand"], {})           # not emitted
        self.assertEqual(r["diagnostics"]["quarantined_pairs"], 1)
        q = r["quarantine"][0]
        self.assertEqual(q["model"], "LEVO EXPERT")
        self.assertEqual(q["maxSingleRow"], 96120)
        self.assertEqual(q["contributingRows"], 1)

    def test_quarantine_does_not_clip_legit_many_small_rows(self):
        # 10 legit size rows of 40 each = 400 total, each row small -> emitted, not quarantined
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "40"] for _ in range(10)]
        r = self._run(rows, max_single_row=500)
        self.assertEqual(r["feed"]["onhand"]["0"]["LEVO EXPERT"]["qty"], 400)
        self.assertEqual(r["diagnostics"]["quarantined_pairs"], 0)

    def test_quarantine_threshold_is_tunable(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "600"]]
        # default 500 -> quarantined
        self.assertEqual(self._run(rows, max_single_row=500)["diagnostics"]["quarantined_pairs"], 1)
        # raised to 1000 -> emitted
        r = self._run(rows, max_single_row=1000)
        self.assertEqual(r["feed"]["onhand"]["0"]["LEVO EXPERT"]["qty"], 600)
        self.assertEqual(r["diagnostics"]["quarantined_pairs"], 0)

    def test_grand_total_row_skipped_not_attributed(self):
        # A real retailer row, then a Grand Total rollup row with a huge value.
        # The rollup must be skipped, NOT carried forward onto the retailer.
        rows = [
            ["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "9"],
            ["Grand Total", "", "", "LEVO EXPERT", "Available Quantity", "", "96120"],
        ]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"]["0"]["LEVO EXPERT"]["qty"], 9)   # only the real row
        self.assertEqual(r["diagnostics"]["skipped_total_rows"], 1)
        self.assertEqual(r["diagnostics"]["quarantined_pairs"], 0)            # never even reached quarantine

    def test_total_in_customer_cell_skipped(self):
        rows = [
            ["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", "5"],
            ["", "B", "LEVO", "Total", "Available Quantity", "", "70000"],
        ]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"]["0"]["LEVO EXPERT"]["qty"], 5)
        self.assertEqual(r["diagnostics"]["skipped_total_rows"], 1)

    def test_blank_is_not_zero(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "", ""]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"], {})
        self.assertEqual(r["diagnostics"]["zero_or_blank_rows"], 1)

    def test_reported_zero_not_emitted(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "0", "0"]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"], {})

    def test_unmatched_retailer_surfaced(self):
        rows = [["MYSTERY SHOP - 9999999", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "4", "4"]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"], {})
        self.assertEqual(r["diagnostics"]["unmatched_retailer_rows"], 1)

    def test_unmatched_model_surfaced(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "X", "NONEXISTENT BIKE", "Available Quantity", "4", "4"]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"], {})
        self.assertEqual(r["diagnostics"]["unmatched_model_rows"], 1)

    def test_domain_guard_rejects_equipment_row(self):
        rows = [["TREK TOWN CYCLES - 1000001", "E", "HELMET", "LEVO EXPERT", "Available Quantity", "9", "9"]]
        r = self._run(rows, domain="bike")
        self.assertEqual(r["feed"]["onhand"], {})
        self.assertEqual(r["diagnostics"]["skipped_wrong_domain_rows"], 1)

    def test_sparse_carry_forward(self):
        rows = [
            ["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "", "", ""],
            ["", "", "", "", "Available Quantity", "6", "11"],
        ]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"]["0"]["LEVO EXPERT"]["qty"], 11)

    def test_negative_flagged_not_emitted(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "5", "-3"]]
        r = self._run(rows)
        self.assertEqual(r["feed"]["onhand"], {})
        self.assertEqual(r["diagnostics"]["negative_value_rows"], 1)

    def test_horizon_validation_flag(self):
        rows = [["TREK TOWN CYCLES - 1000001", "B", "LEVO", "LEVO EXPERT", "Available Quantity", "8", "10"]]
        r = self._run(rows)
        self.assertFalse(r["diagnostics"]["horizon_valid"])
        self.assertEqual(r["diagnostics"]["horizon_months"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
