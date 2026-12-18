"""Isolated permission and lifecycle tests for PCE Tutor assignments."""
import os
import secrets
import unittest
from contextlib import nullcontext
from unittest.mock import patch

os.environ.setdefault("CAMPUS_SECRET_KEY", secrets.token_urlsafe(32))

from app import app
from routes.mentor_assignments import _find_assignable_tutor


class MentorAssignmentTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def login(self, role, user_id="staff-1"):
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = user_id
            sess["role_name"] = role

    def admin_scope(self):
        return {"campus_id": "pce"}

    def scope_patches(self, role="ADMIN", access=None):
        return (
            patch("routes.mentor_assignments.resolve_pce_campus_id", return_value="pce"),
            patch("routes.mentor_assignments.pce_user_access", return_value=access or self.admin_scope()),
        )

    def test_admin_assigns_pce_student_to_scoped_tutor(self):
        self.login("ADMIN")
        patches = self.scope_patches()
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.mentor_assignments.fetch_one", side_effect=[
                 {"student_id": "student-1", "course_id": "course-1", "branch_id": "branch-1"},
                 {"faculty_id": "faculty-1", "user_id": "tutor-user"},
             ]), \
             patch("routes.mentor_assignments.fetch_all", return_value=[]) as assigned, \
             patch("routes.mentor_assignments.execute_query", return_value={"rowcount": 1}) as write:
            response = self.client.post("/api/mentor-assignments", json={"student_id": "student-1", "tutor_faculty_id": "faculty-1"})
        self.assertEqual(response.status_code, 201)
        self.assertIn("INSERT INTO tutor_mentees", write.call_args.args[0])
        self.assertEqual(assigned.call_args.args[1], ("student-1",))

    def test_hod_cannot_assign_student_outside_branch_course_scope(self):
        self.login("HOD")
        access = {"campus_id": "pce", "assignments": [{"campus_id": "pce", "branch_id": "branch-allowed", "course_id": "course-1"}]}
        patches = self.scope_patches("HOD", access)
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.mentor_assignments.fetch_one", return_value=None), \
             patch("routes.mentor_assignments.execute_query") as write:
            response = self.client.post("/api/mentor-assignments", json={"student_id": "student-outside", "tutor_faculty_id": "faculty-1"})
        self.assertEqual(response.status_code, 404)
        write.assert_not_called()

    def test_tutor_lookup_requires_active_pce_role_and_exact_branch_course(self):
        with patch("routes.mentor_assignments.fetch_one", return_value=None) as query:
            _find_assignable_tutor("faculty-1", "pce", "course-1", "branch-1")
        sql, params = query.call_args.args
        self.assertIn("f.campus_id = %s", sql)
        self.assertIn("u.campus_id = f.campus_id", sql)
        self.assertIn("f.faculty_type = 'TUTOR'", sql)
        self.assertIn("f.status = 'ACTIVE'", sql)
        self.assertIn("u.account_status = 'ACTIVE'", sql)
        self.assertIn("usa.course_id = %s AND usa.branch_id = %s", sql)
        self.assertEqual(params, ("faculty-1", "pce", "pce", "course-1", "branch-1", "branch-1", "course-1", "pce"))

    def test_assign_rejects_duplicate_assignment(self):
        self.login("ADMIN")
        patches = self.scope_patches()
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.mentor_assignments.fetch_one", side_effect=[
                 {"student_id": "student-1", "course_id": "course-1", "branch_id": "branch-1"},
                 {"faculty_id": "faculty-1", "user_id": "tutor-user"},
             ]), \
             patch("routes.mentor_assignments.fetch_all", return_value=[{"faculty_id": "faculty-1"}]), \
             patch("routes.mentor_assignments.execute_query") as write:
            response = self.client.post("/api/mentor-assignments", json={"student_id": "student-1", "tutor_faculty_id": "faculty-1"})
        self.assertEqual(response.status_code, 409)
        write.assert_not_called()

    def test_reassignment_replaces_current_assignment_atomically(self):
        self.login("ADMIN")
        patches = self.scope_patches()
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.mentor_assignments.fetch_one", side_effect=[
                 {"student_id": "student-1", "course_id": "course-1", "branch_id": "branch-1"},
                 {"faculty_id": "faculty-2", "user_id": "tutor-user-2"},
             ]), \
             patch("routes.mentor_assignments.fetch_all", return_value=[{"faculty_id": "faculty-1", "campus_id": "pce", "faculty_type": "TUTOR"}]), \
             patch("routes.mentor_assignments.execute_query", return_value={"rowcount": 1}) as write:
            response = self.client.put("/api/mentor-assignments/student-1", json={"tutor_faculty_id": "faculty-2"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(write.call_count, 2)
        self.assertIn("DELETE FROM tutor_mentees", write.call_args_list[0].args[0])
        self.assertIn("INSERT INTO tutor_mentees", write.call_args_list[1].args[0])

    def test_reassignment_refuses_ambiguous_existing_multiple_assignments(self):
        self.login("ADMIN")
        patches = self.scope_patches()
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.mentor_assignments.fetch_one", side_effect=[
                 {"student_id": "student-1", "course_id": "course-1", "branch_id": "branch-1"},
                 {"faculty_id": "faculty-2", "user_id": "tutor-user-2"},
             ]), \
             patch("routes.mentor_assignments.fetch_all", return_value=[
                 {"faculty_id": "faculty-1", "campus_id": "pce", "faculty_type": "TUTOR"},
                 {"faculty_id": "faculty-3", "campus_id": "pce", "faculty_type": "TUTOR"},
             ]), \
             patch("routes.mentor_assignments.execute_query") as write:
            response = self.client.put("/api/mentor-assignments/student-1", json={"tutor_faculty_id": "faculty-2"})
        self.assertEqual(response.status_code, 409)
        write.assert_not_called()

    def test_remove_assignment_requires_pce_student_and_pce_tutor_pair(self):
        self.login("HOD")
        access = {"campus_id": "pce", "assignments": [{"campus_id": "pce", "branch_id": "branch-1", "course_id": "course-1"}]}
        patches = self.scope_patches("HOD", access)
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.transaction", side_effect=lambda: nullcontext()), \
             patch("routes.mentor_assignments.fetch_one", side_effect=[
                 {"student_id": "student-1", "course_id": "course-1", "branch_id": "branch-1"},
                 {"faculty_id": "faculty-1"},
             ]), \
             patch("routes.mentor_assignments.execute_query", return_value={"rowcount": 1}) as write:
            response = self.client.delete("/api/mentor-assignments/student-1/faculty-1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("DELETE FROM tutor_mentees", write.call_args.args[0])

    def test_wrong_role_cannot_access_assignment_endpoints(self):
        self.login("TUTOR", "tutor-user")
        with patch("routes.mentor_assignments.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.mentor_assignments.pce_user_access") as access, \
             patch("routes.mentor_assignments.execute_query") as write:
            response = self.client.post("/api/mentor-assignments", json={"student_id": "student-1", "tutor_faculty_id": "faculty-1"})
        self.assertEqual(response.status_code, 403)
        access.assert_not_called()
        write.assert_not_called()

    def test_tutor_direct_profile_api_denies_unassigned_student(self):
        self.login("TUTOR", "tutor-user")
        with patch("routes.tutor.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.tutor.pce_user_access", return_value={"campus_id": "pce", "mentee_ids": ["assigned-student"]}), \
             patch("routes.tutor.is_student_assigned_to_tutor", return_value=False), \
             patch("routes.tutor.fetch_one") as profile:
            response = self.client.get("/api/tutor/students/unassigned-student")
        self.assertEqual(response.status_code, 403)
        profile.assert_not_called()

    def test_admin_and_hod_assignment_pages_require_matching_roles(self):
        self.login("ADMIN")
        with patch("routes.mentor_assignments.resolve_pce_campus_id", return_value="pce"), \
             patch("routes.mentor_assignments.pce_user_access", return_value=self.admin_scope()), \
             patch("routes.mentor_assignments.fetch_one", return_value={"username": "admin"}):
            allowed = self.client.get("/admin/tutor-assignments")
            denied = self.client.get("/hod/tutor-assignments")
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 403)

    def test_assignment_directory_applies_search_filters_and_pagination(self):
        self.login("ADMIN")
        patches = self.scope_patches()
        query_calls = []
        def rows(sql, params=()):
            query_calls.append((sql, params))
            if "SELECT s.student_id" in sql:
                return [{"student_id": "student-1", "assignment_count": 1}]
            return []
        with patches[0], patches[1], \
             patch("routes.mentor_assignments.fetch_one", return_value={"total": 245}), \
             patch("routes.mentor_assignments.fetch_all", side_effect=rows):
            response = self.client.get("/api/mentor-assignments?search=ABC&course_id=course-1&branch_id=branch-1&tutor_id=faculty-1&status=ASSIGNED&page=2")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["page"], 2)
        self.assertEqual(body["total"], 245)
        student_sql, student_params = query_calls[0]
        self.assertIn("s.campus_id = %s", student_sql)
        self.assertIn("s.registration_no LIKE %s", student_sql)
        self.assertIn("s.course_id = %s", student_sql)
        self.assertIn("s.branch_id = %s", student_sql)
        self.assertIn("assigned.faculty_id = %s", student_sql)
        self.assertEqual(student_params[-2:], (100, 100))


if __name__ == "__main__":
    unittest.main()
