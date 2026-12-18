"""Mocked regressions for PCE-scoped TPO routes and transactional writes."""
import os
import secrets
import unittest
from contextlib import contextmanager
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app


PCE = "pce-campus"


@contextmanager
def tracked_transaction(state):
    try:
        yield
    except Exception:
        state["rolled_back"] += 1
        raise
    else:
        state["committed"] += 1


class TpoStabilizationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.set_tpo()

    def set_tpo(self):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tpo-1"
            sess["role_name"] = "TPO"
            sess["campus_id"] = "other-campus"

    def patch_scope(self):
        return (
            patch("routes.tpo.resolve_pce_campus_id", return_value=PCE),
            patch("routes.tpo.pce_user_access", return_value={"campus_id": PCE}),
        )

    def test_eligible_student_page_loads_only_pce_drives(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_all", return_value=[]) as query:
            response = self.client.get("/tpo/students/eligible")
        self.assertEqual(response.status_code, 200)
        self.assertIn("placement_drives", query.call_args.args[0])
        self.assertIn("campus_id=%s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (PCE,))

    def test_tpo_api_rejects_anonymous_and_wrong_role_sessions(self):
        self.set_tpo()
        with self.client.session_transaction() as sess:
            sess.clear()
        self.assertEqual(self.client.get("/api/tpo/drives").status_code, 401)
        with self.client.session_transaction() as sess:
            sess["user_id"] = "student-1"
            sess["role_name"] = "STUDENT"
        self.assertEqual(self.client.get("/api/tpo/drives").status_code, 403)

    def test_tpo_scope_fails_closed_when_pce_identity_is_unavailable(self):
        with patch("routes.tpo.resolve_pce_campus_id", return_value=None):
            response = self.client.get("/api/tpo/drives")
        self.assertEqual(response.status_code, 503)

    def test_drive_create_rejects_company_outside_pce_scope_before_write(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_one", return_value=None), \
             patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/drives", json={
                "company_id": "other-campus-company", "drive_name": "Drive", "job_role": "Engineer"
            })
        self.assertEqual(response.status_code, 404)
        write.assert_not_called()

    def test_drive_update_rejects_company_outside_pce_scope_before_write(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_one", side_effect=[{"drive_id": "pce-drive"}, None]), \
             patch("routes.tpo.execute_query") as write:
            response = self.client.put("/api/tpo/drives/pce-drive", json={
                "company_id": "other-campus-company", "drive_name": "Drive", "job_role": "Engineer"
            })
        self.assertEqual(response.status_code, 404)
        write.assert_not_called()

    def test_drive_create_rejects_non_pce_eligibility_ids(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_one", return_value={"company_id": "pce-company"}), \
             patch("routes.tpo.fetch_all", return_value=[]), patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/drives", json={
                "company_id": "pce-company", "drive_name": "Drive", "job_role": "Engineer",
                "course_ids": ["other-course"],
            })
        self.assertEqual(response.status_code, 400)
        write.assert_not_called()

    def test_drive_create_rejects_invalid_status_before_write(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_one", return_value={"company_id": "pce-company"}), \
             patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/drives", json={
                "company_id": "pce-company", "drive_name": "Drive", "job_role": "Engineer",
                "drive_status": "OTHER",
            })
        self.assertEqual(response.status_code, 400)
        write.assert_not_called()

    def test_announcement_create_uses_verified_pce_not_session_campus(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/announcements", json={"title": "Update", "description": "Text"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(write.call_args.args[1][1], PCE)

    def test_announcement_list_is_pce_scoped(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/tpo/announcements")
        self.assertEqual(response.status_code, 200)
        self.assertIn("a.campus_id=%s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (PCE,))

    def test_announcement_delete_is_scoped_and_returns_not_found_outside_pce(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.execute_query", return_value={"rowcount": 0}) as write:
            response = self.client.delete("/api/tpo/announcements/other-id")
        self.assertEqual(response.status_code, 404)
        self.assertIn("campus_id = %s", write.call_args.args[0])
        self.assertEqual(write.call_args.args[1], ("other-id", PCE))

    def test_confirm_selection_does_not_overwrite_existing_placement(self):
        resolve, access = self.patch_scope()
        tx_state = {"committed": 0, "rolled_back": 0}
        fetch_rows = [
            {"application_id": "app-1", "student_id": "stu-1", "drive_id": "drive-1", "company_id": "co-1", "drive_package": 5, "drive_name": "Drive", "company_name": "Company"},
            {"placement_id": "placement-1"},
        ]
        with resolve, access, patch("routes.tpo.transaction", side_effect=lambda: tracked_transaction(tx_state)), \
             patch("routes.tpo.fetch_one", side_effect=fetch_rows), patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/selections/confirm", json={"application_id": "app-1"})
        self.assertEqual(response.status_code, 409)
        write.assert_not_called()
        self.assertEqual(tx_state["committed"], 1)

    def test_confirm_selection_rolls_back_application_update_if_placement_insert_fails(self):
        resolve, access = self.patch_scope()
        tx_state = {"committed": 0, "rolled_back": 0}
        app_rec = {"application_id": "app-1", "student_id": "stu-1", "drive_id": "drive-1", "company_id": "co-1", "drive_package": 5, "drive_name": "Drive", "company_name": "Company"}
        with resolve, access, patch("routes.tpo.transaction", side_effect=lambda: tracked_transaction(tx_state)), \
             patch("routes.tpo.fetch_one", side_effect=[app_rec, None]), \
             patch("routes.tpo.execute_query", side_effect=[{"rowcount": 1}, RuntimeError("mocked placement failure")]) as write, \
             patch("routes.tpo.notify_student") as notify:
            response = self.client.post("/api/tpo/selections/confirm", json={"application_id": "app-1"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(write.call_count, 2)
        notify.assert_not_called()
        self.assertEqual(tx_state, {"committed": 0, "rolled_back": 1})

    def test_round_and_candidate_writes_share_transaction(self):
        resolve, access = self.patch_scope()
        tx_state = {"committed": 0, "rolled_back": 0}
        with resolve, access, patch("routes.tpo.fetch_one", return_value={"drive_id": "drive-1"}), \
             patch("routes.tpo.fetch_all", return_value=[{"application_id": "app-1", "student_id": "stu-1"}]), \
             patch("routes.tpo.transaction", side_effect=lambda: tracked_transaction(tx_state)), \
             patch("routes.tpo.execute_query", side_effect=[{"rowcount": 1}, RuntimeError("mocked result failure")]) as write, \
             patch("routes.tpo.notify_student") as notify:
            response = self.client.post("/api/tpo/rounds", json={"drive_id": "drive-1", "round_name": "Round 1"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(write.call_count, 2)
        notify.assert_not_called()
        self.assertEqual(tx_state, {"committed": 0, "rolled_back": 1})

    def test_bulk_action_preflights_all_ids_before_any_write(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.transaction"), \
             patch("routes.tpo.fetch_one", side_effect=[{"application_id": "app-1", "student_id": "stu-1", "drive_name": "D", "company_name": "C"}, None]), \
             patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/applications/bulk-action", json={
                "application_ids": ["app-1", "outside-app"], "action": "shortlist"
            })
        self.assertEqual(response.status_code, 404)
        write.assert_not_called()

    def test_bulk_application_action_rejects_unknown_action_without_writes(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.execute_query") as write:
            response = self.client.post("/api/tpo/applications/bulk-action", json={
                "application_ids": ["app-1"], "action": "delete"
            })
        self.assertEqual(response.status_code, 400)
        write.assert_not_called()

    def test_dashboard_selected_metric_uses_placements_not_round_passes(self):
        resolve, access = self.patch_scope()
        one_rows = [
            {"total_drives": 1}, {"total_companies": 1}, {"total_applications": 3},
            {"placed_students": 2, "avg_package": 5, "max_package": 7},
        ]
        with resolve, access, patch("routes.tpo.fetch_one", side_effect=one_rows), \
             patch("routes.tpo.fetch_all", side_effect=[[], [], [], []]):
            response = self.client.get("/api/tpo/dashboard-stats")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["kpis"]["selected_students"], 2)

    def test_dashboard_does_not_return_database_exception_details(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_one", side_effect=RuntimeError("private database detail")):
            response = self.client.get("/api/tpo/dashboard-stats")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private database detail", response.get_data(as_text=True))

    def test_placed_students_query_includes_confirmed_and_joined(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/tpo/placed-students")
        self.assertEqual(response.status_code, 200)
        self.assertIn("IN ('CONFIRMED','JOINED')", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1][:2], (PCE, PCE))

    def test_drive_creation_uses_one_transaction_and_rolls_back_on_mapping_failure(self):
        resolve, access = self.patch_scope()
        tx_state = {"committed": 0, "rolled_back": 0}
        with resolve, access, patch("routes.tpo.fetch_one", return_value={"company_id": "pce-company"}), \
             patch("routes.tpo.fetch_all", return_value=[{"course_id": "course-1"}]), \
             patch("routes.tpo.transaction", side_effect=lambda: tracked_transaction(tx_state)), \
             patch("routes.tpo.execute_query", side_effect=[{"rowcount": 1}, RuntimeError("mocked mapping failure")]) as write:
            response = self.client.post("/api/tpo/drives", json={
                "company_id": "pce-company", "drive_name": "Drive", "job_role": "Engineer",
                "course_ids": ["course-1"],
            })
        self.assertEqual(response.status_code, 500)
        self.assertEqual(write.call_count, 2)
        self.assertEqual(tx_state, {"committed": 0, "rolled_back": 1})

    def test_tpo_sidebar_and_students_page_hide_eligible_students_link(self):
        resolve, access = self.patch_scope()
        with resolve, access, patch("routes.tpo.fetch_all", return_value=[]):
            dash = self.client.get("/tpo/dashboard")
            studs = self.client.get("/tpo/students")
        self.assertEqual(dash.status_code, 200)
        self.assertEqual(studs.status_code, 200)
        self.assertNotIn("/tpo/students/eligible", dash.get_data(as_text=True))
        self.assertNotIn("/tpo/students/eligible", studs.get_data(as_text=True))

    def test_tpo_company_progress_api_includes_nominated_students_and_excel_details(self):
        drive_rows = [{
            "drive_id": "d-cyntexa",
            "company_id": "co-cyntexa",
            "campus_id": PCE,
            "drive_name": "Cyntexa Labs",
            "job_role": "Software Developer",
            "package_lpa": 4.5,
            "drive_status": "COMPLETED",
        }]
        app_rows = [{
            "application_id": "app-1",
            "drive_id": "d-cyntexa",
            "student_id": "stu-1",
            "application_status": "APPLIED",
            "student_name": "Aarav Sharma",
            "registration_no": "PCE23CS001",
            "enrollment_no": "PCE23CS001",
            "branch_code": "CS",
            "course_name": "B.Tech",
            "drive_name": "Cyntexa Labs",
            "job_role": "Software Developer",
            "package_lpa": 4.5,
        }]

        def all_rows(sql, params=()):
            if "SELECT pd.drive_id,pd.company_id" in sql:
                return drive_rows
            if "FROM placement_applications pa JOIN placement_drives pd" in sql:
                return app_rows
            return []

        with patch("routes.company_progress.resolve_pce_campus_id", return_value=PCE), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": PCE}), \
             patch("routes.company_progress.resolve_pg_campus_ids", return_value=None), \
             patch("routes.company_progress.fetch_one", side_effect=[
                 {"campus_id": PCE, "role_name": "TPO"},
                 {"company_id": "co-cyntexa"},
                 {"company_id": "co-cyntexa", "company_name": "Cyntexa Labs", "industry": "IT"},
             ]), \
             patch("routes.company_progress.fetch_all", side_effect=all_rows):
            response = self.client.get("/api/company-progress/tpo/co-cyntexa")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["success"])
        self.assertEqual(body["summary"]["pce_nominated_students"], 1)
        self.assertEqual(len(body["nominated_students"]), 1)
        self.assertEqual(body["nominated_students"][0]["student_name"], "Aarav Sharma")
        self.assertIsNotNone(body["excel_company"])
        self.assertEqual(body["excel_company"]["parent_company_name"], "Cyntexa Labs")
        self.assertIsNotNone(body["summary"]["nominated_pg"])


if __name__ == "__main__":
    unittest.main()
