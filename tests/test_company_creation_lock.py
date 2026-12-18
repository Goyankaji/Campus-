"""Mocked regression coverage for cross-process company creation serialization."""
import hashlib
import os
import secrets
import threading
import time
import unittest
from contextlib import contextmanager
from io import BytesIO
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from openpyxl import Workbook

from app import app
from database import db_helper
from database.db_helper import company_creation_lock, CompanyCreationLockTimeoutError
from routes import admin as admin_routes
from routes import tpo as tpo_routes


class _LockBackend:
    def __init__(self, names=None, lock_timeout=False, fail_insert_at=None):
        self.guard = threading.Lock()
        self.companies = {}
        for name in names or []:
            self.companies[name.strip().casefold()] = {
                "company_id": f"existing-{len(self.companies) + 1}",
                "company_name": name,
                "status": "ACTIVE",
                "created_by": "existing-user",
            }
        self.lock_timeout = lock_timeout
        self.fail_insert_at = fail_insert_at
        self.insert_count = 0
        self.lock_sql = []
        self.commits = 0
        self.rollbacks = 0
        self.lock_held_at_commit = None


class _FakeConnection:
    def __init__(self, backend):
        self.backend = backend
        self.pending = []
        self.closed = False
        self.started = 0

    def cursor(self, **kwargs):
        return _FakeCursor(self)

    def start_transaction(self):
        self.started += 1

    def commit(self):
        self.backend.lock_held_at_commit = self.backend.guard.locked()
        for company in self.pending:
            self.backend.companies[company["company_name"].strip().casefold()] = company
        self.pending.clear()
        self.backend.commits += 1

    def rollback(self):
        self.pending.clear()
        self.backend.rollbacks += 1

    def close(self):
        self.closed = True


class _FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.backend = connection.backend
        self.rows = []
        self.rowcount = 0
        self.lastrowid = None
        self.closed = False

    def execute(self, query, params=()):
        sql = " ".join(query.split()).lower()
        self.rows = []
        self.rowcount = 0
        if "get_lock(" in sql:
            self.backend.lock_sql.append(sql)
            if self.backend.lock_timeout:
                self.rows = [{"acquired": 0}]
            else:
                acquired = self.backend.guard.acquire(timeout=int(params[1]))
                self.rows = [{"acquired": 1 if acquired else 0}]
        elif "release_lock(" in sql:
            if self.backend.guard.locked():
                self.backend.guard.release()
                self.rows = [{"released": 1}]
            else:
                self.rows = [{"released": 0}]
        elif sql.startswith("select") and "from companies" in sql:
            name = str(params[-1]).strip().casefold()
            existing = self.backend.companies.get(name) or next(
                (row for row in self.connection.pending if row["company_name"].strip().casefold() == name), None
            )
            if existing:
                self.rows = [dict(existing)]
            else:
                self.rows = []
        elif sql.startswith("insert into companies"):
            self.backend.insert_count += 1
            if self.backend.fail_insert_at == self.backend.insert_count:
                raise RuntimeError("mocked company insert failure")
            if "company_code, company_name" in sql:
                name, status, created_by = params[1], params[8], params[9]
            elif "company_id, company_name" in sql:
                name, status, created_by = params[1], "ACTIVE", params[-1]
            else:
                name, status, created_by = params[0], "ACTIVE", params[1]
            self.connection.pending.append({
                "company_id": f"generated-{self.backend.insert_count}",
                "company_name": name,
                "status": status,
                "created_by": created_by,
            })
            self.rowcount = 1
        else:
            raise AssertionError(f"Unexpected SQL in focused test: {sql}")

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)

    def close(self):
        self.closed = True


def _company_bundle_bytes():
    wb = Workbook()
    ws = wb.active
    ws.title = "Placement Tracker 2027"
    ws.append(["Title"])
    ws.append(["S. No.", "Name of Company", "Google Form Deadline", "Date of Placement Drive",
               "Placement organized by (Emp. Code)", "Job Profile", "Package Offered",
               "Eligible Course & Branches", "Student Eligibility Criteria"])
    ws.append([1, "ICICI Bank", "01-Oct-2026 2pm", "07-Oct-2026", "X1", "Officer", "5.5 LPA",
               "B.Tech-(All Branches) Batch 2027", "No Criteria"])
    student = wb.create_sheet("Student Detail")
    student.append(["Registration Number"])
    student.append(["REDACTED-TEST-ID"])
    out = BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()


class CompanyCreationLockTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.pce_scope = patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce")
        self.pce_scope.start()
        self.addCleanup(self.pce_scope.stop)

    def test_admin_creation_uses_lock_and_authenticated_created_by(self):
        backend = _LockBackend()
        conn = _FakeConnection(backend)
        with self.client.session_transaction() as session:
            session.clear()
            session.update({"user_id": "admin-authenticated", "role_name": "ADMIN"})
        with patch.object(admin_routes, "get_db_connection", return_value=conn):
            response = self.client.post("/api/admin/companies", json={"company_name": "New Company"})
        self.assertEqual(response.status_code, 201)
        record = backend.companies["new company"]
        self.assertEqual(record["created_by"], "admin-authenticated")
        self.assertEqual(record["status"], "ACTIVE")
        self.assertTrue(any("get_lock(" in q for q in backend.lock_sql))
        self.assertEqual(backend.commits, 1)

    def test_tpo_creation_uses_the_same_lock_and_preserves_actor(self):
        backend = _LockBackend()
        conn = _FakeConnection(backend)
        with self.client.session_transaction() as session:
            session.clear()
            session.update({"user_id": "tpo-authenticated", "role_name": "TPO"})
        with patch.object(tpo_routes, "resolve_pce_campus_id", return_value="pce"), \
             patch.object(tpo_routes, "pce_user_access", return_value=True), \
             patch.object(tpo_routes, "get_db_connection", return_value=conn):
            response = self.client.post("/api/tpo/companies", json={"company_name": "TPO Company"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(backend.companies["tpo company"]["created_by"], "tpo-authenticated")
        self.assertEqual(backend.commits, 1)
        self.assertTrue(any("get_lock(" in q for q in backend.lock_sql))

    def test_cross_thread_duplicate_creation_serializes_to_one_insert(self):
        backend = _LockBackend()
        outcomes = []

        def create_once():
            conn = _FakeConnection(backend)
            with company_creation_lock(conn, timeout_seconds=2):
                if "shared company" in backend.companies:
                    outcomes.append("skipped")
                else:
                    time.sleep(0.02)
                    conn.pending.append({"company_id": "generated", "company_name": "Shared Company",
                                        "status": "ACTIVE", "created_by": "admin"})
                    conn.commit()
                    outcomes.append("inserted")
            conn.close()

        first = threading.Thread(target=create_once)
        second = threading.Thread(target=create_once)
        first.start(); second.start(); first.join(); second.join()
        self.assertEqual(sorted(outcomes), ["inserted", "skipped"])
        self.assertEqual(len(backend.companies), 1)

    def test_lock_timeout_fails_closed_without_insert(self):
        backend = _LockBackend(lock_timeout=True)
        with self.assertRaises(CompanyCreationLockTimeoutError):
            with company_creation_lock(_FakeConnection(backend), timeout_seconds=1):
                self.fail("Timed-out lock must not enter its critical section")
        self.assertEqual(backend.insert_count, 0)

    def test_transaction_scoped_lock_is_held_through_commit_then_released(self):
        backend = _LockBackend()
        conn = _FakeConnection(backend)
        with patch.object(db_helper, "get_db_connection", return_value=conn):
            with db_helper.transaction() as active_conn:
                self.assertIs(active_conn, conn)
                with company_creation_lock(timeout_seconds=2):
                    pass
                self.assertTrue(backend.guard.locked(), "lock must remain held until transaction ends")
            self.assertTrue(backend.lock_held_at_commit)
            self.assertFalse(backend.guard.locked(), "lock must be released after commit")
        self.assertEqual(backend.commits, 1)
        self.assertEqual(backend.rollbacks, 0)

    def test_company_batch_skips_existing_and_uses_authenticated_admin(self):
        backend = _LockBackend(names=["ICICI Bank"])
        conn = _FakeConnection(backend)
        content = _company_bundle_bytes()
        digest = hashlib.sha256(content).hexdigest()
        report = {"scope": "PCE", "database": "campus_placement", "campus_id": "pce",
                  "blocking_errors": [], "modules": {"companies": {
                      "source_rows": 2, "candidate_companies": 2, "new_valid_records": 1,
                      "importable_records": 1, "skipped_records": 1, "unresolved_records": 0,
                      "categories": {}, "_company_import_rows": [
                          {"company": "ICICI Bank", "rows": [3]},
                          {"company": "Garud Survey", "rows": [4]},
                      ]}}}
        with self.client.session_transaction() as session:
            session.clear()
            session.update({"user_id": "admin-batch-user", "role_name": "ADMIN",
                            "pce_bundle_preview": {"file_digest": digest, "report_signature": "old-signature"}})
        with patch.object(admin_routes, "get_db_connection", return_value=conn), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=report):
            response = self.client.post("/api/admin/excel-import/import-module", data={
                "module": "companies", "confirm_pce_bundle_import": "yes",
                "file": (BytesIO(content), "batch.xlsx"),
            }, content_type="multipart/form-data")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["inserted"], 1)
        self.assertEqual(body["skipped"], 1)
        self.assertEqual(backend.companies["garud survey"]["created_by"], "admin-batch-user")
        self.assertEqual(backend.companies["icici bank"]["created_by"], "existing-user")
        self.assertEqual(backend.commits, 1)

    def test_company_batch_rolls_back_on_unexpected_insert_failure(self):
        backend = _LockBackend(fail_insert_at=2)
        conn = _FakeConnection(backend)
        content = _company_bundle_bytes()
        digest = hashlib.sha256(content).hexdigest()
        report = {"scope": "PCE", "database": "campus_placement", "campus_id": "pce",
                  "blocking_errors": [], "modules": {"companies": {
                      "source_rows": 2, "candidate_companies": 2, "new_valid_records": 2,
                      "importable_records": 2, "skipped_records": 0, "unresolved_records": 0,
                      "categories": {}, "_company_import_rows": [
                          {"company": "ICICI Bank", "rows": [3]},
                          {"company": "Garud Survey", "rows": [4]},
                      ]}}}
        with self.client.session_transaction() as session:
            session.clear()
            session.update({"user_id": "admin-batch-user", "role_name": "ADMIN",
                            "pce_bundle_preview": {"file_digest": digest, "report_signature": "old-signature"}})
        with patch.object(admin_routes, "get_db_connection", return_value=conn), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=report):
            response = self.client.post("/api/admin/excel-import/import-module", data={
                "module": "companies", "confirm_pce_bundle_import": "yes",
                "file": (BytesIO(content), "batch.xlsx"),
            }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(backend.commits, 0)
        self.assertEqual(backend.rollbacks, 1)
        self.assertEqual(backend.companies, {})


if __name__ == "__main__":
    unittest.main()
