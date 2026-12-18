"""
=========================================================
CAMPUS PLACEMENT MANAGEMENT SYSTEM
HEAD OF DEPARTMENT (HOD) PORTAL
ROUTES & CONTROLLER
Poornima College of Engineering
=========================================================
"""

import os
import uuid
from functools import wraps
from datetime import datetime, date
from decimal import Decimal

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify,
    current_app,
)

from database.db_helper import fetch_one, fetch_all, execute_query
from routes.pce_scope import pce_user_access, resolve_pce_campus_id
from routes.requests_workflow import (
    log_approval_history,
    create_notification,
    notify_role,
    notify_campus_role,
    sync_legacy_request_action,
    atomic_request_workflow,
)


hod_bp = Blueprint("hod", __name__, url_prefix="")


def _clean_hod_student_name(first_name, last_name):
    parts = []
    for part in (first_name, last_name):
        s = str(part).strip() if part is not None else ""
        if s and s.lower() != "none":
            parts.append(s)
    return " ".join(parts)


def _get_hod_branch_rows(branch_ids):
    if not branch_ids or branch_ids == ["__none__"]:
        return []
    fmt = ",".join(["%s"] * len(branch_ids))
    return fetch_all(
        f"SELECT branch_id, branch_code, branch_name FROM branches WHERE branch_id IN ({fmt}) ORDER BY branch_name ASC",
        tuple(branch_ids),
    )


def _company_name_to_id_map(campus_id=None):
    rows = fetch_all("SELECT company_id, company_name FROM companies")
    mapping = {}
    for r in rows or []:
        cname = str(r.get("company_name") or "").strip().casefold()
        if cname and r.get("company_id"):
            mapping[cname] = r["company_id"]
    return mapping


@hod_bp.before_request
def _enforce_pce_hod_boundary():
    if not session.get("user_id"):
        return None
    role = str(session.get("role_name") or "").upper()
    if role not in ("HOD", "ADMIN"):
        return None
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return (jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503) if request.path.startswith("/api/") else ("PCE campus scope is unavailable", 503)
    if not pce_user_access("ADMIN" if role == "ADMIN" else "HOD", session.get("user_id")):
        return (jsonify({"success": False, "message": "Access is restricted to the PCE HOD scope"}), 403) if request.path.startswith("/api/") else ("Access is restricted to the PCE HOD scope", 403)
    from flask import g
    g.pce_campus_id = campus_id


# =========================================================
# RBAC DECORATOR & USER CONTEXT
# =========================================================

def hod_required(f):
    """Ensure user is logged in with HOD or ADMIN role."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Authentication required"}), 401
            flash("Please login to access the HOD portal.", "error")
            return redirect(url_for("index"))

        role_name = str(session.get("role_name", "")).upper()
        if role_name not in ("HOD", "ADMIN"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Access denied. HOD privileges required."}), 403
            flash("Access denied. HOD privileges required.", "error")
            return redirect(url_for("dashboard_redirect"))

        return f(*args, **kwargs)
    return decorated_function


def get_current_hod():
    """Fetch current HOD user details."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = fetch_one("""
        SELECT u.user_id, u.username, u.email, u.campus_id, u.last_login_at,
               c.campus_name, c.campus_code, r.role_name
        FROM users u
        LEFT JOIN campuses c ON u.campus_id = c.campus_id
        LEFT JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
        WHERE u.user_id = %s
        LIMIT 1
    """, (user_id,))
    return user


def get_hod_department(user_id):
    """Resolve department from the canonical Phase-1 scope assignment."""
    return fetch_one("""
        SELECT
            d.*,
            usa.campus_id AS faculty_campus_id,
            usa.branch_id,
            usa.course_id
        FROM user_scope_assignments usa
        LEFT JOIN departments d ON d.department_id = usa.department_id
        WHERE usa.user_id = %s
          AND usa.scope_type = 'BRANCH'
        LIMIT 1
    """, (user_id,))


def get_hod_scope(user_id):
    """
    Canonical Phase-1 HOD scope.
    HOD access is bound to campus + degree/program + department + branch.
    The new user_scope_assignments row is authoritative; the legacy faculty
    row is only a compatibility fallback.
    """
    scope = fetch_one("""
        SELECT
            usa.user_id,
            usa.campus_id,
            usa.course_id,
            usa.department_id,
            usa.branch_id,
            usa.position,
            usa.employee_code
        FROM user_scope_assignments usa
        JOIN users u ON u.user_id = usa.user_id
        JOIN roles r ON r.role_id = u.role_id
        WHERE usa.user_id = %s
          AND usa.scope_type = 'BRANCH'
          AND UPPER(r.role_name) = 'HOD'
        LIMIT 1
    """, (user_id,))
    if scope:
        return scope

    # Legacy fallback for installations not yet migrated.
    return fetch_one("""
        SELECT
            f.faculty_id,
            f.user_id,
            f.campus_id,
            NULL AS course_id,
            NULL AS department_id,
            f.employee_id AS employee_code,
            f.designation AS position
        FROM faculty f
        WHERE f.user_id = %s
          AND f.faculty_type = 'HOD'
          AND f.status = 'ACTIVE'
        LIMIT 1
    """, (user_id,))


def get_hod_dept_branch_ids(user_id):
    """Return only the branch explicitly assigned to this HOD."""
    scope = get_hod_scope(user_id)
    if not scope:
        return []

    # New model: one exact branch scope.
    if scope.get("branch_id"):
        campus_id = resolve_pce_campus_id()
        if not campus_id or scope.get("campus_id") != campus_id:
            return []
        branch = fetch_one("""
            SELECT b.branch_id FROM branches b JOIN courses c ON c.course_id=b.course_id
            WHERE b.branch_id=%s AND c.campus_id=%s
        """, (scope["branch_id"],campus_id))
        return [scope["branch_id"]] if branch else []

    # Legacy fallback.
    if scope.get("faculty_id"):
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return []
        rows = fetch_all("""
            SELECT fbs.branch_id
            FROM faculty_branch_scope fbs
            JOIN branches b ON b.branch_id=fbs.branch_id
            JOIN courses c ON c.course_id=b.course_id
            WHERE fbs.faculty_id = %s
              AND c.campus_id=%s
        """, (scope["faculty_id"],campus_id))
        return [r["branch_id"] for r in rows if r.get("branch_id")]

    return []


# =========================================================
# PAGE ROUTES
# =========================================================

@hod_bp.route("/hod/dashboard", methods=["GET"])
@hod_required
def hod_dashboard():
    """Department Placement & Academic Dashboard."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/dashboard.html", user=user, department=dept)


@hod_bp.route("/hod/requests", methods=["GET"])
@hod_required
def hod_requests():
    """Department Student Approval Requests Monitoring Directory."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/requests.html", user=user, department=dept)


@hod_bp.route("/hod/requests/<request_id>", methods=["GET"])
@hod_required
def hod_request_details(request_id):
    """Department Student Request Dossier & Tracking."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/request_details.html", request_id=request_id, user=user, department=dept)


