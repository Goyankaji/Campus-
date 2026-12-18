"""Mocked regression tests for the approved Phase 3 authentication behavior."""
import os
import secrets
from io import BytesIO
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from werkzeug.security import check_password_hash, generate_password_hash

from app import (
    _LOGIN_FAILURES, _login_is_limited, _login_rate_keys,
    _record_login_failure, app,
)
from routes.admin import (
    _public_pce_invalid_rows,
    _redact_import_messages,
    _redact_import_preview_row,
    _ex_resolve_or_create_student_user,
)
from openpyxl import Workbook


class AuthenticationRegressionTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True

    def login_session(self, role="STUDENT", must_change=False):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": "test-user",
                "campus_id": "pce-campus",
                "username": "test-login",
                "role_id": "role-id",
                "role_name": role,
                "must_change_password": must_change,
            })

    def post_login(self, login_id, password="provided-password"):
        return self.client.post("/login", data={"username": login_id, "password": password})

    def test_staff_login_behavior_and_role_redirects_remain_unchanged(self):
        roles = [
            "ADMIN", "TPO", "HOD", "TUTOR", "HIGHER_AUTHORITY",
        ]
        for role in roles:
            with self.subTest(role=role), \
                 patch("app.fetch_one", return_value={
                     "user_id": "staff-id", "campus_id": "pce-campus",
                     "username": "existing-staff-login", "email": "staff@example.test",
                     "password_hash": generate_password_hash("existing-staff-password"),
                     "role_id": "role-id", "must_change_password": 0,
                     "account_status": "ACTIVE", "role_name": role,
                 }), \
                 patch("database.db_helper.execute_query"):
                response = self.post_login("existing-staff-login", "existing-staff-password")
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], "/dashboard")
                with self.client.session_transaction() as sess:
                    self.assertEqual(sess["role_name"], role)
                    self.assertFalse(sess["must_change_password"])

    def _student_login_user(self, **overrides):
        user = {
            "user_id": "student-user", "campus_id": "pce-campus",
            "username": "student@example.edu", "email": "student@example.edu",
            "password_hash": generate_password_hash("PCE23CS001"),
            "role_id": "student-role", "must_change_password": 1,
            "account_status": "ACTIVE", "role_name": "STUDENT",
        }
        user.update(overrides)
        return user

    def test_student_official_email_and_registration_initial_password_redirects_to_change(self):
        with patch("app.fetch_one", return_value=self._student_login_user()), \
             patch("app.fetch_all", return_value=[{"student_id": "student-id", "registration_no": "PCE23CS001"}]), \
             patch("routes.pce_scope.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("database.db_helper.execute_query"):
            response = self.post_login("student@example.edu", "PCE23CS001")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/change-password"))

    def test_student_registration_number_is_not_a_login_id(self):
        with patch("app.fetch_one", return_value=self._student_login_user()), \
             patch("app.fetch_all", return_value=[{"student_id": "student-id", "registration_no": "PCE23CS001"}]), \
             patch("routes.pce_scope.resolve_pce_campus_id", return_value="pce-campus"):
            response = self.post_login("PCE23CS001", "PCE23CS001")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

    def test_student_login_fails_closed_for_local_email_bad_link_or_inactive_profile(self):
        cases = [
            (self._student_login_user(account_status="INACTIVE"), []),
            (self._student_login_user(email="id@students.pce.local", username="id@students.pce.local"),
             [{"student_id": "s", "registration_no": "PCE23CS001"}]),
            (self._student_login_user(email="id@unverified.local", username="id@unverified.local"),
             [{"student_id": "s", "registration_no": "PCE23CS001"}]),
            (self._student_login_user(), []),
            (self._student_login_user(), [{"student_id": "s1", "registration_no": "1"}, {"student_id": "s2", "registration_no": "2"}]),
        ]
        for user, linked in cases:
            with self.subTest(email=user["email"]), \
                 patch("app.fetch_one", return_value=user), \
                 patch("app.fetch_all", return_value=linked), \
                 patch("routes.pce_scope.resolve_pce_campus_id", return_value="pce-campus"):
                response = self.post_login(user["email"], "PCE23CS001")
                self.assertEqual(response.headers["Location"], "/")

    def test_student_login_requires_active_canonical_and_academic_statuses_in_query(self):
        with patch("app.fetch_one", return_value=self._student_login_user()), \
             patch("app.fetch_all", return_value=[{"student_id": "s", "registration_no": "PCE23CS001"}]) as profiles, \
             patch("routes.pce_scope.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("database.db_helper.execute_query"):
            self.post_login("student@example.edu", "PCE23CS001")
        sql = profiles.call_args.args[0]
        self.assertIn("status='ACTIVE'", sql)
        self.assertIn("student_status", sql)
        self.assertIn("user_id=%s AND campus_id=%s", sql)

    def test_login_rate_limit_covers_account_and_ip(self):
        keys = _login_rate_keys("192.0.2.10", "user@example.edu")
        for key in keys:
            _LOGIN_FAILURES.pop(key, None)
        try:
            for _ in range(5):
                _record_login_failure(keys[0])
            self.assertTrue(_login_is_limited(keys[0]))
            self.assertFalse(_login_is_limited(keys[1]))
            for _ in range(25):
                _record_login_failure(keys[1])
            self.assertTrue(_login_is_limited(keys[1]))
        finally:
            for key in keys:
                _LOGIN_FAILURES.pop(key, None)

    def test_student_must_change_password_gate_blocks_pages_and_apis(self):
        self.login_session(must_change=True)
        page = self.client.get("/dashboard")
        api = self.client.get("/api/not-a-real-student-endpoint")
        self.assertEqual(page.status_code, 302)
        self.assertTrue(page.headers["Location"].endswith("/change-password"))
        self.assertEqual(api.status_code, 403)
        self.assertEqual(api.get_json()["code"], "PASSWORD_CHANGE_REQUIRED")
        self.assertEqual(self.client.get("/logout").status_code, 302)

    def _password_change(self, current, new, confirmation, registration="PCE23CS001"):
        self.login_session(must_change=True)
        current_hash = generate_password_hash(current)
        with patch("app.fetch_one", return_value={
            "user_id": "test-user", "password_hash": current_hash,
            "role_name": "STUDENT", "registration_no": registration,
        }), patch("database.db_helper.execute_query") as execute:
            response = self.client.post("/change-password", data={
                "current_password": current,
                "new_password": new,
                "confirm_password": confirmation,
            })
        return response, current_hash, execute

    def test_password_change_rejects_mismatch_weak_current_reuse_and_registration(self):
        good_current = "CurrentPass9!"
        for new, confirm in [("NewPass9!", "OtherPass9!"), ("weak", "weak"), (good_current, good_current), ("PCE23CS001", "PCE23CS001")]:
            with self.subTest(new=new, confirm=confirm):
                response, _old_hash, execute = self._password_change(good_current, new, confirm)
                self.assertEqual(response.status_code, 302)
                execute.assert_not_called()

    def test_password_change_success_hashes_password_and_clears_first_login_flag(self):
        response, _old_hash, execute = self._password_change("InitialPass9!", "NewSecurePass9!", "NewSecurePass9!")
        self.assertEqual(response.status_code, 302)
        sql, params = execute.call_args.args
        self.assertIn("must_change_password = 0", sql)
        self.assertTrue(check_password_hash(params[0], "NewSecurePass9!"))
        self.assertNotEqual(params[0], "NewSecurePass9!")
        with self.client.session_transaction() as sess:
            self.assertFalse(sess["must_change_password"])

    def test_subsequent_student_login_uses_new_password_without_forcing_change_again(self):
        user = self._student_login_user(
            password_hash=generate_password_hash("NewSecurePass9!"),
            must_change_password=0,
        )
        with patch("app.fetch_one", return_value=user), \
             patch("app.fetch_all", return_value=[{"student_id": "s", "registration_no": "PCE23CS001"}]), \
             patch("routes.pce_scope.resolve_pce_campus_id", return_value="pce-campus"), \
             patch("database.db_helper.execute_query"):
            response = self.post_login("student@example.edu", "NewSecurePass9!")
        self.assertEqual(response.headers["Location"], "/dashboard")
        with self.client.session_transaction() as sess:
            self.assertFalse(sess["must_change_password"])

        with patch("app.fetch_one", return_value=user), \
             patch("routes.pce_scope.resolve_pce_campus_id", return_value="pce-campus"):
            old_password = self.post_login("student@example.edu", "PCE23CS001")
        self.assertEqual(old_password.headers["Location"], "/")

    def test_password_change_rejects_incorrect_current_password(self):
        self.login_session(must_change=True)
        with patch("app.fetch_one", return_value={
            "user_id": "test-user", "password_hash": generate_password_hash("CorrectPass9!"),
            "role_name": "STUDENT", "registration_no": "PCE23CS001",
        }), patch("database.db_helper.execute_query") as execute:
            response = self.client.post("/change-password", data={
                "current_password": "IncorrectPass9!",
                "new_password": "NewSecurePass9!",
                "confirm_password": "NewSecurePass9!",
            })
        self.assertEqual(response.status_code, 302)
        execute.assert_not_called()

    def test_logout_clears_session(self):
        self.login_session()
        response = self.client.get("/logout")
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_student_direct_requests_to_staff_apis_are_denied(self):
        self.login_session(must_change=False)
        paths = [
            ("GET", "/api/admin/dashboard"), ("GET", "/api/tpo/dashboard-stats"),
            ("GET", "/api/hod/dashboard-stats"), ("GET", "/api/tutor/dashboard-stats"),
            ("GET", "/api/authority/dashboard-stats"),
            ("PUT", "/api/admin/user-management/other-user/status"),
            ("PUT", "/api/admin/user-management/other-user/role"),
        ]
        with patch("routes.admin.resolve_pce_campus_id", return_value="pce-campus"):
            for method, path in paths:
                with self.subTest(method=method, path=path):
                    response = self.client.open(
                        path, method=method,
                        json={"account_status": "ACTIVE", "official_email_verified": True, "role_id": "student-role"},
                    )
                    self.assertIn(response.status_code, (401, 403))

    def test_admin_cannot_activate_student_without_explicit_email_attestation(self):
        from routes import admin as admin_routes

        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_cursor.fetchall.return_value = [{
            "user_id": "student-user", "email": "student@example.edu",
            "campus_id": "pce-campus", "role_name": "STUDENT",
            "student_id": "student-id", "student_email": "student@example.edu",
            "student_campus_id": "pce-campus", "student_status": "ACTIVE",
            "academic_status": "ACTIVE",
        }]
        self.login_session(role="ADMIN")
        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce-campus"), \
             patch.object(admin_routes, "get_db_connection", return_value=fake_conn):
            response = self.client.put(
                "/api/admin/user-management/student-user/status",
                json={"account_status": "ACTIVE", "official_email_verified": False},
            )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(fake_cursor.execute.call_count, 1)
        fake_conn.commit.assert_not_called()

    def test_admin_activation_requires_matching_active_pce_profile_after_attestation(self):
        from routes import admin as admin_routes

        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_cursor.fetchall.return_value = [{
            "user_id": "student-user", "email": "student@example.edu",
            "campus_id": "pce-campus", "role_name": "STUDENT",
            "student_id": "student-id", "student_email": "student@example.edu",
            "student_campus_id": "pce-campus", "student_status": "ACTIVE",
            "academic_status": "ACTIVE",
        }]
        self.login_session(role="ADMIN")
        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce-campus"), \
             patch.object(admin_routes, "get_db_connection", return_value=fake_conn):
            response = self.client.put(
                "/api/admin/user-management/student-user/status",
                json={"account_status": "ACTIVE", "official_email_verified": True},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(fake_cursor.execute.call_count, 2)
        fake_conn.commit.assert_called_once()

    def test_import_preview_and_error_helpers_redact_student_identifiers(self):
        self.assertEqual(
            _redact_import_preview_row({"Reg. No.": "PCE23CS001", "Name": "Student"})["Reg. No."],
            "[redacted]",
        )
        self.assertEqual(
            _redact_import_preview_row({"Student Reg. No.": "PCE23CS001"})["Student Reg. No."],
            "[redacted]",
        )
        self.assertEqual(
            _redact_import_preview_row({"Student Enrollment No.": "ENR-1"})["Student Enrollment No."],
            "[redacted]",
        )
        self.assertNotIn("registration_no", _public_pce_invalid_rows([
            {"row": 2, "registration_no": "PCE23CS001", "errors": ["bad"]}
        ])[0])
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Reg. No.", "Name"])
        sheet.append(["PCE23CS001", "Student"])
        self.assertNotIn("PCE23CS001", _redact_import_messages(["Row 2 (PCE23CS001): invalid"], workbook)[0])
        sheet.cell(1, 1).value = "Student Registration Number"
        self.assertNotIn("PCE23CS001", _redact_import_messages(["Row 2 (PCE23CS001): invalid"], workbook)[0])

    def test_student_import_exception_responses_do_not_echo_registration_values(self):
        from routes import admin as admin_routes

        marker = "PCE23CA987654"
        self.login_session(role="ADMIN")
        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce-campus"), \
             patch.object(admin_routes, "_pce_analyze_upload", side_effect=RuntimeError(f"duplicate key {marker}")):
            response = self.client.post(
                "/api/admin/students/import-preview",
                data={"file": (BytesIO(b"workbook"), "students.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(marker, response.get_data(as_text=True))

        workbook = Workbook()
        workbook.active.title = "Stduent Detail"
        output = BytesIO()
        workbook.save(output)
        content = output.getvalue()
        import hashlib
        with self.client.session_transaction() as sess:
            sess["excel_hub_pce_preview"] = {
                "file_digest": hashlib.sha256(content).hexdigest(),
                "validation_signature": "unused",
            }

        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce-campus"), \
             patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_preflight", side_effect=RuntimeError(f"duplicate key {marker}")):
            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={
                    "module": "students",
                    "confirm_pce_import": "yes",
                    "file": (BytesIO(content), "students.xlsx"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(marker, response.get_data(as_text=True))
        fake_conn.rollback.assert_called_once()

    def test_import_does_not_attach_active_unverified_orphan_student_account(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "user_id": "existing-user", "campus_id": "pce-campus",
            "email": "student@example.edu", "account_status": "ACTIVE",
            "role_id": "student-role", "role_name": "STUDENT",
        }
        with self.assertRaisesRegex(ValueError, "without verified-email history"):
            _ex_resolve_or_create_student_user(
                cursor, "PCE23CS001", "student@example.edu", "", "pce-campus", "student-role", "admin"
            )

    def test_new_pce_account_is_pending_and_uses_hashed_registration_initial_password(self):
        from routes.admin import _pce_insert_valid_rows

        cursor = MagicMock()
        _pce_insert_valid_rows(cursor, "admin", [{
            "full_name": "Test Student", "registration_no": "PCE23CS001",
            "campus_id": "pce-campus", "email": "student@example.edu",
            "role_id": "student-role", "course_id": "course", "branch_id": "branch",
            "session_id": "session", "gender": "OTHER", "source_status": "ACTIVE",
            "award_name": None, "class_name": None,
        }])
        user_insert = cursor.execute.call_args_list[0]
        self.assertIn("'PENDING'", user_insert.args[0])
        self.assertIn("must_change_password", user_insert.args[0])
        self.assertEqual(user_insert.args[1][2], "student@example.edu")
        self.assertTrue(check_password_hash(user_insert.args[1][4], "PCE23CS001"))


if __name__ == "__main__":
    unittest.main()
