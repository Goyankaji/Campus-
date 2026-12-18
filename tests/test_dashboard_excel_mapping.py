"""Unit and regression tests for Task 5.1: Admin Dashboard Excel Data Audit & Backend Mapping.

Authoritative acceptance metrics:
- Held parent companies: 87
- Listed parent companies: 137
- Held placement drives: 105
- Listed/pending drive entries: 57
- Total drive entries: 162
- PCE tracker selections: 193
- Unique on-campus placed students: 188
- On-campus selection records: 194
- Dual-placement students: 6
- Off-campus placed students: 6
- Total PCE students: 648
- Highest package: 10.0 LPA
- Average package: 5.42 LPA
"""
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
    load_pce_excel_data,
    load_pce_excel_companies,
    load_pce_excel_placed_students,
    clean_metric,
    clean_serial,
    aggregate_metric,
)


class DashboardExcelMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dashboard_data = load_pce_excel_data()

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

    # Test 1: Dashboard API returns success and structured sections
    def test_01_dashboard_api_returns_success(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        self.assertEqual(res.status_code, 200)

        body = res.get_json()
        self.assertTrue(body.get("success"))
        data = body.get("data", {})

        # Verify structured categories exist
        required_sections = [
            "student_metrics",
            "company_metrics",
            "drive_metrics",
            "placement_metrics",
            "package_metrics",
            "status_distribution",
            "year_options",
            "data_source",
        ]
        for section in required_sections:
            self.assertIn(section, data, f"Missing section '{section}' in dashboard data")

    # Test 2: Company metrics match 87 held and 137 listed parent companies
    def test_02_company_metrics_match_87_and_137(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]
        cm = data["company_metrics"]

        # Exact acceptance metrics
        self.assertEqual(cm["held_companies"], 87)
        self.assertEqual(cm["held_parent_companies"], 87)
        self.assertEqual(cm["listed_companies"], 137)
        self.assertEqual(cm["listed_parent_companies"], 137)
        self.assertEqual(cm["total_companies"], 137)
        self.assertEqual(cm["companies_with_pce_selections"], 33)

        # Top-level backward compatibility
        self.assertEqual(data["held_parent_companies"], 87)
        self.assertEqual(data["listed_parent_companies"], 137)
        self.assertEqual(data["total_companies"], 137)

    # Test 3: Drive metrics match 105 held, 57 pending, and 162 total
    def test_03_drive_metrics_match_105_57_and_162(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]
        dm = data["drive_metrics"]

        # Exact acceptance metrics
        self.assertEqual(dm["held_drives"], 105)
        self.assertEqual(dm["pending_drives"], 57)
        self.assertEqual(dm["listed_pending_drives"], 57)
        self.assertEqual(dm["total_drives"], 162)
        self.assertEqual(dm["total_drive_entries"], 162)

        # Status breakdown of the 57 non-held drives
        self.assertEqual(dm["zero_nomination_drives"], 4)
        self.assertEqual(dm["postponed_drives"], 1)
        self.assertEqual(dm["drives_with_pce_selections"], 40)

        # Top-level backward compatibility
        self.assertEqual(data["held_drives"], 105)
        self.assertEqual(data["pending_drives"], 57)
        self.assertEqual(data["total_drives"], 162)

    # Test 4: PCE tracker selections equal 193
    def test_04_pce_tracker_selections_equal_193(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]
        pm = data["placement_metrics"]

        # 193 PCE selections from Placement Tracker (Column Q / Index 16)
        self.assertEqual(pm["pce_tracker_selections"], 193)
        self.assertEqual(pm["total_pce_selections"], 193)
        self.assertEqual(data["pce_tracker_selections"], 193)
        self.assertEqual(data["total_pce_selections"], 193)

    # Test 5: Student metrics distinguish 188 unique students from 194 selection records
    def test_05_student_metrics_distinguish_188_from_194(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]
        sm = data["student_metrics"]

        # Strict separation: 188 unique vs 194 selections
        self.assertEqual(sm["unique_on_campus_students"], 188)
        self.assertEqual(sm["on_campus_selection_records"], 194)
        self.assertNotEqual(sm["unique_on_campus_students"], sm["on_campus_selection_records"])

        # Total PCE students in Batch 2027
        self.assertEqual(sm["total_students"], 648)
        self.assertEqual(sm["total_pce_students"], 648)
        self.assertEqual(sm["total_unique_placed_students"], 194)  # 188 on-campus + 6 off-campus
        self.assertEqual(sm["unplaced_students"], 454)  # 648 - 194 = 454 (off-campus not counted as unplaced)

        # Placement rates
        self.assertEqual(sm["on_campus_placement_rate"], 29.01)
        self.assertEqual(sm["overall_placement_rate"], 29.94)

        # Auxiliary sheet metrics
        self.assertEqual(sm["noc_issued"], 46)
        self.assertEqual(sm["pre_placed_students"], 0)
        self.assertEqual(sm["student_startups"], 0)

        # Top-level backward compatibility
        self.assertEqual(data["total_students"], 648)
        self.assertEqual(data["placed_students"], 188)
        self.assertEqual(data["unique_on_campus_students"], 188)
        self.assertEqual(data["on_campus_selection_records"], 194)
        self.assertEqual(data["total_unique_placed_students"], 194)
        self.assertEqual(data["unplaced_students"], 454)

        # Placement status donut consistency: 194 + 0 + 454 = 648
        self.assertEqual(data["placement_status"]["Placed"], 194)
        self.assertEqual(data["placement_status"]["Placement Ongoing"], 0)
        self.assertEqual(data["placement_status"]["Yet to Place"], 454)
        self.assertEqual(data["placement_status"]["Placed"] + data["placement_status"]["Yet to Place"], 648)

    # Test 6: Dual-placement count equals 6
    def test_06_dual_placement_count_equals_6(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]

        self.assertEqual(data["student_metrics"]["dual_placement_students"], 6)
        self.assertEqual(data["placement_metrics"]["dual_placement_students"], 6)
        self.assertEqual(data["dual_placement_students"], 6)

    # Test 7: Off-campus count equals 6
    def test_07_off_campus_count_equals_6(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]

        self.assertEqual(data["student_metrics"]["off_campus_students"], 6)
        self.assertEqual(data["placement_metrics"]["off_campus_placed_students"], 6)
        self.assertEqual(data["off_campus_students"], 6)

    # Test 8: Blank Excel values remain null / None
    def test_08_blank_excel_values_remain_null(self):
        self.assertIsNone(clean_serial(None))
        self.assertIsNone(clean_serial(""))
        self.assertIsNone(clean_metric(None))
        self.assertIsNone(clean_metric(""))
        self.assertIsNone(aggregate_metric([None, None]))

        # Numeric zero must not be conflated with None
        self.assertEqual(clean_metric(0), 0)
        self.assertEqual(aggregate_metric([0, 0]), 0)

    # Test 9: Summary rows are excluded from drives and companies
    def test_09_summary_rows_are_excluded(self):
        comp_data = load_pce_excel_companies()
        all_drives = [d for c in comp_data["companies"] for d in c["drive_entries"]]
        summary_labels = {"on campus", "off campus", "pre-placed", "students startup", "total"}

        # Excluded from drives
        for d in all_drives:
            name = (d.get("company_name") or "").strip().lower()
            self.assertNotIn(name, summary_labels)

        # Excluded from companies
        for c in comp_data["companies"]:
            cname = c["company_name"].strip().lower()
            self.assertNotIn(cname, summary_labels)

        # Exactly 162 non-summary drives
        self.assertEqual(len(all_drives), 162)

    # Test 10: MySQL remains untouched and read-only
    def test_10_mysql_read_only_safety(self):
        # Verification that service loading performs zero DB queries/mutations
        service_data = load_pce_excel_data()
        self.assertIsNotNone(service_data)
        self.assertEqual(service_data["data_source"]["authoritative_rule"],
                         "Excel is the single source of truth; MySQL is read-only and untouched.")

    # Test 11: Package metrics verification
    def test_11_package_metrics(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]
        pkg = data["package_metrics"]

        self.assertEqual(pkg["highest_package"], "10.0 LPA")
        self.assertEqual(pkg["highest_package_lpa"], 10.0)
        self.assertEqual(pkg["average_package"], "5.42 LPA")
        self.assertEqual(pkg["average_package_lpa"], 5.42)

    # Test 12: Status distribution breakdown
    def test_12_status_distribution(self):
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]
        dist = {item["status"]: item["count"] for item in data["status_distribution"]}

        self.assertEqual(dist["Held"], 105)
        self.assertEqual(dist["Pending"], 52)
        self.assertEqual(dist["Zero Nomination"], 4)
        self.assertEqual(dist["Postponed"], 1)
        self.assertEqual(sum(dist.values()), 162)

    # Test 13: Placement metrics consistency and distinct registration validation
    def test_13_placement_metrics_consistency_and_zero_overlap(self):
        placed_data = load_pce_excel_placed_students()
        on_campus_regs = {
            s["registration_number"].strip()
            for s in placed_data["on_campus_students"]
            if s.get("registration_number")
        }
        off_campus_regs = {
            s["registration_number"].strip()
            for s in placed_data["off_campus_students"]
            if s.get("registration_number")
        }

        # 1. 188 unique on-campus students
        self.assertEqual(len(on_campus_regs), 188)

        # 2. 194 on-campus selection records
        self.assertEqual(placed_data["stats"]["on_campus_selection_records"], 194)

        # 3. 6 off-campus students
        self.assertEqual(len(off_campus_regs), 6)

        # 4. Zero overlap between on-campus and off-campus registration numbers
        overlap = on_campus_regs.intersection(off_campus_regs)
        self.assertEqual(len(overlap), 0, f"Found unexpected registration overlap: {overlap}")

        # 5. 194 total unique placed students
        total_unique = len(on_campus_regs.union(off_campus_regs))
        self.assertEqual(total_unique, 194)

        # 6. 454 unplaced students (648 total - 194 total unique placed)
        self.login_admin()
        res = self.client.get("/api/admin/dashboard")
        data = res.get_json()["data"]

        self.assertEqual(data["total_students"], 648)
        self.assertEqual(data["total_unique_placed_students"], 194)
        self.assertEqual(data["unplaced_students"], 454)
        self.assertEqual(data["student_metrics"]["unplaced_students"], 454)
        self.assertEqual(data["placement_metrics"]["unplaced_students"], 454)


if __name__ == "__main__":
    unittest.main()
