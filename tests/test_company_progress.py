"""Mocked tests for the read-only company progress authorization boundary."""
import os
import secrets
import subprocess
import sys
import unittest
from unittest.mock import patch

# Use an ephemeral test-only key; never allow tests to depend on a production secret.
os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from app import _required_session_secret
from routes.company_progress import (
    PG_CAMPUSES, _can_view_company, _deduplicate_selected_placements,
    _round_verification_for_placement, _scope, resolve_pg_campus_ids,
)


class CompanyProgressTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def set_identity(self, user_id=None, role=None):
        with self.client.session_transaction() as sess:
            sess.clear()
            if user_id:
                sess["user_id"] = user_id
            if role:
                sess["role_name"] = role

    def test_session_secret_is_required_and_missing_production_config_fails_startup(self):
        with self.assertRaisesRegex(RuntimeError, "CAMPUS_SECRET_KEY is required"):
            _required_session_secret({})
        with self.assertRaisesRegex(RuntimeError, "required in production"):
            _required_session_secret({"FLASK_ENV": "production"})
        supplied = "test-key-not-a-production-secret"
        self.assertEqual(_required_session_secret({"CAMPUS_SECRET_KEY": supplied}), supplied)

        child_env = os.environ.copy()
        child_env.pop("CAMPUS_SECRET_KEY", None)
        child_env["FLASK_ENV"] = "production"
        child = subprocess.run(
            [sys.executable, "-c", "import app"],
            env=child_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(child.returncode, 0)
        self.assertIn("CAMPUS_SECRET_KEY is required in production", child.stderr)
        self.assertNotIn("test-key-not-a-production-secret", child.stderr)

    def test_api_rejects_anonymous_and_student_sessions(self):
        self.set_identity()
        self.assertEqual(self.client.get("/api/company-progress/admin/co").status_code, 401)
        self.set_identity("student", "STUDENT")
        self.assertEqual(self.client.get("/api/company-progress/admin/co").status_code, 403)

    def test_tpo_scope_is_campus_scoped(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "campus-1"}), \
             patch("routes.company_progress.fetch_one", return_value={"campus_id": "campus-1", "role_name": "TPO"}):
            scope = _scope("TPO", "tpo-1")
        self.assertEqual(scope["drive"], "pd.campus_id=%s")
        self.assertEqual(scope["drive_params"], ["campus-1"])
        self.assertEqual(scope["student_params"], ["campus-1"])

    def test_higher_authority_without_assignment_fails_closed(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.pce_user_access", return_value=None):
            self.assertIsNone(_scope("HIGHER_AUTHORITY", "authority-1"))

    def test_higher_authority_global_requires_explicit_global_assignment(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "campus-1", "global": True}), \
             patch("routes.company_progress.fetch_one", return_value={"campus_id": None, "role_name": "HIGHER_AUTHORITY"}):
            scope = _scope("HIGHER_AUTHORITY", "authority-1")
            self.assertEqual(scope["drive"], "pd.campus_id=%s")
            self.assertEqual(scope["drive_params"], ["campus-1"])

    def test_tutor_without_mentees_fails_closed(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "campus-1", "mentee_ids": []}), \
             patch("routes.company_progress.fetch_one", return_value={"campus_id": "campus-1", "role_name": "TUTOR"}):
            scope = _scope("TUTOR", "tutor-1")
        self.assertEqual(scope["drive"], "1=0")
        self.assertEqual(scope["student"], "1=0")

    def test_missing_pce_identity_fails_closed(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value=None):
            self.assertIsNone(_scope("ADMIN", "admin-1"))

    def test_pg_membership_resolves_exactly_the_four_verified_campuses(self):
        rows = [
            {"campus_code": code, "campus_id": campus_id, "campus_name": name, "status": "ACTIVE"}
            for code, (campus_id, name) in PG_CAMPUSES.items()
        ]
        rows.append({"campus_code": "OTHER", "campus_id": "unrelated-campus", "campus_name": "Other", "status": "ACTIVE"})
        with patch("routes.company_progress.fetch_all", return_value=rows) as query:
            campus_ids = resolve_pg_campus_ids()
        self.assertEqual(campus_ids, [PG_CAMPUSES[code][0] for code in PG_CAMPUSES])
        query_sql, query_params = query.call_args.args
        self.assertIn("campus_code IN", query_sql)
        self.assertEqual(set(query_params), set(PG_CAMPUSES))
        self.assertNotIn("unrelated-campus", campus_ids)

    def test_pg_membership_fails_closed_on_mismatched_jiet_master(self):
        rows = [
            {"campus_code": code, "campus_id": campus_id, "campus_name": name, "status": "ACTIVE"}
            for code, (campus_id, name) in PG_CAMPUSES.items()
        ]
        next(row for row in rows if row["campus_code"] == "JIET")["campus_name"] = "Different Institution"
        with patch("routes.company_progress.fetch_all", return_value=rows):
            self.assertIsNone(resolve_pg_campus_ids())

    def test_pg_round_clearance_uses_only_verified_campus_ids_and_actual_pass_results(self):
        self.set_identity("admin-1", "ADMIN")
        pg_ids = [PG_CAMPUSES[code][0] for code in PG_CAMPUSES]
        drive = {"drive_id": "pce-drive", "company_id": "co", "campus_id": pg_ids[0], "drive_name": "Drive", "drive_status": "CLOSED"}
        pg_result_rows = [
            {"drive_id": "pce-drive", "round_number": 1, "application_id": "a1", "student_id": "pce-student", "result_status": "PASSED"},
            {"drive_id": "pce-drive", "round_number": 1, "application_id": "a2", "student_id": "piet-student", "result_status": "PASSED"},
            {"drive_id": "pce-drive", "round_number": 1, "application_id": "a3", "student_id": "jiet-student", "result_status": "FAILED"},
            {"drive_id": "pce-drive", "round_number": 2, "application_id": "a4", "student_id": "pu-student", "result_status": "PASSED"},
        ]
        captured = []

        def all_rows(sql, params=()):
            captured.append((sql, tuple(params)))
            if "SELECT pd.drive_id,pd.company_id" in sql:
                return [drive]
            if "FROM placement_rounds pr" in sql and "LEFT JOIN application_round_results arr" not in sql:
                return pg_result_rows
            return []

        with patch("routes.company_progress.resolve_pce_campus_id", return_value=pg_ids[0]), \
             patch("routes.company_progress.resolve_pg_campus_ids", return_value=pg_ids), \
             patch("routes.company_progress.fetch_one", side_effect=[{"company_id": "co"}, {"company_id": "co", "company_name": "Example"}]), \
             patch("routes.company_progress.fetch_all", side_effect=all_rows):
            response = self.client.get("/api/company-progress/admin/co")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["group_membership_available"])
        self.assertEqual(body["drives"][0]["first_round_cleared_pg"], 2)
        self.assertEqual(body["drives"][0]["second_round_cleared_pg"], 1)
        self.assertIsNone(body["drives"][0]["eligible_students_pg"])
        self.assertIsNone(body["drives"][0]["nominated_pg"])
        pg_sql, pg_params = next((sql, params) for sql, params in captured if "s.campus_id IN" in sql)
        self.assertEqual(pg_params[-4:], tuple(pg_ids))
        self.assertNotIn("other-campus", pg_params)

    def test_final_selection_rounds_require_a_pass_for_every_configured_round(self):
        placement = {
            "placement_id": "p1", "student_id": "s1", "company_id": "co", "drive_id": "d1",
            "application_id": "a1", "linked_application_student_id": "s1",
            "linked_application_drive_id": "d1",
        }
        all_passed = [
            {"round_id": "r1", "drive_id": "d1", "application_id": "a1", "result_status": "PASSED"},
            {"round_id": "r2", "drive_id": "d1", "application_id": "a1", "result_status": "PASSED"},
        ]
        self.assertEqual(_round_verification_for_placement(placement, all_passed), ("Verified", False))

        failed_final_round = [dict(row) for row in all_passed]
        failed_final_round[1]["result_status"] = "FAILED"
        self.assertEqual(_round_verification_for_placement(placement, failed_final_round), ("Round result conflict", True))

        incomplete = all_passed[:1] + [
            {"round_id": "r2", "drive_id": "d1", "application_id": None, "result_status": None},
        ]
        self.assertEqual(_round_verification_for_placement(placement, incomplete), ("Not Available", False))
        cancelled_round = all_passed + [
            {"round_id": "r3", "drive_id": "d1", "application_id": None, "result_status": None, "round_status": "CANCELLED"},
        ]
        self.assertEqual(_round_verification_for_placement(placement, cancelled_round), ("Verified", False))

    def test_final_selection_deduplicates_same_drive_but_keeps_separate_placements(self):
        rows = [
            {"placement_id": "old", "student_id": "s1", "company_id": "co", "drive_id": "d1", "placement_status": "CONFIRMED", "placement_recorded_at": "2026-01-01"},
            {"placement_id": "joined", "student_id": "s1", "company_id": "co", "drive_id": "d1", "placement_status": "JOINED", "placement_recorded_at": "2026-01-02"},
            {"placement_id": "other-drive", "student_id": "s1", "company_id": "co", "drive_id": "d2", "placement_status": "CONFIRMED", "placement_recorded_at": "2026-01-03"},
        ]
        selected = _deduplicate_selected_placements(rows)
        self.assertEqual({row["placement_id"] for row in selected}, {"joined", "other-drive"})

    def test_selected_placement_query_enforces_pce_student_and_drive_scope(self):
        self.set_identity("admin-1", "ADMIN")
        captured = []
        drive = {"drive_id": "d1", "company_id": "co", "campus_id": "pce-campus", "drive_name": "PCE drive", "drive_status": "CLOSED"}
        placement = {
            "placement_id": "p1", "student_id": "s1", "company_id": "co", "drive_id": "d1",
            "application_id": None, "placement_status": "CONFIRMED", "campus_id": "pce-campus",
            "campus_name": "PCE", "campus_code": "PCE", "student_name": "Student",
            "registration_no": "masked", "course_id": "c1", "branch_id": "b1",
        }
        application = {"application_id": "a-applied", "drive_id": "d1", "student_id": "s1", "application_status": "APPLIED"}

        def all_rows(sql, params=()):
            captured.append((sql, tuple(params)))
            if "SELECT pd.drive_id,pd.company_id" in sql:
                return [drive]
            if "FROM placement_applications pa JOIN placement_drives pd" in sql:
                return [application]
            if "FROM placements p JOIN students s" in sql:
                return [placement]
            return []

        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.resolve_pg_campus_ids", return_value=["pce-campus", "piet", "jiet", "pu"]), \
             patch("routes.company_progress.fetch_one", side_effect=[{"company_id": "co"}, {"company_id": "co", "company_name": "Example"}]), \
             patch("routes.company_progress.fetch_all", side_effect=all_rows):
            response = self.client.get("/api/company-progress/admin/co")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual([row["student_id"] for row in body["selected_students"]], ["s1"])
        self.assertEqual(body["selected_students"][0]["placement_status"], "CONFIRMED")
        self.assertEqual(body["selected_students"][0]["round_verification"], "Not Available")
        self.assertEqual(body["summary"]["unique_selected"], 1)
        placement_sql, placement_params = next((sql, params) for sql, params in captured if "FROM placements p JOIN students s" in sql)
        self.assertIn("s.campus_id=%s", placement_sql)
        self.assertIn("pdc.campus_id=%s", placement_sql)
        self.assertIn("pce-campus", placement_params)

    def test_company_progress_api_returns_safe_scope_unavailable_error(self):
        self.set_identity("admin-1", "ADMIN")
        with patch("routes.company_progress.resolve_pce_campus_id", return_value=None), \
             patch("routes.company_progress.fetch_one") as lookup, \
             patch("routes.company_progress.fetch_all") as query:
            response = self.client.get("/api/company-progress/admin/company-1")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["message"], "PCE campus scope is unavailable")
        lookup.assert_not_called()
        query.assert_not_called()

    def test_pce_resolver_fails_closed_for_missing_ambiguous_or_inactive_identity(self):
        from routes.pce_scope import resolve_pce_campus_id, PCE_CAMPUS_ID
        valid = {"campus_id": PCE_CAMPUS_ID, "campus_code": "PCE",
                 "campus_name": "Poornima College of Engineering", "status": "ACTIVE"}
        with patch("routes.pce_scope.fetch_all", return_value=[]):
            self.assertIsNone(resolve_pce_campus_id())
        with patch("routes.pce_scope.fetch_all", return_value=[valid, valid]):
            self.assertIsNone(resolve_pce_campus_id())
        with patch("routes.pce_scope.fetch_all", return_value=[dict(valid, status="INACTIVE")]):
            self.assertIsNone(resolve_pce_campus_id())
        with patch("routes.pce_scope.fetch_all", return_value=[valid]):
            self.assertEqual(resolve_pce_campus_id(), PCE_CAMPUS_ID)

    def test_company_direct_placement_access_requires_pce_drive_when_linked(self):
        calls = []
        def lookup(sql, params=()):
            calls.append((sql, params))
            return None if len(calls) == 1 else {"company_id": "co"}
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.fetch_one", side_effect=lookup):
            visible = _can_view_company("co", {
                "drive": "pd.campus_id=%s", "drive_params": ["pce-campus"],
                "student": "s.campus_id=%s", "student_params": ["pce-campus"]
            })
        self.assertTrue(visible)
        sql, params = calls[1]
        self.assertIn("pce_pd.campus_id=%s", sql)
        self.assertEqual(params, ("co", "pce-campus", "pce-campus"))

    def test_global_authority_remains_pce_scoped(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "pce-campus", "global": True}), \
             patch("routes.company_progress.fetch_one", return_value={"campus_id": None, "role_name": "HIGHER_AUTHORITY"}):
            scope = _scope("HIGHER_AUTHORITY", "authority-1")
        self.assertEqual(scope["drive"], "pd.campus_id=%s")
        self.assertEqual(scope["student"], "s.campus_id=%s")
        self.assertEqual(scope["drive_params"], ["pce-campus"])
        self.assertEqual(scope["student_params"], ["pce-campus"])

    def test_hod_scope_intersects_branch_with_pce(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "pce-campus"}), \
             patch("routes.company_progress.fetch_one", return_value={"campus_id": "pce-campus", "role_name": "HOD"}), \
             patch("routes.hod.get_hod_scope", return_value={"campus_id": "pce-campus", "branch_id": "branch-1", "course_id": "course-1"}):
            scope = _scope("HOD", "hod-1")
        self.assertIn("pd.campus_id=%s", scope["drive"])
        self.assertIn("s.campus_id=%s AND s.branch_id=%s AND s.course_id=%s", scope["student"])
        self.assertIn("pce-campus", scope["drive_params"])
        self.assertIn("pce-campus", scope["student_params"])

    def test_tutor_scope_is_pce_mentee_intersection(self):
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "pce-campus", "mentee_ids": ["pce-student"]}), \
             patch("routes.company_progress.fetch_one", return_value={"campus_id": "pce-campus", "role_name": "TUTOR"}):
            scope = _scope("TUTOR", "tutor-1")
        self.assertIn("pd.campus_id=%s", scope["drive"])
        self.assertIn("pce-student", scope["drive_params"])
        self.assertEqual(scope["student_params"], ["pce-campus", "pce-student"])

    def test_authorized_tutor_api_uses_only_pce_mentee_rows(self):
        self.set_identity("tutor-1", "TUTOR")
        drive = {"drive_id": "pce-drive", "company_id": "co", "campus_id": "pce-campus",
                 "drive_name": "PCE Drive", "drive_status": "OPEN"}
        seen = []
        def all_rows(sql, params=()):
            seen.append((sql, tuple(params)))
            if "SELECT pd.drive_id,pd.company_id" in sql:
                return [drive]
            if "FROM placement_applications pa JOIN placement_drives pd" in sql:
                return [{"application_id": "app-1", "drive_id": "pce-drive",
                         "student_id": "pce-mentee", "application_status": "APPLIED"}]
            return []
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "pce-campus", "mentee_ids": ["pce-mentee"]}), \
             patch("routes.company_progress.fetch_one", side_effect=[
                 {"campus_id": "pce-campus", "role_name": "TUTOR"},
                 {"company_id": "co"},
                 {"company_id": "co", "company_name": "PCE Company"}
             ]), \
             patch("routes.company_progress.fetch_all", side_effect=all_rows):
            response = self.client.get("/api/company-progress/tutor/co")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["summary"]["unique_applicants"], 1)
        drive_query = next((sql, params) for sql, params in seen if "SELECT pd.drive_id,pd.company_id" in sql)
        app_query = next((sql, params) for sql, params in seen if "FROM placement_applications pa JOIN placement_drives pd" in sql)
        self.assertIn("pd.campus_id=%s", drive_query[0])
        self.assertIn("pce-campus", drive_query[1])
        self.assertIn("s.campus_id=%s", app_query[0])
        self.assertIn("pce-mentee", app_query[1])

    def test_admin_company_write_api_hides_non_pce_company_ids(self):
        from unittest.mock import MagicMock
        self.set_identity("admin-1", "ADMIN")
        cursor = MagicMock()
        cursor.fetchone.return_value = None
        conn = MagicMock()
        conn.cursor.return_value = cursor
        with patch("routes.admin.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.admin.get_db_connection", return_value=conn):
            response = self.client.put("/api/admin/companies/non-pce-company", json={"company_name": "Updated"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(cursor.execute.call_count, 1)
        self.assertIn("pd.campus_id=%s", cursor.execute.call_args.args[0])
        conn.commit.assert_not_called()

    def test_admin_pce_company_update_sql_binds_all_scope_parameters(self):
        from unittest.mock import MagicMock
        self.set_identity("admin-1", "ADMIN")
        cursor = MagicMock()
        cursor.fetchone.side_effect = [{"company_id": "pce-company"}, None]
        conn = MagicMock()
        conn.cursor.return_value = cursor
        with patch("routes.admin.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.admin.get_db_connection", return_value=conn):
            response = self.client.put("/api/admin/companies/pce-company", json={"company_name": "PCE Company"})
        self.assertEqual(response.status_code, 200)
        for call in cursor.execute.call_args_list:
            sql, params = call.args
            self.assertEqual(sql.count("%s"), len(params))
        update_sql, update_params = cursor.execute.call_args_list[-1].args
        self.assertIn("pd.campus_id=%s", update_sql)
        self.assertEqual(update_params[-4:], ("pce-campus", "pce-campus", "pce-campus", "pce-campus"))
        conn.commit.assert_called_once()

    def test_admin_company_status_and_deactivate_queries_keep_pce_scope(self):
        from unittest.mock import MagicMock
        for path, method, payload in [
            ("/api/admin/companies/pce-company/status", "patch", {"status": "INACTIVE"}),
            ("/api/admin/companies/pce-company", "delete", None),
        ]:
            self.set_identity("admin-1", "ADMIN")
            cursor = MagicMock()
            cursor.fetchone.return_value = {"company_id": "pce-company", "status": "ACTIVE"}
            conn = MagicMock()
            conn.cursor.return_value = cursor
            with patch("routes.admin.resolve_pce_campus_id", return_value="pce-campus"), \
                 patch("routes.admin.get_db_connection", return_value=conn):
                response = getattr(self.client, method)(path, json=payload) if payload else getattr(self.client, method)(path)
            self.assertEqual(response.status_code, 200)
            for call in cursor.execute.call_args_list:
                sql, params = call.args
                self.assertEqual(sql.count("%s"), len(params))
                if sql.lstrip().upper().startswith("UPDATE"):
                    self.assertIn("pd.campus_id=%s", sql)
            conn.commit.assert_called_once()

    def test_admin_company_list_includes_pce_created_companies_without_drives(self):
        from unittest.mock import MagicMock
        self.set_identity("admin-1", "ADMIN")
        cursor = MagicMock()
        cursor.fetchall.side_effect = [[], []]
        cursor.fetchone.side_effect = [{}, {}]
        conn = MagicMock()
        conn.cursor.return_value = cursor
        with patch("routes.admin.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.admin.get_db_connection", return_value=conn):
            response = self.client.get("/api/admin/companies")
        self.assertEqual(response.status_code, 200)
        sql, params = cursor.execute.call_args_list[0].args
        self.assertIn("creator.user_id=c.created_by", sql)
        self.assertEqual(sql.count("%s"), len(params))
        self.assertEqual(params[-1], "pce-campus")

    def test_tpo_company_list_scopes_creator_to_pce(self):
        self.set_identity("tpo-1", "TPO")
        with patch("routes.tpo.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.tpo.pce_user_access", return_value={"campus_id": "pce-campus"}), \
             patch("routes.tpo.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/tpo/companies")
        self.assertEqual(response.status_code, 200)
        sql, params = query.call_args.args
        self.assertIn("creator.user_id=c.created_by", sql)
        self.assertEqual(sql.count("%s"), len(params))
        self.assertEqual(params[0], "pce-campus")

    def test_tpo_company_write_api_hides_non_pce_company_ids(self):
        self.set_identity("tpo-1", "TPO")
        with patch("routes.tpo.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.tpo.pce_user_access", return_value={"campus_id": "pce-campus"}), \
             patch("routes.tpo.fetch_one", return_value=None) as lookup, \
             patch("routes.tpo.execute_query") as write:
            response = self.client.put("/api/tpo/companies/non-pce-company", json={"company_name": "Updated"})
        self.assertEqual(response.status_code, 404)
        self.assertIn("placement_drives", lookup.call_args.args[0])
        write.assert_not_called()

    def test_tpo_pce_company_update_is_parameterized_and_scoped(self):
        self.set_identity("tpo-1", "TPO")
        with patch("routes.tpo.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.tpo.pce_user_access", return_value={"campus_id": "pce-campus"}), \
             patch("routes.tpo.fetch_one", return_value={"company_id": "pce-company"}), \
             patch("routes.tpo.execute_query") as write:
            response = self.client.put("/api/tpo/companies/pce-company", json={"company_name": "PCE Company"})
        self.assertEqual(response.status_code, 200)
        sql, params = write.call_args.args
        self.assertEqual(sql.count("%s"), len(params))
        self.assertIn("pd.campus_id=%s", sql)
        self.assertEqual(params[-4:], ("pce-campus", "pce-campus", "pce-campus", "pce-campus"))

    def test_tutor_placement_report_filters_pce_drive_links(self):
        self.set_identity("tutor-1", "TUTOR")
        captured = []
        def one(sql, params=()):
            captured.append((sql, tuple(params)))
            return {"total_placements": 0, "placed_students_count": 0, "avg_package": 0, "max_package": 0}
        def all_rows(sql, params=()):
            captured.append((sql, tuple(params)))
            return []
        with patch("routes.tutor.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.tutor.pce_user_access", return_value={"campus_id": "pce-campus", "mentee_ids": ["pce-student"]}), \
             patch("routes.tutor.get_tutor_mentee_ids", return_value=["pce-student"]), \
             patch("routes.tutor.fetch_one", side_effect=one), \
             patch("routes.tutor.fetch_all", side_effect=all_rows):
            response = self.client.get("/api/tutor/placements")
        self.assertEqual(response.status_code, 200)
        placement_sql = [(sql, params) for sql, params in captured if "FROM placements p" in sql]
        self.assertEqual(len(placement_sql), 2)
        for sql, params in placement_sql:
            self.assertIn("p.drive_id IS NULL OR", sql)
            self.assertIn("pce-campus", params)

    def test_legacy_admin_access_to_tpo_portal_remains_allowed(self):
        self.set_identity("admin", "ADMIN")
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.fetch_one", side_effect=[{"company_id": "co"}, {"company_id": "co", "company_name": "Example"}]), \
             patch("routes.company_progress.fetch_all", return_value=[]):
            response = self.client.get("/api/company-progress/tpo/co")
        self.assertEqual(response.status_code, 200)

    def test_company_outside_scope_is_not_disclosed(self):
        self.set_identity("tpo-1", "TPO")
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.pce_user_access", return_value={"campus_id": "campus-1"}), \
             patch("routes.company_progress.fetch_one", side_effect=[
                {"campus_id": "campus-1", "role_name": "TPO"}, None, None, None
             ]):
            response = self.client.get("/api/company-progress/tpo/other-campus-company")
        self.assertEqual(response.status_code, 404)

    def test_campus_wide_roles_can_access_pce_created_company_before_first_drive(self):
        calls = []
        def lookup(sql, params=()):
            calls.append((sql, tuple(params)))
            return {"company_id": "pce-company"} if len(calls) == 3 else None
        with patch("routes.company_progress.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("routes.company_progress.fetch_one", side_effect=lookup):
            visible = _can_view_company("pce-company", {
                "drive": "pd.campus_id=%s", "drive_params": ["pce-campus"],
                "student": "s.campus_id=%s", "student_params": ["pce-campus"]
            })
        self.assertTrue(visible)
        self.assertIn("creator.campus_id=%s", calls[2][0])
        self.assertEqual(calls[2][1], ("pce-company", "pce-campus"))

    def test_company_aggregation_counts_unique_students_and_recorded_round_results(self):
        self.set_identity("admin", "ADMIN")
        drive_rows = [
            {"drive_id": "d1", "drive_name": "Drive 1", "job_role": "Engineer", "package_lpa": 5, "drive_date": None, "application_deadline": None, "drive_status": "CLOSED"},
            {"drive_id": "d2", "drive_name": "Drive 2", "job_role": "Analyst", "package_lpa": 6, "drive_date": None, "application_deadline": None, "drive_status": "CLOSED"},
        ]
        application_rows = [
            {"application_id": "a1", "drive_id": "d1", "student_id": "s1", "application_status": "SHORTLISTED"},
            {"application_id": "a2", "drive_id": "d1", "student_id": "s2", "application_status": "REJECTED"},
            {"application_id": "a3", "drive_id": "d2", "student_id": "s1", "application_status": "APPLIED"},
            {"application_id": "a4", "drive_id": "d2", "student_id": "s3", "application_status": "APPLIED"},
        ]
        placement_rows = [
            {"placement_id": "p1", "student_id": "s1", "drive_id": "d1", "company_id": "co", "campus_id": "ca1", "campus_name": "Campus 1", "campus_code": "C1", "package_lpa": 5, "placement_status": "CONFIRMED", "placement_type": "CAMPUS", "student_name": "A", "registration_no": "r1", "branch_id": "b1", "course_id": "c1"},
            {"placement_id": "p2", "student_id": "s1", "drive_id": "d2", "company_id": "co", "campus_id": "ca1", "campus_name": "Campus 1", "campus_code": "C1", "package_lpa": 6, "placement_status": "JOINED", "placement_type": "CAMPUS", "student_name": "A", "registration_no": "r1", "branch_id": "b1", "course_id": "c1"},
        ]
        result_rows = [
            {"round_id": "rr1", "drive_id": "d1", "round_number": 1, "round_name": "Test", "application_id": "a1", "result_status": "PASSED"},
            {"round_id": "rr1", "drive_id": "d1", "round_number": 1, "round_name": "Test", "application_id": "a2", "result_status": "FAILED"},
            {"round_id": "rr2", "drive_id": "d2", "round_number": 1, "round_name": "Interview", "application_id": "a4", "result_status": "PENDING"},
        ]

        def all_rows(sql, params=()):
            if "SELECT pd.drive_id,pd.company_id" in sql:
                return drive_rows
            if "FROM placement_applications pa" in sql:
                return application_rows
            if "FROM placements p JOIN students s" in sql:
                return placement_rows
            if "FROM placement_rounds pr" in sql:
                return result_rows
            return []

        with patch("routes.company_progress.resolve_pce_campus_id", return_value="campus-1"), \
             patch("routes.company_progress.fetch_one", side_effect=[{"company_id": "co"}, {"company_id": "co", "company_name": "Example"}]), \
             patch("routes.company_progress.fetch_all", side_effect=all_rows):
            response = self.client.get("/api/company-progress/admin/co")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["summary"]["unique_applicants"], 3)
        self.assertEqual(body["summary"]["application_count"], 4)
        self.assertEqual(body["summary"]["unique_selected"], 1)
        self.assertEqual(body["summary"]["rejected_students"], 1)
        self.assertEqual(body["summary"]["pending_students"], 1)
        self.assertEqual([d["selected"] for d in body["drives"]], [1, 1])
        self.assertEqual(len(body["selected_students"]), 2)
        self.assertEqual({row["drive_id"] for row in body["selected_students"]}, {"d1", "d2"})
        self.assertEqual(body["rounds"][0]["passed"], 1)
        self.assertEqual(body["rounds"][0]["rejected"], 1)
        self.assertEqual(body["rounds"][0]["pass_percent"], 50.0)


if __name__ == "__main__":
    unittest.main()
