"""PCE-scoped Tutor to student assignment management."""
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, render_template, request, session

from database.db_helper import execute_query, fetch_all, fetch_one, transaction
from routes.pce_scope import pce_user_access, resolve_pce_campus_id


mentor_assignments_bp = Blueprint("mentor_assignments", __name__)


def _assignment_scope():
    role = str(session.get("role_name") or "").upper().replace(" ", "_")
    user_id = session.get("user_id")
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return None, (jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503)
    if role not in ("ADMIN", "HOD") or not user_id:
        return None, (jsonify({"success": False, "message": "Admin or HOD access is required"}), 403)
    access = pce_user_access(role, user_id)
    if not access or access.get("campus_id") != campus_id:
        return None, (jsonify({"success": False, "message": "PCE assignment scope is unavailable"}), 403)
    scopes = []
    if role == "HOD":
        scopes = [
            item for item in (access.get("assignments") or [])
            if item.get("campus_id") == campus_id and item.get("branch_id")
        ]
        if not scopes:
            return None, (jsonify({"success": False, "message": "HOD branch scope is unavailable"}), 403)
    return {"role": role, "user_id": user_id, "campus_id": campus_id, "scopes": scopes}, None


def _student_scope_sql(scope, requested_course=None, requested_branch=None):
    clauses = ["s.campus_id = %s", "c.campus_id = s.campus_id", "b.course_id = s.course_id"]
    params = [scope["campus_id"]]
    if scope["role"] == "HOD":
        limited = []
        for item in scope["scopes"]:
            part = ["s.branch_id = %s"]
            part_params = [item["branch_id"]]
            if item.get("course_id"):
                part.append("s.course_id = %s")
                part_params.append(item["course_id"])
            limited.append("(" + " AND ".join(part) + ")")
            params.extend(part_params)
        clauses.append("(" + " OR ".join(limited) + ")")
    if requested_course:
        clauses.append("s.course_id = %s")
        params.append(requested_course)
    if requested_branch:
        clauses.append("s.branch_id = %s")
        params.append(requested_branch)
    return " AND ".join(clauses), params


def _find_assignable_tutor(faculty_id, campus_id, course_id, branch_id):
    """Require an active PCE Tutor whose verified scope includes the student's branch."""
    return fetch_one("""
        SELECT f.faculty_id, f.user_id
        FROM faculty f
        JOIN users u ON u.user_id = f.user_id
        JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
        WHERE f.faculty_id = %s AND f.campus_id = %s
          AND u.campus_id = f.campus_id
          AND f.faculty_type = 'TUTOR' AND f.status = 'ACTIVE'
          AND u.account_status = 'ACTIVE' AND UPPER(r.role_name) = 'TUTOR'
          AND (
              EXISTS (
                  SELECT 1 FROM user_scope_assignments usa
                  WHERE usa.user_id = f.user_id AND usa.scope_type = 'BRANCH'
                    AND usa.campus_id = %s AND usa.course_id = %s AND usa.branch_id = %s
              )
              OR (
                  NOT EXISTS (
                      SELECT 1 FROM user_scope_assignments usa0
                      WHERE usa0.user_id = f.user_id AND usa0.scope_type = 'BRANCH'
                  )
                  AND EXISTS (
                      SELECT 1 FROM faculty_branch_scope fbs
                      JOIN branches b ON b.branch_id = fbs.branch_id
                      JOIN courses c ON c.course_id = b.course_id
                      WHERE fbs.faculty_id = f.faculty_id AND b.branch_id = %s
                        AND b.course_id = %s AND c.campus_id = %s
                        AND b.status = 'ACTIVE' AND c.status = 'ACTIVE'
                  )
              )
          )
        LIMIT 1
    """, (faculty_id, campus_id, campus_id, course_id, branch_id,
          branch_id, course_id, campus_id))


