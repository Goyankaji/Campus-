"""Unit and integration tests for Placement, Company, and College Analytics Excel integration."""
import os
import secrets
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app


SUMMARY_LABELS = {"On Campus", "Off Campus", "Pre-Placed", "Students Startup", "Total"}


class AnalyticsExcelMappingTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": "test-admin-id",
                "campus_id": "pce-campus-id",
                "username": "admin",
                "role_id": "role-admin",
                "role_name": "ADMIN",
                "must_change_password": False,
            })

    def test_01_analytics_page_routes_and_alias(self):
        for route in (
            "/admin/analytics/placement",
            "/admin/placement-analytics",
            "/admin/analytics/company",
            "/admin/analytics/college",
        ):
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route failed: {route}")

    def test_02_placement_analytics_kpis_from_excel(self):
        resp = self.client.get("/api/admin/placement-analytics")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["success"])
        kpis = payload["kpis"]

        self.assertEqual(kpis["total_drives"], 162)
        self.assertEqual(kpis["held_drives"], 105)
        self.assertEqual(kpis["pending_drives"], 57)
        self.assertEqual(kpis["zero_nomination_drives"], 4)
        self.assertEqual(kpis["postponed_drives"], 1)

        self.assertEqual(kpis["total_eligible_students"], 648)
        self.assertEqual(kpis["unique_on_campus_students"], 188)
        self.assertEqual(kpis["on_campus_selection_records"], 194)
        self.assertEqual(kpis["dual_placement_students"], 6)
        self.assertEqual(kpis["off_campus_students"], 6)
        self.assertEqual(kpis["total_unique_placed"], 194)
        self.assertEqual(kpis["unplaced_students"], 454)
        self.assertEqual(kpis["pce_tracker_selections"], 193)

        self.assertAlmostEqual(kpis["on_campus_placement_rate"], 29.01, places=2)
        self.assertAlmostEqual(kpis["overall_placement_rate"], 29.94, places=2)
        self.assertAlmostEqual(kpis["average_package"], 5.42, places=2)
        self.assertAlmostEqual(kpis["highest_package"], 10.0, places=2)

        # Unsupported ATS metrics must remain null/empty
        self.assertIsNone(kpis["total_applications"])
        self.assertIsNone(kpis["selection_rate"])
        self.assertFalse(payload["application_funnel"]["available"])
        self.assertEqual(payload["round_funnel"], [])

        # Branches sum accurately to 648 eligible and 188 unique on-campus placed
        branches = payload["branch_wise"]
        self.assertEqual(len(branches), 10)
        self.assertEqual(sum(b["total_students"] for b in branches), 648)
        self.assertEqual(sum(b["placed_students"] for b in branches), 188)

        # Summary labels excluded from drive_wise
        drive_names = {d["drive_name"] for d in payload["drive_wise"]}
        self.assertTrue(drive_names.isdisjoint(SUMMARY_LABELS))

    def test_03_placement_analytics_filters(self):
        resp_branch = self.client.get("/api/admin/placement-analytics?branch=B.Tech+CS")
        self.assertEqual(resp_branch.status_code, 200)
        kb = resp_branch.get_json()["kpis"]
        self.assertEqual(kb["total_eligible_students"], 194)
        self.assertEqual(kb["unique_on_campus_students"], 72)

        resp_comp = self.client.get("/api/admin/placement-analytics?company=Infosys+(Campus+Hiring)")
        self.assertEqual(resp_comp.status_code, 200)
        kc = resp_comp.get_json()["kpis"]
        self.assertGreaterEqual(kc["total_drives"], 1)
        self.assertGreater(kc["pce_tracker_selections"], 0)

    def test_04_company_analytics_kpis_and_filters(self):
        resp = self.client.get("/api/admin/company-analytics")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["success"])
        kpis = payload["kpis"]

        self.assertEqual(kpis["total_companies"], 137)
        self.assertEqual(kpis["active_companies"], 87)
        self.assertEqual(kpis["companies_with_selections"], 33)
        self.assertEqual(kpis["total_drives"], 162)
        self.assertEqual(kpis["held_drives"], 105)
        self.assertEqual(kpis["total_selected"], 193)
        self.assertEqual(kpis["unique_pce_placed_students"], 188)
        self.assertAlmostEqual(kpis["average_package"], 5.42, places=2)
        self.assertAlmostEqual(kpis["highest_package"], 10.0, places=2)

        # Ensure summary labels excluded and no fake 100% ATS selection_rate > 100
        comp_names = {r["company_name"] for r in payload["company_performance"]}
        self.assertTrue(comp_names.isdisjoint(SUMMARY_LABELS))
        self.assertTrue(all(r["total_applications"] is None for r in payload["company_performance"]))
        # Pending companies without package preserve None
        self.assertTrue(any(r["average_package"] is None for r in payload["company_performance"]))

        # Status filter
        resp_held = self.client.get("/api/admin/company-analytics?status=held")
        self.assertEqual(resp_held.status_code, 200)
        kh = resp_held.get_json()["kpis"]
        self.assertEqual(kh["total_companies"], 87)
        self.assertEqual(kh["total_drives"], 105)

    def test_05_college_analytics_multicampus_and_null_safety(self):
        resp = self.client.get("/api/admin/college-analytics")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["success"])

        campuses = {c["campus_name"]: c for c in payload["campus_wise"]}
        self.assertEqual(set(campuses.keys()), {"PCE", "PIET", "PU", "JIET"})

        # PCE verified metrics
        pce = campuses["PCE"]
        self.assertEqual(pce["total_students"], 648)
        self.assertEqual(pce["placed_students"], 188)
        self.assertEqual(pce["off_campus_students"], 6)
        self.assertEqual(pce["tracker_selections"], 193)
        self.assertAlmostEqual(pce["placement_rate"], 29.94, places=2)
        self.assertAlmostEqual(pce["average_package"], 5.42, places=2)
        self.assertAlmostEqual(pce["highest_package"], 10.0, places=2)

        # Other campuses: tracker & Students Details verified, Batch 2027 total enrollment stays None (never fabricated)
        self.assertIsNone(campuses["PIET"]["total_students"])
        self.assertEqual(campuses["PIET"]["placed_students"], 112)
        self.assertEqual(campuses["PIET"]["tracker_selections"], 113)

        self.assertIsNone(campuses["PU"]["total_students"])
        self.assertEqual(campuses["PU"]["placed_students"], 201)
        self.assertEqual(campuses["PU"]["off_campus_students"], 177)
        self.assertEqual(campuses["PU"]["tracker_selections"], 203)

        self.assertIsNone(campuses["JIET"]["total_students"])
        self.assertEqual(campuses["JIET"]["placed_students"], 29)
        self.assertEqual(campuses["JIET"]["tracker_selections"], 34)

        # Sum of Col Q+R+S+T on-campus selections == 543 (PG + JIET Col P On Campus total)
        self.assertEqual(sum(c["tracker_selections"] for c in campuses.values()), 543)

        # Campus filter works
        resp_pce = self.client.get("/api/admin/college-analytics?campus_id=PCE")
        self.assertEqual(resp_pce.status_code, 200)
        self.assertEqual(len(resp_pce.get_json()["campus_wise"]), 1)


if __name__ == "__main__":
    unittest.main()
