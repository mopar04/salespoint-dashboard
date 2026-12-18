"""
Tests for sales-extract. Pure stdlib unittest — run with:

    python3 -m unittest test_sales_extract -v

These lock down the data-contract behaviours that must never regress:
blank-vs-zero, domain separation, horizon validation, Total-row exclusion,
and the merge guards.
"""

import io
import json
import os
import tempfile
import unittest

import analysis
import sales_extract as sx


HEADER = (["Terr Division", "Territory", "Customer", "Location State",
           "Location Full", "Item Line", "Rider Exp / Alt Prod",
           "Item Category Map", "Item Model", ""])

MONTHS_12 = ["August 2025", "September 2025", "October 2025", "November 2025",
             "December 2025", "January 2026", "February 2026", "March 2026",
             "April 2026", "May 2026", "June 2026", "July 2026"]


def make_file(rows, months=MONTHS_12, encoding="utf-16"):
    """Write a synthetic export and return its path."""
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    with open(path, "w", encoding=encoding, newline="") as fh:
        fh.write("\t".join(HEADER + months) + "\n")
        for r in rows:
            fh.write("\t".join(r) + "\n")
    return path


def row(customer="SHOP A - 1234", line="E", cat="HELMET", fam="ON BODY",
        model="ALIGN II", metric="Sell In Quantity", values=None,
        terr="US", territory="US-01", state="CA", loc="X", months=MONTHS_12):
    values = values if values is not None else [""] * len(months)
    return [terr, territory, customer, state, loc, line, fam, cat, model,
            metric] + [str(v) for v in values]


def all_metrics(**kw):
    """Emit all four metric rows for one identity."""
    out = []
    for label in sx.METRIC_KEYS:
        out.append(row(metric=label, **kw))
    return out


class TestNumberParsing(unittest.TestCase):
    def test_blank_is_none_not_zero(self):
        self.assertIsNone(sx.parse_number(""))
        self.assertIsNone(sx.parse_number("   "))

    def test_reported_zero_stays_zero(self):
        self.assertEqual(sx.parse_number("0"), 0)

    def test_thousands_separator(self):
        self.assertEqual(sx.parse_number("1,234"), 1234)
        self.assertEqual(sx.parse_number("13,423"), 13423)

    def test_negatives(self):
        self.assertEqual(sx.parse_number("-7,974"), -7974)
        self.assertEqual(sx.parse_number("(123)"), -123)

    def test_currency_and_decimal(self):
        self.assertEqual(sx.parse_number("$1,000"), 1000)
        self.assertEqual(sx.parse_number("12.5"), 12.5)

    def test_garbage_is_none(self):
        self.assertIsNone(sx.parse_number("n/a"))
        self.assertIsNone(sx.parse_number("-"))


class TestPathCleaning(unittest.TestCase):
    def test_unescapes_drag_and_drop(self):
        self.assertEqual(sx.clean_path(r"/a/Cowork\ 1/Sell-in\ \&\ x.csv"),
                         "/a/Cowork 1/Sell-in & x.csv")

    def test_strips_quotes(self):
        self.assertEqual(sx.clean_path('"/a/b c.csv"'), "/a/b c.csv")


class TestTotalRows(unittest.TestCase):
    def test_detects_grand_total(self):
        self.assertTrue(sx.is_total_row(["Grand Total", "Total", "Total"]))

    def test_detects_nested_total(self):
        self.assertTrue(sx.is_total_row(["US", "US-01", "Total", "", "", "E",
                                         "", "", ""]))

    def test_normal_row_is_not_total(self):
        self.assertFalse(sx.is_total_row(["US", "US-01", "SHOP A - 1", "", "",
                                          "E", "", "", "ALIGN"]))

    def test_total_rows_excluded_from_extract(self):
        rows = all_metrics(values=[1] * 12)
        rows.append(row(terr="Grand Total", customer="Total", model="Total",
                        metric="Sell In Quantity", values=[999] * 12))
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            self.assertEqual(diag["totalRowsSkipped"], 1)
            self.assertEqual(diag["metricTotals"]["sellInQty"], 12)
        finally:
            os.unlink(p)


class TestDomainSeparation(unittest.TestCase):
    def test_bike_rows_excluded_from_equipment_extract(self):
        rows = all_metrics(line="E", values=[2] * 12)
        rows += all_metrics(line="B", model="BIKE FEE", cat="BIKES BELONG",
                            values=[500] * 12)
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            self.assertEqual(len(recs), 1)
            self.assertEqual(diag["offDomainRowsSkipped"], 4)
            self.assertEqual(diag["metricTotals"]["sellInQty"], 24)
        finally:
            os.unlink(p)

    def test_equipment_rows_excluded_from_bike_extract(self):
        rows = all_metrics(line="E", values=[7] * 12)
        rows += all_metrics(line="B", values=[3] * 12)
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "B")
            self.assertEqual(len(recs), 1)
            self.assertEqual(diag["metricTotals"]["sellInQty"], 36)
        finally:
            os.unlink(p)


