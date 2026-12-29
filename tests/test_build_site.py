import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_site  # noqa: E402


class TestBuildSite(unittest.TestCase):
    def test_parse_report_filename_variants(self):
        # Given standard AM, PM, and legacy undated-slot filenames
        # When parsed
        self.assertEqual(build_site.parse_report_id("2026-12-28-am.json"), ("2026-12-28", "am"))
        self.assertEqual(build_site.parse_report_id("2026-12-24-pm.json"), ("2026-12-24", "pm"))
        self.assertEqual(build_site.parse_report_id("2026-12-23.json"), ("2026-12-23", "pm"))
        self.assertIsNone(build_site.parse_report_id("notes.json"))
        self.assertIsNone(build_site.parse_report_id("2026-12-25-am.md"))

    def test_build_index_sorts_snapshots_and_tracks_ipo_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp) / "reports"
            reports.mkdir()
            (reports / "2026-12-24-am.json").write_text(json.dumps({
                "mode": "all",
                "date_label": "24 Dec 2026 (Thu)",
                "time_label": "10:00 AM IST",
                "sources": "Chittorgarh",
                "ipos": [{
                    "name": "Alpha Corp",
                    "category": "Mainboard",
                    "closing_today": True,
                    "close_date": "24 Dec",
                    "band": "₹100–₹105",
                    "gmp": "₹15",
                    "gmp_pct": "+14.3%",
                    "est_listing": "₹120",
                    "min_invest": "₹14,700",
                    "est_profit": "₹2,100",
                    "lot_note": "140 sh/lot",
                    "sub_total": "1.2x",
                    "sub_breakdown": "QIB 0.1x · NII 1.0x · Retail 2.0x",
                    "listing_date": "29 Dec",
                }],
            }), encoding="utf-8")
            (reports / "2026-12-24-pm.json").write_text(json.dumps({
                "mode": "closing",
                "date_label": "24 Dec 2026 (Thu)",
                "time_label": "4:00 PM IST",
                "sources": "Chittorgarh",
                "ipos": [{
                    "name": "Alpha Corp",
                    "category": "Mainboard",
                    "closing_today": True,
                    "close_date": "24 Dec",
                    "band": "₹100–₹105",
                    "gmp": "₹20",
                    "gmp_pct": "+19.0%",
                    "est_listing": "₹125",
                    "min_invest": "₹14,700",
                    "est_profit": "₹2,800",
                    "lot_note": "140 sh/lot",
                    "sub_total": "8.4x",
                    "sub_breakdown": "QIB 12.0x · NII 9.1x · Retail 4.5x",
                    "listing_date": "29 Dec",
                }],
            }), encoding="utf-8")
            # Invalid JSON file should not crash the whole build? No, fail-fast!

            data = build_site.build_index(reports)

            # Snapshots newest first (24 PM before 24 AM)
            self.assertEqual([s["id"] for s in data["snapshots"]], ["2026-12-24-pm", "2026-12-24-am"])
            pm_ipo = data["snapshots"][0]["ipos"][0]
            am_ipo = data["snapshots"][1]["ipos"][0]

            # Verdict rules match render_and_send.py (morning capped at NEUTRAL, 4PM qualifies STRONG)
            self.assertEqual(am_ipo["verdict"], "NEUTRAL")
            self.assertEqual(pm_ipo["verdict"], "STRONG")
            self.assertEqual(data["snapshots"][0]["counts"]["strong"], 1)
            self.assertEqual(data["snapshots"][0]["counts"]["neutral"], 0)
            self.assertEqual(data["snapshots"][0]["counts"]["weak"], 0)
            self.assertEqual(data["snapshots"][1]["counts"]["neutral"], 1)
            self.assertEqual(pm_ipo["gmp_confidence"], "MED")
            self.assertEqual(pm_ipo["gmp_confidence_label"], "MED")
            self.assertIsNone(pm_ipo["gmp_sources_count"])
            self.assertEqual(pm_ipo["retail_odds"], "Odds ~1 in 4")
            self.assertAlmostEqual(pm_ipo["gmp_pct_num"], 19.0)
            self.assertAlmostEqual(pm_ipo["sub_total_num"], 8.4)
            self.assertAlmostEqual(pm_ipo["min_invest_num"], 14700.0)
            self.assertFalse(pm_ipo["is_sme"])

            # Cross-day history is chronological (oldest -> newest)
            self.assertEqual(len(data["history"]), 1)
            alpha = data["history"][0]
            self.assertEqual(alpha["name"], "Alpha Corp")
            self.assertEqual([p["snapshot_id"] for p in alpha["points"]], ["2026-12-24-am", "2026-12-24-pm"])
            self.assertEqual(alpha["latest_verdict"], "STRONG")
            self.assertAlmostEqual(alpha["gmp_delta"], 4.7)

    def test_build_index_handles_empty_reports_and_listings_today(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp) / "reports"
            reports.mkdir()
            empty_data = build_site.build_index(reports)
            self.assertEqual(empty_data["snapshots"], [])
            self.assertEqual(empty_data["history"], [])

            (reports / "2026-12-28-am.json").write_text(json.dumps({
                "mode": "all",
                "date_label": "28 Dec 2026 (Mon)",
                "time_label": "10:00 AM IST",
                "sources": "Chittorgarh",
                "ipos": [],
                "listings_today": [{
                    "name": "Anjali LabTech",
                    "category": "Mainboard",
                    "exchange": "NSE/BSE",
                    "issue_price": "₹539",
                    "gmp": "₹250–₹264.5",
                    "gmp_pct": "+46.4–49.1%",
                }],
            }), encoding="utf-8")
            with_listing = build_site.build_index(reports)
            self.assertEqual(len(with_listing["snapshots"][0]["listings_today"]), 1)
            self.assertEqual(with_listing["snapshots"][0]["listings_today"][0]["name"], "Anjali LabTech")

    def test_compute_gmp_confidence_rules(self):
        import render_and_send as rs

        # N/A or empty -> LOW
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "N/A"}),
            {"level": "LOW", "label": "LOW", "cls": "c-low", "sources_count": None},
        )
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": ""}),
            {"level": "LOW", "label": "LOW", "cls": "c-low", "sources_count": None},
        )
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "TBD", "gmp_sources_count": 3}),
            {"level": "LOW", "label": "LOW · 3", "cls": "c-low", "sources_count": 3},
        )

        # Wide spread (>5.0%) -> LOW
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+10–16%", "gmp_sources_count": 4}),
            {"level": "LOW", "label": "LOW · 4", "cls": "c-low", "sources_count": 4},
        )

        # Single source (<=1) -> LOW
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+12.0%", "gmp_sources_count": 1}),
            {"level": "LOW", "label": "LOW · 1", "cls": "c-low", "sources_count": 1},
        )
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+12.0%", "gmp_sources_count": 0}),
            {"level": "LOW", "label": "LOW", "cls": "c-low", "sources_count": 0},
        )

        # 3+ sources & tight spread (<=3.0%) -> HIGH
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+12–15%", "gmp_sources_count": 3}),
            {"level": "HIGH", "label": "HIGH · 3", "cls": "c-high", "sources_count": 3},
        )
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+14.0%", "gmp_sources_count": 5}),
            {"level": "HIGH", "label": "HIGH · 5", "cls": "c-high", "sources_count": 5},
        )

        # Missing gmp_sources_count with single value -> MED
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+14.0%"}),
            {"level": "MED", "label": "MED", "cls": "c-med", "sources_count": None},
        )

        # 2 sources -> MED
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+14–15%", "gmp_sources_count": 2}),
            {"level": "MED", "label": "MED · 2", "cls": "c-med", "sources_count": 2},
        )

        # Spread 3.0–5.0% with 3+ sources -> MED
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+10–14%", "gmp_sources_count": 3}),
            {"level": "MED", "label": "MED · 3", "cls": "c-med", "sources_count": 3},
        )

        # Invalid bool / str / negative -> treated as missing
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+14.0%", "gmp_sources_count": True}),
            {"level": "MED", "label": "MED", "cls": "c-med", "sources_count": None},
        )
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+14.0%", "gmp_sources_count": "3"}),
            {"level": "MED", "label": "MED", "cls": "c-med", "sources_count": None},
        )
        self.assertEqual(
            rs.compute_gmp_confidence({"gmp_pct": "+14.0%", "gmp_sources_count": -1}),
            {"level": "MED", "label": "MED", "cls": "c-med", "sources_count": None},
        )

    def test_caption_includes_site_url_when_configured(self):
        import os
        import render_and_send as rs

        sample = {
            "mode": "all",
            "date_label": "28 Dec 2026 (Mon)",
            "ipos": [{
                "name": "Alpha Corp",
                "category": "Mainboard",
                "closing_today": False,
                "gmp": "₹10",
                "gmp_pct": "+10%",
                "sub_total": "N/A",
                "sub_breakdown": "QIB N/A · NII N/A · Retail N/A",
                "min_invest": "₹14,000",
            }],
            "listings_today": [{
                "name": "Beta Ltd",
                "category": "Mainboard",
                "issue_price": "₹100",
                "est_listing": "₹120",
                "gmp_pct": "+20%",
            }],
        }
        old = os.environ.get("IPO_SITE_URL")
        try:
            os.environ["IPO_SITE_URL"] = "https://example.github.io/IPO-Watcher/"
            self.assertIn("https://example.github.io/IPO-Watcher/", rs.build_caption(sample))
            self.assertIn("https://example.github.io/IPO-Watcher/", rs.build_listings_caption(sample))
            os.environ.pop("IPO_SITE_URL", None)
            self.assertNotIn("Full dashboard:", rs.build_caption(sample))
        finally:
            if old is None:
                os.environ.pop("IPO_SITE_URL", None)
            else:
                os.environ["IPO_SITE_URL"] = old


if __name__ == "__main__":
    unittest.main()
