"""Focused read-only and authorization regressions for the existing Tutor module."""
import os
import secrets
import unittest
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from routes.tutor import get_tutor_mentee_ids


class TutorModuleTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tutor-user"
            sess["role_name"] = "TUTOR"

    def scope(self):
        return (
            patch("routes.tutor.resolve_pce_campus_id", return_value="pce"),
            patch("routes.tutor.pce_user_access", return_value={"campus_id": "pce", "mentee_ids": ["mentee-1"]}),
        )

    def test_mentee_lookup_uses_only_matching_pce_faculty_and_students(self):
        with patch("routes.tutor.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.tutor.fetch_one", return_value={"faculty_id": "faculty-1"}) as faculty_query, \
             patch("routes.tutor.fetch_all", return_value=[{"student_id": "mentee-1"}]) as mentees_query:
            result = get_tutor_mentee_ids("tutor-user")
        self.assertEqual(result, ["mentee-1"])
        self.assertIn("f.campus_id = %s AND u.campus_id = %s", faculty_query.call_args.args[0])
        self.assertEqual(faculty_query.call_args.args[1], ("tutor-user", "pce", "pce"))
        self.assertIn("s.campus_id=%s", mentees_query.call_args.args[0])
        self.assertEqual(mentees_query.call_args.args[1], ("faculty-1", "pce"))

    def test_tutor_student_profile_query_rechecks_assignment_and_pce(self):
        scopes = self.scope()
        with scopes[0], scopes[1], \
             patch("routes.tutor.is_student_assigned_to_tutor", return_value=True), \
             patch("routes.tutor.fetch_one", return_value=None) as profile_query:
            response = self.client.get("/api/tutor/students/student-id")
        self.assertEqual(response.status_code, 404)
        sql, params = profile_query.call_args.args
        self.assertIn("s.campus_id = %s", sql)
        self.assertIn("FROM tutor_mentees tm", sql)
        self.assertIn("tf.user_id = %s", sql)
        self.assertEqual(params, ("pce", "student-id", "pce", "tutor-user", "pce"))

    def test_tutor_request_detail_query_rechecks_current_assignment_and_pce(self):
        scopes = self.scope()
        with scopes[0], scopes[1], \
             patch("routes.tutor.is_request_assigned_to_tutor", return_value=True), \
             patch("routes.tutor.fetch_one", return_value=None) as request_query:
            response = self.client.get("/api/tutor/requests/request-id")
        self.assertEqual(response.status_code, 404)
        sql, params = request_query.call_args.args
        self.assertIn("s.campus_id = %s", sql)
        self.assertIn("FROM tutor_mentees tm", sql)
        self.assertIn("tf.user_id = %s", sql)
        self.assertEqual(params, ("request-id", "pce", "tutor-user", "pce"))

    def test_pending_requests_include_each_active_workflow_stage(self):
        scopes = self.scope()
        with scopes[0], scopes[1], \
             patch("routes.tutor.get_tutor_mentee_ids", return_value=["mentee-1"]), \
             patch("routes.tutor.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/tutor/requests?status=PENDING")
        self.assertEqual(response.status_code, 200)
        sql, params = query.call_args.args
        self.assertIn("r.final_status IN ('PENDING', 'HOD_PENDING', 'AUTHORITY_PENDING', 'TPO_PENDING')", sql)
        self.assertEqual(params, ("mentee-1",))

    def test_tutor_announcements_use_verified_pce_campus_only(self):
        scopes = self.scope()
        with scopes[0], scopes[1], \
             patch("routes.tutor.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/tutor/announcements")
        self.assertEqual(response.status_code, 200)
        sql, params = query.call_args.args
        self.assertIn("a.campus_id = %s", sql)
        self.assertNotIn("a.campus_id IS NULL", sql)
        self.assertEqual(params, ("pce",))

    def test_student_profile_round_results_match_the_application_drive(self):
        scopes = self.scope()
        student = {
            "student_id": "mentee-1", "student_name": "Test Mentee", "first_name": "Test", "last_name": "Mentee",
            "registration_no": "masked", "enrollment_no": "masked", "cgpa": None, "backlogs": 0,
            "tenth_percentage": None, "twelfth_percentage": None, "date_of_birth": None,
        }
        for sem in range(1, 9): student[f"sgpa_sem_{sem}"] = None
        application = {"application_id": "application-1", "drive_id": "drive-1", "applied_at": None}
        with scopes[0], scopes[1], \
             patch("routes.tutor.is_student_assigned_to_tutor", return_value=True), \
             patch("routes.tutor.fetch_one", return_value=student), \
             patch("routes.tutor.fetch_all", side_effect=[[], [application], [], []]) as rows_query:
            response = self.client.get("/api/tutor/students/mentee-1")
        self.assertEqual(response.status_code, 200)
        sql, params = rows_query.call_args_list[2].args
        self.assertIn("pr.drive_id = %s", sql)
        self.assertEqual(params, ("application-1", "drive-1"))

    def test_drive_detail_round_results_match_that_drive(self):
        scopes = self.scope()
        drive = {"drive_id": "drive-1"}
        application = {"application_id": "application-1", "student_id": "mentee-1", "applied_at": None}
        with scopes[0], scopes[1], \
             patch("routes.tutor.get_tutor_mentee_ids", return_value=["mentee-1"]), \
             patch("routes.tutor.fetch_one", side_effect=[drive, None]), \
             patch("routes.tutor.fetch_all", side_effect=[[], [application], []]) as rows_query:
            response = self.client.get("/api/tutor/placement-drives/drive-1")
        self.assertEqual(response.status_code, 200)
        sql, params = rows_query.call_args_list[2].args
        self.assertIn("pr.drive_id = %s", sql)
        self.assertEqual(params, ("application-1", "drive-1"))

    def test_placement_summary_and_rows_apply_same_filters(self):
        scopes = self.scope()
        with scopes[0], scopes[1], \
             patch("routes.tutor.get_tutor_mentee_ids", return_value=["mentee-1"]), \
             patch("routes.tutor.fetch_one", return_value={"total_placements": 0, "placed_students_count": 0, "avg_package": 0, "max_package": 0}) as summary_query, \
             patch("routes.tutor.fetch_all", return_value=[]) as list_query:
            response = self.client.get("/api/tutor/placement-records?branch_id=branch-1&placement_type=ON_CAMPUS&search=sample")
        self.assertEqual(response.status_code, 200)
        summary_sql, summary_params = summary_query.call_args.args
        rows_sql, rows_params = list_query.call_args.args
        for sql in (summary_sql, rows_sql):
            self.assertIn("s.branch_id = %s", sql)
            self.assertIn("p.placement_type = %s", sql)
            self.assertIn("c.company_name LIKE %s", sql)
        self.assertEqual(summary_params, rows_params)
        self.assertEqual(summary_params, ("mentee-1", "pce", "branch-1", "ON_CAMPUS", "%sample%", "%sample%", "%sample%", "%sample%", "%sample%"))

    def test_tutor_cannot_approve_requests_or_write_placement_data(self):
        scopes = self.scope()
        with scopes[0], scopes[1], patch("routes.tutor.execute_query") as write:
            approval = self.client.post("/api/tutor/requests/request-id/action", json={"action": "APPROVE"})
            placement = self.client.post("/api/tutor/placements", json={})
        self.assertEqual(approval.status_code, 403)
        self.assertEqual(placement.status_code, 403)
        write.assert_not_called()

    def test_active_pce_tutor_with_zero_mentees_can_access_empty_dashboard(self):
        from routes.pce_scope import PCE_CAMPUS_ID, pce_user_access
        valid_campus = {
            "campus_id": PCE_CAMPUS_ID,
            "campus_code": "PCE",
            "campus_name": "Poornima College of Engineering",
            "status": "ACTIVE",
        }
        with patch("routes.pce_scope.fetch_all", return_value=[valid_campus]), \
             patch("routes.pce_scope.fetch_one", side_effect=[
                 {"campus_id": PCE_CAMPUS_ID, "role_name": "TUTOR"},
                 {"faculty_id": "faculty-1"},
             ]), \
             patch("routes.tutor.get_tutor_mentee_ids", return_value=[]):
            access = pce_user_access("TUTOR", "tutor-user")
        self.assertEqual(access, {"campus_id": PCE_CAMPUS_ID, "mentee_ids": []})

    def test_tutor_without_active_pce_faculty_fails_closed(self):
        from routes.pce_scope import PCE_CAMPUS_ID, pce_user_access
        valid_campus = {
            "campus_id": PCE_CAMPUS_ID,
            "campus_code": "PCE",
            "campus_name": "Poornima College of Engineering",
            "status": "ACTIVE",
        }
        with patch("routes.pce_scope.fetch_all", return_value=[valid_campus]), \
             patch("routes.pce_scope.fetch_one", side_effect=[
                 {"campus_id": PCE_CAMPUS_ID, "role_name": "TUTOR"},
                 None,
             ]):
            self.assertIsNone(pce_user_access("TUTOR", "tutor-user"))


if __name__ == "__main__":
    unittest.main()