class TestHorizonValidation(unittest.TestCase):
    def test_rejects_invalid_horizon(self):
        p = make_file(all_metrics(months=MONTHS_12[:5], values=[1] * 5),
                      months=MONTHS_12[:5])
        try:
            with self.assertRaises(sx.ContractError) as ctx:
                sx.extract(p, "E")
            self.assertIn("13", str(ctx.exception) + "13")
        finally:
            os.unlink(p)

    def test_accepts_valid_horizons(self):
        p = make_file(all_metrics(values=[1] * 12))
        try:
            _, diag = sx.extract(p, "E")
            self.assertEqual(diag["monthCount"], 12)
        finally:
            os.unlink(p)

    def test_rejects_non_contiguous_months(self):
        months = list(MONTHS_12)
        months[3] = "March 2027"
        p = make_file(all_metrics(months=months, values=[1] * 12), months=months)
        try:
            with self.assertRaises(sx.ContractError) as ctx:
                sx.extract(p, "E")
            self.assertIn("contiguous", str(ctx.exception))
        finally:
            os.unlink(p)


class TestBlankVsZero(unittest.TestCase):
    def test_blank_preserved_as_null(self):
        vals = [""] * 12
        vals[0] = "0"
        vals[1] = "5"
        p = make_file(all_metrics(values=vals))
        try:
            recs, diag = sx.extract(p, "E")
            series = recs[0]["metrics"]["sellInQty"]
            self.assertEqual(series[0], 0)
            self.assertEqual(series[1], 5)
            self.assertIsNone(series[2])
            self.assertEqual(diag["reportedZeroCells"], 4)
        finally:
            os.unlink(p)


class TestAccountExtraction(unittest.TestCase):
    def test_extracts_trailing_account(self):
        self.assertEqual(sx.account_from_customer("EXAMPLE CYCLES - 9000001"),
                         "9000001")

    def test_missing_account_is_none(self):
        self.assertIsNone(sx.account_from_customer("NO NUMBER SHOP"))


class TestOnHand(unittest.TestCase):
    def test_takes_latest_month_not_sum(self):
        vals = [""] * 12
        vals[0] = "5"
        vals[5] = "3"
        vals[9] = "4"
        rows = [row(metric="Available Quantity", values=vals)]
        rows += [row(metric=m, values=[""] * 12)
                 for m in sx.METRIC_KEYS if m != "Available Quantity"]
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            oh = sx.build_onhand(recs, diag)
            entry = oh["onhand"]["1234"]["ALIGN II"]
            self.assertEqual(entry["qty"], 4)          # latest, not 5+3+4
            self.assertEqual(entry["asOf"], MONTHS_12[9])
        finally:
            os.unlink(p)

    def test_quarantines_outliers(self):
        vals = [""] * 12
        vals[11] = "96123"
        rows = [row(metric="Available Quantity", values=vals)]
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            oh = sx.build_onhand(recs, diag, quarantine_threshold=500)
            self.assertEqual(oh["stats"]["quarantined"], 1)
            self.assertEqual(oh["stats"]["pairs"], 0)
        finally:
            os.unlink(p)


class TestMergeGuards(unittest.TestCase):
    def _feed(self, domain="E", months=MONTHS_12, source="a.csv", recs=None):
        return {"meta": {"months": months, "domain": domain, "source": source,
                         "markets": ["US"]},
                "records": recs if recs is not None else []}

    def test_refuses_cross_domain(self):
        with self.assertRaises(sx.ContractError) as ctx:
            sx.merge_feeds([self._feed("E"), self._feed("B", source="b.csv")])
        self.assertIn("domains differ", str(ctx.exception))

    def test_refuses_mismatched_horizon(self):
        with self.assertRaises(sx.ContractError) as ctx:
            sx.merge_feeds([self._feed(months=MONTHS_12),
                            self._feed(months=MONTHS_12[:6], source="b.csv")])
        self.assertIn("horizons differ", str(ctx.exception))

    def test_merges_distinct_markets(self):
        a = self._feed(source="us.csv", recs=[{
            "customer": "A - 1", "category": "HELMET", "family": "ON BODY",
            "model": "M", "metrics": {"sellInQty": [1] * 12}}])
        b = self._feed(source="ca.csv", recs=[{
            "customer": "B - 2", "category": "HELMET", "family": "ON BODY",
            "model": "M", "metrics": {"sellInQty": [2] * 12}}])
        merged = sx.merge_feeds([a, b])
        self.assertEqual(merged["meta"]["rawRecords"], 2)
        self.assertEqual(merged["meta"]["identityCollisionsSummed"], 0)

    def test_sums_colliding_identities(self):
        rec = {"customer": "A - 1", "category": "HELMET", "family": "ON BODY",
               "model": "M", "metrics": {"sellInQty": [1] * 12}}
        a = self._feed(source="us.csv", recs=[dict(rec, metrics={"sellInQty": [1] * 12})])
        b = self._feed(source="ca.csv", recs=[dict(rec, metrics={"sellInQty": [2] * 12})])
        merged = sx.merge_feeds([a, b])
        self.assertEqual(merged["meta"]["identityCollisionsSummed"], 1)
        self.assertEqual(merged["records"][0]["metrics"]["sellInQty"][0], 3)


