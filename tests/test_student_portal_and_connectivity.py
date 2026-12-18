"""Comprehensive internal and cross-module connectivity tests for the Student portal."""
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


class StudentPortalAndConnectivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.placed_stu = cls._fetch_student("PCE23CS135")      # Raveena Dhakar (Infosys 10 LPA, null CGPA)
        cls.dual_stu = cls._fetch_student("PCE23CS003")        # Abhijeet Raj (Cyntexa + Infosys)
        cls.stale_db_stu = cls._fetch_student("PCE23CS006")    # Aditya Awasthi (stale Datansh in DB, unplaced in Excel)
        cls.noc_stu = cls._fetch_student("PCE23CS015")         # Akshat Sharma (NOC at TPO_PENDING)
        cls.rohit_stu = cls._fetch_student("PCE23CS143")       # ROHIT (last_name='None' in DB)

    @staticmethod
    def _fetch_student(enrollment_no):
        return fetch_one(
            """
            SELECT u.*, s.enrollment_no, s.student_id
            FROM users u
            JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
            JOIN students s ON s.user_id = u.user_id
            WHERE UPPER(r.role_name) = 'STUDENT' AND s.enrollment_no = %s
            LIMIT 1
            """,
            (enrollment_no,),
        )

    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True

    def _login_student(self, user_row):
        self.assertIsNotNone(user_row)
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": user_row["user_id"],
                "campus_id": user_row["campus_id"],
                "username": user_row["username"],
                "email": user_row["email"],
                "role_id": user_row["role_id"],
                "role_name": "STUDENT",
                "must_change_password": False,
            })

    def test_all_19_student_menu_routes_load_cleanly(self):
        self._login_student(self.noc_stu)
        routes = [
            "/student/dashboard",
            "/student/placements",
            "/student/applications",
            "/student/history",
            "/student/offers",
            "/student/requests",
            "/student/requests/off-campus",
            "/student/requests/noc",
            "/student/requests/pre-placement",
            "/student/requests/startup",
            "/student/practice",
            "/student/resources",
            "/student/announcements",
            "/student/notifications",
            "/student/feedback",
            "/student/complaints",
            "/student/profile",
            "/student/profile/edit",
            "/student/settings",
        ]
        for path in routes:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Expected 200 on {path}, got {resp.status_code}")

    def test_student_requests_list_and_detail_cross_module_workflow(self):
        self._login_student(self.noc_stu)
        list_resp = self.client.get("/api/student/requests?type=ALL&status=ALL")
        self.assertEqual(list_resp.status_code, 200)
        payload = list_resp.get_json()
        self.assertTrue(payload["success"])
        rows = payload["data"]
        self.assertGreaterEqual(len(rows), 1)
        req = rows[0]
        self.assertIn("hod_status", req)
        self.assertIn("authority_status", req)
        self.assertIn("tpo_status", req)
        self.assertIn("final_status", req)

        # Verify Akshat Sharma's HOD + Authority approved NOC (awaiting TPO Stage 3) shows Stage 1 & 2 approved in stepper
        tpo_pending = next((r for r in rows if r.get("final_status") == "TPO_PENDING"), req)
        det_resp = self.client.get(f"/api/student/requests/{tpo_pending['request_id']}")
        self.assertEqual(det_resp.status_code, 200)
        det = det_resp.get_json()
        self.assertTrue(det["success"])
        self.assertEqual(len(det["stepper"]), 5)
        self.assertEqual(det["data"]["hod_status"], "APPROVED")
        self.assertEqual(det["data"]["authority_status"], "APPROVED")

        # Verify status filters work accurately
        f_resp = self.client.get("/api/student/requests?type=NOC&status=TPO_PENDING")
        self.assertEqual(f_resp.status_code, 200)
        self.assertTrue(all(r["final_status"] == "TPO_PENDING" for r in f_resp.get_json()["data"]))

    def test_student_offers_and_dashboard_match_excel_cross_module_truth(self):
        # 1. Placed student (Infosys 10 LPA, null CGPA preserved as None)
        self._login_student(self.placed_stu)
        dash = self.client.get("/api/student/dashboard-stats").get_json()["data"]
        self.assertIsNone(dash["cgpa"])
        self.assertEqual(dash["offers_count"], 1)
        offers = self.client.get("/api/student/offers").get_json()["data"]
        self.assertEqual(len(offers), 1)
        self.assertIn("Infosys", offers[0]["company_name"])
        self.assertEqual(offers[0]["package_lpa"], 10.0)

        # 2. Dual-placed student (2 selection records in Excel)
        self._login_student(self.dual_stu)
        dual_dash = self.client.get("/api/student/dashboard-stats").get_json()["data"]
        self.assertEqual(dual_dash["offers_count"], 2)
        dual_offers = self.client.get("/api/student/offers").get_json()["data"]
        self.assertEqual(len(dual_offers), 2)

        # 3. Stale MySQL Datansh row must NOT appear on Student Offers
        self._login_student(self.stale_db_stu)
        stale_dash = self.client.get("/api/student/dashboard-stats").get_json()["data"]
        self.assertEqual(stale_dash["offers_count"], 0)
        stale_offers = self.client.get("/api/student/offers").get_json()["data"]
        self.assertEqual(stale_offers, [])

    def test_student_drives_exclude_drafts_and_clean_name_preserved(self):
        self._login_student(self.rohit_stu)
        page_html = self.client.get("/student/profile").get_data(as_text=True)
        self.assertNotIn("ROHIT None", page_html)

        drives_resp = self.client.get("/api/student/placements?status=ALL")
        self.assertEqual(drives_resp.status_code, 200)
        drives = drives_resp.get_json()["data"]
        self.assertGreater(len(drives), 0)
        for d in drives:
            self.assertNotEqual(d["drive_status"], "DRAFT")

        # Verify communication & LMS connectivity endpoints
        for ep in [
            "/api/student/announcements",
            "/api/student/notifications",
            "/api/student/community/posts",
            "/api/student/my-tickets",
            "/api/student/moodle-url",
            "/api/student/applications",
        ]:
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 200, f"{ep} failed: {r.status_code}")
            self.assertTrue(r.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