@hod_bp.route("/hod/students", methods=["GET"])
@hod_required
def hod_students():
    """Department Students Directory with placement eligibility."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/students.html", user=user, department=dept)


@hod_bp.route("/hod/placements", methods=["GET"])
@hod_required
def hod_placements():
    """Department Placements Record."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/placements.html", user=user, department=dept)


@hod_bp.route("/hod/placement-overview", methods=["GET"])
@hod_required
def hod_placement_overview():
    """Department Placement Overview Analytics."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/placement_overview.html", user=user, department=dept)


@hod_bp.route("/hod/reports", methods=["GET"])
@hod_required
def hod_reports():
    """Branch & Department Placement Performance Reports."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/reports.html", user=user, department=dept)


@hod_bp.route("/hod/announcements", methods=["GET"])
@hod_required
def hod_announcements():
    """Placement & Institutional Circulars."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/announcements.html", user=user, department=dept)


@hod_bp.route("/hod/notifications", methods=["GET"])
@hod_required
def hod_notifications():
    """Department Notifications Center."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/notifications.html", user=user, department=dept)


@hod_bp.route("/hod/profile", methods=["GET"])
@hod_required
def hod_profile():
    """HOD Faculty Profile."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/profile.html", user=user, department=dept)


@hod_bp.route("/hod/settings", methods=["GET"])
@hod_required
def hod_settings():
    """HOD Portal Settings."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/settings.html", user=user, department=dept)


@hod_bp.route("/hod/change-password", methods=["GET"])
@hod_required
def hod_change_password():
    """Shortcut route to change password in settings."""
    user = get_current_hod()
    dept = get_hod_department(session.get("user_id"))
    return render_template("hod/settings.html", user=user, department=dept)


# =========================================================
# HOD FIRST-STAGE NOC APPROVAL CONTROLLER
# =========================================================

