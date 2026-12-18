"""Regression tests for read-only PCE workbook preflight and atomic import gating."""
import hashlib
import os
import secrets
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from openpyxl import Workbook

from app import app
from routes import admin as admin_routes


def _bundle_bytes(include_counts=False):
    workbook = Workbook()
    tracker = workbook.active
    tracker.title = "Placement Tracker 2027"
    tracker.append(["Poornima Group Placement Tracker Batch 2027"])
    tracker.append([
        "S. No.", "Name of Company", "Google Form Deadline",
        "Date of Placement Drive", "Placement organized by (Emp. Code)",
        "Job Profile", "Package Offered (Lac Per Annum)",
        "Eligible Course & Branches", "Student Eligibility Criteria",
    ])
    tracker.append(["1", "Example Company", "17-Feb-2026", "28-Mar-2026", "X1",
                    "Engineer", "5 LPA", "B.Tech-(All Branches) Batch 2027", "No Criteria."])
    students = workbook.create_sheet("Student Detail")
    students.append(["Full Name", "Registration Number", "Program Name", "Gender",
                     "Student Status", "Award Name", "Class Name"])
    students.append(["Test Student", "PCE23CS001", "B.Tech CSE", "Other", "Active", "B.Tech", "A"])
    if include_counts:
        counts = workbook.create_sheet("Students Count")
        counts.append(["Snapshot"])
        counts.append(["Program Name", "PCE", "PIET", "PU", "Poornima Total", "JIET"])
        counts.append(["B.Tech", "1", "1", "1", "3", "1"])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


class PceExcelBundleTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.scope_patcher = patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce")
        self.scope_patcher.start()
        self.addCleanup(self.scope_patcher.stop)
        with self.client.session_transaction() as session:
            session.clear()
            session.update({"user_id": "admin-test", "role_name": "ADMIN"})

    def test_bundle_detection_and_tracker_duplicate_row_parser(self):
        workbook = Workbook()
        ws = workbook.active
        ws.title = "Placement Tracker 2027"
        ws.append(["Title"])
        ws.append(["Name of Company", "Job Profile", "Package Offered"])
        ws.append(["Example Company", "Engineer", "5 LPA"])
        ws.append([None, "Analyst", "6 LPA"])
        ws.append([None, "Engineer", "5 LPA"])
        student = workbook.create_sheet("Stduent Detail")
        student.append(["Full Name", "Registration Number"])

        self.assertTrue(admin_routes._pce_is_tracker_bundle(workbook))
        rows, header_row, error = admin_routes._pce_bundle_tracker_rows(ws)
        self.assertIsNone(error)
        self.assertEqual(header_row, 2)
        self.assertEqual(len(rows), 3)
        self.assertFalse(rows[0]["duplicate_source"])
        self.assertTrue(rows[2]["duplicate_source"])
        self.assertEqual(rows[2]["row"], 5)
        workbook.close()

    def test_bundle_analysis_preflights_student_detail_and_loads_random_access_workbook(self):
        content = _bundle_bytes()
        validation = {
            "valid_rows": [{"row_number": 2, "action": "insert", "registration_no": "PCE23CS001", "branch_id": "b1", "session_id": "s1", "role_id": "r1"}],
            "invalid_rows": [],
            "skipped_rows": [],
            "blocking_errors": [],
            "total_rows": 1,
            "valid_count": 1,
            "inserted_count": 1,
            "updated_count": 0,
            "skipped_count": 0,
            "invalid_count": 0,
            "import_date": "2026-12-18",
        }
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        with app.test_request_context("/api/admin/excel-import/preview", method="POST"):
            with patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
                 patch.object(admin_routes, "_pce_preflight", return_value=validation):
                _content, workbook, student_validation = admin_routes._pce_analyze_upload(
                    BytesIO(content), "test_bundle_preview"
                )
            try:
                self.assertIsNotNone(student_validation)
                self.assertEqual(student_validation["valid_count"], 1)
                self.assertFalse(workbook.read_only)
                self.assertTrue(admin_routes._pce_is_tracker_bundle(workbook))
            finally:
                workbook.close()

    def test_tracker_footer_rows_are_not_classified_as_drive_candidates(self):
        workbook = Workbook()
        ws = workbook.active
        ws.title = "Placement Tracker 2027"
        ws.append(["Title"])
        ws.append(["Name of Company", "Job Profile", "Package Offered"])
        ws.append(["Example Company", "Engineer", "5 LPA"])
        ws.append(["On Campus", None, None])
        ws.append(["Total", None, None])
        ws.append(["Off Campus", None, None])
        rows, _, error = admin_routes._pce_bundle_tracker_rows(ws)
        self.assertIsNone(error)
        self.assertEqual([row["company"] for row in rows], ["Example Company"])
        workbook.close()

    def test_preflight_reports_bad_date_and_existing_company_role_without_error(self):
        class SelectOnlyCursor:
            def __init__(self):
                self.rows = []
                self.one = None

            def execute(self, query, params=()):
                normalized = " ".join(query.split()).lower()
                if "select database()" in normalized:
                    self.one = {"database_name": "campus_placement"}
                elif "from campuses" in normalized:
                    self.rows = [{"campus_id": "pce"}]
                elif "from companies" in normalized:
                    self.rows = [{"company_id": "company-1"}]
                elif "select drive_id from placement_drives" in normalized and "job_role" in normalized:
                    self.rows = [{"drive_id": "drive-1"}]
                elif "count(*)" in normalized:
                    self.one = {"total": 0}
                else:
                    self.rows = []
                    self.one = None

            def fetchone(self):
                value, self.one = self.one, None
                return value

            def fetchall(self):
                value, self.rows = self.rows, []
                return value

        workbook = Workbook()
        ws = workbook.active
        ws.title = "Placement Tracker 2027"
        ws.append(["Title"])
        ws.append(["Name of Company", "Google Form Deadline", "Job Profile", "Package Offered"])
        ws.append(["Example Company", "First come first serve", "Engineer", "5 LPA"])
        report = admin_routes._pce_bundle_preflight(SelectOnlyCursor(), workbook, "pce")
        tracker = report["modules"]["tracker"]
        self.assertEqual(tracker["categories"]["invalid_source_date"][0]["row"], 3)
        self.assertEqual(tracker["categories"]["possible_duplicate_date_unresolved"][0]["row"], 3)
        workbook.close()

    def test_pce_placement_package_parser_preserves_company_and_rejects_ranges_as_scalar(self):
        self.assertEqual(
            admin_routes._pce_placement_company_parts("Softshala Technologies (4.5 LPA to 5.12 LPA)"),
            ("Softshala Technologies", None),
        )
        self.assertEqual(
            admin_routes._pce_placement_company_parts("Example Co (5 LPA)"),
            ("Example Co", 5.0),
        )
        self.assertEqual(
            admin_routes._pce_placement_company_parts("KCC Infra (2.4 LPA 3.5 LPA)"),
            ("KCC Infra", None),
        )

    def test_fuzzy_non_date_text_is_not_converted_to_a_date(self):
        self.assertIsNone(admin_routes._ex_parse_datetime("First come first serve (100 Students)"))
        self.assertEqual(
            admin_routes._ex_parse_datetime("25-Sep-2026 1pm").isoformat(),
            "2026-09-25T13:00:00",
        )

    def test_preview_includes_report_without_exposing_student_identifiers(self):
        content = _bundle_bytes()
        validation = {
            "valid_rows": [], "invalid_rows": [{"row": 2, "registration_no": "PCE23CS001", "errors": ["missing"]}],
            "blocking_errors": ["student sheet excluded"], "total_rows": 1,
            "valid_count": 0, "invalid_count": 1, "import_date": "2026-11-18",
        }
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        report = {
            "scope": "PCE", "database": "campus_placement", "campus_id": "pce",
            "blocking_errors": [], "excluded_sheets": [{"name": "Student Detail", "rows": 1, "reason": "excluded"}],
            "modules": {"tracker": {"sheet": "Placement Tracker 2027", "source_rows": 1,
                                      "exact_matches": 0, "new_valid_records": 0, "importable_records": 0,
                                      "duplicate_records": 0, "unresolved_records": 1, "skipped_records": 0,
                                      "categories": {"manual": [{"row": 3, "company": "Example Company", "reason": "Review"}]}}},
        }
        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce"), \
             patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_preflight", return_value=validation), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=report):
            response = self.client.post(
                "/api/admin/excel-import/preview",
                data={"file": (BytesIO(content), "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIn("pce_import_report", payload)
        self.assertEqual(payload["pce_import_report"]["modules"]["tracker"]["unresolved_records"], 1)
        self.assertNotIn("PCE23CS001", response.get_data(as_text=True))
        fake_conn.rollback.assert_called()

    def test_unresolved_batch_is_rolled_back_before_any_importer_runs(self):
        content = _bundle_bytes()
        report = {
            "scope": "PCE", "database": "campus_placement", "campus_id": "pce",
            "blocking_errors": [], "excluded_sheets": [],
            "modules": {"tracker": {"source_rows": 1, "exact_matches": 0,
                                      "new_valid_records": 0, "importable_records": 0,
                                      "unresolved_records": 1, "skipped_records": 0,
                                      "duplicate_records": 0, "categories": {}}},
        }
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        signature = admin_routes._pce_bundle_report_signature(report)
        digest = hashlib.sha256(content).hexdigest()
        with self.client.session_transaction() as session:
            session["pce_bundle_preview"] = {"file_digest": digest, "report_signature": signature}
        with patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=report), \
             patch.dict(admin_routes._EX_IMPORTERS, {"tracker": MagicMock(side_effect=AssertionError("legacy importer must not run"))}):
            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={"module": "all", "confirm_pce_bundle_import": "yes",
                      "file": (BytesIO(content), "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 422)
        self.assertFalse(response.get_json()["success"])
        fake_conn.commit.assert_not_called()
        fake_conn.rollback.assert_called_once()

    def test_students_count_is_rejected_by_server_for_pce_bundle(self):
        content = _bundle_bytes(include_counts=True)
        with patch.object(admin_routes, "get_db_connection", side_effect=AssertionError("must reject before DB use")):
            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={"module": "students_count",
                      "file": (BytesIO(content), "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 422)
        self.assertIn("non-PCE", response.get_json()["message"])

    def test_student_detail_import_executes_direct_preflight_for_pce_bundle(self):
        content = _bundle_bytes()
        digest = hashlib.sha256(content).hexdigest()
        validation = {
            "valid_rows": [{
                "row_number": 2, "action": "insert", "registration_no": "PCE23CS001",
                "full_name": "Test Student", "gender": "Other", "award_name": "B.Tech",
                "class_name": "A", "campus_id": "pce", "course_id": "btech",
                "branch_id": "b1", "session_id": "s1", "role_id": "r1",
                "email": "pce23cs001@students.pce.local", "source_status": "ACTIVE",
                "target_status": "ACTIVE",
            }],
            "invalid_rows": [],
            "skipped_rows": [],
            "blocking_errors": [],
            "total_rows": 1,
            "valid_count": 1,
            "inserted_count": 1,
            "updated_count": 0,
            "skipped_count": 0,
            "invalid_count": 0,
            "import_date": "2026-12-18",
        }
        signature = admin_routes._pce_validation_signature(validation)
        with self.client.session_transaction() as sess:
            sess["excel_hub_pce_preview"] = {"file_digest": digest, "validation_signature": signature}
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        with patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_preflight", return_value=validation), \
             patch.object(admin_routes, "_pce_insert_valid_rows") as insert_mock, \
             patch.object(admin_routes, "_pce_write_student_import_log"):
            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={"module": "students", "confirm_pce_import": "yes",
                      "file": (BytesIO(content), "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["inserted"], 1)
        insert_mock.assert_called_once()
        fake_conn.commit.assert_called_once()

    def test_safe_placement_rows_use_one_transaction_and_no_master_creation(self):
        content = _bundle_bytes()
        report = {
            "scope": "PCE", "database": "campus_placement", "campus_id": "pce",
            "blocking_errors": [], "excluded_sheets": [],
            "modules": {"placed": {"source_rows": 1, "exact_matches": 0,
                                    "new_valid_records": 1, "importable_records": 1,
                                    "unresolved_records": 2, "skipped_records": 0,
                                    "duplicate_records": 0, "categories": {},
                                    "_importable_rows": [{"row": 2, "slot": "first", "student_id": "s",
                                        "company_id": "c", "drive_id": "d", "application_id": "a", "package_lpa": 5.0}]}},
        }
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_cursor.fetchone.side_effect = [
            {"drive_id": "d"}, {"application_id": "a"}, None, {"verified": 1}
        ]
        signature = admin_routes._pce_bundle_report_signature(report)
        digest = hashlib.sha256(content).hexdigest()
        with self.client.session_transaction() as session:
            session["pce_bundle_preview"] = {"file_digest": digest, "report_signature": signature}
        with patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=report):
            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={"module": "placed", "confirm_pce_bundle_import": "yes",
                      "file": (BytesIO(content), "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["inserted"], 1)
        self.assertEqual(response.get_json()["unresolved_left_unchanged"], 2)
        fake_conn.commit.assert_called_once()
        inserts = [call.args[0] for call in fake_cursor.execute.call_args_list if "INSERT" in call.args[0].upper()]
        self.assertEqual(len(inserts), 1)
        self.assertIn("INSERT INTO placements", inserts[0])
        self.assertNotIn("placement_drives", inserts[0])
        self.assertNotIn("companies", inserts[0])
        self.assertNotIn("placement_applications", inserts[0])

    def test_unexpected_placement_insert_failure_rolls_back_batch(self):
        content = _bundle_bytes()
        report = {
            "scope": "PCE", "database": "campus_placement", "campus_id": "pce",
            "blocking_errors": [], "excluded_sheets": [],
            "modules": {"placed": {"source_rows": 1, "exact_matches": 0,
                                    "new_valid_records": 1, "importable_records": 1,
                                    "unresolved_records": 0, "skipped_records": 0,
                                    "duplicate_records": 0, "categories": {},
                                    "_importable_rows": [{"row": 2, "slot": "first", "student_id": "s",
                                        "company_id": "c", "drive_id": "d", "application_id": "a", "package_lpa": 5.0}]}},
        }
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_cursor.fetchone.side_effect = [{"drive_id": "d"}, {"application_id": "a"}, None]
        fake_cursor.execute.side_effect = lambda sql, params=None: (
            (_ for _ in ()).throw(RuntimeError("simulated insert failure"))
            if "INSERT INTO PLACEMENTS" in str(sql).upper() else None
        )
        signature = admin_routes._pce_bundle_report_signature(report)
        digest = hashlib.sha256(content).hexdigest()
        with self.client.session_transaction() as session:
            session["pce_bundle_preview"] = {"file_digest": digest, "report_signature": signature}
        with patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=report):
            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={"module": "placed", "confirm_pce_bundle_import": "yes",
                      "file": (BytesIO(content), "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 500)
        self.assertFalse(response.get_json()["success"])
        fake_conn.rollback.assert_called_once()
        fake_conn.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