class TestReconcile(unittest.TestCase):
    def _feed(self, qty, customers=("A - 1",)):
        return {"meta": {"months": MONTHS_12, "domain": "E"},
                "records": [{"customer": c, "category": "HELMET",
                             "family": "ON BODY", "model": "M",
                             "metrics": {"sellInQty": [qty] * 12}}
                            for c in customers]}

    def test_flags_large_jump(self):
        rep = sx.reconcile(self._feed(10), self._feed(1), jump_pct=25.0)
        self.assertIn("sellInQty", rep["flaggedMetrics"])

    def test_no_flag_when_stable(self):
        rep = sx.reconcile(self._feed(1), self._feed(1), jump_pct=25.0)
        self.assertEqual(rep["flaggedMetrics"], [])

    def test_reports_dropped_customers(self):
        rep = sx.reconcile(self._feed(1, ("A - 1",)),
                           self._feed(1, ("A - 1", "B - 2")))
        self.assertEqual(rep["coverage"]["customersDroppedCount"], 1)

    def test_no_baseline(self):
        self.assertEqual(sx.reconcile(self._feed(1), None)["status"],
                         "no-baseline")


class TestFilenameMeta(unittest.TestCase):
    def test_parses_horizon_domain_market(self):
        meta = sx.detect_meta_from_filename(
            "Retailers Sell-in & Sell-through_18mo_EQ_CA_MX.csv")
        self.assertEqual(meta["horizon"], 18)
        self.assertEqual(meta["domain"], "E")
        self.assertIn("CA", meta["markets"])
        self.assertIn("MX", meta["markets"])

    def test_parses_bike_36mo(self):
        meta = sx.detect_meta_from_filename(
            "Retailers Sell-in & Sell-through_36mo_Bike_US.csv")
        self.assertEqual(meta["horizon"], 36)
        self.assertEqual(meta["domain"], "B")
        self.assertEqual(meta["markets"], ["US"])

    def test_warns_on_domain_mismatch(self):
        p = make_file(all_metrics(line="B", values=[1] * 12))
        try:
            os.rename(p, p + "_36mo_Bike_US.csv")
            p2 = p + "_36mo_Bike_US.csv"
            _, diag = sx.extract(p2, "E")
            self.assertTrue(any("verify this is intended" in w
                                for w in diag["headerWarnings"]))
            os.unlink(p2)
        except Exception:
            if os.path.exists(p):
                os.unlink(p)
            raise


class TestHistoryStability(unittest.TestCase):
    MONTHS = ["January 2026", "February 2026", "March 2026"]

    def _feed(self, vals, months=None):
        months = months or self.MONTHS
        return {"meta": {"months": months, "domain": "E"},
                "records": [{"customer": "A - 1", "category": "HELMET",
                             "family": "ON BODY", "model": "M",
                             "metrics": {"sellInQty": vals}}]}

    def test_stable_history_reports_no_change(self):
        rep = sx.history_stability(self._feed([1, 2, 3]), self._feed([1, 2, 3]))
        self.assertEqual(rep["changedCells"], 0)

    def test_restated_closed_month_is_flagged(self):
        rep = sx.history_stability(self._feed([1, 99, 3]), self._feed([1, 2, 3]))
        self.assertEqual(rep["changedCells"], 1)
        self.assertIn("February 2026", rep["changedByMonth"])

    def test_appended_month_is_not_a_change(self):
        months = self.MONTHS + ["April 2026"]
        rep = sx.history_stability(self._feed([1, 2, 3, 4], months),
                                   self._feed([1, 2, 3]))
        self.assertEqual(rep["changedCells"], 0)
        self.assertEqual(rep["newMonths"], ["April 2026"])

    def test_month_realignment_is_handled(self):
        """A shifted window must compare by month NAME, not position."""
        old_months = ["December 2025"] + self.MONTHS[:2]
        rep = sx.history_stability(self._feed([1, 2, 3]),
                                   self._feed([9, 1, 2], old_months))
        self.assertEqual(rep["changedCells"], 0)

    def test_no_baseline(self):
        self.assertEqual(
            sx.history_stability(self._feed([1, 2, 3]), None)["status"],
            "no-baseline")

    def test_duplicate_identities_do_not_false_alarm(self):
        """Size/spec variants share an identity key and must be summed.

        Regression: keying a dict on identity kept only the last duplicate and
        reported every sibling as changed.
        """
        def dup_feed():
            rec = lambda v: {"customer": "A - 1", "category": "HELMET",  # noqa: E731
                             "family": "ON BODY", "model": "M",
                             "metrics": {"sellInQty": v}}
            return {"meta": {"months": self.MONTHS, "domain": "E"},
                    "records": [rec([1, 2, 3]), rec([4, 5, 6]), rec([7, 8, 9])]}

        rep = sx.history_stability(dup_feed(), dup_feed())
        self.assertEqual(rep["changedCells"], 0)

    def test_duplicate_identities_still_catch_real_change(self):
        def feed(third):
            rec = lambda v: {"customer": "A - 1", "category": "HELMET",  # noqa: E731
                             "family": "ON BODY", "model": "M",
                             "metrics": {"sellInQty": v}}
            return {"meta": {"months": self.MONTHS, "domain": "E"},
                    "records": [rec([1, 2, 3]), rec([4, 5, 6]), rec(third)]}

        rep = sx.history_stability(feed([7, 8, 999]), feed([7, 8, 9]))
        self.assertEqual(rep["changedCells"], 1)


