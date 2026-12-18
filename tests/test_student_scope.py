"""Regression tests for PCE-only student placement access."""
import os
import secrets
import unittest
import io
import tempfile
from contextlib import contextmanager, nullcontext
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from routes import student as student_routes


PCE_ID = "9bac8d1a-6ac3-4731-b65e-9b91f5c46e48"


class StudentPceScopeTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "student-user"
            sess["role_name"] = "STUDENT"

    def test_non_pce_profile_is_denied_before_student_api_runs(self):
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=None) as lookup, \
             patch("routes.student.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/student/placements")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["success"], False)
        self.assertTrue(any("s.campus_id = %s" in str(c.args[0]) for c in lookup.call_args_list))
        query.assert_not_called()

    def test_student_api_returns_json_authentication_errors(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        anonymous = self.client.get("/api/student/placements")
        self.assertEqual(anonymous.status_code, 401)
        self.assertTrue(anonymous.is_json)

        with self.client.session_transaction() as sess:
            sess["user_id"] = "staff-user"
            sess["role_name"] = "TPO"
        wrong_role = self.client.get("/api/student/placements")
        self.assertEqual(wrong_role.status_code, 403)
        self.assertTrue(wrong_role.is_json)

    def test_student_drive_list_and_application_lookup_are_pce_scoped(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        captured = []

        def fetch_all(query, params=None):
            captured.append((query, params))
            return []

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", side_effect=fetch_all):
            response = self.client.get("/api/student/placements?status=ALL")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"], [])
        self.assertIn("d.campus_id = %s", captured[0][0])
        self.assertEqual(captured[0][1][0], PCE_ID)
        self.assertIn("JOIN placement_drives d", captured[1][0])
        self.assertIn("d.campus_id = %s", captured[1][0])
        self.assertEqual(captured[1][1], ("pce-student", PCE_ID))

    def test_drive_details_show_only_mapped_pce_course_and_branch_criteria(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID,
                   "course_id": "pce-course", "branch_id": "pce-branch", "first_name": "Test",
                   "last_name": "Student", "cgpa": None, "backlogs": 0}
        drive = {"drive_id": "drive-1", "campus_id": PCE_ID, "drive_status": "OPEN",
                 "company_name": "Company", "industry": "Technology", "job_role": "Engineer",
                 "drive_name": "PCE Drive", "minimum_cgpa": 7.0, "minimum_backlogs": 0}
        statements = []

        def fetch_one(sql, params=()):
            return drive if "FROM placement_drives d" in sql else None

        def fetch_all(sql, params=()):
            statements.append((sql, tuple(params)))
            return []

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.get_current_student", return_value=profile), \
             patch("routes.student.fetch_one", side_effect=fetch_one), \
             patch("routes.student.fetch_all", side_effect=fetch_all):
            response = self.client.get("/student/placements/drive-1")

        self.assertEqual(response.status_code, 200)
        self.assertIn("No course mapping recorded", response.get_data(as_text=True))
        self.assertIn("No branch mapping recorded", response.get_data(as_text=True))
        self.assertIn("Not recorded", response.get_data(as_text=True))
        self.assertIn("No minimum configured", response.get_data(as_text=True))
        course_sql, course_params = statements[-2]
        branch_sql, branch_params = statements[-1]
        self.assertIn("co.campus_id = %s", course_sql)
        self.assertEqual(course_params, ("drive-1", PCE_ID))
        self.assertIn("co.campus_id = %s", branch_sql)
        self.assertEqual(branch_params, ("drive-1", PCE_ID))

    def test_legacy_profile_fallback_is_read_only_and_rejects_ambiguous_matches(self):
        with app.test_request_context("/api/student/placements"):
            from flask import g, session
            session["user_id"] = "student-user"
            g.pce_campus_id = PCE_ID
            user = {"user_id": "student-user", "email": "same@example.test", "username": "PCE123"}
            with patch("routes.student.fetch_one", side_effect=[None, user]), \
                 patch("routes.student.fetch_all", return_value=[{"student_id": "s1"}, {"student_id": "s2"}]), \
                 patch("routes.student.execute_query") as write:
                self.assertIsNone(student_routes.get_current_student())
            write.assert_not_called()

    def test_eligibility_rejects_student_and_drive_campus_mismatch(self):
        from flask import g
        with app.test_request_context("/"):
            g.pce_campus_id = PCE_ID
            student = {"campus_id": "other-campus"}
            drive = {"drive_id": "drive-1", "campus_id": PCE_ID}
            eligible, reasons = student_routes.check_student_eligibility(student, drive)
        self.assertFalse(eligible)
        self.assertIn("This placement drive is not available to your campus.", reasons)

    def test_draft_drive_is_not_eligible_for_student_application(self):
        from flask import g
        student = {"campus_id": PCE_ID, "cgpa": 8.0, "backlogs": 0}
        drive = {"drive_id": "draft-drive", "campus_id": PCE_ID, "drive_status": "DRAFT"}
        with app.test_request_context("/"):
            g.pce_campus_id = PCE_ID
            with patch("routes.student.fetch_all", return_value=[]):
                eligible, reasons = student_routes.check_student_eligibility(student, drive)
        self.assertFalse(eligible)
        self.assertIn("Drive is currently DRAFT.", reasons)

    def test_missing_required_academic_value_fails_eligibility_closed(self):
        from flask import g
        student = {"campus_id": PCE_ID, "cgpa": None, "backlogs": 0}
        drive = {
            "drive_id": "drive-1", "campus_id": PCE_ID, "drive_status": "OPEN",
            "minimum_cgpa": 7.0,
        }
        with app.test_request_context("/"):
            g.pce_campus_id = PCE_ID
            with patch("routes.student.fetch_all", return_value=[]):
                eligible, reasons = student_routes.check_student_eligibility(student, drive)
        self.assertFalse(eligible)
        self.assertTrue(any("CGPA is not available" in reason for reason in reasons))

    def test_zero_cgpa_and_percentage_thresholds_do_not_require_missing_scores(self):
        from flask import g
        student = {"campus_id": PCE_ID, "cgpa": None, "backlogs": 0,
                   "tenth_percentage": None, "twelfth_percentage": None}
        drive = {"drive_id": "drive-1", "campus_id": PCE_ID, "drive_status": "OPEN",
                 "minimum_cgpa": 0, "minimum_backlogs": 0,
                 "minimum_tenth_percentage": 0, "minimum_twelfth_percentage": 0}
        with app.test_request_context("/"):
            g.pce_campus_id = PCE_ID
            with patch("routes.student.fetch_all", return_value=[]):
                eligible, reasons = student_routes.check_student_eligibility(student, drive)
        self.assertTrue(eligible)
        self.assertEqual(reasons, [])

    def test_direct_apply_rejects_draft_drive_before_writes(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID,
                   "cgpa": 8.0, "backlogs": 0}
        drive = {"drive_id": "draft-drive", "campus_id": PCE_ID, "drive_status": "DRAFT"}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", side_effect=[profile, drive]), \
             patch("routes.student.fetch_all", return_value=[]), \
             patch("routes.student.execute_query") as write:
            response = self.client.post("/api/student/apply", json={"drive_id": "draft-drive"})
        self.assertEqual(response.status_code, 400)
        write.assert_not_called()

    def test_direct_apply_hides_drive_outside_pce(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", side_effect=[profile, None]) as lookup, \
             patch("routes.student.execute_query") as write:
            response = self.client.post("/api/student/apply", json={"drive_id": "other-campus-drive"})
        self.assertEqual(response.status_code, 404)
        self.assertIn("campus_id = %s", lookup.call_args.args[0])
        self.assertEqual(lookup.call_args.args[1], ("other-campus-drive", PCE_ID))
        write.assert_not_called()

    def test_application_and_notification_share_one_transaction(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        drive = {"drive_id": "drive-1", "campus_id": PCE_ID, "drive_status": "OPEN", "drive_name": "PCE role"}
        lookups = [profile, drive, None, {"document_id": "resume-1"}, None]
        tx_state = {"entered": False, "rolled_back": False}

        @contextmanager
        def mock_transaction():
            tx_state["entered"] = True
            try:
                yield object()
            except Exception:
                tx_state["rolled_back"] = True
                raise

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", side_effect=lookups), \
             patch("routes.student.fetch_all", return_value=[]), \
             patch("routes.student.transaction", side_effect=mock_transaction), \
             patch("routes.student.execute_query", side_effect=[{"rowcount": 1}, RuntimeError("notification failure")]) as write:
            response = self.client.post("/api/student/apply", json={"drive_id": "drive-1"})

        self.assertEqual(response.status_code, 500)
        self.assertTrue(tx_state["entered"])
        self.assertTrue(tx_state["rolled_back"])
        self.assertEqual(write.call_count, 2)

    def test_concurrent_duplicate_application_returns_conflict_after_unique_constraint(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID,
                   "cgpa": 8.0, "backlogs": 0}
        drive = {"drive_id": "drive-1", "campus_id": PCE_ID, "drive_status": "OPEN", "drive_name": "PCE role"}
        lookups = [profile, drive, None, {"document_id": "resume-1"}, {"application_id": "existing-app"}]
        duplicate_error = RuntimeError("duplicate entry")
        duplicate_error.errno = 1062
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", side_effect=lookups), \
             patch("routes.student.fetch_all", return_value=[]), \
             patch("routes.student.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.student.execute_query", side_effect=duplicate_error) as write:
            response = self.client.post("/api/student/apply", json={"drive_id": "drive-1"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("already applied", response.get_json()["message"])
        write.assert_called_once()

    def test_student_announcements_are_campus_scoped(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID,
                   "course_id": "pce-course", "branch_id": "pce-branch"}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/student/announcements")
        self.assertEqual(response.status_code, 200)
        self.assertIn("a.campus_id = %s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (PCE_ID, PCE_ID, "pce-course", "pce-branch"))

    def test_notification_reads_and_updates_are_limited_to_signed_in_user(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", return_value=[]) as query:
            response = self.client.get("/api/student/notifications")
        self.assertEqual(response.status_code, 200)
        self.assertIn("WHERE user_id = %s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], ("student-user",))

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.execute_query") as write:
            response = self.client.put("/api/student/notifications/other-user-notif/read")
        self.assertEqual(response.status_code, 200)
        self.assertIn("WHERE notification_id = %s AND user_id = %s", write.call_args.args[0])
        self.assertEqual(write.call_args.args[1], ("other-user-notif", "student-user"))

    def test_student_community_posts_and_comments_are_pce_scoped(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", return_value=[]) as query:
            posts = self.client.get("/api/student/community/posts")
        self.assertEqual(posts.status_code, 200)
        self.assertIn("p.campus_id = %s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (PCE_ID,))

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", return_value=[]) as query:
            comments = self.client.get("/api/student/community/post/other-campus-post/comments")
        self.assertEqual(comments.status_code, 200)
        self.assertIn("p.campus_id = %s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (PCE_ID, "other-campus-post"))

    def test_application_round_history_is_correlated_to_its_drive(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        application = {
            "application_id": "application-1", "application_status": "APPLIED", "applied_at": None,
            "drive_id": "drive-1", "drive_name": "PCE drive", "job_role": "Engineer",
            "package_lpa": 5, "drive_status": "CLOSED", "drive_date": None,
            "company_name": "Company", "company_location": "Jaipur",
        }
        captured = []

        def fetch_all(sql, params=()):
            captured.append((sql, tuple(params)))
            return [application] if "FROM placement_applications pa" in sql else []

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", side_effect=fetch_all):
            response = self.client.get("/api/student/applications")
        self.assertEqual(response.status_code, 200)
        round_sql, round_params = captured[1]
        self.assertIn("r.drive_id = %s", round_sql)
        self.assertEqual(round_params, ("application-1", "drive-1", "drive-1"))

    def test_dashboard_upcoming_rounds_match_the_application_drive(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID,
                   "cgpa": 8.0, "backlogs": 0}
        statements = []

        def fetch_all(sql, params=()):
            statements.append((sql, tuple(params)))
            return []

        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.fetch_all", side_effect=fetch_all):
            response = self.client.get("/api/student/dashboard-stats")
        self.assertEqual(response.status_code, 200)
        upcoming_sql, upcoming_params = next((sql, params) for sql, params in statements if "application_round_results arr" in sql)
        self.assertIn("r.drive_id = pa.drive_id", upcoming_sql)
        self.assertEqual(upcoming_params, ("pce-student", PCE_ID))

    def test_student_cannot_comment_on_non_pce_post(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", side_effect=[profile, None]) as query, \
             patch("routes.student.execute_query") as write:
            response = self.client.post("/api/student/community/comment", json={
                "post_id": "other-campus-post", "comment": "hello",
            })
        self.assertEqual(response.status_code, 404)
        self.assertIn("campus_id = %s", query.call_args_list[-1].args[0])
        self.assertEqual(query.call_args_list[-1].args[1], ("other-campus-post", PCE_ID))
        write.assert_not_called()

    def test_resume_upload_rejects_files_over_existing_limit(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        payload = io.BytesIO(b"x" * (student_routes.MAX_RESUME_SIZE_BYTES + 1))
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.execute_query") as write:
            response = self.client.post("/api/student/resume/upload", data={"resume_file": (payload, "resume.pdf")},
                                        content_type="multipart/form-data")
        payload.close()
        self.assertEqual(response.status_code, 413)
        write.assert_not_called()

    def test_resume_download_rejects_path_outside_resume_storage(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        document = {"document_id": "doc-1", "student_id": "pce-student", "document_type": "RESUME",
                    "file_path": "uploads/../../secrets.txt"}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", side_effect=[profile, document]) as lookup:
            response = self.client.get("/api/student/resume/download/doc-1")
        self.assertEqual(response.status_code, 404)
        self.assertIn("student_id = %s", lookup.call_args.args[0])
        self.assertIn("document_type = 'RESUME'", lookup.call_args.args[0])

    def test_resume_metadata_failure_rolls_back_and_removes_saved_file(self):
        from contextlib import contextmanager
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID,
                   "enrollment_no": "../PCE-001", "first_name": "Test", "last_name": "Student"}
        tx_state = {"rollback": False}

        @contextmanager
        def transaction():
            try:
                yield
            except Exception:
                tx_state["rollback"] = True
                raise

        with tempfile.TemporaryDirectory() as temp_dir:
            fake_file = os.path.join(temp_dir, "routes", "student.py")
            lookups = [profile, {"max_v": 0}]
            with patch.object(student_routes, "__file__", fake_file), \
                 patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
                 patch("routes.student.fetch_one", side_effect=lookups), \
                 patch("routes.student.transaction", side_effect=transaction), \
                 patch("routes.student.execute_query", side_effect=[{"rowcount": 1}, RuntimeError("insert failed")]):
                response = self.client.post("/api/student/resume/upload", data={
                    "resume_file": (io.BytesIO(b"%PDF-1.4 test"), "resume.pdf")
                }, content_type="multipart/form-data")
            self.assertEqual(response.status_code, 500)
            self.assertTrue(tx_state["rollback"])
            resume_dir = os.path.join(temp_dir, "uploads", "resumes")
            self.assertEqual(os.listdir(resume_dir), [])

    def test_profile_update_does_not_expose_database_exception_details(self):
        profile = {"student_id": "pce-student", "user_id": "student-user", "campus_id": PCE_ID}
        with patch("routes.student.resolve_pce_campus_id", return_value=PCE_ID), \
             patch("routes.student.fetch_one", return_value=profile), \
             patch("routes.student.execute_query", side_effect=RuntimeError("private SQL details")):
            response = self.client.post("/api/student/profile/update", json={"phone": "12345678"})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private SQL details", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
