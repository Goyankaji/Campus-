"""Performance and batching regression tests across role modules."""
import gzip
import json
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
from database.db_helper import fetch_one
from services.pce_excel_source import (
    _load_hod_excel_department_data_cached,
    invalidate_excel_caches,
    load_hod_excel_department_data,
)


class PerformanceOptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.users = {}
        for role_name in ("ADMIN", "TPO", "HIGHER_AUTHORITY", "HOD", "STUDENT"):
            cls.users[role_name] = fetch_one(
                """
                SELECT u.*, r.role_name
                FROM users u
                JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
                WHERE UPPER(r.role_name) = %s
                LIMIT 1
                """,
                (role_name,),
            )

    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True

    def _login(self, role_name):
        u = self.users[role_name]
        self.assertIsNotNone(u, f"No test user found for {role_name}")
        with self.client.session_transaction() as sess:
            sess.clear()
            sess.update({
                "user_id": u["user_id"],
                "campus_id": u.get("campus_id") or 1,
                "username": u["username"],
                "email": u.get("email"),
                "role_id": u["role_id"],
                "role_name": u["role_name"],
                "must_change_password": False,
            })

    def test_student_placements_batches_eligibility_queries_without_n_plus_1(self):
        import routes.student as rs

        self._login("STUDENT")
        orig_fa = rs.fetch_all
        calls = []

        def counted_fa(q, p=None):
            calls.append(q)
            return orig_fa(q, p)

        rs.fetch_all = counted_fa
        try:
            resp = self.client.get("/api/student/placements?status=ALL")
        finally:
            rs.fetch_all = orig_fa

        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["success"])
        self.assertGreater(len(body["data"]), 50)
        self.assertLessEqual(len(calls), 6, f"Expected batched queries, got {len(calls)}")

    def test_admin_pre_placed_endpoint_recovers_and_returns_200(self):
        self._login("ADMIN")
        resp = self.client.get("/api/admin/pre-placed")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["success"])
        self.assertIsInstance(body["data"], list)

    def test_gzip_compression_shrinks_large_json_when_requested(self):
        self._login("ADMIN")
        raw_resp = self.client.get("/api/admin/placement-overview")
        self.assertEqual(raw_resp.status_code, 200)
        self.assertNotIn("Content-Encoding", raw_resp.headers)

        gz_resp = self.client.get(
            "/api/admin/placement-overview",
            headers={"Accept-Encoding": "gzip, deflate"},
        )
        self.assertEqual(gz_resp.status_code, 200)
        self.assertEqual(gz_resp.headers.get("Content-Encoding"), "gzip")
        self.assertLess(len(gz_resp.data), len(raw_resp.data) * 0.35)
        parsed = json.loads(gzip.decompress(gz_resp.data).decode("utf-8"))
        self.assertTrue(parsed["success"])

    def test_hod_excel_loader_is_cached_and_cleared_on_invalidation(self):
        invalidate_excel_caches()
        info_before = _load_hod_excel_department_data_cached.cache_info()
        self.assertEqual(info_before.currsize, 0)

        first = load_hod_excel_department_data(["CS"])
        second = load_hod_excel_department_data(["CS"])
        info_after = _load_hod_excel_department_data_cached.cache_info()
        self.assertGreaterEqual(info_after.hits, 1)
        self.assertEqual(first["placed_students"], second["placed_students"])

        invalidate_excel_caches()
        self.assertEqual(_load_hod_excel_department_data_cached.cache_info().currsize, 0)

    def test_tpo_authority_hod_endpoints_return_200(self):
        for role_name, path in (
            ("TPO", "/api/tpo/dashboard-stats"),
            ("TPO", "/api/tpo/companies"),
            ("TPO", "/api/tpo/reports/company"),
            ("TPO", "/api/tpo/reports/drive"),
            ("HIGHER_AUTHORITY", "/api/authority/placement-pipeline"),
            ("HOD", "/api/hod/dashboard-stats"),
            ("HOD", "/api/hod/placement-overview"),
        ):
            self._login(role_name)
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"{role_name} {path} returned {resp.status_code}")
            self.assertTrue(resp.get_json().get("success"))

    def test_html_responses_inject_prepaint_theme_script_in_head(self):
        self._login("ADMIN")
        resp = self.client.get("/admin/dashboard")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        head_idx = html.lower().find("<head")
        prepaint_idx = html.find("campus-prepaint-css")
        body_idx = html.lower().find("<body")
        self.assertNotEqual(head_idx, -1)
        self.assertNotEqual(prepaint_idx, -1)
        self.assertNotEqual(body_idx, -1)
        self.assertLess(head_idx, prepaint_idx)
        self.assertLess(prepaint_idx, body_idx)


if __name__ == "__main__":
    unittest.main()
