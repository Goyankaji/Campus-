"""Unit and regression tests for Task 3: Placement Drives Excel Mapping & Backend API."""
import os
import secrets
import sys
import unittest
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from services.pce_excel_source import load_pce_excel_companies


class PlacementDrivesExcelMappingTests(unittest.TestCase):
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

    def test_01_placement_drives_count_and_status_audit(self):
        """Verify 162 non-summary drives, 105 held, 57 listed/pending, and specific status counts."""
        data = load_pce_excel_companies()
        companies = data["companies"]
        all_drives = [d for c in companies for d in c["drive_entries"]]

        # Total drives (excluding 5 summary rows)
        self.assertEqual(len(all_drives), 162)

        # Held drives (105 numeric serial numbers)
        held_drives = [d for d in all_drives if d.get("is_held")]
        self.assertEqual(len(held_drives), 105)
        numeric_snos = [d["serial_no"] for d in held_drives if isinstance(d["serial_no"], (int, float))]
        self.assertEqual(len(numeric_snos), 105)
        self.assertEqual(min(numeric_snos), 1)
        self.assertEqual(max(numeric_snos), 109)

        # Non-held (listed/pending) drives
        pending_drives = [d for d in all_drives if not d.get("is_held")]
        self.assertEqual(len(pending_drives), 57)

        # Status breakdown of the 57 non-held drives
        zero_nom = [d for d in pending_drives if d.get("status") == "Zero Nomination"]
        postponed = [d for d in pending_drives if d.get("status") == "Postponed"]
        pending_plain = [d for d in pending_drives if d.get("status") == "Pending"]

        self.assertEqual(len(zero_nom), 4)
        self.assertEqual(len(postponed), 1)
        self.assertEqual(len(pending_plain), 52)
        self.assertEqual(len(zero_nom) + len(postponed) + len(pending_plain), 57)

        # Exclude summary rows verification
        summary_names = {"on campus", "off campus", "pre-placed", "students startup", "total"}
        for d in all_drives:
            self.assertNotIn(d["company_name"].strip().lower(), summary_names)

    def test_02_placement_drives_api_endpoint(self):
        """Verify GET /api/admin/placement-drives endpoint returns accurate data and stats."""
        self.login_admin()
        res = self.client.get("/api/admin/placement-drives")
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["success"])

        data = body["data"]
        drives = data["drives"]
        stats = data["stats"]

        self.assertEqual(len(drives), 162)
        self.assertEqual(stats["total_drives"], 162)
        self.assertEqual(stats["held_drives"], 105)
        self.assertEqual(stats["pending_drives"], 57)
        self.assertEqual(stats["zero_nomination_drives"], 4)
        self.assertEqual(stats["postponed_drives"], 1)
        self.assertEqual(stats["total_pce_selections"], 193)

        # Check status distribution
        status_dist = {item["status"]: item["count"] for item in data["status_distribution"]}
        self.assertEqual(status_dist["Held"], 105)
        self.assertEqual(status_dist["Pending"], 52)
        self.assertEqual(status_dist["Zero Nomination"], 4)
        self.assertEqual(status_dist["Postponed"], 1)

    def test_03_drive_detail_excel_column_mapping(self):
        """Verify 5 Excel campus columns mapping for Row 6, Row 15, and Row 16."""
        self.login_admin()
        res = self.client.get("/api/admin/placement-drives")
        drives = res.get_json()["data"]["drives"]
        drives_by_row = {d["excel_row"]: d for d in drives}

        # ---------------------------------------------------------
        # Row 6: Infosys HackWithInfy (Digital Specialist Engineer)
        # Col P (15) = 4, Col Q (16) = 0, Col R (17) = 2, Col S (18) = 2, Col T (19) = 0
        # ---------------------------------------------------------
        d6 = drives_by_row[6]
        self.assertEqual(d6["company_name"], "Infosys HackWithInfy")
        self.assertEqual(d6["serial_no"], 1)
        self.assertEqual(d6["status"], "Held")
        self.assertTrue(d6["is_held"])
        self.assertEqual(d6["pg_jiet_placed"], 4)  # Col P: PG + JIET Placed
        self.assertEqual(d6["pce_placed"], 0)      # Col Q: PCE Placed
        self.assertEqual(d6["piet_placed"], 2)     # Col R: PIET Placed
        self.assertEqual(d6["pu_placed"], 2)       # Col S: PU Placed
        self.assertEqual(d6["jiet_placed"], 0)     # Col T: JIET Placed

        # Profile level check for Row 6
        self.assertGreaterEqual(len(d6["job_profiles"]), 1)
        p6 = d6["job_profiles"][0]
        self.assertEqual(p6["excel_row"], 6)
        self.assertEqual(p6["pg_jiet_placed"], 4)
        self.assertEqual(p6["pce_placed"], 0)
        self.assertEqual(p6["piet_placed"], 2)
        self.assertEqual(p6["pu_placed"], 2)
        self.assertEqual(p6["jiet_placed"], 0)

        # ---------------------------------------------------------
        # Celebal Technologies: 2 profiles across Row 15 & Row 16
        # ---------------------------------------------------------
        d15 = drives_by_row[15]
        self.assertEqual(d15["company_name"], "Celebal Technologies")
        self.assertEqual(d15["serial_no"], 5)
        self.assertEqual(d15["status"], "Held")
        self.assertEqual(len(d15["job_profiles"]), 2)

        # Row 15 Profile: Data Science (DS)
        # Col P = 5, Col Q = 2, Col R = 2, Col S = 0, Col T = 1
        p15 = d15["job_profiles"][0]
        self.assertEqual(p15["excel_row"], 15)
        self.assertEqual(p15["job_profile"], "Data Science (DS)")
        self.assertEqual(p15["pg_jiet_placed"], 5)  # Col P: PG + JIET Placed
        self.assertEqual(p15["pce_placed"], 2)      # Col Q: PCE Placed
        self.assertEqual(p15["piet_placed"], 2)     # Col R: PIET Placed
        self.assertEqual(p15["pu_placed"], 0)       # Col S: PU Placed
        self.assertEqual(p15["jiet_placed"], 1)     # Col T: JIET Placed

        # Row 16 Profile: Data Engineering (DE)
        # Col P = 16, Col Q = 2, Col R = 11, Col S = 3, Col T = 0
        p16 = d15["job_profiles"][1]
        self.assertEqual(p16["excel_row"], 16)
        self.assertEqual(p16["job_profile"], "Data Engineering (DE)")
        self.assertEqual(p16["pg_jiet_placed"], 16)  # Col P: PG + JIET Placed
        self.assertEqual(p16["pce_placed"], 2)       # Col Q: PCE Placed
        self.assertEqual(p16["piet_placed"], 11)     # Col R: PIET Placed
        self.assertEqual(p16["pu_placed"], 3)        # Col S: PU Placed
        self.assertEqual(p16["jiet_placed"], 0)      # Col T: JIET Placed

        # Drive-level aggregated totals (Row 15 + Row 16)
        self.assertEqual(d15["pg_jiet_placed"], 21)  # 5 + 16
        self.assertEqual(d15["pce_placed"], 4)       # 2 + 2
        self.assertEqual(d15["piet_placed"], 13)     # 2 + 11
        self.assertEqual(d15["pu_placed"], 3)        # 0 + 3
        self.assertEqual(d15["jiet_placed"], 1)      # 1 + 0

    def test_04_api_admin_placement_drive_detail_endpoint(self):
        """Verify GET /api/admin/placement-drives/<drive_id>/details for Excel drives."""
        self.login_admin()
        res = self.client.get("/api/admin/placement-drives/excel-1-6/details")
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["success"])
        drive = body["data"]["drive"]
        self.assertEqual(drive["company_name"], "Infosys HackWithInfy")
        self.assertEqual(drive["serial_no"], 1)
        self.assertEqual(drive["excel_row"], 6)
        self.assertEqual(drive["status"], "Held")
        self.assertEqual(drive["pce_placed"], 0)

    def test_05_status_filter_categorization(self):
        """Verify Zero Nomination (Rows 187-190) and Postponed (Row 191) distinct statuses."""
        self.login_admin()
        res = self.client.get("/api/admin/placement-drives")
        drives = res.get_json()["data"]["drives"]
        drives_by_row = {d["excel_row"]: d for d in drives}

        # Zero nomination rows
        for r in [187, 188, 189, 190]:
            d = drives_by_row[r]
            self.assertEqual(d["status"], "Zero Nomination")
            self.assertFalse(d["is_held"])
            self.assertIsNone(d["serial_no"])

        # Postponed row
        d191 = drives_by_row[191]
        self.assertEqual(d191["status"], "Postponed")
        self.assertFalse(d191["is_held"])
        self.assertIsNone(d191["serial_no"])

    def test_06_blank_metrics_preservation(self):
        """Verify blank Excel cells remain None, not coerced to 0."""
        self.login_admin()
        res = self.client.get("/api/admin/placement-drives")
        drives = res.get_json()["data"]["drives"]
        drives_by_row = {d["excel_row"]: d for d in drives}

        # Row 192: NTF Group
        d192 = drives_by_row[192]
        self.assertIsNone(d192["serial_no"])
        self.assertIsNone(d192["pce_placed"])
        self.assertIsNone(d192["total_selections_placements"])
        self.assertIsNone(d192["piet_placed"])


if __name__ == "__main__":
    unittest.main()
