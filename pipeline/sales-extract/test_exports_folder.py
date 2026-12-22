"""Shared Sales Data folder: discovery, newest-wins, ignored files."""
import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import destinations as D
import pipeline as pl
import sales_extract as sx


def export(folder, name, domain="B", markets=("US",), horizon=36):
    path = os.path.join(folder, name)
    open(path, "w").close()
    return {"path": path, "name": name, "kind": "export", "error": None,
            "domain": domain, "markets": list(markets), "horizon": horizon}


class ExportsFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def names(self, files):
        return sorted(f["name"] for f in files)

    def test_newest_pull_wins_per_domain_and_market(self):
        plan = pl.build_plan([
            export(self.dir, "Bike_US_10.20.26.csv"),
            export(self.dir, "Bike_US_12.15.26.csv"),
            export(self.dir, "Bike_CA_MX_10.20.26.csv", markets=("CA", "MX")),
            export(self.dir, "EQ_US_10.20.26.csv", domain="E", horizon=18)])
        self.assertEqual(plan["issues"], [])
        self.assertEqual(self.names(plan["bikes"]),
                         ["Bike_CA_MX_10.20.26.csv", "Bike_US_12.15.26.csv"])
        self.assertEqual(self.names(plan["superseded"]), ["Bike_US_10.20.26.csv"])
        self.assertEqual(len(plan["equipment"]), 1)

    def test_same_date_or_partial_overlap_still_stops_the_run(self):
        same = pl.build_plan([export(self.dir, "a_10.20.26.csv"),
                              export(self.dir, "b_10.20.26.csv")])
        self.assertTrue(same["issues"])
        overlap = pl.build_plan([
            export(self.dir, "c_10.20.26.csv", markets=("CA", "MX")),
            export(self.dir, "d_12.15.26.csv", markets=("CA",))])
        self.assertTrue(overlap["issues"])

    def test_notes_locks_and_samples_are_skipped(self):
        for n in ("READ ME.md", "Bundle 11.29.zip", "~$x.xlsx", ".DS_Store",
                  "Bike format reference.csv"):
            open(os.path.join(self.dir, n), "w").close()
        self.assertEqual(pl.classify_folder(self.dir), [])

    def test_yearless_stamp_is_never_in_the_future(self):
        with mock.patch.object(sx, "datetime", wraps=datetime) as dt:
            dt.now.return_value = datetime(2027, 1, 16)
            self.assertEqual(sx.pull_date_from_filename("US_12.20.csv")[0], "2026-12-20")
            self.assertEqual(sx.pull_date_from_filename("US_1.15.csv")[0], "2027-01-15")

    def test_current_export_names_supersede_october(self):
        old = [export(self.dir, "Retailers Sell-in & Sell-through_36mo_Bike_US_10.20.csv"),
               export(self.dir, "Retailers Sell-in & Sell-through_36mo_Bike_CA_MX_10.20.csv",
                      markets=("CA", "MX"))]
        new = [export(self.dir, "Retailers Sell-in & Sell-through Bike 36mo US 11.29.csv"),
               export(self.dir, "Retailers Sell-in & Sell-through Bike 36mo CA.MX 11.29.csv",
                      markets=("CA", "MX"))]
        plan = pl.build_plan(old + new)
        self.assertEqual(plan["issues"], [])
        self.assertEqual(self.names(plan["bikes"]), self.names(new))

    def test_folder_and_overrides_resolution(self):
        onedrive = os.path.join(self.dir, "Library", "CloudStorage", "OneDrive-X")
        cloud = os.path.join(onedrive, "Cowork")
        shared = os.path.join(onedrive, "Retailer Analysis Automation",
                              D.SALES_DATA_FOLDER_NAME)
        old_copy = os.path.join(cloud, "Retailer Analysis and Compliance", "imported",
                                "Retailer Analysis Automation", D.SALES_DATA_FOLDER_NAME)
        tool = os.path.join(cloud, "Data Intake Studio", "tools", "sales-extract")
        env = {"HOME": self.dir}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(sx, "OVERRIDES_FILE", os.path.join(self.dir, "none.json")):
            os.environ.pop("SALESPOINT_EXPORTS_DIR", None)
            os.environ.pop("SALESPOINT_OVERRIDES", None)
            self.assertEqual(D.find_exports_folder(),
                             os.path.join(self.dir, "Desktop", "Refresh Drop"))
            os.makedirs(old_copy)      # stale copy is never used for exports
            self.assertEqual(D.find_exports_folder(),
                             os.path.join(self.dir, "Desktop", "Refresh Drop"))
            os.makedirs(shared)
            os.makedirs(tool)
            rules = os.path.join(tool, "data_overrides.json")
            with open(rules, "w") as f:
                f.write('{"onHandSuppressions": [{"account": "9000001"}]}')
            self.assertEqual(D.find_exports_folder(), shared)
            self.assertEqual(sx.find_overrides_file(), rules)
            self.assertEqual(len(sx.load_overrides()), 1)
            os.environ["SALESPOINT_EXPORTS_DIR"] = "/elsewhere"
            self.assertEqual(D.find_exports_folder(), "/elsewhere")


if __name__ == "__main__":
    unittest.main()