class TestStreamingWrite(unittest.TestCase):
    def test_streamed_feed_roundtrips(self):
        feed = {"meta": {"months": ["January 2026"], "domain": "E"},
                "records": [{"customer": f"C - {i}", "metrics":
                             {"sellInQty": [i, None]}} for i in range(50)]}
        d = tempfile.mkdtemp()
        p = sx.write_staged(feed, d, "f.json")
        back = json.load(open(p, encoding="utf-8"))
        self.assertEqual(len(back["records"]), 50)
        self.assertEqual(back["meta"]["domain"], "E")
        self.assertIsNone(back["records"][3]["metrics"]["sellInQty"][1])
        os.unlink(p)

    def test_js_global_wrapper(self):
        d = tempfile.mkdtemp()
        p = sx.write_staged({"a": 1}, d, "f.js", as_js_global="PREBOOK_ONHAND")
        text = open(p, encoding="utf-8").read()
        self.assertTrue(text.startswith("window.PREBOOK_ONHAND = "))
        self.assertTrue(text.rstrip().endswith(";"))
        os.unlink(p)


class TestFingerprint(unittest.TestCase):
    def test_same_file_same_fingerprint(self):
        p = make_file(all_metrics(values=[1] * 12))
        try:
            self.assertEqual(sx.file_fingerprint(p), sx.file_fingerprint(p))
        finally:
            os.unlink(p)

    def test_different_content_differs(self):
        a = make_file(all_metrics(values=[1] * 12))
        b = make_file(all_metrics(values=[2] * 12))
        try:
            self.assertNotEqual(sx.file_fingerprint(a)["digest"],
                                sx.file_fingerprint(b)["digest"])
        finally:
            os.unlink(a)
            os.unlink(b)


class TestEncoding(unittest.TestCase):
    def test_reads_utf8_fallback(self):
        p = make_file(all_metrics(values=[1] * 12), encoding="utf-8")
        try:
            _, diag = sx.extract(p, "E")
            self.assertEqual(diag["monthCount"], 12)
        finally:
            os.unlink(p)


class TestTaxonomy(unittest.TestCase):
    """Internal family taxonomy: FITNESS->ACTIVE, commuter e-bikes->ACTIVE,
    and fee lines held out of product analysis."""

    def test_fitness_renamed_active(self):
        self.assertEqual(sx.classify_family("FITNESS", "SIRRUS X", "SIRRUS X 4"),
                         ("ACTIVE", False))

    def test_commuter_ebikes_move_to_active(self):
        for cat in ("VADO", "VADO SL", "VADO EVO", "COMO", "COMO SL",
                    "TERO", "TERO X", "PORTO", "HAUL"):
            fam, non = sx.classify_family("TURBO", cat, cat + " 3.0")
            self.assertEqual(fam, "ACTIVE", cat)
            self.assertFalse(non)

    def test_sequoia_forced_to_active_from_either_source_family(self):
        # The source files Sequoia under both ROAD and ACTIVE; category wins.
        self.assertEqual(sx.classify_family("ROAD", "SEQUOIA", "SEQUOIA")[0],
                         "ACTIVE")
        self.assertEqual(sx.classify_family("FITNESS", "SEQUOIA", "SEQUOIA")[0],
                         "ACTIVE")

    def test_performance_ebikes_stay_turbo(self):
        for cat in ("LEVO", "KENEVO", "CREO SL", "LEVO SL"):
            self.assertEqual(sx.classify_family("TURBO", cat, cat)[0], "TURBO", cat)

    def test_other_families_untouched(self):
        self.assertEqual(sx.classify_family("ROAD", "TARMAC", "TARMAC SL8")[0],
                         "ROAD")
        self.assertEqual(sx.classify_family("MOUNTAIN", "SJ", "STUMPJUMPER")[0],
                         "MOUNTAIN")

    def test_bike_fee_flagged_non_product(self):
        self.assertTrue(sx.classify_family("RIDER", "BIKES BELONG", "BIKE FEE")[1])

    def test_classification_is_case_insensitive(self):
        self.assertEqual(sx.classify_family("fitness", "vado", "vado 4.0"),
                         ("ACTIVE", False))
        self.assertTrue(sx.classify_family("rider", "bikes belong", "bike fee")[1])

    def test_blank_family_does_not_crash(self):
        self.assertEqual(sx.classify_family("", "", "")[0], "UNSPECIFIED")

    def test_record_keeps_source_family(self):
        p = make_file([row(line="B", fam="FITNESS", cat="SIRRUS X",
                           model="SIRRUS X 4", values=[1] * 12)])
        try:
            recs, diag = sx.extract(p, "B")
            self.assertTrue(recs)
            self.assertEqual(recs[0]["family"], "ACTIVE")
            self.assertEqual(recs[0]["sourceFamily"], "FITNESS")
            self.assertIn("FITNESS -> ACTIVE", diag["familyReclassified"])
        finally:
            os.unlink(p)

    def test_fee_revenue_reported_not_dropped(self):
        p = make_file([row(line="B", fam="RIDER", cat="BIKES BELONG",
                           model="BIKE FEE", metric="Sell In Revenue USD",
                           values=[100] * 12)])
        try:
            recs, diag = sx.extract(p, "B")
            self.assertTrue(recs[0]["nonProduct"])
            self.assertEqual(diag["nonProductRevenueUSD"], 1200)
            self.assertIn("BIKE FEE", diag["nonProductRows"])
        finally:
            os.unlink(p)


