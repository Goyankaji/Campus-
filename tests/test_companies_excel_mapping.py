"""Unit and regression tests for Task 1: Companies Page Excel Data Mapping & Backend Correction."""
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
from services.pce_excel_source import (
    load_pce_excel_companies,
    normalize_parent_company,
    strip_package_suffix,
    clean_serial,
    clean_metric,
    aggregate_metric,
)


class CompaniesExcelMappingTests(unittest.TestCase):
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

    def test_01_normalization_and_phase_stripping(self):
        """Test phase suffix normalization and package stripping."""
        # Explicit phase normalization
        self.assertEqual(normalize_parent_company("Celebal Technologies (Phase-II)"), "Celebal Technologies")
        self.assertEqual(normalize_parent_company("Celebal Technologies (Phase-IV)"), "Celebal Technologies")
        self.assertEqual(normalize_parent_company("Celebal Technologies(Phase-VI)"), "Celebal Technologies")
        self.assertEqual(normalize_parent_company("Josh Technology (Phase-III)"), "Josh Technology")
        self.assertEqual(normalize_parent_company("Infosys (Campus Hiring) (Phase-II)"), "Infosys (Campus Hiring)")
        self.assertEqual(normalize_parent_company("Pickyourtrail (Phase-II)"), "Pickyourtrail")
        
        # Unrelated companies must never be merged
        self.assertEqual(normalize_parent_company("Pod.AI (Josh Technology)"), "Pod.AI (Josh Technology)")
        self.assertEqual(normalize_parent_company("Infosys HackWithInfy"), "Infosys HackWithInfy")
        self.assertEqual(normalize_parent_company("NTF Group"), "NTF Group")

        # Package stripping
        self.assertEqual(strip_package_suffix("Celebal Technologies (Phase-II) (7 LPA)"), "Celebal Technologies (Phase-II)")
        self.assertEqual(strip_package_suffix("Infosys (Campus Hiring) (Phase-II) (3.6 LPA)"), "Infosys (Campus Hiring) (Phase-II)")
        self.assertEqual(strip_package_suffix("Alois Solutions (2.58 LPA)"), "Alois Solutions")
        self.assertEqual(strip_package_suffix("Key2Source INC ()"), "Key2Source INC")
        self.assertEqual(strip_package_suffix("BIMQP (3 LPA to 4.2 LPA)"), "BIMQP")

    def test_02_metrics_and_blank_preservation(self):
        """Verify that blank Excel cells remain None, not converted to 0."""
        self.assertIsNone(clean_serial(None))
        self.assertIsNone(clean_serial(""))
        self.assertEqual(clean_serial(1), 1)
        self.assertEqual(clean_serial(1.0), 1)
        self.assertEqual(clean_serial("#"), "#")

        self.assertIsNone(clean_metric(None))
        self.assertIsNone(clean_metric(""))
        self.assertEqual(clean_metric(0), 0)
        self.assertEqual(clean_metric(0.0), 0)
        self.assertEqual(clean_metric(2), 2)
        self.assertEqual(clean_metric("NA"), "NA")
        self.assertEqual(clean_metric("R/A"), "R/A")

        # Aggregation
        self.assertIsNone(aggregate_metric([None, None]))
        self.assertEqual(aggregate_metric([0, 0]), 0)
        self.assertEqual(aggregate_metric([2, 11]), 13)
        self.assertEqual(aggregate_metric([None, 2, None]), 2)
        self.assertEqual(aggregate_metric(["NA", "NA"]), "NA")

    def test_03_drive_counts_and_parent_groups_audit(self):
        """Verify 162 drive entries, 105 held drives (numeric S.No.), 87 held companies, and 137 listed parent companies."""
        data = load_pce_excel_companies()
        companies = data["companies"]
        stats = data["stats"]

        # Listed & Held parent company counts
        self.assertEqual(len(companies), 137)
        self.assertEqual(stats["total_companies"], 137)
        self.assertEqual(stats["listed_companies"], 137)
        self.assertEqual(stats["held_companies"], 87)

        # Drive counts (excluding 5 summary rows)
        self.assertEqual(stats["total_drives"], 162)
        self.assertEqual(stats["held_drives"], 105)
        all_drives = [d for c in companies for d in c["drive_entries"]]
        self.assertEqual(len(all_drives), 162)

        # Numeric S.No count (105 held placement drives)
        numeric_sno_drives = [d for d in all_drives if isinstance(d["serial_no"], (int, float)) and not isinstance(d["serial_no"], bool)]
        self.assertEqual(len(numeric_sno_drives), 105)

        # Blank S.No count (57 pending / listed drives)
        blank_sno_drives = [d for d in all_drives if d["serial_no"] is None]
        self.assertEqual(len(blank_sno_drives), 57)

        # Distinct exact company name labels
        distinct_names = {d["company_name"] for d in all_drives}
        self.assertEqual(len(distinct_names), 161)

        # PCE selections metrics
        self.assertEqual(stats["total_pce_selections"], 193)
        self.assertEqual(stats["drives_with_pce_selections"], 40)
        self.assertEqual(stats["companies_with_pce_selections"], 33)

    def test_04_excel_column_mapping_index_16_for_pce(self):
        """Verify PCE selected counts strictly use Excel Column Q (Index 16)."""
        data = load_pce_excel_companies()
        companies_by_name = {c["company_name"].casefold(): c for c in data["companies"]}

        # Infosys HackWithInfy (Row 6)
        infosys_hw = companies_by_name["infosys hackwithinfy"]
        d6 = infosys_hw["drive_entries"][0]
        self.assertEqual(d6["excel_row"], 6)
        self.assertEqual(d6["pce_placed"], 0)  # Column Q is 0
        self.assertEqual(d6["total_selections_placements"], 4)  # Column P is 4
        self.assertEqual(d6["pg_jiet_placed"], 4)  # Column P is 4
        self.assertEqual(d6["piet_placed"], 2)  # Column R is 2
        self.assertEqual(d6["pu_placed"], 2)  # Column S is 2
        self.assertEqual(d6["jiet_placed"], 0)  # Column T is 0

        # Celebal Technologies (Parent contains 6 drives: rows 15, 17, 23, 24, 151, 194)
        celebal = companies_by_name["celebal technologies"]
        self.assertEqual(celebal["drive_count"], 6)
        self.assertEqual(celebal["held_drive_count"], 5)
        d15 = next(d for d in celebal["drive_entries"] if d["excel_row"] == 15)
        # Row 15 has 2 profiles: Row 15 (DS) and Row 16 (DE)
        # Row 15: PCE=2, Row 16: PCE=2 -> Total drive PCE=4
        self.assertEqual(d15["pce_placed"], 4)
        self.assertEqual(len(d15["job_profiles"]), 2)
        p15_1 = d15["job_profiles"][0]
        self.assertEqual(p15_1["job_profile"], "Data Science (DS)")
        self.assertEqual(p15_1["pce_placed"], 2)  # Column Q
        self.assertEqual(p15_1["pg_jiet_placed"], 5)  # Column P
        self.assertEqual(p15_1["total_selections_placements"], 5)  # Column P
        self.assertEqual(p15_1["piet_placed"], 2)  # Column R
        self.assertEqual(p15_1["pu_placed"], 0)  # Column S
        self.assertEqual(p15_1["jiet_placed"], 1)  # Column T

        p15_2 = d15["job_profiles"][1]
        self.assertEqual(p15_2["job_profile"], "Data Engineering (DE)")
        self.assertEqual(p15_2["pce_placed"], 2)  # Column Q
        self.assertEqual(p15_2["pg_jiet_placed"], 16)  # Column P
        self.assertEqual(p15_2["total_selections_placements"], 16)  # Column P
        self.assertEqual(p15_2["piet_placed"], 11)  # Column R
        self.assertEqual(p15_2["pu_placed"], 3)  # Column S
        self.assertEqual(p15_2["jiet_placed"], 0)  # Column T

    def test_05_blank_serial_and_metrics_remain_blank(self):
        """Verify blank serial numbers and blank metrics stay None in response."""
        data = load_pce_excel_companies()
        companies_by_name = {c["company_name"].casefold(): c for c in data["companies"]}

        # NTF Group (Rows 192 and 248)
        ntf = companies_by_name["ntf group"]
        self.assertEqual(ntf["drive_count"], 2)
        d192 = next(d for d in ntf["drive_entries"] if d["excel_row"] == 192)
        self.assertIsNone(d192["serial_no"])
        self.assertIsNone(d192["pce_placed"])
        self.assertIsNone(d192["total_selections_placements"])
        self.assertIsNone(d192["jiet_placed"])

    def test_06_student_matching_totals_and_unmatched_reporting(self):
        """Verify PCE student matching: 188 students, 194 selections (188 matched, 6 unmatched)."""
        data = load_pce_excel_companies()
        stats = data["stats"]
        self.assertEqual(stats["total_pce_students"], 188)
        self.assertEqual(stats["matched_student_placements"], 188)
        self.assertEqual(stats["unmatched_student_placements_count"], 6)

        unmatched = data["unmatched_student_placements"]
        self.assertEqual(len(unmatched), 6)
        
        # Check that the 6 unmatched are 4 Celebal Technology and 2 Precision Design and Engineering
        celebal_unmatched = [u for u in unmatched if "celebal" in u["excel_company_value"].lower()]
        pde_unmatched = [u for u in unmatched if "precision" in u["excel_company_value"].lower()]
        self.assertEqual(len(celebal_unmatched), 4)
        self.assertEqual(len(pde_unmatched), 2)

    def test_07_api_admin_companies(self):
        """Test GET /api/admin/companies endpoint."""
        self.login_admin()
        res = self.client.get("/api/admin/companies")
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["success"])
        data = body["data"]
        self.assertEqual(len(data["companies"]), 137)
        self.assertEqual(data["stats"]["total_companies"], 137)
        self.assertEqual(data["stats"]["listed_companies"], 137)
        self.assertEqual(data["stats"]["held_companies"], 87)
        self.assertEqual(data["stats"]["total_drives"], 162)
        self.assertEqual(data["stats"]["held_drives"], 105)
        self.assertEqual(data["stats"]["companies_with_drives"], 87)

    def test_08_api_admin_company_detail(self):
        """Test GET /api/admin/companies/<company_name> endpoint."""
        self.login_admin()
        # Query parent company name
        res = self.client.get("/api/admin/companies/Celebal%20Technologies")
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["success"])
        d = body["data"]
        self.assertEqual(d["company"]["company_name"], "Celebal Technologies")
        self.assertEqual(d["stats"]["total_drives"], 6)
        self.assertEqual(len(d["drives"]), 6)
        # Students in Celebal Technologies (4 students with exact/normalized match)
        self.assertEqual(len(d["students"]), 4)

        # Query by phase name
        res_phase = self.client.get("/api/admin/companies/Celebal%20Technologies%20(Phase-II)")
        self.assertEqual(res_phase.status_code, 200)
        self.assertEqual(res_phase.get_json()["data"]["company"]["company_name"], "Celebal Technologies")

    def test_09_api_admin_placement_drives(self):
        """Test GET /api/admin/placement-drives endpoint."""
        self.login_admin()
        res = self.client.get("/api/admin/placement-drives")
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["success"])
        drives = body["data"]["drives"]
        self.assertEqual(len(drives), 162)
        self.assertEqual(body["data"]["stats"]["total_drives"], 162)


if __name__ == "__main__":
    unittest.main()