def _load_assignment_page(scope):
    search = request.args.get("search", "").strip()
    course_id = request.args.get("course_id", "").strip()
    branch_id = request.args.get("branch_id", "").strip()
    faculty_id = request.args.get("tutor_id", "").strip()
    status = request.args.get("status", "ALL").strip().upper()
    where, params = _student_scope_sql(scope, course_id or None, branch_id or None)
    if search:
        where += " AND (s.registration_no LIKE %s OR s.enrollment_no LIKE %s OR s.student_name LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s)"
        term = f"%{search}%"
        params.extend([term] * 5)
    if faculty_id:
        where += " AND assigned.faculty_id = %s"
        params.append(faculty_id)
    if status == "ASSIGNED":
        where += " AND COALESCE(assigned.assignment_count, 0) > 0"
    elif status == "UNASSIGNED":
        where += " AND COALESCE(assigned.assignment_count, 0) = 0"

    try:
        page = max(1, int(request.args.get("page", "1")))
    except (TypeError, ValueError):
        page = 1
    page_size = 100
    total = fetch_one(f"""
        SELECT COUNT(*) AS total
        FROM students s
        JOIN courses c ON c.course_id = s.course_id
        JOIN branches b ON b.branch_id = s.branch_id
        LEFT JOIN (
            SELECT student_id, COUNT(*) AS assignment_count, MIN(faculty_id) AS faculty_id
            FROM tutor_mentees GROUP BY student_id
        ) assigned ON assigned.student_id = s.student_id
        WHERE {where}
    """, tuple(params))

    students = fetch_all(f"""
        SELECT s.student_id, s.registration_no, s.enrollment_no,
               COALESCE(NULLIF(s.student_name, ''), CONCAT_WS(' ', s.first_name, s.last_name)) AS student_name,
               s.course_id, c.course_name, s.branch_id, b.branch_name, b.branch_code,
               COALESCE(assigned.assignment_count, 0) AS assignment_count,
               assigned.faculty_id AS tutor_faculty_id,
               tutor_user.username AS tutor_name
        FROM students s
        JOIN courses c ON c.course_id = s.course_id
        JOIN branches b ON b.branch_id = s.branch_id
        LEFT JOIN (
            SELECT student_id, COUNT(*) AS assignment_count, MIN(faculty_id) AS faculty_id
            FROM tutor_mentees GROUP BY student_id
        ) assigned ON assigned.student_id = s.student_id
        LEFT JOIN faculty tutor ON tutor.faculty_id = assigned.faculty_id
                               AND tutor.campus_id = s.campus_id
                               AND tutor.faculty_type = 'TUTOR'
        LEFT JOIN users tutor_user ON tutor_user.user_id = tutor.user_id
        WHERE {where}
        ORDER BY c.course_name, b.branch_name, student_name
        LIMIT %s OFFSET %s
    """, tuple(params + [page_size, (page - 1) * page_size]))

    tutors = fetch_all("""
        SELECT eligible.faculty_id, eligible.user_id, eligible.username,
               eligible.designation, eligible.course_id, eligible.course_name,
               eligible.branch_id, eligible.branch_name, eligible.branch_code
        FROM (
            SELECT f.faculty_id, f.user_id, u.username, f.designation,
                   c.course_id, c.course_name, b.branch_id, b.branch_name, b.branch_code
            FROM faculty f
            JOIN users u ON u.user_id = f.user_id
            JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
            JOIN user_scope_assignments usa ON usa.user_id = f.user_id AND usa.scope_type = 'BRANCH'
            JOIN branches b ON b.branch_id = usa.branch_id AND b.course_id = usa.course_id
            JOIN courses c ON c.course_id = b.course_id AND c.campus_id = usa.campus_id
            WHERE f.campus_id = %s AND u.campus_id = f.campus_id
              AND usa.campus_id = %s AND f.faculty_type = 'TUTOR'
              AND f.status = 'ACTIVE' AND u.account_status = 'ACTIVE' AND UPPER(r.role_name) = 'TUTOR'
              AND b.status = 'ACTIVE' AND c.status = 'ACTIVE'
            UNION
            SELECT f.faculty_id, f.user_id, u.username, f.designation,
                   c.course_id, c.course_name, b.branch_id, b.branch_name, b.branch_code
            FROM faculty f
            JOIN users u ON u.user_id = f.user_id
            JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
            JOIN faculty_branch_scope fbs ON fbs.faculty_id = f.faculty_id
            JOIN branches b ON b.branch_id = fbs.branch_id
            JOIN courses c ON c.course_id = b.course_id AND c.campus_id = f.campus_id
            WHERE f.campus_id = %s AND u.campus_id = f.campus_id AND f.faculty_type = 'TUTOR'
              AND f.status = 'ACTIVE' AND u.account_status = 'ACTIVE' AND UPPER(r.role_name) = 'TUTOR'
              AND b.status = 'ACTIVE' AND c.status = 'ACTIVE'
              AND NOT EXISTS (
                  SELECT 1 FROM user_scope_assignments usa0
                  WHERE usa0.user_id = f.user_id AND usa0.scope_type = 'BRANCH'
              )
        ) eligible
        ORDER BY eligible.username, eligible.course_name, eligible.branch_name
    """, (scope["campus_id"], scope["campus_id"], scope["campus_id"]))

    # HOD operators only see Tutors who can serve at least one of their exact scopes.
    if scope["role"] == "HOD":
        allowed_scopes = scope["scopes"]
        tutors = [
            t for t in tutors
            if any(
                a.get("branch_id") == t.get("branch_id")
                and (not a.get("course_id") or a.get("course_id") == t.get("course_id"))
                for a in allowed_scopes
            )
        ]
    courses = fetch_all("""
        SELECT course_id, course_name FROM courses
        WHERE campus_id = %s AND status = 'ACTIVE' ORDER BY course_name
    """, (scope["campus_id"],))
    branches = fetch_all("""
        SELECT b.branch_id, b.branch_name, b.branch_code, b.course_id
        FROM branches b JOIN courses c ON c.course_id = b.course_id
        WHERE c.campus_id = %s AND c.status = 'ACTIVE' AND b.status = 'ACTIVE'
        ORDER BY b.branch_name
    """, (scope["campus_id"],))
    if scope["role"] == "HOD":
        branches = [b for b in branches if any(
            a.get("branch_id") == b["branch_id"]
            and (not a.get("course_id") or a.get("course_id") == b["course_id"])
            for a in scope["scopes"]
        )]
        course_ids = {b["course_id"] for b in branches}
        courses = [c for c in courses if c["course_id"] in course_ids]
    return {
        "students": students, "tutors": tutors, "courses": courses, "branches": branches,
        "page": page, "page_size": page_size, "total": int((total or {}).get("total") or 0),
    }