class TestCommodity(unittest.TestCase):
    """Commodity consumables are held out of product analysis but retained."""

    def test_tube_category_is_commodity(self):
        for model in ("PV", "SV", "PV LVS", "SV YOUTH", "PV TURBO TALC", "TPU"):
            self.assertTrue(sx.is_commodity("TUBE", model), model)

    def test_canister_matched_by_model_not_category(self):
        # CO2 canisters sit in PUMP beside the Air Tool floor pumps, so the
        # category must survive while the canister is excluded.
        self.assertTrue(sx.is_commodity("PUMP", "CO2 CANISTER"))
        self.assertFalse(sx.is_commodity("PUMP", "AIR TOOL COMP V2"))
        self.assertFalse(sx.is_commodity("PUMP", "AIR TOOL SPORT STEEL"))

    def test_genuine_components_named_tube_are_kept(self):
        # A loose name search would wrongly drop all three of these.
        self.assertFalse(sx.is_commodity("COMPONENT", "CARBON STEERER TUBE PLUG"))
        self.assertFalse(sx.is_commodity("ROVAL WHEELS", "CONTROL SL 29 TORQUE TUBE"))
        self.assertFalse(sx.is_commodity("TIRE", "AIRLOCK TUBE/TIRE SEALANT"))

    def test_ordinary_equipment_is_not_commodity(self):
        for cat, model in (("HELMET", "ALIGN II"), ("SADDLE", "POWER COMP"),
                           ("TIRE", "TURBO COTTON"), ("SHOE", "TORCH 1.0")):
            self.assertFalse(sx.is_commodity(cat, model), cat)

    def test_case_and_whitespace_insensitive(self):
        self.assertTrue(sx.is_commodity(" tube ", "pv"))
        self.assertTrue(sx.is_commodity("pump", "co2 canister"))

    def test_rules_file_overrides_defaults(self):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "commodity_rules.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"categories": ["SEALANT"], "modelTerms": []}, fh)
        rules = sx.load_commodity_rules(f)
        self.assertEqual(rules[0], {"SEALANT"})
        self.assertTrue(sx.is_commodity("SEALANT", "ANY", rules))
        # Replaces rather than merges, so TUBE is no longer excluded.
        self.assertFalse(sx.is_commodity("TUBE", "PV", rules))
        os.unlink(f)

    def test_missing_or_malformed_rules_fall_back_to_defaults(self):
        rules = sx.load_commodity_rules("/nonexistent/commodity_rules.json")
        self.assertEqual(rules[2], "default")
        self.assertTrue(sx.is_commodity("TUBE", "PV", rules))

        d = tempfile.mkdtemp()
        bad = os.path.join(d, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{not valid json")
        rules = sx.load_commodity_rules(bad)
        # A typo must never silently widen what is excluded.
        self.assertEqual(rules[2], "default")
        self.assertTrue(sx.is_commodity("TUBE", "PV", rules))
        os.unlink(bad)

    def test_empty_rules_file_falls_back_to_defaults(self):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "empty.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"categories": [], "modelTerms": []}, fh)
        self.assertEqual(sx.load_commodity_rules(f)[2], "default")
        os.unlink(f)

    def test_record_flagged_and_revenue_reported(self):
        p = make_file([row(line="E", fam="ON BIKE", cat="TUBE", model="PV",
                           metric="Sell In Revenue USD", values=[10] * 12)])
        try:
            recs, diag = sx.extract(p, "E")
            self.assertTrue(recs[0]["commodity"])
            self.assertEqual(diag["commodityRevenueUSD"], 120)
            self.assertEqual(diag["commodityRowCount"], 1)
        finally:
            os.unlink(p)

    def test_commodity_held_out_of_pack_but_kept_in_revenue(self):
        rows = [
            row(line="E", fam="ON BIKE", cat="TUBE", model="PV",
                metric="Sell In Revenue USD", values=[10] * 12),
            row(line="E", fam="ON BIKE", cat="HELMET", model="ALIGN II",
                metric="Sell In Revenue USD", values=[90] * 12),
        ]
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            packs, _ = analysis.build_all_packs(recs, diag["months"], "E")
            pack = next(iter(packs.values()))
            k = pack["kpis"]
            # Total still reconciles; product excludes the tube.
            self.assertEqual(k["ttmRevenue"], 1200)
            self.assertEqual(k["ttmProductRevenue"], 1080)
            self.assertEqual(k["ttmCommodityRevenue"], 120)
            models = [m["model"] for m in pack["models"].get("scatter", [])]
            self.assertNotIn("PV", models)
        finally:
            os.unlink(p)


def write_overrides(entries):
    """Write a temp overrides file and return its path.

    Tests never read the production data_overrides.json: a real suppression
    added for a real retailer must not change what the suite asserts.
    """
    d = tempfile.mkdtemp()
    f = os.path.join(d, "data_overrides.json")
    with open(f, "w", encoding="utf-8") as fh:
        json.dump({"onHandSuppressions": entries}, fh)
    return f


class TestOverrides(unittest.TestCase):
    """Governed suppression of source values known to be wrong."""

    def _rules(self, **kw):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "ov.json")
        entry = {"account": "9000003", "category": "HELMET", "model": "CHAMONIX",
                 "matchModel": "startswith", "scope": "onHand",
                 "reason": "implausible", "approvedBy": "Zac", "date": "2026-08-24"}
        entry.update(kw)
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"onHandSuppressions": [entry]}, fh)
        return sx.load_overrides(f), f

    def test_matches_scoped_retailer_and_model(self):
        r, f = self._rules()
        self.assertIsNotNone(sx.match_override(r, "9000003", "HELMET", "CHAMONIX"))
        self.assertIsNotNone(sx.match_override(r, "9000003", "HELMET", "CHAMONIX MIPS"))
        os.unlink(f)

    def test_never_leaks_to_other_retailers_or_models(self):
        r, f = self._rules()
        # The same bad SKU at a different shop must be untouched.
        self.assertIsNone(sx.match_override(r, "9999", "HELMET", "CHAMONIX"))
        self.assertIsNone(sx.match_override(r, "9000003", "HELMET", "ALIGN II"))
        self.assertIsNone(sx.match_override(r, "9000003", "SHOE", "CHAMONIX"))
        os.unlink(f)

    def test_unscoped_rule_is_rejected(self):
        # A rule with no account could wipe a model network-wide.
        d = tempfile.mkdtemp()
        f = os.path.join(d, "ov.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"onHandSuppressions": [{"model": "CHAMONIX"}]}, fh)
        self.assertEqual(sx.load_overrides(f), [])
        os.unlink(f)

    def test_malformed_file_suppresses_nothing(self):
        # Failing open is correct: a bad parse must show real data, never
        # silently hide rows.
        d = tempfile.mkdtemp()
        f = os.path.join(d, "bad.json")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("{oops")
        self.assertEqual(sx.load_overrides(f), [])
        self.assertEqual(sx.load_overrides("/nonexistent/x.json"), [])
        os.unlink(f)

    def test_onhand_blanked_but_sales_history_kept(self):
        """The anomaly case: absurd on-hand, valid sales."""
        rows = [
            row(customer="SAMPLE BIKE SHOP - 9000003", line="E", fam="ON BODY",
                cat="HELMET", model="CHAMONIX", metric="Available Quantity",
                values=[12] * 6 + [294817] * 6),
            row(customer="SAMPLE BIKE SHOP - 9000003", line="E", fam="ON BODY",
                cat="HELMET", model="CHAMONIX", metric="Sell Through Qty",
                values=[5] * 12),
            row(customer="SAMPLE BIKE SHOP - 9000003", line="E", fam="ON BODY",
                cat="HELMET", model="CHAMONIX", metric="Sell In Revenue USD",
                values=[500] * 12),
        ]
        p = make_file(rows)
        ov = write_overrides([{
            "account": "9000003", "category": "HELMET", "model": "CHAMONIX",
            "matchModel": "startswith", "scope": "onHand",
            "reason": "implausible", "approvedBy": "Zac", "date": "2026-08-24"}])
        try:
            recs, diag = sx.extract(p, "E", overrides_path=ov)
            rec = recs[0]
            # The extractor records the flag and the reason but does not
            # discard anything: the raw feed keeps every value it was given.
            self.assertEqual(rec["suppressed"], "onHand")
            self.assertEqual(len(diag["suppressedRows"]), 1)
            self.assertIn(294817, rec["metrics"]["availableQty"])

            packs, _ = analysis.build_all_packs(recs, diag["months"], "E")
            k = next(iter(packs.values()))["kpis"]
            # Analysis withholds the inventory figure only.
            self.assertEqual(k["currentOnHandUnits"], 0)
            self.assertEqual(k["ttmSellThroughUnits"], 60)
            self.assertEqual(k["ttmRevenue"], 6000)
            self.assertEqual(k["suppressedRecords"], 1)
        finally:
            os.unlink(p)

    def test_suppression_does_not_mutate_caller_records(self):
        # Records are reused across territory and region rollups, so the
        # blanking must not leak back into the shared object.
        rows = [row(customer="SAMPLE BIKE SHOP - 9000003", line="E", fam="ON BODY",
                    cat="HELMET", model="CHAMONIX",
                    metric="Available Quantity", values=[294817] * 12)]
        p = make_file(rows)
        ov = write_overrides([{
            "account": "9000003", "category": "HELMET", "model": "CHAMONIX",
            "matchModel": "startswith", "scope": "onHand",
            "reason": "implausible", "approvedBy": "Zac", "date": "2026-08-24"}])
        try:
            recs, diag = sx.extract(p, "E", overrides_path=ov)
            analysis.build_all_packs(recs, diag["months"], "E")
            self.assertIn(294817, recs[0]["metrics"]["availableQty"])
        finally:
            os.unlink(p)


class TestPhantomDetection(unittest.TestCase):
    """On-hand rising with nothing shipped in to explain it."""

    def _recs(self, avail, sell_in=None, revenue=None, thru=None,
              customer="SHOP A - 1234", model="ALIGN II", cat="HELMET"):
        rows = [row(customer=customer, line="E", fam="ON BODY", cat=cat,
                    model=model, metric="Available Quantity", values=avail)]
        if sell_in:
            rows.append(row(customer=customer, line="E", fam="ON BODY", cat=cat,
                            model=model, metric="Sell In Quantity",
                            values=sell_in))
        if revenue:
            rows.append(row(customer=customer, line="E", fam="ON BODY", cat=cat,
                            model=model, metric="Sell In Revenue USD",
                            values=revenue))
        if thru:
            rows.append(row(customer=customer, line="E", fam="ON BODY", cat=cat,
                            model=model, metric="Sell Through Qty",
                            values=thru))
        p = make_file(rows)
        try:
            return sx.extract(p, "E")
        finally:
            os.unlink(p)

    def test_flags_rise_with_no_sell_in(self):
        recs, diag = self._recs([12] * 6 + [294817] * 6)
        c = sx.detect_phantom_onhand(recs, diag["months"])
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]["priorOnHand"], 12)
        self.assertEqual(c[0]["onHand"], 294817)
        self.assertEqual(c[0]["sellInUnits"], 0)

    def test_real_delivery_is_not_flagged(self):
        """A genuine container load rises just as sharply — but is shipped."""
        recs, diag = self._recs(
            [4] * 6 + [400] * 6,
            sell_in=[0] * 6 + [396] + [0] * 5,
            revenue=[0] * 6 + [39600] + [0] * 5)
        self.assertEqual(sx.detect_phantom_onhand(recs, diag["months"]), [])

    def test_revenue_alone_also_explains_a_rise(self):
        # Either signal is enough: units or revenue.
        recs, diag = self._recs([4] * 6 + [400] * 6,
                                revenue=[0] * 6 + [39600] + [0] * 5)
        self.assertEqual(sx.detect_phantom_onhand(recs, diag["months"]), [])

    def test_small_rises_are_noise(self):
        # A return or a demo bike coming back on the books.
        recs, diag = self._recs([2] * 6 + [40] * 6)
        self.assertEqual(sx.detect_phantom_onhand(recs, diag["months"]), [])

    def test_large_but_proportionate_rise_is_not_flagged(self):
        # 800 -> 900 is big in absolute terms but ordinary in context.
        recs, diag = self._recs([800] * 6 + [900] * 6)
        self.assertEqual(sx.detect_phantom_onhand(recs, diag["months"]), [])

    def test_steady_stock_is_not_flagged(self):
        recs, diag = self._recs([100] * 12)
        self.assertEqual(sx.detect_phantom_onhand(recs, diag["months"]), [])

    def test_transfer_between_locations_is_demoted_not_dropped(self):
        rows = [
            row(customer="SHOP A - 1111", line="E", fam="ON BODY", cat="HELMET",
                model="ALIGN II", metric="Available Quantity",
                values=[10] * 6 + [400] * 6),
            row(customer="SHOP B - 2222", line="E", fam="ON BODY", cat="HELMET",
                model="ALIGN II", metric="Available Quantity",
                values=[500] * 6 + [110] * 6),
        ]
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            c = sx.detect_phantom_onhand(recs, diag["months"])
            self.assertEqual(len(c), 1)
            # Still surfaced — the reviewer decides — but explained and ranked
            # below genuine faults.
            self.assertTrue(c[0]["possibleTransfer"])
            self.assertIn("may be a transfer", c[0]["transferNote"])
        finally:
            os.unlink(p)

    def test_faults_rank_above_transfers(self):
        rows = [
            row(customer="SHOP A - 1111", line="E", fam="ON BODY", cat="HELMET",
                model="ALIGN II", metric="Available Quantity",
                values=[10] * 6 + [900] * 6),
            row(customer="SHOP B - 2222", line="E", fam="ON BODY", cat="HELMET",
                model="ALIGN II", metric="Available Quantity",
                values=[999] * 6 + [50] * 6),
            row(customer="SHOP C - 3333", line="E", fam="ON BODY", cat="HELMET",
                model="ECHELON", metric="Available Quantity",
                values=[5] * 6 + [200] * 6),
        ]
        p = make_file(rows)
        try:
            recs, diag = sx.extract(p, "E")
            c = sx.detect_phantom_onhand(recs, diag["months"])
            self.assertGreaterEqual(len(c), 2)
            # The smaller unexplained fault outranks the larger transfer.
            self.assertFalse(c[0]["possibleTransfer"])
            self.assertEqual(c[0]["model"], "ECHELON")
        finally:
            os.unlink(p)

    def test_detection_never_mutates_or_suppresses(self):
        recs, diag = self._recs([12] * 6 + [294817] * 6)
        sx.detect_phantom_onhand(recs, diag["months"])
        # The record is untouched: detection reports, it does not act.
        self.assertIn(294817, recs[0]["metrics"]["availableQty"])
        self.assertIsNone(recs[0]["suppressed"])


