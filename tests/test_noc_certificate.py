"""Isolated tests for PCE NOC certificate issuance and access."""
import os
import secrets
import tempfile
import unittest
from contextlib import nullcontext
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from routes.requests_workflow import _noc_certificate_document_id, _noc_certificate_html


REQUEST_ID = "12345678-1234-5678-1234-567812345678"


class TransactionCursor:
    def __init__(self, statements):
        self.statements = statements
        self.rowcount = 1
        self.lastrowid = None

    def execute(self, sql, params=()):
        self.statements.append((sql, params))

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def close(self):
        pass


class TransactionConnection:
    def __init__(self):
        self.statements = []
        self.commits = 0
        self.rollbacks = 0

    def cursor(self, **kwargs):
        return TransactionCursor(self.statements)

    def start_transaction(self):
        pass

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


def approved_request(**overrides):
    row = {
        "request_id": REQUEST_ID, "request_type": "NOC", "student_id": "student-pce",
        "student_user_id": "student-user", "student_campus_id": "pce",
        "student_course_id": "course-pce", "student_branch_id": "branch-pce",
        "registration_no": "PCE-REG-001", "first_name": "Test", "last_name": "Student",
        "company_name": "Verified Company", "category": "Employment",
        "description": "Approved purpose", "course_name": "BTECH", "branch_name": "AI",
        "status": "APPROVED", "final_status": "APPROVED", "hod_status": "APPROVED",
        "authority_status": "APPROVED", "tpo_status": "APPROVED",
    }
    row.update(overrides)
    return row


class NOCCertificateTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.certificate_parent = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads")
        self.tmp = tempfile.TemporaryDirectory(dir=self.certificate_parent)
        app.config["NOC_CERTIFICATE_DIR"] = self.tmp.name

    def tearDown(self):
        app.config.pop("NOC_CERTIFICATE_DIR", None)
        self.tmp.cleanup()

    def login(self, role, user_id):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = user_id
            sess["role_name"] = role

    def test_certificate_html_uses_escaped_verified_values_and_optional_signatory(self):
        with app.app_context():
            html = _noc_certificate_html(approved_request(company_name="A & B"), "NOC-PCE-REF", "2026-11-17")
        self.assertIn("PCE-REG-001", html)
        self.assertIn("A &amp; B", html)
        self.assertNotIn("Authorized Signatory", html)

    def test_issue_requires_all_approval_stages_and_makes_no_write(self):
        self.login("TPO", "tpo-user")
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value=approved_request(tpo_status="PENDING")), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.execute_query") as write:
            response = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
        self.assertEqual(response.status_code, 409)
        write.assert_not_called()

    def test_issue_blocks_repeat_when_document_already_exists(self):
        self.login("TPO", "tpo-user")
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", side_effect=[approved_request(), {"document_id": "existing"}]), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.execute_query") as write:
            response = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
        self.assertEqual(response.status_code, 409)
        write.assert_not_called()

    def test_issue_blocks_repeat_when_audit_event_exists(self):
        self.login("TPO", "tpo-user")
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", side_effect=[approved_request(), None, {"history_id": "issued"}]), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.execute_query") as write:
            response = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
        self.assertEqual(response.status_code, 409)
        write.assert_not_called()

    def test_issue_requires_tpo_and_persists_document_history_and_notification(self):
        self.login("TPO", "tpo-user")
        from routes.requests_workflow import _noc_certificate_document_id
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", side_effect=[approved_request(), None, None]), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.execute_query", return_value={"rowcount": 1}) as write, \
             patch("routes.requests_workflow.log_approval_history") as history, \
             patch("routes.requests_workflow.create_notification") as notification:
            response = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(write.call_count, 1)
        self.assertIn("'CERTIFICATE'", write.call_args.args[0])
        self.assertIn("'NOC'", write.call_args.args[0])
        self.assertEqual(write.call_args.args[1][0], _noc_certificate_document_id(REQUEST_ID))
        history.assert_called_once()
        self.assertEqual(history.call_args.kwargs["action"], "NOC_CERTIFICATE_ISSUED")
        notification.assert_called_once()
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, f"{_noc_certificate_document_id(REQUEST_ID)}.html")))

    def test_document_record_and_audit_history_share_one_transaction(self):
        self.login("TPO", "tpo-user")
        from database import db_helper
        connection = TransactionConnection()
        with patch.object(db_helper, "get_db_connection", return_value=connection), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", side_effect=[approved_request(), None, None]), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=True), \
             patch("routes.requests_workflow.create_notification"):
            response = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
        self.assertEqual(response.status_code, 201)
        sql = "\n".join(statement for statement, _ in connection.statements)
        self.assertIn("INSERT INTO student_documents", sql)
        self.assertIn("INSERT INTO request_approval_history", sql)
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)

    def test_non_tpo_cannot_issue_even_with_direct_api_request(self):
        self.login("HOD", "hod-user")
        with patch("routes.requests_workflow.fetch_one") as lookup:
            response = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
        self.assertEqual(response.status_code, 403)
        lookup.assert_not_called()

    def test_student_download_is_owner_only(self):
        self.login("STUDENT", "student-user")
        row = {
            "document_id": _noc_certificate_document_id(REQUEST_ID),
            "file_path": f"uploads/noc_certificates/{_noc_certificate_document_id(REQUEST_ID)}.html",
            "title": "NOC", "mime_type": "text/html", "request_id": REQUEST_ID,
            "student_id": "student-pce", "student_campus_id": "pce",
            "student_branch_id": "branch-pce", "student_course_id": "course-pce",
        }
        with open(os.path.join(self.tmp.name, os.path.basename(row["file_path"])), "w", encoding="utf-8") as f:
            f.write("certificate")
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value=row), \
             patch("routes.requests_workflow.get_current_student", return_value={"student_id": "another-student"}):
            denied = self.client.get(f"/api/requests/{REQUEST_ID}/noc-certificate")
        self.assertEqual(denied.status_code, 403)

    def test_student_owner_can_download_only_pce_certificate(self):
        self.login("STUDENT", "student-user")
        document_id = _noc_certificate_document_id(REQUEST_ID)
        base_dir = os.path.dirname(os.path.dirname(__file__))
        relative_file = os.path.relpath(os.path.join(self.tmp.name, f"{document_id}.html"), base_dir).replace(os.sep, "/")
        row = {
            "document_id": document_id,
            "file_path": relative_file,
            "title": "NOC", "mime_type": "text/html", "request_id": REQUEST_ID,
            "student_id": "student-pce", "student_campus_id": "pce",
            "student_branch_id": "branch-pce", "student_course_id": "course-pce",
        }
        with open(os.path.join(self.tmp.name, f"{document_id}.html"), "w", encoding="utf-8") as f:
            f.write("certificate")
        with patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value=row) as lookup, \
             patch("routes.requests_workflow.get_current_student", return_value={"student_id": "student-pce"}):
            response = self.client.get(f"/api/requests/{REQUEST_ID}/noc-certificate?download=1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("s.campus_id = %s", lookup.call_args.args[0])
        self.assertEqual(lookup.call_args.args[1][-1], "pce")
        response.close()

    def test_staff_download_requires_request_scope(self):
        self.login("TUTOR", "tutor-user")
        row = {
            "document_id": _noc_certificate_document_id(REQUEST_ID), "file_path": "x.html",
            "request_id": REQUEST_ID, "student_id": "student-other", "student_campus_id": "pce",
            "student_branch_id": "branch-pce", "student_course_id": "course-pce",
        }
        with patch("routes.requests_workflow.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.requests_workflow.fetch_one", return_value=row), \
             patch("routes.requests_workflow._request_row_in_scope", return_value=False):
            response = self.client.get(f"/api/requests/{REQUEST_ID}/noc-certificate")
        self.assertEqual(response.status_code, 404)

    def test_pce_scope_failure_fails_closed_for_issue_and_download(self):
        self.login("TPO", "tpo-user")
        with patch("routes.requests_workflow.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.requests_workflow.resolve_pce_campus_id", return_value=None), \
             patch("routes.requests_workflow.fetch_one") as lookup:
            issue = self.client.post(f"/api/tpo/requests/{REQUEST_ID}/noc-certificate/issue")
            download = self.client.get(f"/api/requests/{REQUEST_ID}/noc-certificate")
        self.assertEqual(issue.status_code, 503)
        self.assertEqual(download.status_code, 503)
        lookup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
