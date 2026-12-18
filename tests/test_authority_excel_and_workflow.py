"""Unit and integration tests for Higher Authority portal (Excel metrics & 3-stage verification)."""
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


class AuthorityExcelAndWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth_user = fetch_one(
            """
            SELECT u.user_id, u.campus_id, u.username, u.email, u.role_id, r.role_name
            FROM users u
            LEFT JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
            WHERE u.username = %s
            """,
            ("authority",),
        )
        cls.sample_req = fetch_one(
            "SELECT request_id FROM student_requests ORDER BY CASE WHEN authority_status='APPROVED' THEN 0 ELSE 1 END, submitted_at DESC LIMIT 1"
        )

    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        self.assertIsNotNone(self.auth_user, "Expected authority user in DB")
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": self.auth_user["user_id"],
                "campus_id": self.auth_user["campus_id"],
                "username": self.auth_user["username"],
                "email": self.auth_user["email"],
                "role_id": self.auth_user["role_id"],
                "role_name": self.auth_user["role_name"] or "HIGHER_AUTHORITY",
                "must_change_password": False,
            })

    def test_authority_dashboard_uses_excel_metrics(self):
        resp = self.client.get("/api/authority/dashboard-stats")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        po = data["placement_overview"]
        self.assertEqual(po["total_students"], 648)
        self.assertEqual(po["placed_students"], 188)
        self.assertEqual(po["avg_package"], 5.42)
        self.assertEqual(po["max_package"], 10.0)
        self.assertEqual(po["total_companies"], 137)
        self.assertEqual(po["total_drives"], 162)
        for p in data.get("recent_placements", []):
            self.assertNotIn("datansh", str(p.get("company_name") or "").lower())
        for req in data.get("recent_requests", []):
            self.assertIn("hod_status", req)

    def test_authority_placement_overview_and_branch_reports_match_excel(self):
        ov_resp = self.client.get("/api/authority/placement-overview")
        self.assertEqual(ov_resp.status_code, 200)
        ov = ov_resp.get_json()
        self.assertTrue(ov["success"])
        kpis = ov["kpis"]
        self.assertEqual(kpis["total_students"], 648)
        self.assertEqual(kpis["eligible_students"], 648)
        self.assertEqual(kpis["placed_students"], 188)
        self.assertEqual(kpis["off_campus_students"], 6)
        self.assertEqual(kpis["total_unique_placed"], 194)
        self.assertEqual(kpis["unplaced_students"], 454)
        self.assertEqual(kpis["placement_rate"], 29.0)
        self.assertEqual(kpis["total_offers"], 194)
        self.assertEqual(kpis["avg_package"], 5.42)
        self.assertEqual(kpis["max_package"], 10.0)

        cs = next((b for b in ov["branches"] if b["branch_code"] == "CS"), None)
        it = next((b for b in ov["branches"] if b["branch_code"] == "IT"), None)
        self.assertIsNotNone(cs)
        self.assertEqual(cs["total_students"], 194)
        self.assertEqual(cs["placed_students"], 72)
        self.assertEqual(cs["placement_percentage"], 37.1)
        self.assertIsNotNone(it)
        self.assertEqual(it["total_students"], 63)
        self.assertEqual(it["placed_students"], 18)
        self.assertEqual(it["placement_percentage"], 28.6)

        br_resp = self.client.get("/api/authority/reports/branches")
        self.assertEqual(br_resp.status_code, 200)
        self.assertEqual(len(br_resp.get_json()["branches"]), 10)

    def test_authority_companies_drives_and_master_placements_match_excel(self):
        comp_resp = self.client.get("/api/authority/companies")
        self.assertEqual(comp_resp.status_code, 200)
        comps = comp_resp.get_json()["companies"]
        self.assertEqual(len(comps), 137)

        dr_resp = self.client.get("/api/authority/placement-drives")
        self.assertEqual(dr_resp.status_code, 200)
        drives = dr_resp.get_json()["drives"]
        self.assertEqual(len(drives), 162)
        for d in drives:
            self.assertNotIn("0206", str(d.get("deadline_formatted") or ""))

        pl_resp = self.client.get("/api/authority/reports/placements")
        self.assertEqual(pl_resp.status_code, 200)
        pls = pl_resp.get_json()["placements"]
        self.assertEqual(len(pls), 200)
        for p in pls:
            self.assertNotIn("datansh", str(p.get("company_name") or "").lower())
            self.assertNotEqual(p.get("job_role"), "Associate Software Engineer")
            self.assertNotIn("None", str(p.get("student_name") or ""))

    def test_authority_requests_pipeline_summary_and_details(self):
        all_resp = self.client.get("/api/authority/requests?type=ALL&status=ALL")
        self.assertEqual(all_resp.status_code, 200)
        payload = all_resp.get_json()
        self.assertTrue(payload["success"])
        self.assertIn("summary_counts", payload)
        self.assertGreaterEqual(payload["summary_counts"]["total"], 1)
        for row in payload["data"]:
            self.assertIn("hod_status", row)
            self.assertNotIn("None", str(row.get("student_name") or ""))

        if self.sample_req:
            det_resp = self.client.get(f"/api/authority/requests/{self.sample_req['request_id']}")
            self.assertEqual(det_resp.status_code, 200)
            det = det_resp.get_json()
            self.assertTrue(det["success"])
            self.assertIn("hod_status", det["request"])
            self.assertIn("hod_remarks", det["request"])
            self.assertIn("hod_action_at_formatted", det["request"])


if __name__ == "__main__":
    unittest.main()
