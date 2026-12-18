"""Isolated regression tests for PCE request scope and transaction safety."""
import os
import secrets
import io
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from database import db_helper
from routes.requests_workflow import (
    _request_row_in_scope,
    _request_scope_filter,
    sync_legacy_request_create,
    sync_legacy_request_action,
)


class FakeCursor:
    def __init__(self, fail=False, fail_on=None):
        self.fail = fail
        self.fail_on = fail_on
        self.statements = []
        self.rowcount = 1
        self.lastrowid = None
        self.rows = []

    def execute(self, query, params=()):
        self.statements.append(query)
        normalized = " ".join(query.split()).lower()
        if "get_lock(" in normalized:
            self.rows = [{"acquired": 1}]
            return
        if "release_lock(" in normalized:
            self.rows = [{"released": 1}]
            return
        if normalized.startswith("select") and "from companies" in normalized:
            self.rows = [{"company_id": "mock-existing-company"}]
            return
        if self.fail or (self.fail_on and len(self.statements) == self.fail_on):
            raise RuntimeError("mocked database failure")

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return []

    def close(self):
        pass


class FakeConnection:
    def __init__(self, fail=False, fail_on=None):
        self.cursor_obj = FakeCursor(fail, fail_on)
        self.commits = 0
        self.rollbacks = 0
        self.closed = False
        self.started = 0

    def cursor(self, **kwargs):
        return self.cursor_obj

    def start_transaction(self):
        self.started += 1

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class RequestWorkflowTests(unittest.TestCase):
    def test_tutor_request_scope_intersects_mentees_with_pce(self):
        access = {"campus_id": "pce", "mentee_ids": ["mentee-pce"]}
        with patch("routes.requests_workflow.pce_user_access", return_value=access):
            scope = _request_scope_filter("TUTOR", "tutor-1")
        self.assertIn("s.campus_id = %s", scope[0])
        self.assertIn("s.student_id IN (%s)", scope[0])
        self.assertEqual(scope[1], ["pce", "mentee-pce"])

    def test_hod_request_scope_keeps_branch_restriction(self):
        access = {"campus_id": "pce", "assignments": [{"branch_id": "branch-1"}]}
        with patch("routes.requests_workflow.pce_user_access", return_value=access):
            scope = _request_scope_filter("HOD", "hod-1")
        self.assertIn("s.branch_id IN (%s)", scope[0])
        self.assertEqual(scope[1], ["pce", "branch-1"])

    def test_authority_global_scope_is_still_pce_only(self):
        access = {"campus_id": "pce", "global": True}
        with patch("routes.requests_workflow.pce_user_access", return_value=access):
            scope = _request_scope_filter("HIGHER_AUTHORITY", "authority-1")
        self.assertEqual(scope, ("s.campus_id = %s", ["pce"]))

    def test_request_id_scope_denies_non_pce_tutor_mentee(self):
        row = {"request_id": "r", "student_id": "other", "student_campus_id": "pce"}
        access = {"campus_id": "pce", "mentee_ids": ["mentee-pce"]}
        with patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.pce_user_access", return_value=access):
            self.assertFalse(_request_row_in_scope("TUTOR", "tutor-1", row))

    def test_document_direct_api_denies_non_mentee(self):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tutor-1"
            sess["role_name"] = "TUTOR"
        request_row = {
            "request_id": "request-1", "student_id": "student-other", "document_path": "uploads/private.pdf",
            "student_campus_id": "pce", "student_branch_id": "branch-1", "student_course_id": "course-1",
        }
        with patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value=request_row), \
             patch("routes.requests_workflow.pce_user_access", return_value={"campus_id": "pce", "mentee_ids": ["student-assigned"]}):
            response = client.get("/api/requests/document/request-1")
        self.assertEqual(response.status_code, 404)

    def test_student_request_document_download_rejects_paths_outside_upload_root(self):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "student-user"
            sess["role_name"] = "STUDENT"
        row = {
            "request_id": "request-1", "student_id": "student-1",
            "document_path": "uploads/requests/../../private.txt", "student_campus_id": "pce",
        }
        with patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value=row), \
             patch("routes.requests_workflow.get_current_student", return_value={"student_id": "student-1"}):
            response = client.get("/api/requests/document/request-1")
        self.assertEqual(response.status_code, 404)

    def test_monitor_sql_contains_pce_and_hod_branch_scope(self):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-1"
            sess["role_name"] = "HOD"
        access = {"campus_id": "pce", "assignments": [{"branch_id": "branch-1"}]}
        with patch("routes.requests_workflow.pce_user_access", return_value=access), \
             patch("routes.requests_workflow.fetch_all", return_value=[]) as query:
            response = client.get("/api/requests/monitor")
        self.assertEqual(response.status_code, 200)
        sql, params = query.call_args.args
        self.assertIn("s.campus_id = %s", sql)
        self.assertIn("s.branch_id IN (%s)", sql)
        self.assertEqual(params[:2], ("pce", "branch-1"))

    def test_hod_request_queue_and_detail_use_authorized_branch_set(self):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-1"
            sess["role_name"] = "HOD"
        branches = ["branch-a", "branch-b"]
        with patch("routes.hod.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.hod.pce_user_access", return_value={"campus_id": "pce"}), \
             patch("routes.hod.get_hod_scope", return_value={"campus_id": "pce", "branch_id": "branch-a"}), \
             patch("routes.hod.get_hod_dept_branch_ids", return_value=branches), \
             patch("routes.hod.fetch_all", return_value=[]) as list_query, \
             patch("routes.hod.fetch_one", return_value=None) as detail_query:
            queue = client.get("/api/hod/requests")
            detail = client.get("/api/hod/requests/request-outside")
        self.assertEqual(queue.status_code, 200)
        self.assertEqual(detail.status_code, 404)
        list_sql, list_params = list_query.call_args.args
        self.assertIn("b.branch_id IN (%s,%s)", list_sql)
        self.assertEqual(list_params[:3], ("pce", "branch-a", "branch-b"))
        detail_sql, detail_params = detail_query.call_args.args
        self.assertIn("b.branch_id IN (%s,%s)", detail_sql)
        self.assertEqual(detail_params, ("request-outside", "pce", "branch-a", "branch-b"))

    def test_hod_request_document_link_uses_scoped_document_endpoint(self):
        template = Path("templates/hod/request_details.html").read_text(encoding="utf-8")
        self.assertIn("/api/requests/document/${encodeURIComponent(requestId)}", template)
        self.assertNotIn('href="/${r.document_path.replace', template)

    def test_hod_announcements_are_limited_to_pce(self):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-1"
            sess["role_name"] = "HOD"
        with patch("routes.hod.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.hod.pce_user_access", return_value={"campus_id": "pce"}), \
             patch("routes.hod.fetch_all", return_value=[]) as query:
            response = client.get("/api/hod/announcements")
        self.assertEqual(response.status_code, 200)
        sql, params = query.call_args.args
        self.assertIn("a.campus_id = %s", sql)
        self.assertEqual(params, ("pce",))

    def test_hod_announcements_fail_closed_without_pce_campus(self):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-1"
            sess["role_name"] = "HOD"
        with patch("routes.hod.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.hod.pce_user_access", return_value={"campus_id": "pce"}), \
             patch("routes.hod.fetch_all") as query:
            with patch("routes.hod.resolve_pce_campus_id", return_value=None):
                response = client.get("/api/hod/announcements")
        self.assertEqual(response.status_code, 503)
        query.assert_not_called()

    def test_transaction_commits_once_and_uses_shared_connection(self):
        conn = FakeConnection()
        with patch.object(db_helper, "get_db_connection", return_value=conn):
            with db_helper.transaction():
                db_helper.execute_query("INSERT INTO mock_table (value) VALUES (%s)", ("safe mock",))
        self.assertEqual(conn.started, 1)
        self.assertEqual(conn.commits, 1)
        self.assertEqual(conn.rollbacks, 0)
        self.assertTrue(conn.closed)

    def test_transaction_rolls_back_entire_batch_after_database_failure(self):
        conn = FakeConnection(fail=True)
        with patch.object(db_helper, "get_db_connection", return_value=conn):
            with self.assertRaisesRegex(RuntimeError, "mocked database failure"):
                with db_helper.transaction():
                    db_helper.execute_query("UPDATE mock_table SET value=%s", ("unsafe mock",))
        self.assertEqual(conn.commits, 0)
        self.assertEqual(conn.rollbacks, 1)
        self.assertTrue(conn.closed)

    def test_workflow_canonical_legacy_history_notifications_and_placement_share_rollback(self):
        # Company creation now takes the shared advisory lock (+ acquire/release
        # statements); fail at the same logical workflow point after that pair.
        conn = FakeConnection(fail_on=9)
        with patch.object(db_helper, "get_db_connection", return_value=conn):
            with self.assertRaisesRegex(RuntimeError, "mocked database failure"):
                with db_helper.transaction():
                    db_helper.execute_query("UPDATE student_requests SET status=%s", ("APPROVED",))
                    sync_legacy_request_action("request-1", "OFF_CAMPUS", "TPO", "APPROVE", "", "tpo-1")
                    from routes.requests_workflow import log_approval_history, create_notification, create_placement_from_approved_request
                    log_approval_history("request-1", "TPO_APPROVED", "TPO", "tpo-1", "TPO_PENDING", "APPROVED")
                    create_placement_from_approved_request({
                        "request_id": "request-1", "request_type": "OFF_CAMPUS", "student_id": "student-1",
                        "company_name": "Source Company", "package_lpa": None, "start_date": None,
                    }, "tpo-1")
                    create_notification("student-user", "Approved", "Approved", rel_id="request-1")
        self.assertEqual(conn.commits, 0)
        self.assertEqual(conn.rollbacks, 1)
        self.assertTrue(conn.closed)
        self.assertGreaterEqual(len(conn.cursor_obj.statements), 9)

    def test_legacy_approval_sync_rejects_duplicate_approval_rows(self):
        with patch("routes.requests_workflow.execute_query", return_value={"rowcount": 2}):
            with self.assertRaisesRegex(RuntimeError, "exactly one legacy off-campus approval row"):
                sync_legacy_request_action("request-1", "OFF_CAMPUS", "TPO", "APPROVE", "", "tpo-1")

    def test_missing_legacy_approval_row_rolls_back_canonical_transition(self):
        conn = FakeConnection()
        conn.cursor_obj.rowcount = 0
        with patch.object(db_helper, "get_db_connection", return_value=conn):
            with self.assertRaisesRegex(RuntimeError, "exactly one legacy off-campus approval row"):
                with db_helper.transaction():
                    db_helper.execute_query("UPDATE student_requests SET status=%s", ("APPROVED",))
                    sync_legacy_request_action("request-1", "OFF_CAMPUS", "TPO", "APPROVE", "", "tpo-1")
        self.assertEqual(conn.commits, 0)
        self.assertEqual(conn.rollbacks, 1)
        self.assertTrue(conn.closed)

    def test_hod_state_is_canonical_and_legacy_tables_use_supported_approval_roles(self):
        calls = []
        with patch("routes.requests_workflow.execute_query", side_effect=lambda sql, params=(): calls.append(sql) or {"rowcount": 1}):
            sync_legacy_request_create({
                "request_id": "request-1", "student_id": "student-1", "request_type": "NOC",
                "created_by": "student-user", "company_name": "Company", "description": "Purpose",
            })
        approval_insert = calls[1]
        self.assertIn("'AUTHORITY'", approval_insert)
        self.assertIn("'TPO'", approval_insert)
        self.assertNotIn("'HOD'", approval_insert)
        with patch("routes.requests_workflow.execute_query") as write:
            sync_legacy_request_action("request-1", "NOC", "HOD", "APPROVE", "", "hod-1")
        write.assert_not_called()

    def test_repeated_tpo_approval_is_rejected_without_second_write(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tpo-1"
            sess["role_name"] = "TPO"
        pending = {
            "request_id": "request-1", "student_id": "student-1", "student_campus_id": "pce",
            "student_branch_id": "branch-1", "student_course_id": "course-1",
            "request_type": "NOC", "hod_status": "APPROVED", "authority_status": "APPROVED",
            "tpo_status": "PENDING", "final_status": "TPO_PENDING", "status": "TPO_PENDING",
            "student_user_id": "student-user", "title": "NOC", "enrollment_no": "masked",
        }
        approved = dict(pending, tpo_status="APPROVED", final_status="APPROVED", status="APPROVED")
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.fetch_one", side_effect=[pending, {"user_id": "student-user"}, approved]) as lookup, \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_action"), \
             patch("routes.requests_workflow.create_notification"), \
             patch("routes.requests_workflow.notify_campus_role"):
            first = client.post("/api/tpo/requests/request-1/action", json={"action": "APPROVE"})
            writes_after_first_action = write.call_count
            second = client.post("/api/tpo/requests/request-1/action", json={"action": "APPROVE"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(write.call_count, writes_after_first_action)
        self.assertIn("FOR UPDATE", lookup.call_args_list[0].args[0].upper())

    def test_off_campus_can_be_cancelled_before_first_hod_action(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "student-user"
            sess["role_name"] = "STUDENT"
        student = {"student_id": "student-1", "campus_id": "pce", "branch_id": "branch-1"}
        pending = {
            "request_id": "request-1", "request_type": "OFF_CAMPUS", "title": "Offer",
            "student_id": "student-1", "status": "HOD_PENDING", "final_status": "HOD_PENDING",
            "hod_status": "PENDING", "authority_status": "PENDING", "tpo_status": "PENDING",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.get_current_student", return_value=student), \
             patch("routes.requests_workflow.fetch_one", return_value=pending), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.get_hod_for_student", return_value={"user_id": "hod-user"}), \
             patch("routes.requests_workflow.create_notification") as notification:
            response = client.post("/api/student/requests/request-1/cancel")
        self.assertEqual(response.status_code, 200)
        self.assertIn("CANCELLED", write.call_args.args[0])
        notification.assert_called_once()

    def test_student_noc_submission_enters_hod_queue_and_notifies_hod(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "student-user"
            sess["role_name"] = "STUDENT"
        student = {
            "student_id": "student-1", "user_id": "student-user", "campus_id": "pce",
            "branch_id": "branch-1", "enrollment_no": "masked", "first_name": "Test", "last_name": "Student",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.get_current_student", return_value=student), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value={"department_id": "dept-1"}), \
             patch("routes.requests_workflow.get_hod_for_student", return_value={"user_id": "hod-user"}), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_create"), \
             patch("routes.requests_workflow.create_notification") as notification:
            response = client.post("/api/student/requests/submit", json={
                "request_type": "NOC", "company_name": "Example Organization", "purpose": "Verified purpose",
            })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(write.call_count, 1)
        self.assertIn("HOD_PENDING", write.call_args.args[1])
        notification.assert_called_once()

    def test_failed_request_submission_removes_uploaded_attachment_after_rollback(self):
        from routes import requests_workflow

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "student-user"
            sess["role_name"] = "STUDENT"
        student = {
            "student_id": "student-1", "user_id": "student-user", "campus_id": "pce",
            "branch_id": "branch-1", "department_id": "dept-1", "enrollment_no": "../PCE-001",
            "first_name": "Test", "last_name": "Student",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            fake_file = os.path.join(temp_dir, "routes", "requests_workflow.py")
            with patch.object(requests_workflow, "__file__", fake_file), \
                 patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
                 patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
                 patch("routes.requests_workflow.get_current_student", return_value=student), \
                 patch("routes.requests_workflow.get_hod_for_student", return_value={"user_id": "hod-user"}), \
                 patch("routes.requests_workflow.fetch_one", return_value={"department_id": "dept-1"}), \
                 patch("routes.requests_workflow.execute_query", side_effect=RuntimeError("insert failure")):
                response = client.post("/api/student/requests/submit", data={
                    "request_type": "NOC", "company_name": "Example Company", "purpose": "Employment",
                    "document": (io.BytesIO(b"PDF"), "evidence.pdf"),
                }, content_type="multipart/form-data")

            self.assertEqual(response.status_code, 500)
            request_dir = os.path.join(temp_dir, "uploads", "requests")
            self.assertEqual(os.listdir(request_dir), [])

    def test_hod_approval_advances_noc_to_authority_and_notifies_next_stage(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-user"
            sess["role_name"] = "HOD"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "NOC",
            "title": "NOC", "first_name": "Test", "last_name": "Student", "enrollment_no": "masked",
            "student_user_id": "student-user", "student_branch_id": "branch-1", "student_campus_id": "pce",
            "student_department_id": "dept-1", "status": "HOD_PENDING", "final_status": "HOD_PENDING",
            "hod_status": "PENDING", "authority_status": "PENDING", "tpo_status": "PENDING",
        }
        with patch("routes.hod.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.hod.pce_user_access", return_value={"campus_id": "pce", "assignments": [{"branch_id": "branch-1"}]}), \
             patch("routes.hod.get_hod_scope", return_value={"campus_id": "pce", "department_id": "dept-1", "branch_id": "branch-1"}), \
             patch("routes.hod.get_hod_dept_branch_ids", return_value=["branch-1"]), \
             patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.hod.fetch_one", side_effect=lambda sql, params=(): req if "FROM student_requests r" in sql else None) as query, \
             patch("routes.hod.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.hod.log_approval_history"), \
             patch("routes.hod.sync_legacy_request_action"), \
             patch("routes.hod.create_notification"), \
             patch("routes.hod.notify_campus_role") as notify_next:
            response = client.post("/api/hod/requests/request-1/action", json={"action": "APPROVE"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "AUTHORITY_PENDING")
        self.assertIn("s.branch_id IN (%s)", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], ("request-1", "pce", "branch-1"))
        self.assertIn("AUTHORITY_PENDING", write.call_args.args[0])
        notify_next.assert_called_once()

    def test_hod_rejection_closes_request_and_records_history(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-user"
            sess["role_name"] = "HOD"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "OFF_CAMPUS",
            "title": "Offer", "first_name": "Test", "last_name": "Student", "enrollment_no": "masked",
            "student_user_id": "student-user", "student_branch_id": "branch-1", "student_campus_id": "pce",
            "student_department_id": "dept-1", "status": "HOD_PENDING", "final_status": "HOD_PENDING",
            "hod_status": "PENDING", "authority_status": "PENDING", "tpo_status": "PENDING",
        }
        with patch("routes.hod.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.hod.pce_user_access", return_value={"campus_id": "pce", "assignments": [{"branch_id": "branch-1"}]}), \
             patch("routes.hod.get_hod_scope", return_value={"campus_id": "pce", "department_id": "dept-1", "branch_id": "branch-1"}), \
             patch("routes.hod.get_hod_dept_branch_ids", return_value=["branch-1"]), \
             patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.hod.fetch_one", side_effect=lambda sql, params=(): req if "FROM student_requests r" in sql else None), \
             patch("routes.hod.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.hod.log_approval_history") as history, \
             patch("routes.hod.sync_legacy_request_action"), \
             patch("routes.hod.create_notification"):
            response = client.post("/api/hod/requests/request-1/action", json={"action": "REJECT", "remarks": "Not approved"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "HOD_REJECTED")
        self.assertIn("hod_status = 'REJECTED'", write.call_args.args[0])
        history.assert_called_once()

    def test_hod_action_rejects_sibling_branch_even_if_it_shares_department(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "hod-user"
            sess["role_name"] = "HOD"
        req = {
            "request_id": "request-outside", "request_type": "NOC", "title": "NOC",
            "student_branch_id": "sibling-branch", "student_campus_id": "pce",
            "student_department_id": "same-department", "hod_status": "PENDING",
            "final_status": "HOD_PENDING", "status": "HOD_PENDING",
        }
        with patch("routes.hod.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.hod.pce_user_access", return_value={"campus_id": "pce"}), \
             patch("routes.hod.get_hod_scope", return_value={"campus_id": "pce", "department_id": "same-department", "branch_id": "allowed-branch"}), \
             patch("routes.hod.get_hod_dept_branch_ids", return_value=["allowed-branch"]), \
             patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.hod.fetch_one", return_value=req) as query, \
             patch("routes.hod.execute_query") as write:
            response = client.post("/api/hod/requests/request-outside/action", json={"action": "APPROVE"})
        self.assertEqual(response.status_code, 404)
        self.assertIn("s.branch_id IN (%s)", query.call_args.args[0])
        write.assert_not_called()

    def test_authority_approval_advances_off_campus_to_tpo(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "authority-user"
            sess["role_name"] = "HIGHER_AUTHORITY"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "OFF_CAMPUS",
            "title": "Offer", "status": "AUTHORITY_PENDING", "final_status": "AUTHORITY_PENDING",
            "hod_status": "APPROVED", "authority_status": "PENDING", "tpo_status": "PENDING",
            "student_user_id": "student-user", "student_campus_id": "pce", "student_branch_id": "branch-1",
            "student_course_id": "course-1",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.pce_user_access", return_value={"campus_id": "pce", "global": True}), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.fetch_one", side_effect=[req, {"user_id": "student-user"}]), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_action"), \
             patch("routes.requests_workflow.create_notification"), \
             patch("routes.requests_workflow.notify_campus_role") as notify_next:
            response = client.post("/api/authority/requests/request-1/action", json={"action": "APPROVE"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "TPO_PENDING")
        self.assertIn("TPO_PENDING", write.call_args.args[0])
        notify_next.assert_called_once()

    def test_authority_rejection_is_recorded_and_student_is_notified(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "authority-user"
            sess["role_name"] = "HIGHER_AUTHORITY"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "OFF_CAMPUS",
            "title": "Offer", "status": "AUTHORITY_PENDING", "final_status": "AUTHORITY_PENDING",
            "hod_status": "APPROVED", "authority_status": "PENDING", "tpo_status": "PENDING",
            "student_user_id": "student-user", "student_campus_id": "pce", "student_branch_id": "branch-1",
            "student_course_id": "course-1",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.pce_user_access", return_value={"campus_id": "pce", "global": True}), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.fetch_one", side_effect=[req, {"user_id": "student-user"}]), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_action"), \
             patch("routes.requests_workflow.create_notification") as notification:
            response = client.post("/api/authority/requests/request-1/action", json={"action": "REJECT", "remarks": "Not approved"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "AUTHORITY_REJECTED")
        self.assertIn("AUTHORITY_REJECTED", write.call_args.args[0])
        notification.assert_called_once()

    def test_tpo_issues_final_noc_approval_only_after_prior_stages(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tpo-user"
            sess["role_name"] = "TPO"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "NOC",
            "title": "NOC", "status": "TPO_PENDING", "final_status": "TPO_PENDING",
            "hod_status": "APPROVED", "authority_status": "APPROVED", "tpo_status": "PENDING",
            "student_user_id": "student-user", "student_campus_id": "pce", "student_branch_id": "branch-1",
            "student_course_id": "course-1", "enrollment_no": "masked",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.fetch_one", side_effect=[req, {"user_id": "student-user"}]), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_action"), \
             patch("routes.requests_workflow.create_notification") as notification, \
             patch("routes.requests_workflow.notify_campus_role"), \
             patch("routes.requests_workflow.create_placement_from_approved_request") as placement:
            response = client.post("/api/tpo/requests/request-1/action", json={"action": "APPROVE"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "APPROVED")
        self.assertIn("final_status = 'APPROVED'", write.call_args.args[0])
        placement.assert_not_called()
        notification.assert_called_once()

    def test_tpo_rejection_closes_noc_without_creating_placement(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tpo-user"
            sess["role_name"] = "TPO"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "NOC",
            "title": "NOC", "status": "TPO_PENDING", "final_status": "TPO_PENDING",
            "hod_status": "APPROVED", "authority_status": "APPROVED", "tpo_status": "PENDING",
            "student_user_id": "student-user", "student_campus_id": "pce", "student_branch_id": "branch-1",
            "student_course_id": "course-1", "enrollment_no": "masked",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.fetch_one", side_effect=[req, {"user_id": "student-user"}]), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_action"), \
             patch("routes.requests_workflow.create_notification") as notification, \
             patch("routes.requests_workflow.create_placement_from_approved_request") as placement, \
             patch("routes.requests_workflow.notify_campus_role"):
            response = client.post("/api/tpo/requests/request-1/action", json={"action": "REJECT", "remarks": "Not approved"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "TPO_REJECTED")
        self.assertIn("tpo_status = 'REJECTED'", write.call_args.args[0])
        notification.assert_called_once()
        placement.assert_not_called()

    def test_tpo_off_campus_final_approval_records_placement(self):
        from contextlib import nullcontext

        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "tpo-user"
            sess["role_name"] = "TPO"
        req = {
            "request_id": "request-1", "student_id": "student-1", "request_type": "OFF_CAMPUS",
            "title": "Offer", "status": "TPO_PENDING", "final_status": "TPO_PENDING",
            "hod_status": "APPROVED", "authority_status": "APPROVED", "tpo_status": "PENDING",
            "student_user_id": "student-user", "student_campus_id": "pce", "student_branch_id": "branch-1",
            "student_course_id": "course-1", "enrollment_no": "masked",
        }
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.fetch_one", side_effect=[req, {"user_id": "student-user"}]), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}), \
             patch("routes.requests_workflow.log_approval_history"), \
             patch("routes.requests_workflow.sync_legacy_request_action"), \
             patch("routes.requests_workflow.create_notification"), \
             patch("routes.requests_workflow.create_placement_from_approved_request") as placement:
            response = client.post("/api/tpo/requests/request-1/action", json={"action": "APPROVE"})
        self.assertEqual(response.status_code, 200)
        placement.assert_called_once_with(req, "tpo-user")

    def test_admin_off_campus_detail_get_does_not_seed_approval_rows(self):
        class DetailCursor:
            def __init__(self):
                self.calls = []
                self.queries = []
                self.params = []
                self._one = None

            def execute(self, query, params=()):
                self.calls.append(query.strip().split(None, 1)[0].upper())
                self.queries.append(query)
                self.params.append(params)
                if "FROM off_campus_requests r" in query:
                    self._one = {"request_id": "request-pce", "student_id": "student-pce"}

            def fetchone(self):
                return self._one

            def fetchall(self):
                return []

            def close(self):
                pass

        class DetailConnection:
            def __init__(self):
                self.cur = DetailCursor()
                self.commits = 0

            def cursor(self, **kwargs):
                return self.cur

            def commit(self):
                self.commits += 1

            def rollback(self):
                pass

            def close(self):
                pass

        conn = DetailConnection()
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "admin-1"
            sess["role_name"] = "ADMIN"
        with patch("routes.admin.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.admin.get_db_connection", return_value=conn), \
             patch("routes.admin.ensure_off_campus_approvals") as ensure:
            response = client.get("/api/admin/off-campus/request-pce")
        self.assertEqual(response.status_code, 200)
        ensure.assert_not_called()
        self.assertEqual(conn.commits, 0)
        self.assertFalse(any(statement in {"INSERT", "UPDATE", "DELETE"} for statement in conn.cur.calls))

    def test_admin_off_campus_export_is_limited_to_pce_students(self):
        class ExportCursor:
            def __init__(self):
                self.queries = []
                self.params = []

            def execute(self, query, params=()):
                self.queries.append(query)
                self.params.append(params)

            def fetchall(self):
                return []

            def close(self):
                pass

        class ExportConnection:
            def __init__(self):
                self.cur = ExportCursor()

            def cursor(self, **kwargs):
                return self.cur

            def close(self):
                pass

        conn = ExportConnection()
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "admin-1"
            sess["role_name"] = "ADMIN"
        with patch("routes.admin.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.admin.get_db_connection", return_value=conn):
            response = client.get("/api/admin/off-campus/export?format=json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(conn.cur.params[-1], ("pce",))
        self.assertIn("WHERE s.campus_id = %s", conn.cur.queries[-1])


if __name__ == "__main__":
    unittest.main()
