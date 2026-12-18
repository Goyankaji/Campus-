"""Unit and integration tests for HOD Portal Excel data alignment.

Verifies that HOD department endpoints derive placement counts, offers,
packages, company breakdowns, and student placement statuses from the
authoritative Batch 2027 Excel workbook rather than stale MySQL rows.
"""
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
from database.db_helper import fetch_one
from services.pce_excel_source import load_hod_excel_department_data


class HodExcelMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs_user = fetch_one(
            """
            SELECT u.user_id, u.campus_id, u.username, u.email, u.role_id, r.role_name
            FROM users u
            LEFT JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
            WHERE u.username = %s
            """,
            ("PCE_HOD_CS",),
        )
        cls.it_user = fetch_one(
            """
            SELECT u.user_id, u.campus_id, u.username, u.email, u.role_id, r.role_name
            FROM users u
            LEFT JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
            WHERE u.username = %s
            """,
            ("Pce_Hod_IT",),
        )

    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True

    def _login_hod_session(self, user_row):
        self.assertIsNotNone(user_row, "Expected HOD account in database")
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": user_row["user_id"],
                "campus_id": user_row["campus_id"],
                "username": user_row["username"],
                "email": user_row["email"],
                "role_id": user_row["role_id"],
                "role_name": user_row["role_name"] or "HOD",
                "must_change_password": False,
            })

    def test_service_cs_department_metrics(self):
        data = load_hod_excel_department_data(["CS"])
        self.assertEqual(data["total_students"], 194)
        self.assertEqual(data["placed_students"], 72)
        self.assertEqual(data["placement_count"], 74)
        self.assertEqual(data["placement_rate"], 37.1)
        self.assertEqual(data["off_campus_students"], 0)
        self.assertGreater(data["avg_package"], 0)
        self.assertEqual(data["max_package"], 10.0)
        for p in data["placements"]:
            self.assertNotIn("datansh", str(p.get("company_name") or "").lower())
        rohit = data["student_map"].get("PCE23CS143")
        self.assertIsNotNone(rohit)
        self.assertTrue(rohit["is_placed"])

    def test_service_it_department_metrics(self):
        data = load_hod_excel_department_data(["IT"])
        self.assertEqual(data["total_students"], 63)
        self.assertEqual(data["placed_students"], 18)
        self.assertEqual(data["placement_count"], 19)
        self.assertEqual(data["placement_rate"], 28.6)
        self.assertEqual(data["max_package"], 9.09)

    def test_api_cs_hod_endpoints_match_excel(self):
        self._login_hod_session(self.cs_user)

        dash_resp = self.client.get("/api/hod/dashboard-stats")
        self.assertEqual(dash_resp.status_code, 200)
        dash = dash_resp.get_json()
        self.assertTrue(dash["success"])
        self.assertEqual(dash["stats"]["total_students"], 194)
        self.assertEqual(dash["stats"]["placed_students"], 72)
        self.assertEqual(dash["stats"]["placement_count"], 74)
        self.assertEqual(dash["stats"]["placement_rate"], 37.1)

        stud_resp = self.client.get("/api/hod/students")
        self.assertEqual(stud_resp.status_code, 200)
        studs = stud_resp.get_json()
        self.assertTrue(studs["success"])
        self.assertEqual(len(studs["students"]), 194)
        self.assertEqual(sum(1 for s in studs["students"] if s.get("is_placed")), 72)
        rohit = next((s for s in studs["students"] if s.get("enrollment_no") == "PCE23CS143"), None)
        self.assertIsNotNone(rohit)
        self.assertEqual(rohit["student_name"], "ROHIT")
        self.assertNotIn("None", rohit["student_name"])
        for s in studs["students"]:
            self.assertNotIn("datansh", str(s.get("placed_company") or "").lower())

        pl_resp = self.client.get("/api/hod/placements")
        self.assertEqual(pl_resp.status_code, 200)
        pls = pl_resp.get_json()
        self.assertTrue(pls["success"])
        self.assertEqual(len(pls["placements"]), 74)
        for p in pls["placements"]:
            self.assertNotIn("datansh", str(p.get("company_name") or "").lower())
            self.assertNotEqual(p.get("designation"), "Software Engineer")

        ov_resp = self.client.get("/api/hod/placement-overview")
        self.assertEqual(ov_resp.status_code, 200)
        ov = ov_resp.get_json()
        self.assertTrue(ov["success"])
        self.assertEqual(len(ov["branch_breakdown"]), 1)
        self.assertEqual(ov["branch_breakdown"][0]["placed_students"], 72)
        self.assertEqual(ov["branch_breakdown"][0]["total_students"], 194)
        self.assertEqual(ov["branch_breakdown"][0]["placement_rate"], 37.1)
        self.assertEqual(ov["placement_types"]["ON_CAMPUS"], 74)

        rep_resp = self.client.get("/api/hod/reports")
        self.assertEqual(rep_resp.status_code, 200)
        rep = rep_resp.get_json()
        self.assertTrue(rep["success"])
        self.assertGreater(len(rep["top_placements"]), 0)
        for p in rep["top_placements"] + rep["high_achievers"]:
            self.assertNotIn("datansh", str(p.get("company_name") or "").lower())
        for u in rep["unplaced_eligible"]:
            self.assertNotEqual(u.get("cgpa"), 0.0)

    def test_api_it_hod_endpoints_match_excel(self):
        self._login_hod_session(self.it_user)

        dash = self.client.get("/api/hod/dashboard-stats").get_json()
        self.assertTrue(dash["success"])
        self.assertEqual(dash["stats"]["total_students"], 63)
        self.assertEqual(dash["stats"]["placed_students"], 18)
        self.assertEqual(dash["stats"]["placement_count"], 19)
        self.assertEqual(dash["stats"]["placement_rate"], 28.6)

        pls = self.client.get("/api/hod/placements").get_json()
        self.assertTrue(pls["success"])
        self.assertEqual(len(pls["placements"]), 19)

        ov = self.client.get("/api/hod/placement-overview").get_json()
        self.assertTrue(ov["success"])
        self.assertEqual(ov["branch_breakdown"][0]["placed_students"], 18)
        self.assertEqual(ov["branch_breakdown"][0]["total_students"], 63)
        self.assertEqual(ov["branch_breakdown"][0]["placement_rate"], 28.6)


if __name__ == "__main__":
    unittest.main()