@mentor_assignments_bp.route("/admin/tutor-assignments", methods=["GET"])
def admin_tutor_assignments_page():
    scope, error = _assignment_scope()
    if error:
        return error
    if scope["role"] != "ADMIN":
        return "Admin access required", 403
    return render_template("hod/tutor_assignments.html", user=fetch_one(
        "SELECT username, email FROM users WHERE user_id=%s", (scope["user_id"],)
    ), assignment_api="/api/mentor-assignments", assignment_page_url="/admin/tutor-assignments")


@mentor_assignments_bp.route("/hod/tutor-assignments", methods=["GET"])
def hod_tutor_assignments_page():
    scope, error = _assignment_scope()
    if error:
        return error
    if scope["role"] != "HOD":
        return "HOD access required", 403
    return render_template("hod/tutor_assignments.html", user=fetch_one(
        "SELECT username, email FROM users WHERE user_id=%s", (scope["user_id"],)
    ), assignment_api="/api/mentor-assignments", assignment_page_url="/hod/tutor-assignments")


@mentor_assignments_bp.route("/api/mentor-assignments", methods=["GET"])
def api_list_mentor_assignments():
    scope, error = _assignment_scope()
    if error:
        return error
    try:
        return jsonify({"success": True, **_load_assignment_page(scope)})
    except Exception:
        current_app.logger.exception("Unable to load PCE Tutor assignments")
        return jsonify({"success": False, "message": "Unable to load Tutor assignments"}), 500


def _validated_student_for_scope(student_id, scope):
    where, params = _student_scope_sql(scope)
    return fetch_one(f"""
        SELECT s.student_id, s.course_id, s.branch_id
        FROM students s
        JOIN courses c ON c.course_id = s.course_id
        JOIN branches b ON b.branch_id = s.branch_id
        WHERE s.student_id = %s AND {where}
        FOR UPDATE
    """, tuple([student_id] + params))


def _validate_assignment_payload(data, scope):
    student_id = str(data.get("student_id") or "").strip()
    faculty_id = str(data.get("tutor_faculty_id") or "").strip()
    if not student_id or not faculty_id:
        return None, (jsonify({"success": False, "message": "Student and Tutor are required."}), 400)
    student = _validated_student_for_scope(student_id, scope)
    if not student:
        return None, (jsonify({"success": False, "message": "Student not found in your PCE scope."}), 404)
    tutor = _find_assignable_tutor(
        faculty_id, scope["campus_id"], student["course_id"], student["branch_id"]
    )
    if not tutor:
        return None, (jsonify({"success": False, "message": "Selected active Tutor is not authorized for this PCE branch/course."}), 409)
    return {"student": student, "tutor": tutor}, None