@hod_bp.route("/api/hod/requests/<request_id>/action", methods=["POST"])
@hod_required
@atomic_request_workflow
def api_hod_request_action(request_id):
    """
    HOD FIRST-STAGE APPROVAL / REJECTION FOR DEPARTMENT NOC REQUESTS:
    Validates department scope, request type, current state, and executes transactional approval or rejection.
    """
    try:
        data = request.get_json() or {}
        action = str(data.get("action", "")).upper()
        remarks = str(data.get("remarks", "")).strip()

        if action not in ("APPROVE", "REJECT"):
            return jsonify({"success": False, "message": "Invalid action. Must be APPROVE or REJECT."}), 400

        if action == "REJECT" and not remarks:
            return jsonify({"success": False, "message": "Rejection remarks are mandatory."}), 400

        user_id = session["user_id"]
        hod_scope = get_hod_scope(user_id)
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)

        if not hod_scope or not allowed_branch_ids:
            return jsonify({
                "success": False,
                "message": "No active PCE HOD branch assignment was found for this account."
            }), 403

        # The authenticated HOD scope is branch/course based. Department
        # membership alone is broader and could expose a sibling branch.
        branch_marks = ",".join(["%s"] * len(allowed_branch_ids))
        req = fetch_one("""
            SELECT
                r.*,
                s.first_name,
                s.last_name,
                s.enrollment_no,
                s.user_id AS student_user_id,
                s.branch_id AS student_branch_id,
                s.campus_id AS student_campus_id,
                b.department_id AS student_department_id
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            JOIN branches b ON s.branch_id = b.branch_id
            WHERE r.request_id = %s
              AND s.campus_id = %s
              AND s.branch_id IN ({branch_marks})
            LIMIT 1
            FOR UPDATE
        """.format(branch_marks=branch_marks), tuple(
            [request_id, hod_scope["campus_id"]] + list(allowed_branch_ids)
        ))

        if not req:
            return jsonify({"success": False, "message": "Request not found."}), 404
        if (req.get("student_campus_id") != hod_scope.get("campus_id")
                or req.get("student_branch_id") not in allowed_branch_ids):
            return jsonify({"success": False, "message": "Request not found."}), 404
        student_full_name = f"{req.get('first_name', '')} {req.get('last_name', '')}".strip() or req.get("enrollment_no", "Student")

        # =========================================================
        # COMMON 3-LEVEL WORKFLOW
        # HOD -> HIGHER AUTHORITY -> TPO
        # Applies to NOC, OFF_CAMPUS, PRE_PLACEMENT and STARTUP.
        # =========================================================
        allowed_types = {"NOC", "OFF_CAMPUS", "PRE_PLACEMENT", "STARTUP"}
        if req.get("request_type") in allowed_types:
            if req.get("hod_status") != "PENDING" or req.get("final_status") != "HOD_PENDING":
                return jsonify({
                    "success": False,
                    "message": f"Request is not awaiting HOD action (Current status: {req.get('status')})."
                }), 400

            status_before = req.get("status", "HOD_PENDING")
            request_label = req.get("request_type", "REQUEST").replace("_", " ")

            if action == "APPROVE":
                execute_query("""
                    UPDATE student_requests
                    SET hod_status = 'APPROVED',
                        hod_user_id = %s,
                        hod_action_at = NOW(),
                        hod_remarks = %s,
                        status = 'AUTHORITY_PENDING',
                        final_status = 'AUTHORITY_PENDING',
                        updated_at = NOW()
                    WHERE request_id = %s
                      AND hod_status = 'PENDING'
                      AND final_status = 'HOD_PENDING'
                """, (user_id, remarks, request_id))

                log_approval_history(
                    request_id=request_id,
                    action="HOD_APPROVED",
                    actor_role="HOD",
                    actor_user_id=user_id,
                    status_before=status_before,
                    status_after="AUTHORITY_PENDING",
                    remarks=remarks or f"Approved by Department HOD. Forwarded to Higher Authority for {request_label}."
                )

                sync_legacy_request_action(request_id, req["request_type"], "HOD", "APPROVE", remarks, user_id)

                create_notification(
                    req["student_user_id"],
                    f"{request_label} Approved by Department HOD",
                    f"Your request '{req['title']}' has been approved by your Department HOD and forwarded to Higher Authority.",
                    "REQUEST", "REQUEST", request_id, user_id
                )
                notify_campus_role(
                    req.get("student_campus_id"),
                    "HIGHER_AUTHORITY",
                    f"New {request_label} Request Awaiting Higher Authority Approval",
                    f"{request_label} request '{req['title']}' for {student_full_name} ({req['enrollment_no']}) is awaiting your approval.",
                    rel_id=request_id,
                    created_by=user_id
                )

                return jsonify({
                    "success": True,
                    "message": f"{request_label} request approved by HOD and forwarded to Higher Authority.",
                    "status": "AUTHORITY_PENDING"
                })

            execute_query("""
                UPDATE student_requests
                SET hod_status = 'REJECTED',
                    hod_user_id = %s,
                    hod_action_at = NOW(),
                    hod_remarks = %s,
                    status = 'HOD_REJECTED',
                    final_status = 'REJECTED',
                    finalized_at = NOW(),
                    updated_at = NOW()
                WHERE request_id = %s
                  AND hod_status = 'PENDING'
                  AND final_status = 'HOD_PENDING'
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="HOD_REJECTED",
                actor_role="HOD",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="REJECTED",
                remarks=remarks
            )
            sync_legacy_request_action(request_id, req["request_type"], "HOD", "REJECT", remarks, user_id)
            create_notification(
                req["student_user_id"],
                f"{request_label} Rejected by Department HOD",
                f"Your request '{req['title']}' was rejected by your Department HOD. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )
            return jsonify({
                "success": True,
                "message": f"{request_label} request rejected by Department HOD.",
                "status": "HOD_REJECTED"
            })

        # Strictly enforce NOC request type
        if req.get("request_type") != "NOC":
            return jsonify({"success": False, "message": "HOD approval authority applies specifically to NOC requests."}), 400

        # Defense-in-depth: the SQL query already scoped the request, but
        # keep explicit checks so authorization remains obvious and safe.
        if req.get("student_campus_id") != hod_scope.get("campus_id"):
            return jsonify({
                "success": False,
                "message": "Access Denied: Student belongs to another campus."
            }), 403

        if req.get("student_branch_id") not in allowed_branch_ids:
            return jsonify({
                "success": False,
                "message": "Access Denied: Student belongs to another branch."
            }), 403

        # Verify request is currently awaiting HOD
        if req.get("hod_status") != "PENDING" or req.get("final_status") not in ("HOD_PENDING", "PENDING"):
            return jsonify({"success": False, "message": f"NOC request is not awaiting HOD action (Current status: {req.get('status')})."}), 400

        if req.get("final_status") == "REJECTED":
            return jsonify({"success": False, "message": "Cannot act on an already rejected request."}), 400

        status_before = req.get("status", "HOD_PENDING")
        student_full_name = f"{req.get('first_name', '')} {req.get('last_name', '')}".strip() or req.get("enrollment_no", "Student")

        if action == "APPROVE":
            execute_query("""
                UPDATE student_requests
                SET hod_status = 'APPROVED', hod_user_id = %s, hod_action_at = NOW(),
                    hod_remarks = %s, status = 'AUTHORITY_PENDING', final_status = 'AUTHORITY_PENDING',
                    updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="HOD_APPROVED",
                actor_role="HOD",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="AUTHORITY_PENDING",
                remarks=remarks or "Approved by Department HOD. Forwarded to Higher Authority."
            )

            sync_legacy_request_action(request_id, "NOC", "HOD", "APPROVE", remarks, user_id)

            # Notify student
            create_notification(
                req["student_user_id"],
                "NOC Approved by Department HOD",
                f"Your NOC request '{req['title']}' has been APPROVED by your Department HOD and is forwarded to Higher Authority for review.",
                "REQUEST", "REQUEST", request_id, user_id
            )

            # Notify Higher Authority for next approval stage
            # Notify only Higher Authority users belonging to the student's campus.
            notify_campus_role(
                req.get("student_campus_id"),
                "HIGHER_AUTHORITY",
                "New NOC Request Awaiting Authorization",
                f"NOC request '{req['title']}' for {student_full_name} ({req['enrollment_no']}) has been approved by Department HOD and is awaiting your review.",
                rel_id=request_id,
                created_by=user_id
            )

            return jsonify({
                "success": True,
                "message": "NOC request successfully approved by Department HOD and forwarded to Higher Authority.",
                "status": "AUTHORITY_PENDING"
            })

        else:  # REJECT
            execute_query("""
                UPDATE student_requests
                SET hod_status = 'REJECTED', hod_user_id = %s, hod_action_at = NOW(),
                    hod_remarks = %s, status = 'HOD_REJECTED', final_status = 'REJECTED',
                    finalized_at = NOW(), updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="HOD_REJECTED",
                actor_role="HOD",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="REJECTED",
                remarks=remarks
            )

            sync_legacy_request_action(request_id, "NOC", "HOD", "REJECT", remarks, user_id)

            # Notify student
            create_notification(
                req["student_user_id"],
                "NOC Rejected by Department HOD",
                f"Your NOC request '{req['title']}' was rejected by your Department HOD. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )

            return jsonify({
                "success": True,
                "message": "NOC request rejected by Department HOD.",
                "status": "HOD_REJECTED"
            })

    except Exception as e:
        current_app.logger.exception(f"Error in api_hod_request_action: {e}")
        return jsonify({"success": False, "message": "Failed to process HOD action."}), 500


# =========================================================
# API ENDPOINTS
# =========================================================

@hod_bp.route("/api/hod/branches", methods=["GET"])
@hod_required
def api_hod_branches():
    """Retrieve list of engineering branches scoped to HOD's department."""
    try:
        user_id = session.get("user_id")
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not allowed_branch_ids:
            return jsonify({"success": True, "branches": []})

        fmt = ','.join(['%s'] * len(allowed_branch_ids))
        branches = fetch_all(f"""
            SELECT branch_id, branch_name, branch_code
            FROM branches
            WHERE branch_id IN ({fmt})
            ORDER BY branch_name ASC
        """, tuple(allowed_branch_ids))
        return jsonify({"success": True, "branches": branches})
    except Exception as e:
        current_app.logger.exception(f"Error fetching branches: {e}")
        return jsonify({"success": False, "message": "Failed to load branches"}), 500


@hod_bp.route("/api/hod/dashboard-stats", methods=["GET"])
@hod_required
def api_hod_dashboard_stats():
    """Retrieve departmental KPIs, request queues, charts, and recent placements."""
    try:
        user_id = session.get("user_id")
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not allowed_branch_ids:
            allowed_branch_ids = ["__none__"]

        req_branch_id = request.args.get("branch_id")
        if req_branch_id and req_branch_id != "ALL" and req_branch_id in allowed_branch_ids:
            target_branch_ids = [req_branch_id]
        else:
            target_branch_ids = allowed_branch_ids

        from flask import g
        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(target_branch_ids))
        params_branch = list(target_branch_ids)
        branch_rows = _get_hod_branch_rows(target_branch_ids)
        branch_codes = [r.get("branch_code") for r in branch_rows if r.get("branch_code")]

        # 1. Total & Eligible students in department (single scan)
        stu_counts_row = fetch_one(f"""
            SELECT
                COUNT(*) as total_count,
                SUM(CASE WHEN (s.cgpa >= 6.0 OR s.cgpa IS NULL) AND (s.backlogs = 0 OR s.backlogs IS NULL) THEN 1 ELSE 0 END) as eligible_count
            FROM students s
            WHERE s.status = 'ACTIVE' AND s.campus_id=%s AND s.branch_id IN ({fmt})
        """, tuple([campus_id] + params_branch)) or {}
        db_total_students = int(stu_counts_row.get("total_count") or 0)
        eligible_students = int(stu_counts_row.get("eligible_count") or 0)

        # 2. Authoritative Excel-backed departmental placement stats
        from services.pce_excel_source import load_hod_excel_department_data
        excel_dept = load_hod_excel_department_data(branch_codes) if branch_codes else {
            "total_students": 0, "placed_students": 0, "placement_count": 0,
            "placement_rate": 0.0, "avg_package": 0.0, "max_package": 0.0,
            "package_brackets": {"under_5": 0, "5_to_10": 0, "10_to_15": 0, "above_15": 0},
            "on_campus_placements": [],
        }
        total_students = excel_dept.get("total_students") or db_total_students
        placed_students = excel_dept.get("placed_students", 0)
        placement_count = excel_dept.get("placement_count", 0)
        avg_package = float(excel_dept.get("avg_package") or 0.0)
        max_package = float(excel_dept.get("max_package") or 0.0)
        placement_rate = round((placed_students / total_students * 100), 1) if total_students > 0 else 0.0

        # 4-7. NOC & Total Request counts consolidated into a single scan
        req_agg = fetch_one(f"""
            SELECT
                SUM(CASE WHEN r.request_type = 'NOC' AND r.hod_status = 'PENDING' AND r.final_status IN ('HOD_PENDING', 'PENDING') THEN 1 ELSE 0 END) as pending_noc,
                SUM(CASE WHEN r.request_type = 'NOC' AND r.hod_status = 'APPROVED' THEN 1 ELSE 0 END) as approved_noc,
                SUM(CASE WHEN r.request_type = 'NOC' AND (r.hod_status = 'REJECTED' OR r.final_status = 'REJECTED') THEN 1 ELSE 0 END) as rejected_noc,
                SUM(CASE WHEN r.final_status IN ('PENDING', 'HOD_PENDING', 'AUTHORITY_PENDING', 'TPO_PENDING') THEN 1 ELSE 0 END) as pending_all
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            WHERE s.campus_id=%s AND s.branch_id IN ({fmt})
        """, tuple([campus_id] + params_branch)) or {}
        pending_noc_requests = int(req_agg.get("pending_noc") or 0)
        approved_noc_requests = int(req_agg.get("approved_noc") or 0)
        rejected_noc_requests = int(req_agg.get("rejected_noc") or 0)
        pending_requests = int(req_agg.get("pending_all") or 0)

        # 8. Recent Requests Queue (Top 6)
        recent_requests_rows = fetch_all(f"""
            SELECT r.request_id, r.request_type, r.title, r.company_name, r.package_lpa,
                   r.hod_status, r.tpo_status, r.authority_status, r.final_status, r.status, r.submitted_at,
                   s.enrollment_no, s.first_name, s.last_name, b.branch_code
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.campus_id=%s AND s.branch_id IN ({fmt})
            ORDER BY r.submitted_at DESC
            LIMIT 6
        """, tuple([campus_id] + params_branch))

        recent_requests = []
        for r in recent_requests_rows:
            can_act = (r["request_type"] == "NOC" and r.get("hod_status") == "PENDING" and r.get("final_status") in ("HOD_PENDING", "PENDING"))
            recent_requests.append({
                "request_id": r["request_id"],
                "request_type": r["request_type"],
                "title": r.get("title") or "",
                "company_name": r.get("company_name") or "",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "hod_status": r.get("hod_status") or "PENDING",
                "authority_status": r.get("authority_status") or "PENDING",
                "tpo_status": r.get("tpo_status") or "PENDING",
                "final_status": r["final_status"],
                "status": r.get("status") or r["final_status"],
                "can_hod_act": can_act,
                "student_name": _clean_hod_student_name(r.get("first_name"), r.get("last_name")),
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "submitted_at_formatted": r["submitted_at"].strftime("%d %b %Y") if r.get("submitted_at") else ""
            })

        # 9. Recent Placements (Top 5 from authoritative Excel)
        recent_placements = [
            {
                "placement_id": item["placement_id"],
                "company_name": item["company_name"],
                "designation": item.get("designation") or "—",
                "package_lpa": item.get("package_lpa"),
                "student_name": item["student_name"],
                "enrollment_no": item["enrollment_no"],
                "branch_code": item["branch_code"],
                "placed_date_formatted": item.get("placed_date_formatted") or "",
            }
            for item in (excel_dept.get("on_campus_placements") or [])[:5]
        ]

        # 10. Department Charts Data (Excel-backed distribution & brackets)
        unplaced_students = max(0, total_students - placed_students)
        pkg_rows = {
            "bracket_under_5": excel_dept.get("package_brackets", {}).get("under_5", 0),
            "bracket_5_to_10": excel_dept.get("package_brackets", {}).get("5_to_10", 0),
            "bracket_10_to_15": excel_dept.get("package_brackets", {}).get("10_to_15", 0),
            "bracket_above_15": excel_dept.get("package_brackets", {}).get("above_15", 0),
        }

        req_type_rows = fetch_all(f"""
            SELECT r.request_type, COUNT(*) as count
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            WHERE s.campus_id=(SELECT campus_id FROM campuses WHERE campus_code='PCE' AND status='ACTIVE' LIMIT 1) AND s.branch_id IN ({fmt})
            GROUP BY r.request_type
        """, tuple(params_branch))
        req_types_map = {r["request_type"]: r["count"] for r in req_type_rows}

        stats_dict = {
            "total_students": total_students,
            "eligible_students": eligible_students,
            "placed_students": placed_students,
            "placement_rate": placement_rate,
            "pending_noc_requests": pending_noc_requests,
            "approved_noc_requests": approved_noc_requests,
            "rejected_noc_requests": rejected_noc_requests,
            "placement_count": placement_count,
            "avg_package": avg_package,
            "max_package": max_package,
            "pending_requests": pending_requests
        }

        return jsonify({
            "success": True,
            "stats": stats_dict,
            "kpis": stats_dict,
            "avg_package": avg_package,
            "max_package": max_package,
            "charts": {
                "placement_status": {
                    "labels": ["Placed", "Unplaced"],
                    "data": [placed_students, unplaced_students]
                },
                "package_brackets": {
                    "labels": ["< 5 LPA", "5 - 10 LPA", "10 - 15 LPA", "> 15 LPA"],
                    "data": [
                        pkg_rows.get("bracket_under_5", 0),
                        pkg_rows.get("bracket_5_to_10", 0),
                        pkg_rows.get("bracket_10_to_15", 0),
                        pkg_rows.get("bracket_above_15", 0)
                    ]
                },
                "request_types": {
                    "labels": ["Off-Campus", "NOC", "Pre-Placement", "Startup"],
                    "data": [
                        req_types_map.get("OFF_CAMPUS", 0),
                        req_types_map.get("NOC", 0),
                        req_types_map.get("PRE_PLACEMENT", 0),
                        req_types_map.get("STARTUP", 0)
                    ]
                }
            },
            "recent_requests": recent_requests,
            "recent_placements": recent_placements
        })
    except Exception as e:
        current_app.logger.exception(f"Error in api_hod_dashboard_stats: {e}")
        return jsonify({"success": False, "message": "Failed to load dashboard metrics"}), 500