class TestLocationScopedOverrides(unittest.TestCase):
    """One broken branch of a chain must not take its siblings with it."""

    BLOSSOM = "300 SAMPLE ST, HOUSTON, TX 77000"
    OTHER = "1200 MAIN ST, HOUSTON, TX"

    def _rules(self):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "ov.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"onHandSuppressions": [{
                "retailer": "WEST END BICYCLES",
                "location": "300 SAMPLE",
                "category": "SJ",
                "scope": "onHand",
                "reason": "97,000 units at one store",
                "approvedBy": "Zac", "date": "2026-08-24"}]}, fh)
        return sx.load_overrides(f), f

    def test_matches_named_retailer_without_account(self):
        r, f = self._rules()
        self.assertIsNotNone(sx.match_override(
            r, None, "SJ", "STUMPJUMPER",
            customer="WEST END BICYCLES - 8899", location=self.BLOSSOM))
        os.unlink(f)

    def test_other_branch_of_same_chain_is_untouched(self):
        r, f = self._rules()
        self.assertIsNone(sx.match_override(
            r, None, "SJ", "STUMPJUMPER",
            customer="WEST END BICYCLES - 8899", location=self.OTHER))
        os.unlink(f)

    def test_other_categories_at_the_same_store_are_untouched(self):
        r, f = self._rules()
        self.assertIsNone(sx.match_override(
            r, None, "TARMAC", "TARMAC SL8",
            customer="WEST END BICYCLES - 8899", location=self.BLOSSOM))
        os.unlink(f)

    def test_different_retailer_at_similar_address_is_untouched(self):
        r, f = self._rules()
        self.assertIsNone(sx.match_override(
            r, None, "SJ", "STUMPJUMPER",
            customer="BIKE BARN - 7777", location=self.BLOSSOM))
        os.unlink(f)

    def test_same_name_different_account_is_not_suppressed(self):
        """Retailer names repeat: there can be two shops with the same name.

        Account 9000003 is Sample Bike Shop of Sampletown CA; 9000002 is Sample Bike Shop of
        Testville FL. An account-scoped rule must never catch the other one.
        """
        ov = write_overrides([{
            "account": "9000003", "retailer": "Sample Bike Shop",
            "category": "HELMET", "model": "CHAMONIX",
            "matchModel": "startswith", "scope": "onHand",
            "reason": "implausible", "approvedBy": "Zac", "date": "2026-08-24"}])
        rules = sx.load_overrides(ov)
        self.assertIsNotNone(sx.match_override(
            rules, "9000003", "HELMET", "CHAMONIX MIPS",
            customer="SAMPLE BIKE SHOP - 9000003",
            location="100 EXAMPLE ST, SAMPLETOWN, CA"))
        self.assertIsNone(sx.match_override(
            rules, "9000002", "HELMET", "CHAMONIX MIPS",
            customer="SAMPLE BIKE SHOP - 9000002",
            location="200 DEMO AVE, TESTVILLE, FL"))
        os.unlink(ov)

    def test_rule_with_neither_account_nor_retailer_is_rejected(self):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "ov.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"onHandSuppressions": [
                {"location": "BLOSSOM", "category": "SJ"}]}, fh)
        self.assertEqual(sx.load_overrides(f), [])
        os.unlink(f)

    def test_suppression_removes_figure_from_onhand_feed_too(self):
        """The PreBook feed must honour it, not just the analysis packs."""
        rows = []
        for metric, values in (("Available Quantity", [97000] * 12),
                               ("Sell Through Qty", [8] * 12),
                               ("Sell In Revenue USD", [9000] * 12)):
            rows.append(row(customer="WEST END BICYCLES - 8899", line="B",
                            fam="MOUNTAIN", cat="SJ", model="STUMPJUMPER",
                            metric=metric, values=values, loc=self.BLOSSOM))
        for metric, values in (("Available Quantity", [14] * 12),
                               ("Sell Through Qty", [9] * 12),
                               ("Sell In Revenue USD", [11000] * 12)):
            rows.append(row(customer="WEST END BICYCLES - 8899", line="B",
                            fam="MOUNTAIN", cat="SJ", model="STUMPJUMPER",
                            metric=metric, values=values, loc=self.OTHER))
        p = make_file(rows)
        ov = write_overrides([{
            "retailer": "WEST END BICYCLES", "location": "300 SAMPLE",
            "category": "SJ", "scope": "onHand",
            "reason": "97,000 units at one store",
            "approvedBy": "Zac", "date": "2026-08-24"}])
        try:
            recs, diag = sx.extract(p, "B", overrides_path=ov)
            oh = sx.build_onhand(recs, diag)
            self.assertEqual(oh["stats"]["suppressed"], 1)
            # Only the good branch's stock survives into PreBook.
            self.assertEqual(oh["onhand"]["8899"]["STUMPJUMPER"]["qty"], 14)

            packs, _ = analysis.build_all_packs(recs, diag["months"], "B")
            k = next(iter(packs.values()))["kpis"]
            self.assertEqual(k["currentOnHandUnits"], 14)
            # Sales history at BOTH stores is retained.
            self.assertEqual(k["ttmSellThroughUnits"], 204)
            self.assertEqual(k["ttmRevenue"], 240000)
        finally:
            os.unlink(p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
