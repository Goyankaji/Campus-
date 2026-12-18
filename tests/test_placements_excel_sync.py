"""Tests for PLACEMENTS tabs fixes and live Excel sync (/api/admin/excel-sync/upload)."""
import io
import os
import secrets
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from services.pce_excel_source import (
    MASTER_TRACKER_NAME,
    WORKBOOK_NAME,
    invalidate_excel_caches,
    load_pce_excel_companies,
    load_pce_excel_data,
    load_pce_excel_placed_students,
)


class PlacementsExcelSyncTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        app.config.pop("EXCEL_SYNC_DIR", None)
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

    def tearDown(self):
        app.config.pop("EXCEL_SYNC_DIR", None)
        invalidate_excel_caches()

    def test_01_placed_students_export_and_off_campus_routes(self):
        # Previously /export and /off-campus were intercepted by <path:reg_no> -> 404
        resp_export = self.client.get("/api/admin/placed-students/export")
        self.assertEqual(resp_export.status_code, 200)
        self.assertIn("text/csv", resp_export.content_type)
        csv_text = resp_export.data.decode("utf-8")
        self.assertIn("Registration No.", csv_text)
        self.assertIn("PCE23CS097", csv_text)

        resp_off_csv = self.client.get("/api/admin/placed-students/export?type=off-campus")
        self.assertEqual(resp_off_csv.status_code, 200)
        off_lines = [line for line in resp_off_csv.data.decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(off_lines), 7)  # 1 header + 6 off-campus students

        resp_off = self.client.get("/api/admin/placed-students/off-campus")
        self.assertEqual(resp_off.status_code, 200)
        body = resp_off.get_json()
        self.assertTrue(body["success"])
        self.assertEqual(body["total"], 6)
        self.assertEqual(len(body["students"]), 6)

    def test_02_sidebar_counts_from_excel(self):
        resp = self.client.get("/api/admin/sidebar-counts")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["success"])
        counts = body["counts"]
        self.assertEqual(counts["companies"], 137)
        self.assertEqual(counts["placement_drives"], 162)
        self.assertEqual(counts["placed_students"], 188)
        self.assertEqual(counts["noc_issued"], 46)

    def test_03_excel_sync_rejects_invalid_workbook(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "RandomSheet"
        ws.append(["Col1", "Col2"])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        with tempfile.TemporaryDirectory() as tmpdir:
            app.config["EXCEL_SYNC_DIR"] = tmpdir
            resp = self.client.post(
                "/api/admin/excel-sync/upload",
                data={"file": (buf, "invalid.xlsx")},
                content_type="multipart/form-data",
            )
            self.assertEqual(resp.status_code, 400)
            self.assertFalse(resp.get_json()["success"])

    def test_04_excel_sync_updates_companies_drives_and_placed_students_live(self):
        src_dir = PROJECT_ROOT / "excelSheet"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            master_tmp = tmp_path / MASTER_TRACKER_NAME
            pce_tmp = tmp_path / WORKBOOK_NAME
            shutil.copy2(src_dir / MASTER_TRACKER_NAME, master_tmp)
            shutil.copy2(src_dir / WORKBOOK_NAME, pce_tmp)

            # Build an updated PCE workbook copy in memory with +1 placed student & +1 held drive company
            # Load data_only=True so evaluated values mirror a normal Microsoft Excel save
            wb = load_workbook(str(pce_tmp), data_only=True)
            ws_psd = wb["Placed Students Details"]
            ws_psd.append([
                189, "PCE23CS999", "TEST SYNC STUDENT", "Male", "B.Tech", "B.Tech CS",
                "3CSA1", "PCE", "SyncTestCorp (9 LPA)", None,
                "testsync@poornima.org", "9999999999", None, None,
            ])

            ws_pt = wb["Placement Tracker 2027"]
            # Insert a held drive row before the On Campus summary row (row 286)
            summary_row_idx = None
            for idx in range(6, ws_pt.max_row + 1):
                if str(ws_pt.cell(idx, 2).value or "").strip() == "On Campus":
                    summary_row_idx = idx
                    break
            self.assertIsNotNone(summary_row_idx)
            ws_pt.insert_rows(summary_row_idx, 1)
            ws_pt.cell(summary_row_idx, 1, 106)
            ws_pt.cell(summary_row_idx, 2, "SyncTestCorp")
            ws_pt.cell(summary_row_idx, 3, "01-Dec-2026")
            ws_pt.cell(summary_row_idx, 4, "05-Dec-2026")
            ws_pt.cell(summary_row_idx, 5, "3130")
            ws_pt.cell(summary_row_idx, 6, "Software Engineer")
            ws_pt.cell(summary_row_idx, 7, "9 LPA")
            ws_pt.cell(summary_row_idx, 16, 1)
            ws_pt.cell(summary_row_idx, 17, 1)

            buf = io.BytesIO()
            wb.save(buf)
            wb.close()
            buf.seek(0)

            app.config["EXCEL_SYNC_DIR"] = str(tmp_path)
            resp = self.client.post(
                "/api/admin/excel-sync/upload",
                data={"file": (buf, "Placement_Tracker_Batch_2027_PCE_Only.xlsx")},
                content_type="multipart/form-data",
            )
            self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
            body = resp.get_json()
            self.assertTrue(body["success"])
            stats = body["stats"]

            # All metrics increment dynamically across both synced workbooks
            self.assertEqual(stats["listed_companies"], 138)
            self.assertEqual(stats["held_companies"], 88)
            self.assertEqual(stats["held_drives"], 106)
            self.assertEqual(stats["total_drives"], 163)
            self.assertEqual(stats["pce_tracker_selections"], 194)
            self.assertEqual(stats["unique_on_campus_students"], 189)
            self.assertEqual(stats["on_campus_selection_records"], 195)

            # Verify direct loader reads on tmp_path also match cleanly
            fresh_comp = load_pce_excel_companies(tracker_path=master_tmp, placed_path=pce_tmp)
            fresh_ps = load_pce_excel_placed_students(workbook_path=pce_tmp)
            fresh_dash = load_pce_excel_data(tracker_path=master_tmp, pce_path=pce_tmp)
            self.assertEqual(fresh_comp["stats"]["listed_companies"], 138)
            self.assertEqual(fresh_ps["stats"]["unique_on_campus_students"], 189)
            self.assertEqual(fresh_dash["total_drives"], 163)


if __name__ == "__main__":
    unittest.main()
