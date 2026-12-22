"""Exports are read by column name, so extra columns don't shift the data."""
import os
import tempfile
import unittest

import pipeline as pl
import sales_extract as sx

MONTHS = [f"{m} 2026" for m in (
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December")]
ROW = {"Channel": "INDEPENDENT RETAIL", "Terr Division": "US",
       "Terr Region": "EXAMPLE", "Territory": "99",
       "Customer": "EXAMPLE CYCLES - 9000001", "Location State": "CA",
       "Location City": "ANYTOWN", "Location Full": "1 EXAMPLE ST",
       "Item Line": "B", "Rider Exp / Alt Prod": "ROAD",
       "Item Category Map": "TARMAC", "Item Model": "TARMAC SL8"}
NEW = ["Channel", "Terr Division", "Terr Region", "Territory", "Customer",
       "Location State", "Location City", "Location Full", "Item Line",
       "Rider Exp / Alt Prod", "Item Category Map", "Item Model"]


class Layouts(unittest.TestCase):
    def write(self, cols, name):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        rows = [cols + [""] + MONTHS]
        for i, metric in enumerate(sx.METRIC_KEYS):
            rows.append(["Grand Total" if n == 0 else "Total" for n in range(len(cols))]
                        + [metric] + ["9,999"] * 12)
            rows.append([ROW[c] for c in cols] + [metric] + [str(i + 1)] * 11 + [""])
            if "Channel" in cols:
                for ch, acct in (("SPECIALIZED RETAIL", 9000002), ("ECOMMERCE", 9000003)):
                    other = dict(ROW, Channel=ch, Customer=f"{ch} - {acct}")
                    rows.append([other[c] for c in cols] + [metric] + ["500"] * 12)
        rows.append(["short"])
        path = os.path.join(tmp.name, name)
        with open(path, "w", encoding="utf-16") as f:
            f.write("\n".join("\t".join(r) for r in rows))
        return path

    def test_new_layout_extracts_the_same_records(self):
        old = self.write(sx.STRUCT_COLUMNS, "Bike 12mo US 10.20.csv")
        new = self.write(NEW, "Bike 12mo US 11.29.csv")
        self.assertEqual(sx.read_header(new), (MONTHS, []))
        a, da = sx.extract(old, "B")
        b, db = sx.extract(new, "B")
        self.assertEqual(len(b), 1)
        self.assertEqual(a, b)
        self.assertEqual(da["metricTotals"], db["metricTotals"])
        self.assertEqual(db["totalRowsSkipped"], 4)
        self.assertEqual(db["otherChannelRows"],
                         {"SPECIALIZED RETAIL": 4, "ECOMMERCE": 4})
        self.assertEqual(db["shortRowsSkipped"], 1)

    def test_new_layout_is_classified(self):
        info = pl.classify_file(self.write(NEW, "Bike 12mo US 11.29.csv"))
        self.assertIsNone(info["error"])
        self.assertEqual((info["domain"], info["markets"]), ("B", ["US"]))
        self.assertIn("Specialized Retail", info["note"])

    def test_missing_column_is_reported_not_guessed(self):
        cols = [c for c in NEW if c != "Territory"]
        info = pl.classify_file(self.write(cols, "Bike 12mo US 11.29.csv"))
        self.assertTrue(info["error"])


if __name__ == "__main__":
    unittest.main()