@hod_bp.route("/api/hod/requests", methods=["GET"])
@hod_required
def api_hod_get_requests():
    """Return NOC/student requests strictly inside the logged-in HOD department."""
    try:
        user_id = session.get("user_id")
        hod_scope = get_hod_scope(user_id)
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not hod_scope or not allowed_branch_ids:
            return jsonify({
                "success": False,
                "message": "No active HOD faculty assignment found."
            }), 403

        r_type = (request.args.get("type") or request.args.get("request_type") or "ALL").upper()
        status = (request.args.get("status") or "ALL").upper()
        req_branch_id = request.args.get("branch_id")
        search = request.args.get("search", "").strip()

        # IMPORTANT: department_id comes from the authenticated HOD faculty
        # record, while campus_id comes from that same faculty assignment.
        # The student's branch must belong to that department.
        sql = """
            SELECT
                r.request_id,
                r.request_type,
                r.title,
                r.company_name,
                r.package_lpa,
                r.hod_status,
                r.authority_status,
                r.tpo_status,
                r.final_status,
                r.status,
                r.hod_remarks,
                r.hod_action_at,
                r.submitted_at,
                s.enrollment_no,
                s.first_name,
                s.last_name,
                b.branch_id,
                b.branch_name,
                b.branch_code,
                c.campus_name
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN campuses c ON s.campus_id = c.campus_id
            WHERE s.campus_id = %s
              AND b.branch_id IN ({branch_marks})
        """
        branch_marks = ",".join(["%s"] * len(allowed_branch_ids))
        sql = sql.format(branch_marks=branch_marks)
        params = [hod_scope["campus_id"]] + list(allowed_branch_ids)

        if r_type != "ALL":
            sql += " AND r.request_type = %s"
            params.append(r_type)

        if status == "HOD_PENDING":
            sql += """
                AND r.hod_status = 'PENDING'
                AND r.final_status = 'HOD_PENDING'
            """
        elif status == "PENDING":
            sql += """
                AND r.final_status IN
                    ('PENDING', 'HOD_PENDING', 'AUTHORITY_PENDING', 'TPO_PENDING')
            """
        elif status == "APPROVED":
            sql += " AND r.final_status = 'APPROVED'"
        elif status == "REJECTED":
            sql += " AND r.final_status = 'REJECTED'"

        if req_branch_id and req_branch_id != "ALL":
            # Still require the selected branch to belong to the HOD's
            # department; never allow the client to expand the scope.
            sql += " AND b.branch_id = %s"
            params.append(req_branch_id)

        if search:
            sql += """
                AND (
                    s.enrollment_no LIKE %s
                    OR s.first_name LIKE %s
                    OR s.last_name LIKE %s
                    OR r.title LIKE %s
                    OR r.company_name LIKE %s
                )
            """
            p = f"%{search}%"
            params.extend([p, p, p, p, p])

        # Keep the response bounded. The UI is a review queue, not a data dump.
        sql += " ORDER BY r.submitted_at DESC LIMIT 100"

        rows = fetch_all(sql, tuple(params))

        for item in rows:
            item["package_lpa"] = (
                float(item["package_lpa"]) if item.get("package_lpa") is not None else None
            )
            item["student_name"] = (
                f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
            )
            item["submitted_at_formatted"] = (
                item["submitted_at"].strftime("%d %b %Y, %I:%M %p")
                if item.get("submitted_at") else ""
            )
            item["hod_status"] = item.get("hod_status") or "PENDING"
            item["authority_status"] = item.get("authority_status") or "PENDING"
            item["tpo_status"] = item.get("tpo_status") or "PENDING"
            item["final_status"] = item.get("final_status") or "PENDING"
            item["hod_remarks"] = item.get("hod_remarks") or ""
            item["hod_action_at_formatted"] = (
                item["hod_action_at"].strftime("%d %b %Y, %I:%M %p")
                if item.get("hod_action_at") else ""
            )
            item["can_hod_act"] = (
                item.get("request_type") in ("NOC", "OFF_CAMPUS", "PRE_PLACEMENT", "STARTUP")
                and item.get("hod_status") == "PENDING"
                and item.get("final_status") == "HOD_PENDING"
            )

        return jsonify({
            "success": True,
            "data": rows,
            "scope": {
                "campus_id": hod_scope["campus_id"],
                "course_id": hod_scope.get("course_id"),
                "department_id": hod_scope.get("department_id"),
                "branch_id": hod_scope.get("branch_id")
            }
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching HOD requests: {e}")
        return jsonify({
            "success": False,
            "message": "Failed to load requests"
        }), 500


@hod_bp.route("/api/hod/requests/<request_id>", methods=["GET"])
@hod_required
def api_hod_get_request_details(request_id):
    """Return one NOC dossier, strictly scoped to the HOD campus + department."""
    try:
        user_id = session.get("user_id")
        hod_scope = get_hod_scope(user_id)
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)

        if not hod_scope or not allowed_branch_ids:
            return jsonify({
                "success": False,
                "message": "No active HOD faculty assignment found."
            }), 403

        # One focused query. The student's branch is joined to enforce the
        # department boundary from the database, not from browser state.
        branch_marks = ",".join(["%s"] * len(allowed_branch_ids))
        req_item = fetch_one("""
            SELECT
                r.request_id,
                r.request_type,
                r.title,
                r.description,
                r.company_name,
                r.job_role,
                r.package_lpa,
                NULL AS stipend_amount,
                r.location,
                r.start_date,
                r.end_date,
                r.document_path,

                r.status,
                r.hod_status,
                r.hod_remarks,
                r.hod_action_at,

                r.authority_status,
                r.authority_remarks,
                r.authority_action_at,

                r.tpo_status,
                r.tpo_remarks,
                r.tpo_action_at,

                r.final_status,
                r.final_remarks,
                r.submitted_at,
                r.finalized_at,

                s.registration_no AS enrollment_no,
                s.first_name,
                s.last_name,
                s.cgpa,
                s.backlogs,
                s.phone,
                s.email AS student_email,

                s.branch_id AS student_branch_id,
                b.branch_name,
                b.branch_code,
                b.department_id AS student_department_id,

                c.campus_name

            FROM student_requests r

            INNER JOIN students s
                ON r.student_id = s.student_id

            INNER JOIN branches b
                ON s.branch_id = b.branch_id

            LEFT JOIN campuses c
                ON s.campus_id = c.campus_id

            WHERE r.request_id = %s

              /* SECURITY:
                 HOD can only access students
                 from the same campus and department.
              */
              AND s.campus_id = %s
              AND b.branch_id IN ({branch_marks})

            LIMIT 1
        """.format(branch_marks=branch_marks), tuple(
            [request_id, hod_scope["campus_id"]] + list(allowed_branch_ids)
        ))

        if not req_item:
            return jsonify({
                "success": False,
                "message": "Request not found or outside your department authority."
            }), 404

        # Only NOC requests can be acted on by HOD.
        can_hod_act = (
            req_item.get("request_type") == "NOC"
            and req_item.get("hod_status") == "PENDING"
            and req_item.get("final_status") in ("HOD_PENDING", "PENDING")
        )

        req_data = {
            "request_id": req_item["request_id"],
            "request_type": req_item["request_type"],
            "title": req_item.get("title") or "",
            "description": req_item.get("description") or "",
            "company_name": req_item.get("company_name") or "",
            "job_role": req_item.get("job_role") or "",
            "package_lpa": (
                float(req_item["package_lpa"])
                if req_item.get("package_lpa") is not None else None
            ),
            "stipend_amount": (
                float(req_item["stipend_amount"])
                if req_item.get("stipend_amount") is not None else None
            ),
            "location": req_item.get("location") or "",
            "start_date": (
                req_item["start_date"].strftime("%d %b %Y")
                if req_item.get("start_date") else ""
            ),
            "end_date": (
                req_item["end_date"].strftime("%d %b %Y")
                if req_item.get("end_date") else ""
            ),
            "document_path": req_item.get("document_path") or "",
            "hod_status": req_item.get("hod_status") or "PENDING",
            "hod_remarks": req_item.get("hod_remarks") or "",
            "hod_action_at_formatted": (
                req_item["hod_action_at"].strftime("%d %b %Y, %I:%M %p")
                if req_item.get("hod_action_at") else ""
            ),
            "authority_status": req_item.get("authority_status") or "PENDING",
            "authority_remarks": req_item.get("authority_remarks") or "",
            "authority_action_at_formatted": (
                req_item["authority_action_at"].strftime("%d %b %Y, %I:%M %p")
                if req_item.get("authority_action_at") else ""
            ),
            "tpo_status": req_item.get("tpo_status") or "PENDING",
            "tpo_remarks": req_item.get("tpo_remarks") or "",
            "tpo_action_at_formatted": (
                req_item["tpo_action_at"].strftime("%d %b %Y, %I:%M %p")
                if req_item.get("tpo_action_at") else ""
            ),
            "final_status": req_item.get("final_status") or "PENDING",
            "submitted_at_formatted": (
                req_item["submitted_at"].strftime("%d %b %Y, %I:%M %p")
                if req_item.get("submitted_at") else ""
            )
        }

        student_data = {
            "student_name": f"{req_item.get('first_name', '')} {req_item.get('last_name', '')}".strip(),
            "enrollment_no": req_item.get("enrollment_no", ""),
            "branch_name": req_item.get("branch_name") or "",
            "branch_code": req_item.get("branch_code") or "",
            "campus_name": req_item.get("campus_name") or "",
            "cgpa": (
                float(req_item["cgpa"]) if req_item.get("cgpa") is not None else None
            ),
            "backlogs": req_item.get("backlogs", 0),
            "phone": req_item.get("phone") or "",
            "email": req_item.get("student_email") or ""
        }

        if req_item["request_type"] == "NOC":
            stepper = [
                {
                    "step": 1,
                    "title": "Submission",
                    "label": "Student Submitted",
                    "status": "COMPLETED",
                    "date": req_item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("submitted_at") else "",
                    "actor": student_data["student_name"] or "Student",
                    "remarks": req_item.get("description") or ""
                },
                {
                    "step": 2,
                    "title": "Department HOD",
                    "label": "HOD Review & Approval",
                    "status": req_item.get("hod_status") or "PENDING",
                    "date": req_item["hod_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("hod_action_at") else "",
                    "actor": "Department HOD",
                    "remarks": req_item.get("hod_remarks") or ""
                },
                {
                    "step": 3,
                    "title": "Higher Authority",
                    "label": "Institutional Approval",
                    "status": req_item.get("authority_status") or "PENDING",
                    "date": req_item["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("authority_action_at") else "",
                    "actor": "Director / Principal",
                    "remarks": req_item.get("authority_remarks") or ""
                },
                {
                    "step": 4,
                    "title": "TPO Final Approval",
                    "label": "Training & Placement Cell",
                    "status": req_item.get("tpo_status") or "PENDING",
                    "date": req_item["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("tpo_action_at") else "",
                    "actor": "Head TPO",
                    "remarks": req_item.get("tpo_remarks") or ""
                },
                {
                    "step": 5,
                    "title": "Outcome",
                    "label": "Final Decision",
                    "status": req_item.get("final_status") or "PENDING",
                    "date": req_item["finalized_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("finalized_at") else "",
                    "actor": "System",
                    "remarks": req_item.get("final_remarks") or ""
                }
            ]
        else:
            stepper = [
                {
                    "step": 1,
                    "title": "Submission",
                    "label": "Student Submitted",
                    "status": "COMPLETED",
                    "date": req_item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("submitted_at") else "",
                    "actor": student_data["student_name"] or "Student",
                    "remarks": req_item.get("description") or ""
                },
                {
                    "step": 2,
                    "title": "TPO Review",
                    "label": "Placement Verification",
                    "status": req_item.get("tpo_status") or "PENDING",
                    "date": req_item["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("tpo_action_at") else "",
                    "actor": "Head TPO",
                    "remarks": req_item.get("tpo_remarks") or ""
                },
                {
                    "step": 3,
                    "title": "Higher Authority",
                    "label": "Institutional Approval",
                    "status": req_item.get("authority_status") or "PENDING",
                    "date": req_item["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("authority_action_at") else "",
                    "actor": "Director / Principal",
                    "remarks": req_item.get("authority_remarks") or ""
                },
                {
                    "step": 4,
                    "title": "Outcome",
                    "label": "Final Decision",
                    "status": req_item.get("final_status") or "PENDING",
                    "date": req_item["finalized_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("finalized_at") else "",
                    "actor": "System",
                    "remarks": req_item.get("final_remarks") or ""
                }
            ]

        return jsonify({
            "success": True,
            "request": req_data,
            "student": student_data,
            "stepper": stepper,
            "can_hod_act": can_hod_act
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching HOD dossier: {e}")
        return jsonify({
            "success": False,
            "message": "Failed to load request dossier"
        }), 500


@hod_bp.route("/api/hod/students", methods=["GET"])
@hod_required
def api_hod_students():
    """Retrieve students directory filtered by department and placement status."""
    try:
        user_id = session.get("user_id")
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not allowed_branch_ids:
            allowed_branch_ids = ["__none__"]

        req_branch_id = request.args.get("branch_id")
        if req_branch_id and req_branch_id != "ALL" and req_branch_id in allowed_branch_ids:
            active_branch_ids = [req_branch_id]
        else:
            active_branch_ids = allowed_branch_ids

        placement_status = request.args.get("placement_status")
        search = request.args.get("search", "").strip()

        from services.pce_excel_source import load_hod_excel_department_data
        branch_rows = _get_hod_branch_rows(active_branch_ids)
        branch_codes = [r.get("branch_code") for r in branch_rows if r.get("branch_code")]
        excel_dept = load_hod_excel_department_data(branch_codes) if branch_codes else {"student_map": {}}
        student_map = excel_dept.get("student_map", {})

        from flask import g
        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(active_branch_ids))
        sql = f"""
            SELECT s.student_id, s.enrollment_no, s.first_name, s.last_name, s.cgpa, s.backlogs,
                   s.phone, s.email,
                   b.branch_name, b.branch_code
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.status = 'ACTIVE' AND s.campus_id=%s AND s.branch_id IN ({fmt})
        """
        params = [campus_id] + list(active_branch_ids)

        if search:
            sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR s.email LIKE %s)"
            p = f"%{search}%"
            params.extend([p, p, p, p])

        sql += " ORDER BY s.enrollment_no ASC LIMIT 500"
        rows = fetch_all(sql, tuple(params))

        students = []
        for s in rows:
            reg_u = str(s.get("enrollment_no") or "").strip().upper()
            ex_info = student_map.get(reg_u)
            is_placed = bool(ex_info and ex_info.get("is_placed"))
            if placement_status == "PLACED" and not is_placed:
                continue
            if placement_status == "UNPLACED" and is_placed:
                continue
            students.append({
                "student_id": s["student_id"],
                "student_name": _clean_hod_student_name(s.get("first_name"), s.get("last_name")),
                "enrollment_no": s.get("enrollment_no", ""),
                "branch_code": s.get("branch_code", ""),
                "branch_name": s.get("branch_name", ""),
                "cgpa": float(s["cgpa"]) if s.get("cgpa") is not None else None,
                "active_backlogs": s.get("backlogs", 0),
                "is_placed": is_placed,
                "placed_company": (ex_info.get("placed_company") if ex_info else "") or "",
                "highest_package": ex_info.get("highest_package") if ex_info else None,
                "phone": s.get("phone") or "",
                "email": s.get("email") or ""
            })

        return jsonify({"success": True, "students": students})
    except Exception as e:
        current_app.logger.exception(f"Error fetching HOD students: {e}")
        return jsonify({"success": False, "message": "Failed to load students"}), 500


@hod_bp.route("/api/hod/placements", methods=["GET"])
@hod_required
def api_hod_placements():
    """Retrieve Excel-verified placement records for students in department."""
    try:
        user_id = session.get("user_id")
        hod_scope = get_hod_scope(user_id)
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not allowed_branch_ids:
            allowed_branch_ids = ["__none__"]

        req_branch_id = request.args.get("branch_id")
        if req_branch_id and req_branch_id != "ALL" and req_branch_id in allowed_branch_ids:
            active_branch_ids = [req_branch_id]
        else:
            active_branch_ids = allowed_branch_ids

        placement_type = request.args.get("placement_type")
        search = request.args.get("search", "").strip().lower()

        from services.pce_excel_source import load_hod_excel_department_data
        branch_rows = _get_hod_branch_rows(active_branch_ids)
        branch_codes = [r.get("branch_code") for r in branch_rows if r.get("branch_code")]
        excel_dept = load_hod_excel_department_data(branch_codes) if branch_codes else {"placements": []}
        comp_id_map = _company_name_to_id_map(hod_scope.get("campus_id") if hod_scope else resolve_pce_campus_id())

        placements = []
        for item in excel_dept.get("placements", []):
            ptype = item.get("placement_type") or "ON_CAMPUS"
            if placement_type and placement_type != "ALL" and ptype != placement_type:
                continue
            if search:
                hay = f"{item.get('student_name', '')} {item.get('enrollment_no', '')} {item.get('company_name', '')}".lower()
                if search not in hay:
                    continue
            cid = comp_id_map.get(str(item.get("company_name") or "").strip().casefold()) or comp_id_map.get(str(item.get("parent_company") or "").strip().casefold())
            placements.append({
                "placement_id": item["placement_id"],
                "company_id": cid,
                "student_name": item["student_name"],
                "enrollment_no": item["enrollment_no"],
                "branch_code": item["branch_code"],
                "company_name": item["company_name"],
                "designation": item.get("designation") or "—",
                "package_lpa": item.get("package_lpa"),
                "placement_type": ptype,
                "placed_date_formatted": item.get("placed_date_formatted") or "",
            })

        return jsonify({"success": True, "placements": placements})
    except Exception as e:
        current_app.logger.exception(f"Error fetching HOD placements: {e}")
        return jsonify({"success": False, "message": "Failed to load placements"}), 500


@hod_bp.route("/api/hod/announcements", methods=["GET"])
@hod_required
def api_hod_announcements():
    """Retrieve only published PCE announcements."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        rows = fetch_all("""
            SELECT a.announcement_id, a.title, a.description,
                   a.created_at, u.username as author_name
            FROM announcements a
            LEFT JOIN users u ON a.created_by = u.user_id
            WHERE a.status = 'PUBLISHED' AND a.campus_id = %s
            ORDER BY a.created_at DESC
            LIMIT 50
        """, (campus_id,))

        announcements = []
        for r in rows:
            announcements.append({
                "announcement_id": r["announcement_id"],
                "title": r.get("title") or "Notice",
                "description": r.get("description") or "",
                "author_name": r.get("author_name") or "TPO Office",
                "created_at_formatted": r["created_at"].strftime("%d %b %Y, %I:%M %p") if r.get("created_at") else ""
            })

        return jsonify({"success": True, "announcements": announcements})
    except Exception as e:
        current_app.logger.exception(f"Error loading announcements: {e}")
        return jsonify({"success": False, "message": "Failed to load announcements"}), 500


@hod_bp.route("/api/hod/notifications", methods=["GET"])
@hod_required
def api_hod_notifications():
    """Retrieve notifications directed to current HOD user."""
    try:
        user_id = session.get("user_id")
        rows = fetch_all("""
            SELECT notification_id, title, message, notification_type, is_read, created_at
            FROM notifications
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT 50
        """, (user_id,))

        notifs = []
        for r in rows:
            notifs.append({
                "notification_id": r["notification_id"],
                "title": r.get("title") or "",
                "message": r.get("message") or "",
                "notification_type": r.get("notification_type") or "SYSTEM",
                "is_read": bool(r.get("is_read")),
                "created_at_formatted": r["created_at"].strftime("%d %b %Y, %I:%M %p") if r.get("created_at") else ""
            })

        return jsonify({"success": True, "notifications": notifs})
    except Exception as e:
        current_app.logger.exception(f"Error fetching notifications: {e}")
        return jsonify({"success": False, "message": "Failed to load notifications"}), 500


@hod_bp.route("/api/hod/notifications/read-all", methods=["POST"])
@hod_required
def api_hod_notifications_read_all():
    """Mark all notifications as read for current user."""
    try:
        user_id = session.get("user_id")
        execute_query("""
            UPDATE notifications
            SET is_read = 1
            WHERE user_id = %s
        """, (user_id,))
        return jsonify({"success": True, "message": "All notifications marked as read"})
    except Exception as e:
        current_app.logger.exception(f"Error updating notifications: {e}")
        return jsonify({"success": False, "message": "Failed to update notifications"}), 500


@hod_bp.route("/api/hod/profile", methods=["POST"])
@hod_required
def api_hod_update_profile():
    """Update contact email for current HOD user."""
    try:
        data = request.get_json() or {}
        email = data.get("email", "").strip()

        if not email or "@" not in email:
            return jsonify({"success": False, "message": "Please provide a valid official email address"}), 400

        user_id = session.get("user_id")
        execute_query("""
            UPDATE users
            SET email = %s, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s
        """, (email, user_id))

        session["email"] = email
        return jsonify({"success": True, "message": "Contact profile updated successfully"})
    except Exception as e:
        current_app.logger.exception(f"Error updating profile: {e}")
        return jsonify({"success": False, "message": "Failed to update profile"}), 500


@hod_bp.route("/api/hod/placement-overview", methods=["GET"])
@hod_required
def api_hod_placement_overview():
    """Detailed departmental placement analytics by branch, company, and package."""
    try:
        user_id = session.get("user_id")
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not allowed_branch_ids:
            allowed_branch_ids = ["__none__"]

        from flask import g
        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(allowed_branch_ids))
        params_branch = list(allowed_branch_ids)

        from services.pce_excel_source import HOD_BRANCH_CODE_TO_EXCEL_BRANCH, load_hod_excel_department_data

        # 1. Branch-by-branch eligibility from DB combined with Excel placement truth (single branch aggregation)
        branch_stats_rows = fetch_all(f"""
            SELECT b.branch_id, b.branch_name, b.branch_code,
                   COALESCE(stu_b.total_students, 0) as total_students,
                   COALESCE(stu_b.eligible_students, 0) as eligible_students
            FROM branches b
            JOIN courses co ON co.course_id = b.course_id
            LEFT JOIN (
                SELECT s.branch_id,
                       COUNT(*) as total_students,
                       SUM(CASE WHEN (s.cgpa >= 6.0 OR s.cgpa IS NULL) AND (s.backlogs = 0 OR s.backlogs IS NULL) THEN 1 ELSE 0 END) as eligible_students
                FROM students s
                WHERE s.campus_id = %s AND s.status = 'ACTIVE' AND s.branch_id IN ({fmt})
                GROUP BY s.branch_id
            ) stu_b ON stu_b.branch_id = b.branch_id
            WHERE b.branch_id IN ({fmt}) AND co.campus_id = %s
            ORDER BY b.branch_name ASC
        """, tuple([campus_id] + params_branch + params_branch + [campus_id]))

        branch_codes = [r.get("branch_code") for r in branch_stats_rows if r.get("branch_code")]
        excel_dept = load_hod_excel_department_data(branch_codes) if branch_codes else {"per_branch": {}, "top_companies": [], "placement_types": {}}
        per_branch = excel_dept.get("per_branch", {})

        branches_data = []
        for r in branch_stats_rows:
            ex_b = HOD_BRANCH_CODE_TO_EXCEL_BRANCH.get(str(r.get("branch_code") or "").strip().upper())
            ex_stat = per_branch.get(ex_b, {}) if ex_b else {}
            tot = ex_stat.get("total_students") or r["total_students"] or 0
            plc = ex_stat.get("placed_students", 0)
            rate = round((plc / tot * 100), 1) if tot > 0 else 0.0
            branches_data.append({
                "branch_id": r["branch_id"],
                "branch_name": r["branch_name"],
                "branch_code": r["branch_code"],
                "total_students": tot,
                "eligible_students": r["eligible_students"] or 0,
                "placed_students": plc,
                "total_offers": ex_stat.get("total_offers", 0),
                "placement_rate": rate,
                "avg_package": ex_stat.get("avg_package", 0.0),
                "max_package": ex_stat.get("max_package", 0.0),
            })

        # 2. Top recruiting companies from authoritative Excel
        comp_id_map = _company_name_to_id_map(resolve_pce_campus_id())
        companies_data = []
        for c in excel_dept.get("top_companies", []):
            cid = comp_id_map.get(str(c["company_name"]).strip().casefold())
            companies_data.append({
                "company_id": cid,
                "company_name": c["company_name"],
                "hires_count": c["hires_count"],
                "avg_package": c["avg_package"],
                "max_package": c["max_package"],
            })

        return jsonify({
            "success": True,
            "branches": branches_data,
            "branch_breakdown": branches_data,
            "top_companies": companies_data,
            "placement_types": excel_dept.get("placement_types", {}),
        })
    except Exception as e:
        current_app.logger.exception(f"Error in api_hod_placement_overview: {e}")
        return jsonify({"success": False, "message": "Failed to load placement overview"}), 500


@hod_bp.route("/api/hod/reports", methods=["GET"])
@hod_required
def api_hod_reports():
    """Consolidated departmental placement reports and action list grounded in authoritative Excel."""
    try:
        user_id = session.get("user_id")
        allowed_branch_ids = get_hod_dept_branch_ids(user_id)
        if not allowed_branch_ids:
            allowed_branch_ids = ["__none__"]

        from services.pce_excel_source import load_hod_excel_department_data
        branch_rows = _get_hod_branch_rows(allowed_branch_ids)
        branch_codes = [r.get("branch_code") for r in branch_rows if r.get("branch_code")]
        excel_dept = load_hod_excel_department_data(branch_codes) if branch_codes else {"high_achievers": [], "student_map": {}}
        student_map = excel_dept.get("student_map", {})

        from flask import g
        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(allowed_branch_ids))
        params_branch = list(allowed_branch_ids)

        # Eligible students from DB filtered against authoritative Excel placement status
        candidate_rows = fetch_all(f"""
            SELECT s.student_id, s.enrollment_no, s.first_name, s.last_name, s.cgpa, s.email, s.phone,
                   b.branch_code
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.status = 'ACTIVE' AND s.campus_id=%s AND s.branch_id IN ({fmt})
              AND (s.cgpa >= 6.0 OR s.cgpa IS NULL)
              AND (s.backlogs = 0 OR s.backlogs IS NULL)
            ORDER BY s.cgpa DESC, s.enrollment_no ASC
        """, tuple([campus_id] + params_branch))

        unplaced_eligible = []
        for u in candidate_rows:
            reg_u = str(u.get("enrollment_no") or "").strip().upper()
            if reg_u and reg_u in student_map:
                continue
            unplaced_eligible.append({
                "student_name": _clean_hod_student_name(u.get("first_name"), u.get("last_name")),
                "enrollment_no": u.get("enrollment_no") or "",
                "branch_code": u.get("branch_code") or "",
                "cgpa": float(u["cgpa"]) if u.get("cgpa") is not None else None,
                "email": u.get("email") or "",
                "phone": u.get("phone") or "",
            })
            if len(unplaced_eligible) >= 30:
                break

        top_placements_list = [
            {
                "student_name": item["student_name"],
                "enrollment_no": item["enrollment_no"],
                "branch_code": item["branch_code"],
                "company_name": item["company_name"],
                "designation": item.get("designation") or "—",
                "package_lpa": item.get("package_lpa"),
                "placed_date": item.get("placed_date_formatted") or "",
            }
            for item in excel_dept.get("high_achievers", [])
        ]

        return jsonify({
            "success": True,
            "top_placements": top_placements_list,
            "high_achievers": top_placements_list,
            "unplaced_eligible": unplaced_eligible,
        })
    except Exception as e:
        current_app.logger.exception(f"Error in api_hod_reports: {e}")
        return jsonify({"success": False, "message": "Failed to load reports"}), 500
