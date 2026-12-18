"""Unit and regression tests for Task 4: Placed Students Excel Data Mapping & UI Backend.

Authoritative metrics:
- Unique PCE on-campus placed students: 188
- PCE on-campus selection records: 194 (188 First Company + 6 Second Company)
- Dual-placed students: 6
- PCE off-campus placed students: 6
"""
import os
import secrets
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from services.pce_excel_source import (
    load_pce_excel_placed_students,
    strip_package_suffix,
    extract_package,
    extract_numeric_lpa,
    _resolve_sheet_header_indices,
    SCHEMA_PLACED_STUDENTS,
    REQUIRED_PLACED_FIELDS,
    SCHEMA_OFF_CAMPUS,
    REQUIRED_OFF_CAMPUS_FIELDS,
)


class PlacedStudentsExcelMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_pce_excel_placed_students()

    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True

    def login_admin(self):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": "test-admin-id",
                "campus_id": "pce-campus-id",
                "username": "admin",
                "role_id": "role-admin",
                "role_name": "ADMIN",
                "must_change_password": False,
            })

    # Test 1: Authoritative Counts
    def test_authoritative_metrics(self):
        stats = self.data["stats"]
        self.assertEqual(stats["unique_on_campus_students"], 188)
        self.assertEqual(stats["on_campus_selection_records"], 194)
        self.assertEqual(stats["dual_placement_students"], 6)
        self.assertEqual(stats["off_campus_students"], 6)
        self.assertEqual(stats["total_unique_students"], 194)
        self.assertEqual(stats["highest_package"], "10.0 LPA")
        self.assertEqual(stats["highest_package_lpa"], 10.0)
        self.assertEqual(stats["average_package"], "5.42 LPA")

    # Test 2: Dual Placement Students Verification
    def test_dual_placement_students(self):
        duals = self.data["dual_placement_students"]
        self.assertEqual(len(duals), 6)

        dual_map = {s["registration_number"]: s for s in duals}
        expected_regs = {"PCE23CS003", "PCE23CS106", "PCE23IT004", "PCE23CR025", "PCE23CR017", "PCE23ME017"}
        self.assertEqual(set(dual_map.keys()), expected_regs)

        # Verify specific dual placement details
        cs003 = dual_map["PCE23CS003"]
        self.assertEqual(cs003["student_name"], "ABHIJEET RAJ")
        self.assertIn("Cyntexa", cs003["first_company"])
        self.assertEqual(cs003["first_package"], "5 LPA")
        self.assertIn("Infosys", cs003["second_company"])
        self.assertEqual(cs003["second_package"], "6.25 LPA")

        me017 = dual_map["PCE23ME017"]
        self.assertEqual(me017["student_name"], "MAYANK PRAJAPAT")
        self.assertIn("Rajasthan Fasteners", me017["first_company"])
        self.assertEqual(me017["first_package"], "2.52 LPA")
        self.assertIn("3S Structure", me017["second_company"])
        self.assertEqual(me017["second_package"], "3.6 LPA")

    # Test 3: Off-Campus Students Verification
    def test_off_campus_students(self):
        off = self.data["off_campus_students"]
        self.assertEqual(len(off), 6)
        for s in off:
            self.assertTrue(s["is_off_campus"])
            self.assertEqual(s["college"], "PCE")
            self.assertIsNone(s["second_company"])
            self.assertIsNone(s["second_package"])

        off_regs = {s["registration_number"] for s in off}
        expected_off_regs = {"PCE23CE010", "PCE23CE021", "PCE23ME027", "PCE23ME006", "PCE23CY015", "PCE23CR063"}
        self.assertEqual(off_regs, expected_off_regs)

    # Test 4: Package Parsing Helpers
    def test_package_helpers(self):
        self.assertEqual(extract_package("Celebal Technologies (Phase-II) (7 LPA)"), "7 LPA")
        self.assertEqual(extract_package("Dotsquares Technologies India (2.5 LPA to 3 LPA)"), "2.5 LPA to 3 LPA")
        self.assertEqual(extract_package("Drone Lab & UAV Technician (20k for three months)"), "20k for three months")

        self.assertEqual(strip_package_suffix("Celebal Technologies (Phase-II) (7 LPA)"), "Celebal Technologies (Phase-II)")
        self.assertEqual(strip_package_suffix("Smartworks (3.5 LPA)"), "Smartworks")

        self.assertEqual(extract_numeric_lpa("7 LPA"), 7.0)
        self.assertEqual(extract_numeric_lpa("2.5 LPA to 3 LPA"), 3.0)
        self.assertEqual(extract_numeric_lpa("20k for three months"), 2.4)

    # Test 5: API Get Placed Students Default & Type Filters
    def test_api_placed_students_listing(self):
        self.login_admin()

        # Default: 188 on-campus
        res = self.client.get("/api/admin/placed-students")
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertTrue(d["success"])
        self.assertEqual(d["total"], 188)
        self.assertEqual(len(d["students"]), 10)
        self.assertEqual(d["stats"]["unique_on_campus_students"], 188)
        self.assertEqual(d["stats"]["on_campus_selection_records"], 194)

        # Type = dual: 6 students
        res_dual = self.client.get("/api/admin/placed-students?type=dual")
        self.assertEqual(res_dual.status_code, 200)
        d_dual = res_dual.get_json()
        self.assertTrue(d_dual["success"])
        self.assertEqual(d_dual["total"], 6)

        # Type = off-campus: 6 students
        res_off = self.client.get("/api/admin/placed-students?type=off-campus")
        self.assertEqual(res_off.status_code, 200)
        d_off = res_off.get_json()
        self.assertTrue(d_off["success"])
        self.assertEqual(d_off["total"], 6)

        # Type = all: 194 students
        res_all = self.client.get("/api/admin/placed-students?type=all")
        self.assertEqual(res_all.status_code, 200)
        d_all = res_all.get_json()
        self.assertTrue(d_all["success"])
        self.assertEqual(d_all["total"], 194)

    # Test 6: API Search & Branch Filtering
    def test_api_search_and_filters(self):
        self.login_admin()

        # Search by company name
        res = self.client.get("/api/admin/placed-students?search=Smartworks")
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertTrue(d["success"])
        self.assertGreater(d["total"], 0)
        for s in d["students"]:
            match = "smartworks" in (s["first_company"] or "").lower() or "smartworks" in (s["second_company"] or "").lower()
            self.assertTrue(match)

        # Filter by branch
        res_branch = self.client.get("/api/admin/placed-students?branch=Civil")
        self.assertEqual(res_branch.status_code, 200)
        d_b = res_branch.get_json()
        self.assertTrue(d_b["success"])
        for s in d_b["students"]:
            self.assertIn("civil", s["branch"].lower())

    # Test 7: API Student Detail & Filter Endpoints
    def test_api_student_detail_and_filters(self):
        self.login_admin()

        # Detail endpoint
        res = self.client.get("/api/admin/placed-students/PCE23CS097")
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertTrue(d["success"])
        self.assertEqual(d["data"]["student_name"], "NAMAN AGARWAL")
        self.assertEqual(d["data"]["branch"], "B.Tech CS")

        # Filters endpoint
        res_f = self.client.get("/api/admin/placed-students/filters")
        self.assertEqual(res_f.status_code, 200)
        d_f = res_f.get_json()
        self.assertTrue(d_f["success"])
        self.assertIn("branches", d_f["data"])
        self.assertIn("companies", d_f["data"])

    # Test 8: Page Route Endpoints
    def test_placed_students_page_routes(self):
        self.login_admin()

        res1 = self.client.get("/admin/placed-students")
        self.assertEqual(res1.status_code, 200)
        self.assertIn(b"Placed Students Directory", res1.data)

        res2 = self.client.get("/admin/placed_students")
        self.assertEqual(res2.status_code, 200)
        self.assertIn(b"Placed Students Directory", res2.data)

    # Test 9: Export Route
    def test_placed_students_export(self):
        self.login_admin()

        res = self.client.get("/api/admin/placed-students/export?type=on-campus")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("Content-Type"), "text/csv; charset=utf-8")
        lines = res.data.decode("utf-8").strip().splitlines()
        # Header + 188 rows = 189 lines
        self.assertEqual(len(lines), 189)

    # Test 10: Header-Based Mapping & Validation
    def test_header_mapping_and_validation(self):
        valid_placed_headers = [
            "Sr.. No.", "Reg. No.", "Name of Student", "Gender", "Course",
            "Branch", "Section", "College", "First Company", "Second Company",
            "Primary E-mail ID", "Mobile No.", "Stu_Linkedin ID", "Students Photographs Link"
        ]
        cols = _resolve_sheet_header_indices(
            valid_placed_headers, SCHEMA_PLACED_STUDENTS, REQUIRED_PLACED_FIELDS, "Test Placed Sheet"
        )
        self.assertIn("registration_number", cols)
        self.assertIn("student_name", cols)
        self.assertIn("first_company", cols)
        self.assertEqual(cols["registration_number"], 1)
        self.assertEqual(cols["first_company"], 8)

        # Ensure missing required header raises ValueError with clear message
        invalid_headers = ["Sr.. No.", "Name of Student", "Gender"]
        with self.assertRaises(ValueError) as ctx:
            _resolve_sheet_header_indices(
                invalid_headers, SCHEMA_PLACED_STUDENTS, REQUIRED_PLACED_FIELDS, "Test Invalid Sheet"
            )
        err_msg = str(ctx.exception)
        self.assertIn("missing required column header(s)", err_msg)
        self.assertIn("registration_number", err_msg)

    # Test 11: Duplicate Registration Detection
    def test_duplicate_registration_detection(self):
        # Current workbook has 0 duplicates
        duplicates = self.data.get("duplicates", {})
        self.assertEqual(duplicates.get("count"), 0)
        self.assertEqual(len(duplicates.get("records", [])), 0)
        self.assertFalse(duplicates.get("has_duplicates", False))

        # Check API response includes duplicates stats
        self.login_admin()
        res = self.client.get("/api/admin/placed-students")
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertIn("duplicate_registration_count", d["stats"])
        self.assertEqual(d["stats"]["duplicate_registration_count"], 0)

    # Test 12: GET /api/admin/placed-students/audit on Actual Workbook (Zero Duplicates)
    def test_audit_api_zero_duplicates(self):
        self.login_admin()
        res = self.client.get("/api/admin/placed-students/audit")
        self.assertEqual(res.status_code, 200)
        d = res.get_json()

        # Verify API response structure
        self.assertTrue(d["success"])
        self.assertFalse(d["has_duplicates"])
        self.assertEqual(d["total_duplicate_registration_records"], 0)
        self.assertEqual(d["total_duplicates"], 0)
        self.assertIsInstance(d["duplicate_registration_records"], list)
        self.assertEqual(len(d["duplicate_registration_records"]), 0)
        self.assertIsInstance(d["duplicates"], list)
        self.assertEqual(len(d["duplicates"]), 0)

    # Test 13: Simulated Duplicate Across Two Sheets (Placed Students Details + Off Campus)
    def test_audit_simulated_duplicate_across_sheets(self):
        import tempfile
        from openpyxl import Workbook

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_wb_path = Path(tmpdir) / "Test_Placement_Tracker.xlsx"
            wb = Workbook()

            # Sheet 1: Placed Students Details
            ws_placed = wb.active
            ws_placed.title = "Placed Students Details"
            placed_headers = [
                "Sr.. No.", "Reg. No.", "Name of Student", "Gender", "Course",
                "Branch", "Section", "College", "First Company", "Second Company",
                "Primary E-mail ID", "Mobile No.", "Stu_Linkedin ID", "Students Photographs Link"
            ]
            ws_placed.append(placed_headers)
            # Row 2 in Placed Students Details
            ws_placed.append([
                1, "PCE23CS999", "TEST STUDENT", "Male", "B.Tech",
                "B.Tech CS", "3CSA1", "PCE", "Celebal Technologies (7 LPA)", None,
                "test@pce.edu", "9876543210", None, None
            ])

            # Sheet 2: Off Campus
            ws_off = wb.create_sheet(title="Off Campus")
            off_headers = [
                "S. No.", "Reg. No.", "Name of Student", "Gender", "Course",
                "Branch", "Section", "College", "Off-Campus S6 ISSUED",
                "Primary E-mail ID", "Mobile No.", "Stu_Linkedin ID", "Students Photographs Link"
            ]
            ws_off.append(off_headers)
            # Row 2 in Off Campus (same registration number PCE23CS999)
            ws_off.append([
                1, "PCE23CS999", "TEST STUDENT", "Male", "B.Tech",
                "B.Tech CS", "3CSA1", "PCE", "Tech Mahindra (4 LPA)",
                "test@pce.edu", "9876543210", None, None
            ])

            wb.save(temp_wb_path)

            # Load using existing parsing logic with custom workbook path
            parsed = load_pce_excel_placed_students(str(temp_wb_path))

            dup_info = parsed["duplicates"]
            self.assertTrue(dup_info["has_duplicates"])
            self.assertEqual(dup_info["count"], 1)

            records = parsed["duplicate_registration_numbers"]
            self.assertEqual(len(records), 1)
            record = records[0]

            # Verify exact duplicate metadata and row references
            self.assertEqual(record["registration_number"], "PCE23CS999")
            self.assertEqual(record["student_name"], "TEST STUDENT")
            self.assertEqual(record["original_sheet"], "Placed Students Details")
            self.assertEqual(record["original_excel_row"], 2)
            self.assertEqual(record["duplicate_sheet"], "Off Campus")
            self.assertEqual(record["duplicate_excel_row"], 2)

    # Test 14: Audit API Response Structure with Simulated Duplicate
    def test_audit_api_simulated_duplicate_response(self):
        from unittest.mock import patch

        mock_source = {
            "duplicates": {
                "count": 1,
                "has_duplicates": True,
                "records": [
                    {
                        "registration_number": "PCE23CS999",
                        "student_name": "TEST STUDENT",
                        "original_sheet": "Placed Students Details",
                        "original_excel_row": 5,
                        "duplicate_sheet": "Off Campus",
                        "duplicate_excel_row": 8,
                    }
                ],
            },
            "duplicate_registration_numbers": [
                {
                    "registration_number": "PCE23CS999",
                    "student_name": "TEST STUDENT",
                    "original_sheet": "Placed Students Details",
                    "original_excel_row": 5,
                    "duplicate_sheet": "Off Campus",
                    "duplicate_excel_row": 8,
                }
            ],
        }

        self.login_admin()
        with patch("services.pce_excel_source.load_pce_excel_placed_students", return_value=mock_source):
            res = self.client.get("/api/admin/placed-students/audit")
            self.assertEqual(res.status_code, 200)
            d = res.get_json()

            # Verify top-level structure
            self.assertTrue(d["success"])
            self.assertTrue(d["has_duplicates"])
            self.assertEqual(d["total_duplicate_registration_records"], 1)
            self.assertEqual(d["total_duplicates"], 1)

            # Verify duplicate record details
            dups = d["duplicate_registration_records"]
            self.assertEqual(len(dups), 1)
            item = dups[0]
            self.assertEqual(item["duplicate_registration_number"], "PCE23CS999")
            self.assertEqual(item["registration_number"], "PCE23CS999")
            self.assertEqual(item["student_name"], "TEST STUDENT")
            self.assertEqual(item["original_sheet"], "Placed Students Details")
            self.assertEqual(item["original_excel_row"], 5)
            self.assertEqual(item["duplicate_sheet"], "Off Campus")
            self.assertEqual(item["duplicate_excel_row"], 8)

    # Test 15: Same-Sheet Duplicate Row References
    def test_audit_same_sheet_duplicate_row_references(self):
        import tempfile
        from openpyxl import Workbook

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_wb_path = Path(tmpdir) / "Test_Same_Sheet_Tracker.xlsx"
            wb = Workbook()

            # Sheet 1: Placed Students Details with duplicate on row 2 and row 4
            ws = wb.active
            ws.title = "Placed Students Details"
            placed_headers = [
                "Sr.. No.", "Reg. No.", "Name of Student", "Gender", "Course",
                "Branch", "Section", "College", "First Company", "Second Company",
                "Primary E-mail ID", "Mobile No.", "Stu_Linkedin ID", "Students Photographs Link"
            ]
            ws.append(placed_headers)
            # Row 2 (original)
            ws.append([
                1, "PCE23CS111", "SAME STUDENT", "Male", "B.Tech",
                "B.Tech CS", "3CSA1", "PCE", "Company A (5 LPA)", None,
                "same@pce.edu", "9876543210", None, None
            ])
            # Row 3 (different student)
            ws.append([
                2, "PCE23CS222", "OTHER STUDENT", "Female", "B.Tech",
                "B.Tech CS", "3CSB1", "PCE", "Company B (6 LPA)", None,
                "other@pce.edu", "9876543211", None, None
            ])
            # Row 4 (duplicate of row 2)
            ws.append([
                3, "PCE23CS111", "SAME STUDENT", "Male", "B.Tech",
                "B.Tech CS", "3CSA1", "PCE", "Company C (8 LPA)", None,
                "same@pce.edu", "9876543210", None, None
            ])

            wb.save(temp_wb_path)

            parsed = load_pce_excel_placed_students(str(temp_wb_path))
            records = parsed["duplicate_registration_numbers"]
            self.assertEqual(len(records), 1)
            rec = records[0]

            self.assertEqual(rec["registration_number"], "PCE23CS111")
            self.assertEqual(rec["student_name"], "SAME STUDENT")
            self.assertEqual(rec["original_sheet"], "Placed Students Details")
            self.assertEqual(rec["original_excel_row"], 2)
            self.assertEqual(rec["duplicate_sheet"], "Placed Students Details")
            self.assertEqual(rec["duplicate_excel_row"], 4)


if __name__ == "__main__":
    unittest.main()
