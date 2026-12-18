"""Mocked tests for previewing workbooks with a blocked PCE student sheet."""
import os
import secrets
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from openpyxl import Workbook

from app import app
from routes import admin as admin_routes


class ExcelImportPreviewTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session.clear()
            session.update({"user_id": "admin-test", "role_name": "ADMIN"})

    def test_pce_sheet_missing_email_is_reported_while_other_sheets_preview(self):
        workbook = Workbook()
        students = workbook.active
        students.title = "Stduent Detail"
        students.append([
            "Full Name", "Registration Number", "Program Name", "Gender",
            "Student Status", "Award Name", "Class Name",
        ])
        students.append(["Student", "PCE23CS001", "B.Tech (CSE)", "Other", "ACTIVE", "BTECH", "First"])
        # Keep this as an unrelated secondary sheet so this tests the PCE
        # student-only preview path rather than the excluded PCE bundle flow.
        tracker = workbook.create_sheet("Recruitment Notes")
        tracker.append(["Company Name", "Drive Name"])
        tracker.append(["Company", "Drive"])
        content = BytesIO()
        workbook.save(content)

        validation = {
            "valid_rows": [],
            "invalid_rows": [{
                "row": 2,
                "registration_no": "PCE23CS001",
                "errors": ["Missing required PCE headers: official_email."],
            }],
            "blocking_errors": [
                "PCE student import is blocked by missing required headers: official_email."
            ],
            "total_rows": 1,
            "valid_count": 0,
            "invalid_count": 1,
            "import_date": "2026-11-18",
        }
        fake_conn = MagicMock()
        fake_cursor = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        bundle_report = {
            "scope": "PCE", "database": "campus_placement", "campus_id": "pce-campus",
            "blocking_errors": [], "excluded_sheets": [], "modules": {},
        }

        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce-campus"), \
             patch.object(admin_routes, "get_db_connection", return_value=fake_conn), \
             patch.object(admin_routes, "_pce_preflight", return_value=validation), \
             patch.object(admin_routes, "_pce_bundle_preflight", return_value=bundle_report):
            response = self.client.post(
                "/api/admin/excel-import/preview",
                data={"file": (BytesIO(content.getvalue()), "placement.xlsx")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual([sheet["name"] for sheet in payload["sheets"]], [
            "Stduent Detail", "Recruitment Notes",
        ])
        self.assertEqual(payload["pce_validation"]["valid_count"], 0)
        self.assertTrue(payload["pce_validation"]["blocking_errors"])
        self.assertNotIn("PCE23CS001", response.get_data(as_text=True))
        fake_conn.rollback.assert_called()

    def test_single_tracker_sheet_cannot_be_mistaken_for_company_batch_import(self):
        workbook = Workbook()
        tracker = workbook.active
        tracker.title = "Placement Tracker 2027"
        tracker.append(["Name of Company", "Job Profile", "Package Offered"])
        tracker.append(["Example Company", "Engineer", "5 LPA"])
        content = BytesIO()
        workbook.save(content)
        workbook.close()
        uploaded = content.getvalue()

        with patch.object(admin_routes, "resolve_pce_campus_id", return_value="pce-campus"), \
             patch.object(admin_routes, "get_db_connection",
                          side_effect=AssertionError("single-sheet rejection must not access DB")):
            preview = self.client.post(
                "/api/admin/excel-import/preview",
                data={"file": (BytesIO(uploaded), "Book3.xlsx")},
                content_type="multipart/form-data",
            )
            payload = preview.get_json()
            self.assertEqual(preview.status_code, 200)
            self.assertEqual([sheet["name"] for sheet in payload["sheets"]], ["Placement Tracker 2027"])
            self.assertNotIn("pce_import_report", payload)

            response = self.client.post(
                "/api/admin/excel-import/import-module",
                data={"module": "companies", "file": (BytesIO(uploaded), "Book3.xlsx")},
                content_type="multipart/form-data",
            )

        result = response.get_json()
        self.assertEqual(response.status_code, 422)
        self.assertFalse(result["success"])
        self.assertIn("approved PCE tracker bundle", result["message"])
        self.assertIn("No companies were imported", result["message"])

    def test_student_row_mapper_accepts_seven_column_pce_sheet_without_email(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Student Detail"
        sheet.append([
            "Full Name", "Registration Number", "Program Name", "Gender",
            "Student Status", "Award Name", "Class Name",
        ])
        sheet.append(["Student One", "PCE23CA001", "B. Tech. (CA)_PCE", "Female", "Active", "B. Tech._PCE", "A"])
        sheet.append(["Student Two", "PCE23CR002", "B. Tech. (CSE-R)_PCE", "Male", "Inactive", "B. Tech._PCE", "A"])

        rows = list(admin_routes._pce_student_rows(sheet))
        self.assertEqual(len(rows), 2)
        self.assertNotIn("_error", rows[0])
        self.assertEqual(rows[0]["branch_code"], "AI")
        self.assertEqual(rows[0]["target_status"], "ACTIVE")
        self.assertNotIn("_error", rows[1])
        self.assertEqual(rows[1]["branch_code"], "CS-R")
        self.assertEqual(rows[1]["target_status"], "INACTIVE")
        self.assertEqual(rows[1]["source_status"], "DROPPED")

    def test_source_matched_excel_templates_match_pce_sheet_order(self):
        self.assertEqual(
            admin_routes.admin_excel_import_template.__name__,
            "admin_excel_import_template",
        )
        expected = {
            "students": ("Student Detail", ["Full Name", "Registration Number", "Program Name", "Gender", "Student Status", "Award Name", "Class Name"]),
            "placed": ("Placed Students Details", ["Sr.. No.", "Reg. No.", "Name of Student", "Gender", "Course", "Branch", "Section", "College", "First Company", "Second Company", "Primary E-mail ID", "Mobile No.", "Stu_Linkedin ID", "Students Photographs Link"]),
            "off_campus": ("Off Campus", ["S. No.", "Reg. No.", "Name of Student", "Gender", "Course", "Branch", "Section", "College", "Off-Campus S6 ISSUED", "Primary E-mail ID", "Mobile No.", "Stu_Linkedin ID", "Students Photographs Link"]),
            "noc": ("NOC Issued", ["S. No.", "Reg. No.", "Name of Student", "Gender", "Course", "Branch", "Section", "College", "Placed in Company (ON Campus)", "NOC Issued for Company", "Primary E-mail ID", "Mobile No."]),
            "pre_placed": ("Pre-Placed", ["S. No.", "Reg. No.", "Name of Student", "Gender", "Course", "Branch", "Section", "College", "Pre-Placed Company", "Primary E-mail ID", "Mobile No."]),
            "startup": ("Students Startup", ["S. No.", "Reg. No.", "Name of Student", "Gender", "Course", "Branch", "Section", "College", "Students Startup", "Primary E-mail ID", "Mobile No."]),
        }
        from openpyxl import load_workbook
        for mod, (sheet_name, headers) in expected.items():
            res = self.client.get(f"/api/admin/excel-import/template/{mod}")
            self.assertEqual(res.status_code, 200)
            wb = load_workbook(BytesIO(res.data), read_only=True)
            self.assertEqual(wb.sheetnames, [sheet_name])
            actual_headers = list(next(wb[sheet_name].iter_rows(min_row=1, max_row=1, values_only=True)))
            self.assertEqual(actual_headers, headers)
            wb.close()


if __name__ == "__main__":
    unittest.main()
