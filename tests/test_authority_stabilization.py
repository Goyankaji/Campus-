"""Mocked regression tests for Higher Authority PCE scope and workflow fixes."""
import os
import secrets
import unittest
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app


PCE = "verified-pce-campus"


class AuthorityStabilizationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "authority-user"
            sess["role_name"] = "HIGHER_AUTHORITY"
            # Prove request scope does not trust a conflicting session campus.
            sess["campus_id"] = "unrelated-campus"

    def pce_scope(self):
        return (
            patch("routes.authority.resolve_pce_campus_id", return_value=PCE),
            patch("routes.authority.pce_user_access", return_value={"campus_id": PCE, "global": True}),
        )

    def test_authority_dashboard_counts_only_requests_at_authority_stage(self):
        resolve, access = self.pce_scope()
        statements = []

        def fetch_one(sql, params=()):
            statements.append((sql, tuple(params)))
            if "FROM student_requests r JOIN students s" in sql:
                return {"total_requests": 1, "pending_authority_reviews": 1}
            return {}

        with resolve, access, patch("routes.authority._request_scope_filter", return_value={"sql": "", "params": []}), \
             patch("routes.authority.fetch_one", side_effect=fetch_one), \
             patch("routes.authority.fetch_all", return_value=[]):
            response = self.client.get("/api/authority/dashboard-stats")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["stats"]["pending_authority_reviews"], 1)
        request_sql = next(sql for sql, _ in statements if "FROM student_requests r JOIN students s" in sql)
        self.assertIn("final_status = 'AUTHORITY_PENDING'", request_sql)
        self.assertIn("hod_status = 'APPROVED'", request_sql)

    def test_request_detail_can_act_only_at_authority_stage_after_hod_approval(self):
        resolve, access = self.pce_scope()
        request_row = {
            "request_id": "request-1", "request_type": "NOC", "student_id": "student-1",
            "branch_id": "branch-1", "course_id": "course-1", "hod_status": "APPROVED",
            "authority_status": "PENDING", "final_status": "AUTHORITY_PENDING",
        }
        with resolve, access, patch("routes.authority._request_scope_filter", return_value={"allowed": True}), \
             patch("routes.authority._request_row_in_scope", return_value=True), \
             patch("routes.authority.fetch_one", return_value=request_row), \
             patch("routes.authority.fetch_all", return_value=[]):
            response = self.client.get("/api/authority/requests/request-1")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["can_act"])

        request_row["final_status"] = "PENDING"
        with resolve, access, patch("routes.authority._request_scope_filter", return_value={"allowed": True}), \
             patch("routes.authority._request_row_in_scope", return_value=True), \
             patch("routes.authority.fetch_one", return_value=request_row), \
             patch("routes.authority.fetch_all", return_value=[]):
            response = self.client.get("/api/authority/requests/request-1")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["can_act"])

    def test_drive_detail_round_and_candidate_queries_are_drive_and_pce_scoped(self):
        resolve, access = self.pce_scope()
        drive = {
            "drive_id": "pce-drive", "drive_name": "PCE Drive", "company_id": "company-1",
            "company_name": "Company", "package_lpa": 6,
        }
        statements = []

        def fetch_all(sql, params=()):
            statements.append((sql, tuple(params)))
            return []

        with resolve, access, patch("routes.authority.fetch_one", return_value=drive), \
             patch("routes.authority.fetch_all", side_effect=fetch_all):
            response = self.client.get("/api/authority/placement-drives/pce-drive")

        self.assertEqual(response.status_code, 200)
        round_sql, round_params = statements[0]
        self.assertIn("pa.drive_id = pr.drive_id", round_sql)
        self.assertIn("rs.campus_id = %s", round_sql)
        self.assertEqual(round_params, (PCE, "pce-drive"))
        candidate_sql, candidate_params = statements[1]
        self.assertIn("s.campus_id=%s", candidate_sql)
        self.assertEqual(candidate_params, ("pce-drive", PCE))
        placement_sql, placement_params = statements[2]
        self.assertIn("s.campus_id=%s", placement_sql)
        self.assertIn("pd.campus_id=%s", placement_sql)
        self.assertEqual(placement_params, ("pce-drive", PCE, PCE))

    def test_pipeline_round_results_must_belong_to_the_application_drive(self):
        resolve, access = self.pce_scope()
        statements = []

        def fetch_one(sql, params=()):
            statements.append((sql, tuple(params)))
            return {"count": 0}

        with resolve, access, patch("routes.authority.fetch_one", side_effect=fetch_one), \
             patch("routes.authority.fetch_all", return_value=[]):
            response = self.client.get("/api/authority/placement-pipeline")

        self.assertEqual(response.status_code, 200)
        round_queries = [sql for sql, _ in statements if "application_round_results arr" in sql]
        self.assertGreaterEqual(len(round_queries), 1)
        self.assertTrue(all("pr.drive_id = pa.drive_id" in sql for sql in round_queries))
        self.assertTrue(any("pr.round_number = 1" in sql and "pr.round_number = 2" in sql and "pr.round_number >= 3" in sql for sql in round_queries))

    def test_announcement_list_is_pce_scoped_even_for_global_authority(self):
        resolve, access = self.pce_scope()
        with resolve, access, patch("routes.authority.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/authority/announcements")
        self.assertEqual(response.status_code, 200)
        self.assertIn("a.campus_id = %s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (PCE,))

    def test_announcement_post_uses_verified_pce_and_never_session_campus(self):
        resolve, access = self.pce_scope()
        with resolve, access, patch("routes.authority.execute_query") as write:
            response = self.client.post("/api/authority/announcements", json={"title": "Notice", "description": "Text"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(write.call_args.args[1][1], PCE)

    def test_missing_pce_identity_fails_closed_for_announcements(self):
        with patch("routes.authority.resolve_pce_campus_id", return_value=None), \
             patch("routes.authority.pce_user_access", return_value=None), \
             patch("routes.authority.execute_query") as write, \
             patch("routes.authority.fetch_all") as read:
            response = self.client.post("/api/authority/announcements", json={"title": "Notice", "description": "Text"})
        self.assertEqual(response.status_code, 503)
        write.assert_not_called()
        read.assert_not_called()

    def test_student_cannot_call_higher_authority_api(self):
        with self.client.session_transaction() as sess:
            sess["role_name"] = "STUDENT"
        with patch("routes.authority.resolve_pce_campus_id", return_value=PCE):
            response = self.client.get("/api/authority/announcements")
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