@mentor_assignments_bp.route("/api/mentor-assignments", methods=["POST"])
def api_assign_mentor():
    scope, error = _assignment_scope()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        with transaction():
            validated, error = _validate_assignment_payload(data, scope)
            if error:
                return error
            existing = fetch_all(
                "SELECT faculty_id FROM tutor_mentees WHERE student_id=%s FOR UPDATE",
                (validated["student"]["student_id"],)
            )
            if existing:
                message = "Student is already assigned. Use reassign to change Tutors." if existing[0]["faculty_id"] != validated["tutor"]["faculty_id"] else "This Tutor is already assigned to the student."
                return jsonify({"success": False, "message": message}), 409
            execute_query("""
                INSERT INTO tutor_mentees (faculty_id, student_id, assigned_at)
                VALUES (%s, %s, NOW())
            """, (validated["tutor"]["faculty_id"], validated["student"]["student_id"]))
        return jsonify({"success": True, "message": "Tutor assigned to the PCE student."}), 201
    except Exception:
        current_app.logger.exception("PCE Tutor assignment failed")
        return jsonify({"success": False, "message": "Unable to assign Tutor"}), 500


@mentor_assignments_bp.route("/api/mentor-assignments/<student_id>", methods=["PUT"])
def api_reassign_mentor(student_id):
    scope, error = _assignment_scope()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    data["student_id"] = student_id
    try:
        with transaction():
            validated, error = _validate_assignment_payload(data, scope)
            if error:
                return error
            existing = fetch_all("""
                SELECT tm.faculty_id, f.campus_id, f.faculty_type
                FROM tutor_mentees tm
                LEFT JOIN faculty f ON f.faculty_id = tm.faculty_id
                WHERE tm.student_id = %s FOR UPDATE
            """, (student_id,))
            if len(existing) != 1:
                return jsonify({"success": False, "message": "Student must have exactly one current Tutor assignment before reassignment."}), 409
            if existing[0].get("campus_id") != scope["campus_id"] or existing[0].get("faculty_type") != "TUTOR":
                return jsonify({"success": False, "message": "Current assignment is outside the verified PCE Tutor scope."}), 409
            if existing[0]["faculty_id"] == validated["tutor"]["faculty_id"]:
                return jsonify({"success": False, "message": "Selected Tutor is already assigned to this student."}), 409
            execute_query("DELETE FROM tutor_mentees WHERE student_id=%s", (student_id,))
            execute_query("""
                INSERT INTO tutor_mentees (faculty_id, student_id, assigned_at)
                VALUES (%s, %s, NOW())
            """, (validated["tutor"]["faculty_id"], student_id))
        return jsonify({"success": True, "message": "Tutor assignment updated."})
    except Exception:
        current_app.logger.exception("PCE Tutor reassignment failed")
        return jsonify({"success": False, "message": "Unable to reassign Tutor"}), 500


@mentor_assignments_bp.route("/api/mentor-assignments/<student_id>/<faculty_id>", methods=["DELETE"])
def api_remove_mentor(student_id, faculty_id):
    scope, error = _assignment_scope()
    if error:
        return error
    try:
        with transaction():
            student = _validated_student_for_scope(student_id, scope)
            if not student:
                return jsonify({"success": False, "message": "Student not found in your PCE scope."}), 404
            assigned = fetch_one("""
                SELECT tm.faculty_id
                FROM tutor_mentees tm
                JOIN faculty f ON f.faculty_id = tm.faculty_id
                WHERE tm.student_id = %s AND tm.faculty_id = %s
                  AND f.campus_id = %s AND f.faculty_type = 'TUTOR'
                FOR UPDATE
            """, (student_id, faculty_id, scope["campus_id"]))
            if not assigned:
                return jsonify({"success": False, "message": "Tutor assignment not found in PCE."}), 404
            result = execute_query(
                "DELETE FROM tutor_mentees WHERE student_id=%s AND faculty_id=%s",
                (student_id, faculty_id)
            )
            if not isinstance(result, dict) or result.get("rowcount") != 1:
                return jsonify({"success": False, "message": "Tutor assignment not found."}), 404
        return jsonify({"success": True, "message": "Tutor assignment removed."})
    except Exception:
        current_app.logger.exception("PCE Tutor assignment removal failed")
        return jsonify({"success": False, "message": "Unable to remove Tutor assignment"}), 500
