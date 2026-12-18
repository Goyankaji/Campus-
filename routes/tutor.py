"""
=========================================================
CAMPUS PLACEMENT MANAGEMENT SYSTEM
TUTOR (CLASS MENTOR) PORTAL
ROUTES & CONTROLLER
Poornima College of Engineering
=========================================================
"""

import os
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
    g,
)

from database.db_helper import fetch_one, fetch_all, execute_query
from routes.pce_scope import pce_user_access, resolve_pce_campus_id


tutor_bp = Blueprint("tutor", __name__, url_prefix="")


@tutor_bp.before_request
def _enforce_pce_tutor_boundary():
    if not session.get("user_id"):
        return None
    role = str(session.get("role_name") or "").upper()
    if role not in ("TUTOR", "ADMIN"):
        return None
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return (jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503) if request.path.startswith("/api/") else ("PCE campus scope is unavailable", 503)
    if not pce_user_access("ADMIN" if role == "ADMIN" else "TUTOR", session.get("user_id")):
        return (jsonify({"success": False, "message": "Access is restricted to PCE-assigned mentees"}), 403) if request.path.startswith("/api/") else ("Access is restricted to PCE-assigned mentees", 403)
    g.pce_campus_id = campus_id


# =========================================================
# RBAC DECORATOR & USER CONTEXT
# =========================================================

def tutor_required(f):
    """Ensure user is logged in with TUTOR or ADMIN role."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Authentication required"}), 401
            flash("Please login to access the Tutor portal.", "error")
            return redirect(url_for("index"))

        role_name = str(session.get("role_name", "")).upper()
        if role_name not in ("TUTOR", "ADMIN"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Access denied. Tutor privileges required."}), 403
            flash("Access denied. Tutor privileges required.", "error")
            return redirect(url_for("dashboard_redirect"))

        return f(*args, **kwargs)
    return decorated_function


def get_current_tutor():
    """Fetch current Tutor user and faculty profile details."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = fetch_one("""
        SELECT u.user_id, u.username, u.email, u.campus_id, u.last_login_at,
               c.campus_name, c.campus_code, r.role_name,
               f.faculty_id, f.employee_id, f.designation, f.joining_date, f.status as faculty_status
        FROM users u
        LEFT JOIN campuses c ON u.campus_id = c.campus_id
        LEFT JOIN roles r ON CAST(r.role_id AS CHAR) = CAST(u.role_id AS CHAR)
        LEFT JOIN faculty f ON u.user_id = f.user_id AND f.faculty_type = 'TUTOR'
        WHERE u.user_id = %s
        LIMIT 1
    """, (user_id,))
    return user


def get_tutor_mentee_ids(user_id):
    """
    Fetch all student_ids strictly assigned to this Tutor as mentees in tutor_mentees.
    STRICT DATA ISOLATION RULE: Never fallback to arbitrary students.
    If no mentees are assigned, return an empty list.
    """
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return []
    # Resolve only the Tutor's verified PCE faculty identity. The assignment
    # rows are then intersected with PCE students below.
    fac = fetch_one("""
        SELECT f.faculty_id
        FROM faculty f
        JOIN users u ON u.user_id = f.user_id
        WHERE f.user_id = %s AND f.faculty_type = 'TUTOR'
          AND f.campus_id = %s AND u.campus_id = %s
        LIMIT 1
    """, (user_id, campus_id, campus_id))
    if not fac:
        return []
    rows = fetch_all("""
        SELECT tm.student_id FROM tutor_mentees tm
        JOIN students s ON s.student_id=tm.student_id
        WHERE tm.faculty_id=%s AND s.campus_id=%s
    """, (fac["faculty_id"],campus_id))
    return [r["student_id"] for r in rows] if rows else []


def is_student_assigned_to_tutor(user_id, student_id):
    """
    Check if a specific student is officially assigned to the logged-in tutor.
    Returns True if assigned, False otherwise.
    """
    if not user_id or not student_id:
        return False
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return False
    row = fetch_one("""
        SELECT 1 FROM tutor_mentees tm
        JOIN faculty f ON tm.faculty_id = f.faculty_id
        JOIN students s ON s.student_id=tm.student_id
        WHERE f.user_id = %s AND tm.student_id = %s
          AND f.campus_id=%s AND s.campus_id=%s
        LIMIT 1
    """, (user_id, student_id, campus_id, campus_id))
    return bool(row)


def is_request_assigned_to_tutor(user_id, request_id):
    """
    Check if a specific request was submitted by an officially assigned mentee of this tutor.
    """
    if not user_id or not request_id:
        return False
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return False
    row = fetch_one("""
        SELECT 1 FROM student_requests r
        JOIN tutor_mentees tm ON r.student_id = tm.student_id
        JOIN faculty f ON tm.faculty_id = f.faculty_id
        JOIN students s ON s.student_id=r.student_id
        WHERE f.user_id = %s AND r.request_id = %s
          AND f.campus_id=%s AND s.campus_id=%s
        LIMIT 1
    """, (user_id, request_id, campus_id, campus_id))
    return bool(row)


# =========================================================
# PAGE ROUTES
# =========================================================

@tutor_bp.route("/tutor/dashboard", methods=["GET"])
@tutor_required
def tutor_dashboard():
    """Mentee Placement & Academic Dashboard."""
    user = get_current_tutor()
    return render_template("tutor/dashboard.html", user=user)


@tutor_bp.route("/tutor/students", methods=["GET"])
@tutor_required
def tutor_students():
    """Assigned Mentee Students Directory with academic & placement overview."""
    user = get_current_tutor()
    return render_template("tutor/students.html", user=user)


@tutor_bp.route("/tutor/students/<student_id>", methods=["GET"])
@tutor_required
def tutor_student_profile(student_id):
    """
    Mentee Detailed Student Profile & Academic Dossier.
    Enforces strict mentee isolation: Tutor can ONLY view their assigned students.
    """
    user_id = session.get("user_id")
    if not is_student_assigned_to_tutor(user_id, student_id):
        flash("Access Denied: You can only view profiles of your officially assigned mentees.", "error")
        return redirect(url_for("tutor.tutor_students"))

    user = get_current_tutor()
    return render_template("tutor/student_profile.html", student_id=student_id, user=user)


@tutor_bp.route("/tutor/academic-progress", methods=["GET"])
@tutor_required
def tutor_academic_progress():
    """Mentee Academic Performance & CGPA/Backlog Progression Tracker."""
    user = get_current_tutor()
    return render_template("tutor/academic_progress.html", user=user)


@tutor_bp.route("/tutor/placement-drives", methods=["GET"])
@tutor_required
def tutor_placement_drives():
    """Institutional Placement Drives Directory with mentee participation metrics."""
    user = get_current_tutor()
    return render_template("tutor/placement_drives.html", user=user)


@tutor_bp.route("/tutor/placement-drives/<drive_id>", methods=["GET"])
@tutor_required
def tutor_drive_details(drive_id):
    """Placement Drive Dossier & Mentee Participation Breakdown."""
    user = get_current_tutor()
    return render_template("tutor/drive_details.html", drive_id=drive_id, user=user)


@tutor_bp.route("/tutor/placement-progress", methods=["GET"])
@tutor_required
def tutor_placement_progress():
    """Mentee Placement Pipeline & Funnel Progression Overview."""
    user = get_current_tutor()
    return render_template("tutor/placement_progress.html", user=user)


@tutor_bp.route("/tutor/placement-records", methods=["GET"])
@tutor_bp.route("/tutor/placements", methods=["GET"])
@tutor_required
def tutor_placement_records():
    """Confirmed Placement Records for assigned mentees."""
    user = get_current_tutor()
    return render_template("tutor/placement_records.html", user=user)


@tutor_bp.route("/tutor/requests", methods=["GET"])
@tutor_required
def tutor_requests():
    """Mentee Student Approval Requests Monitoring (All Requests)."""
    user = get_current_tutor()
    return render_template("tutor/requests.html", initial_type="ALL", user=user)


@tutor_bp.route("/tutor/requests/off-campus", methods=["GET"])
@tutor_required
def tutor_requests_off_campus():
    """Mentee Off-Campus Requests Monitoring."""
    user = get_current_tutor()
    return render_template("tutor/requests.html", initial_type="OFF_CAMPUS", user=user)


@tutor_bp.route("/tutor/requests/noc", methods=["GET"])
@tutor_required
def tutor_requests_noc():
    """Mentee NOC Requests Monitoring."""
    user = get_current_tutor()
    return render_template("tutor/requests.html", initial_type="NOC", user=user)


@tutor_bp.route("/tutor/requests/pre-placement", methods=["GET"])
@tutor_required
def tutor_requests_pre_placement():
    """Mentee Pre-Placement Requests Monitoring."""
    user = get_current_tutor()
    return render_template("tutor/requests.html", initial_type="PRE_PLACEMENT", user=user)


@tutor_bp.route("/tutor/requests/startup", methods=["GET"])
@tutor_required
def tutor_requests_startup():
    """Mentee Startup Approval Requests Monitoring."""
    user = get_current_tutor()
    return render_template("tutor/requests.html", initial_type="STARTUP", user=user)


@tutor_bp.route("/tutor/requests/<request_id>", methods=["GET"])
@tutor_required
def tutor_request_details(request_id):
    """
    Mentee Student Request Dossier & Dual-Approval Tracking.
    Enforces strict mentee isolation: Tutor can ONLY view requests of assigned mentees.
    """
    user_id = session.get("user_id")
    if not is_request_assigned_to_tutor(user_id, request_id):
        flash("Access Denied: You can only view requests submitted by your assigned mentees.", "error")
        return redirect(url_for("tutor.tutor_requests"))

    user = get_current_tutor()
    return render_template("tutor/request_details.html", request_id=request_id, user=user)


@tutor_bp.route("/tutor/announcements", methods=["GET"])
@tutor_required
def tutor_announcements():
    """Campus & Faculty Announcements Notice Board."""
    user = get_current_tutor()
    return render_template("tutor/announcements.html", user=user)


@tutor_bp.route("/tutor/notifications", methods=["GET"])
@tutor_required
def tutor_notifications():
    """Mentee & Placement Notifications Center."""
    user = get_current_tutor()
    return render_template("tutor/notifications.html", user=user)


@tutor_bp.route("/tutor/profile", methods=["GET"])
@tutor_required
def tutor_profile():
    """Tutor Faculty Profile Details."""
    user = get_current_tutor()
    return render_template("tutor/profile.html", user=user)


@tutor_bp.route("/tutor/settings", methods=["GET"])
@tutor_required
def tutor_settings():
    """Tutor Portal Settings & Appearance."""
    user = get_current_tutor()
    return render_template("tutor/settings.html", user=user)


# =========================================================
# STRICT SECURITY / RBAC WRITE-BLOCKERS
# =========================================================

@tutor_bp.route("/api/tutor/requests/<request_id>/action", methods=["POST"])
@tutor_required
def api_tutor_request_action(request_id):
    """
    STRICT SECURITY RULE:
    Tutor is strictly a READ-ONLY / MONITORING role.
    Dual-approval authority rests exclusively with TPO and Higher Authority.
    Any attempt to execute an approval/rejection action from Tutor role returns 403 Forbidden.
    """
    return jsonify({
        "success": False,
        "message": "Access Denied: Tutor role does not possess approval authority. Dual-approval authority is restricted to TPO and Higher Authority."
    }), 403


@tutor_bp.route("/api/tutor/placement-drives", methods=["POST"])
@tutor_bp.route("/api/tutor/placement-drives/<drive_id>", methods=["PUT", "DELETE"])
@tutor_required
def api_tutor_block_drives_write(drive_id=None):
    """Tutor cannot create, modify, or delete placement drives."""
    return jsonify({
        "success": False,
        "message": "Access Denied: Tutor role is strictly read-only and cannot create or modify placement drives."
    }), 403


@tutor_bp.route("/api/tutor/companies", methods=["POST"])
@tutor_bp.route("/api/tutor/companies/<company_id>", methods=["PUT", "DELETE"])
@tutor_required
def api_tutor_block_companies_write(company_id=None):
    """Tutor cannot create, modify, or delete companies."""
    return jsonify({
        "success": False,
        "message": "Access Denied: Tutor role is strictly read-only and cannot create or modify corporate partners."
    }), 403


@tutor_bp.route("/api/tutor/placements", methods=["POST"])
@tutor_bp.route("/api/tutor/placements/<placement_id>", methods=["PUT", "DELETE"])
@tutor_required
def api_tutor_block_placements_write(placement_id=None):
    """Tutor cannot create, modify, or delete placement records."""
    return jsonify({
        "success": False,
        "message": "Access Denied: Tutor role is strictly read-only and cannot alter placement records."
    }), 403


@tutor_bp.route("/api/tutor/students/<student_id>/academic", methods=["POST", "PUT"])
@tutor_required
def api_tutor_block_student_academic_write(student_id):
    """Tutor cannot alter official student academic records or backlogs."""
    return jsonify({
        "success": False,
        "message": "Access Denied: Tutor role is strictly read-only and cannot alter student academic records."
    }), 403


# =========================================================
# API ENDPOINTS
# =========================================================

@tutor_bp.route("/api/tutor/branches", methods=["GET"])
@tutor_required
def api_tutor_branches():
    """Retrieve list of branches where tutor has assigned mentees."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({"success": True, "branches": []})

        fmt = ','.join(['%s'] * len(mentee_ids))
        branches = fetch_all(f"""
            SELECT DISTINCT b.branch_id, b.branch_name, b.branch_code
            FROM branches b
            JOIN students s ON b.branch_id = s.branch_id
            WHERE s.student_id IN ({fmt})
            ORDER BY b.branch_name ASC
        """, tuple(mentee_ids))
        return jsonify({"success": True, "branches": branches})
    except Exception as e:
        current_app.logger.exception(f"Error fetching branches: {e}")
        return jsonify({"success": False, "message": "Failed to load branches"}), 500


@tutor_bp.route("/api/tutor/dashboard-stats", methods=["GET"])
@tutor_required
def api_tutor_dashboard_stats():
    """Retrieve mentee batch KPIs, request queues, charts, and recent placements."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({
                "success": True,
                "stats": {
                    "total_students": 0, "placed_students": 0, "placement_rate": 0.0,
                    "avg_cgpa": 0.0, "backlog_students": 0, "avg_package": 0.0,
                    "max_package": 0.0, "pending_requests": 0
                },
                "recent_requests": [],
                "recent_placements": [],
                "charts": {
                    "placement_status": {"placed": 0, "unplaced": 0},
                    "package_brackets": {"under_5": 0, "5_to_10": 0, "10_to_15": 0, "above_15": 0},
                    "request_types": {"OFF_CAMPUS": 0, "NOC": 0, "PRE_PLACEMENT": 0, "STARTUP": 0},
                    "cgpa_distribution": {"excellent": 0, "good": 0, "average": 0, "low": 0},
                    "backlog_distribution": {"zero": 0, "one": 0, "two_or_more": 0}
                }
            })

        req_branch_id = request.args.get("branch_id")
        branch_filter = ""
        branch_params = []
        if req_branch_id and req_branch_id != "ALL":
            branch_filter = " AND s.branch_id = %s"
            branch_params.append(req_branch_id)

        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(mentee_ids))
        base_params = list(mentee_ids) + branch_params

        # 1. Total students, academic KPIs & distributions in a single scan
        stu_agg = fetch_one(f"""
            SELECT
                COUNT(*) as count,
                COALESCE(AVG(s.cgpa), 0) as avg_cgpa,
                COUNT(CASE WHEN s.backlogs > 0 THEN 1 END) as backlog_students,
                COUNT(CASE WHEN s.cgpa >= 8.5 THEN 1 END) as excellent,
                COUNT(CASE WHEN s.cgpa >= 7.5 AND s.cgpa < 8.5 THEN 1 END) as good,
                COUNT(CASE WHEN s.cgpa >= 6.5 AND s.cgpa < 7.5 THEN 1 END) as average,
                COUNT(CASE WHEN s.cgpa < 6.5 OR s.cgpa IS NULL THEN 1 END) as low,
                COUNT(CASE WHEN s.backlogs = 0 OR s.backlogs IS NULL THEN 1 END) as zero,
                COUNT(CASE WHEN s.backlogs = 1 THEN 1 END) as one,
                COUNT(CASE WHEN s.backlogs >= 2 THEN 1 END) as two_or_more
            FROM students s
            WHERE s.student_id IN ({fmt}) {branch_filter}
        """, tuple(base_params)) or {}
        total_students = stu_agg.get("count", 0) or 0
        avg_cgpa = round(float(stu_agg.get("avg_cgpa") or 0.0), 2)
        backlog_students = stu_agg.get("backlog_students", 0) or 0

        # 2. Placed students, packages & brackets in a single scan
        placement_stats_row = fetch_one(f"""
            SELECT
                COUNT(DISTINCT p.student_id) as placed_students,
                COALESCE(AVG(p.package_lpa), 0) as avg_package,
                COALESCE(MAX(p.package_lpa), 0) as max_package,
                COUNT(CASE WHEN p.package_lpa < 5.0 THEN 1 END) as bracket_under_5,
                COUNT(CASE WHEN p.package_lpa >= 5.0 AND p.package_lpa < 10.0 THEN 1 END) as bracket_5_to_10,
                COUNT(CASE WHEN p.package_lpa >= 10.0 AND p.package_lpa < 15.0 THEN 1 END) as bracket_10_to_15,
                COUNT(CASE WHEN p.package_lpa >= 15.0 THEN 1 END) as bracket_above_15
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            LEFT JOIN placement_drives pd ON pd.drive_id=p.drive_id
            WHERE s.student_id IN ({fmt}) {branch_filter}
              AND (p.drive_id IS NULL OR pd.campus_id=%s)
        """, tuple(base_params + [campus_id])) or {}

        placed_students = placement_stats_row.get("placed_students", 0) or 0
        avg_package = float(placement_stats_row.get("avg_package") or 0.0)
        max_package = float(placement_stats_row.get("max_package") or 0.0)
        placement_rate = round((placed_students / total_students * 100), 1) if total_students > 0 else 0.0

        # 3. Pending requests in mentee batch
        pending_req_row = fetch_one(f"""
            SELECT COUNT(*) as count
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            WHERE r.final_status IN ('PENDING', 'HOD_PENDING', 'AUTHORITY_PENDING', 'TPO_PENDING')
              AND s.student_id IN ({fmt}) {branch_filter}
        """, tuple(base_params))
        pending_requests = pending_req_row["count"] if pending_req_row else 0

        # 4. Recent Requests Queue (Top 5)
        recent_requests_rows = fetch_all(f"""
            SELECT r.request_id, r.request_type, r.title, r.company_name, r.package_lpa,
                   r.hod_status, r.tpo_status, r.authority_status, r.final_status, r.submitted_at,
                   s.enrollment_no, s.first_name, s.last_name, b.branch_code
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.student_id IN ({fmt}) {branch_filter}
            ORDER BY r.submitted_at DESC
            LIMIT 5
        """, tuple(base_params))

        recent_requests = []
        for r in recent_requests_rows:
            recent_requests.append({
                "request_id": r["request_id"],
                "request_type": r["request_type"],
                "title": r.get("title") or "",
                "company_name": r.get("company_name") or "",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "hod_status": r.get("hod_status") or "PENDING",
                "tpo_status": r["tpo_status"],
                "authority_status": r["authority_status"],
                "final_status": r["final_status"],
                "student_name": f"{r.get('first_name', '')} {r.get('last_name', '')}".strip(),
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "submitted_at_formatted": r["submitted_at"].strftime("%d %b %Y") if r.get("submitted_at") else ""
            })

        # 5. Recent Placements (Top 5)
        recent_placements_rows = fetch_all(f"""
            SELECT p.placement_id, pd.job_role as designation, p.package_lpa, COALESCE(p.joining_date, p.created_at) as placed_date,
                   c.company_name,
                   s.enrollment_no, s.first_name, s.last_name, b.branch_code
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            LEFT JOIN companies c ON p.company_id = c.company_id
            LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.student_id IN ({fmt}) {branch_filter}
              AND (p.drive_id IS NULL OR pd.campus_id=%s)
            ORDER BY COALESCE(p.joining_date, p.created_at) DESC, p.created_at DESC
            LIMIT 5
        """, tuple(base_params + [campus_id]))

        recent_placements = []
        for p in recent_placements_rows:
            recent_placements.append({
                "placement_id": p["placement_id"],
                "company_name": p.get("company_name") or "Corporate Partner",
                "designation": p.get("designation") or "Associate Engineer",
                "package_lpa": float(p["package_lpa"]) if p.get("package_lpa") else None,
                "student_name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
                "enrollment_no": p.get("enrollment_no", ""),
                "branch_code": p.get("branch_code", ""),
                "placed_date_formatted": p["placed_date"].strftime("%d %b %Y") if p.get("placed_date") else ""
            })

        # 6. Mentee Charts Data (5 Real Charts)
        unplaced_students = max(0, total_students - placed_students)

        req_type_rows = fetch_all(f"""
            SELECT r.request_type, COUNT(*) as count
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            WHERE s.student_id IN ({fmt}) {branch_filter}
            GROUP BY r.request_type
        """, tuple(base_params))
        req_types_map = {r["request_type"]: r["count"] for r in req_type_rows}

        return jsonify({
            "success": True,
            "stats": {
                "total_students": total_students,
                "placed_students": placed_students,
                "placement_rate": placement_rate,
                "avg_cgpa": avg_cgpa,
                "backlog_students": backlog_students,
                "avg_package": avg_package,
                "max_package": max_package,
                "pending_requests": pending_requests
            },
            "recent_requests": recent_requests,
            "recent_placements": recent_placements,
            "charts": {
                "placement_status": {
                    "placed": placed_students,
                    "unplaced": unplaced_students
                },
                "package_brackets": {
                    "under_5": int(placement_stats_row.get("bracket_under_5") or 0),
                    "5_to_10": int(placement_stats_row.get("bracket_5_to_10") or 0),
                    "10_to_15": int(placement_stats_row.get("bracket_10_to_15") or 0),
                    "above_15": int(placement_stats_row.get("bracket_above_15") or 0)
                },
                "request_types": {
                    "OFF_CAMPUS": req_types_map.get("OFF_CAMPUS", 0),
                    "NOC": req_types_map.get("NOC", 0),
                    "PRE_PLACEMENT": req_types_map.get("PRE_PLACEMENT", 0),
                    "STARTUP": req_types_map.get("STARTUP", 0)
                },
                "cgpa_distribution": {
                    "excellent": int(stu_agg.get("excellent") or 0),
                    "good": int(stu_agg.get("good") or 0),
                    "average": int(stu_agg.get("average") or 0),
                    "low": int(stu_agg.get("low") or 0)
                },
                "backlog_distribution": {
                    "zero": int(stu_agg.get("zero") or 0),
                    "one": int(stu_agg.get("one") or 0),
                    "two_or_more": int(stu_agg.get("two_or_more") or 0)
                }
            }
        })
    except Exception as e:
        current_app.logger.exception(f"Error in api_tutor_dashboard_stats: {e}")
        return jsonify({"success": False, "message": "Failed to load dashboard metrics"}), 500


@tutor_bp.route("/api/tutor/students", methods=["GET"])
@tutor_required
def api_tutor_students():
    """Retrieve students directory filtered strictly by mentee batch."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({"success": True, "students": []})

        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(mentee_ids))
        branch_id = request.args.get("branch_id")
        placement_status = request.args.get("placement_status")
        backlogs = request.args.get("backlogs")
        search = request.args.get("search", "").strip()

        sql = f"""
            SELECT s.student_id, s.registration_no, s.enrollment_no, s.roll_no, s.first_name, s.last_name, s.student_name,
                   s.cgpa, s.backlogs, s.tenth_percentage, s.twelfth_percentage,
                   s.phone, s.email, s.student_status,
                   b.branch_name, b.branch_code,
                   COALESCE(plc.placement_count, 0) as placement_count,
                   plc.highest_package
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN (
                SELECT p.student_id,
                       COUNT(*) as placement_count,
                       MAX(p.package_lpa) as highest_package
                FROM placements p
                LEFT JOIN placement_drives pd ON pd.drive_id = p.drive_id
                WHERE p.student_id IN ({fmt})
                  AND (p.drive_id IS NULL OR pd.campus_id = %s)
                GROUP BY p.student_id
            ) plc ON plc.student_id = s.student_id
            WHERE s.student_id IN ({fmt})
        """
        params = list(mentee_ids) + [campus_id] + list(mentee_ids)

        if branch_id and branch_id != "ALL":
            sql += " AND s.branch_id = %s"
            params.append(branch_id)

        if placement_status == "PLACED":
            sql += " AND COALESCE(plc.placement_count, 0) > 0"
        elif placement_status == "UNPLACED":
            sql += " AND COALESCE(plc.placement_count, 0) = 0"

        if backlogs == "NO_BACKLOGS":
            sql += " AND (s.backlogs = 0 OR s.backlogs IS NULL)"
        elif backlogs == "HAS_BACKLOGS":
            sql += " AND s.backlogs > 0"

        if search:
            sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR s.email LIKE %s OR s.phone LIKE %s)"
            p = f"%{search}%"
            params.extend([p, p, p, p, p])

        try:
            row_limit = max(1, min(1000, int(request.args.get("limit", "300"))))
        except (TypeError, ValueError):
            row_limit = 300
        sql += " ORDER BY s.enrollment_no ASC LIMIT %s"
        rows = fetch_all(sql, tuple(params + [row_limit]))

        placed_company_map = {}
        placed_student_ids = [r["student_id"] for r in rows if (r.get("placement_count") or 0) > 0]
        if placed_student_ids:
            pmarks = ",".join(["%s"] * len(placed_student_ids))
            comp_rows = fetch_all(f"""
                SELECT p.student_id, c.company_name
                FROM placements p
                JOIN companies c ON p.company_id = c.company_id
                LEFT JOIN placement_drives pd ON pd.drive_id = p.drive_id
                WHERE p.student_id IN ({pmarks})
                  AND (p.drive_id IS NULL OR pd.campus_id = %s)
                ORDER BY p.package_lpa DESC
            """, tuple(placed_student_ids + [campus_id]))
            for cr in comp_rows:
                placed_company_map.setdefault(cr["student_id"], cr.get("company_name") or "")

        students = []
        for s in rows:
            name = s.get("student_name") or f"{s.get('first_name', '')} {s.get('last_name', '')}".strip()
            cgpa_val = float(s["cgpa"]) if s.get("cgpa") is not None else None
            bl_val = s.get("backlogs") or 0

            # Academic status tag
            if bl_val > 0 or (cgpa_val is not None and cgpa_val < 6.0):
                academic_tag = "High Risk"
            elif cgpa_val is not None and cgpa_val < 7.0:
                academic_tag = "Watchlist"
            else:
                academic_tag = "Good Standing"

            students.append({
                "student_id": s["student_id"],
                "student_name": name,
                "registration_no": s.get("registration_no", ""),
                "enrollment_no": s.get("enrollment_no", ""),
                "roll_no": s.get("roll_no", ""),
                "branch_code": s.get("branch_code", ""),
                "branch_name": s.get("branch_name", ""),
                "cgpa": cgpa_val,
                "active_backlogs": bl_val,
                "tenth_percentage": float(s["tenth_percentage"]) if s.get("tenth_percentage") else None,
                "twelfth_percentage": float(s["twelfth_percentage"]) if s.get("twelfth_percentage") else None,
                "is_placed": (s.get("placement_count", 0) > 0),
                "placed_company": placed_company_map.get(s["student_id"], ""),
                "highest_package": float(s["highest_package"]) if s.get("highest_package") else None,
                "academic_tag": academic_tag,
                "student_status": s.get("student_status") or "ACTIVE",
                "phone": s.get("phone") or "",
                "email": s.get("email") or ""
            })

        return jsonify({
            "success": True, "students": students,
            "assigned_total": len(mentee_ids), "returned_count": len(students),
            "truncated": len(students) < len(mentee_ids) and not search and not branch_id and not placement_status and not backlogs,
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching Tutor students: {e}")
        return jsonify({"success": False, "message": "Failed to load students"}), 500


@tutor_bp.route("/api/tutor/students/<student_id>", methods=["GET"])
@tutor_required
def api_tutor_student_profile(student_id):
    """
    Retrieve full student profile for an assigned mentee.
    STRICT SECURITY CHECK: Must be an assigned mentee of this tutor.
    """
    try:
        user_id = session.get("user_id")
        if not is_student_assigned_to_tutor(user_id, student_id):
            return jsonify({
                "success": False,
                "message": "Access Denied: Student is not in your officially assigned mentee list."
            }), 403

        stu = fetch_one("""
            SELECT s.*, b.branch_name, b.branch_code, c.campus_name, c.campus_code,
                   cr.course_name, cr.course_code, sec.section_name,
                   (SELECT COUNT(*) FROM placements p LEFT JOIN placement_drives pd ON pd.drive_id=p.drive_id
                    WHERE p.student_id=s.student_id
                      AND (p.drive_id IS NULL OR pd.campus_id=%s)) as placement_count
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN campuses c ON s.campus_id = c.campus_id
            LEFT JOIN courses cr ON s.course_id = cr.course_id
            LEFT JOIN sections sec ON s.section_id = sec.section_id
            WHERE s.student_id = %s AND s.campus_id = %s
              AND EXISTS (
                  SELECT 1 FROM tutor_mentees tm
                  JOIN faculty tf ON tf.faculty_id = tm.faculty_id
                  WHERE tm.student_id = s.student_id AND tf.user_id = %s
                    AND tf.faculty_type = 'TUTOR' AND tf.campus_id = %s
              )
            LIMIT 1
        """, (g.pce_campus_id, student_id, g.pce_campus_id, user_id, g.pce_campus_id))

        if not stu:
            return jsonify({"success": False, "message": "Student record not found"}), 404

        # 1. Confirmed Placements
        placements_rows = fetch_all("""
            SELECT p.placement_id, p.placement_type, p.package_lpa, p.joining_date, p.created_at,
                   c.company_name, pd.job_role as designation
            FROM placements p
            JOIN students ps ON ps.student_id = p.student_id AND ps.campus_id = %s
            LEFT JOIN companies c ON p.company_id = c.company_id
            LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
            WHERE p.student_id = %s
              AND (p.drive_id IS NULL OR pd.campus_id=%s)
            ORDER BY COALESCE(p.joining_date, p.created_at) DESC
        """, (g.pce_campus_id, student_id, g.pce_campus_id))

        placements = []
        for p in placements_rows:
            placements.append({
                "placement_id": p["placement_id"],
                "company_name": p.get("company_name") or "Corporate Partner",
                "designation": p.get("designation") or "Associate Engineer",
                "package_lpa": float(p["package_lpa"]) if p.get("package_lpa") else None,
                "placement_type": p.get("placement_type") or "CAMPUS",
                "joining_date_formatted": p["joining_date"].strftime("%d %b %Y") if p.get("joining_date") else (p["created_at"].strftime("%d %b %Y") if p.get("created_at") else "-")
            })

        # 2. Drive Applications & Results
        apps_rows = fetch_all("""
            SELECT a.application_id, a.drive_id, a.application_status, a.applied_at,
                   pd.drive_name, pd.job_role, pd.package_lpa, pd.drive_date, pd.drive_status,
                   c.company_name
            FROM placement_applications a
            JOIN students applicant ON applicant.student_id = a.student_id AND applicant.campus_id = %s
            JOIN placement_drives pd ON a.drive_id = pd.drive_id
            LEFT JOIN companies c ON pd.company_id = c.company_id
            WHERE a.student_id = %s AND pd.campus_id = %s
            ORDER BY a.applied_at DESC
        """, (g.pce_campus_id, student_id, g.pce_campus_id))

        applications = []
        for a in apps_rows:
            # Fetch round results for this application
            round_results = fetch_all("""
                SELECT r.result_id, r.result_status, r.score, r.remarks, pr.round_name, pr.round_number
                FROM application_round_results r
                JOIN placement_rounds pr ON r.round_id = pr.round_id
                WHERE r.application_id = %s AND pr.drive_id = %s
                ORDER BY pr.round_number ASC
            """, (a["application_id"], a["drive_id"]))

            applications.append({
                "application_id": a["application_id"],
                "drive_id": a["drive_id"],
                "drive_name": a.get("drive_name") or "Placement Drive",
                "company_name": a.get("company_name") or "Partner",
                "job_role": a.get("job_role") or "Role",
                "package_lpa": float(a["package_lpa"]) if a.get("package_lpa") else None,
                "drive_status": a.get("drive_status") or "OPEN",
                "application_status": a.get("application_status") or "APPLIED",
                "applied_at_formatted": a["applied_at"].strftime("%d %b %Y") if a.get("applied_at") else "-",
                "rounds": [{
                    "round_name": rr.get("round_name") or f"Round {rr.get('round_number')}",
                    "status": rr.get("result_status") or "PENDING",
                    "score": float(rr["score"]) if rr.get("score") is not None else None,
                    "remarks": rr.get("remarks") or ""
                } for rr in round_results]
            })

        # 3. Student Requests History
        req_rows = fetch_all("""
            SELECT r.*
            FROM student_requests r
            JOIN students req_student ON req_student.student_id = r.student_id
            WHERE r.student_id = %s AND req_student.campus_id = %s
            ORDER BY r.submitted_at DESC
        """, (student_id, g.pce_campus_id))

        requests = []
        for r in req_rows:
            requests.append({
                "request_id": r["request_id"],
                "request_type": r["request_type"],
                "title": r.get("title") or "",
                "company_name": r.get("company_name") or "",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "hod_status": r.get("hod_status") or "PENDING",
                "hod_remarks": r.get("hod_remarks") or "",
                "tpo_status": r.get("tpo_status") or "PENDING",
                "tpo_remarks": r.get("tpo_remarks") or "",
                "authority_status": r.get("authority_status") or "PENDING",
                "authority_remarks": r.get("authority_remarks") or "",
                "final_status": r.get("final_status") or "PENDING",
                "submitted_at_formatted": r["submitted_at"].strftime("%d %b %Y") if r.get("submitted_at") else "-"
            })

        name = stu.get("student_name") or f"{stu.get('first_name', '')} {stu.get('last_name', '')}".strip()
        cgpa_val = float(stu["cgpa"]) if stu.get("cgpa") is not None else None
        backlogs_val = stu.get("backlogs") or 0

        # SGPAs
        sgpas = {}
        for sem in range(1, 9):
            k = f"sgpa_sem_{sem}"
            sgpas[f"sem_{sem}"] = float(stu[k]) if stu.get(k) is not None else None

        student_data = {
            "student_id": stu["student_id"],
            "student_name": name,
            "registration_no": stu.get("registration_no", ""),
            "enrollment_no": stu.get("enrollment_no", ""),
            "roll_no": stu.get("roll_no", ""),
            "email": stu.get("email", ""),
            "phone": stu.get("phone", ""),
            "gender": stu.get("gender", ""),
            "date_of_birth": stu["date_of_birth"].strftime("%d %b %Y") if stu.get("date_of_birth") else "",
            "address": stu.get("address", ""),
            "city": stu.get("city", ""),
            "state": stu.get("state", ""),
            "father_name": stu.get("father_name", ""),
            "father_mobile": stu.get("father_mobile", ""),
            "mother_name": stu.get("mother_name", ""),
            "branch_name": stu.get("branch_name", ""),
            "branch_code": stu.get("branch_code", ""),
            "course_name": stu.get("course_name", "B.Tech"),
            "section_name": stu.get("section_name", ""),
            "campus_name": stu.get("campus_name", "Poornima College of Engineering"),
            "cgpa": cgpa_val,
            "backlogs": backlogs_val,
            "tenth_percentage": float(stu["tenth_percentage"]) if stu.get("tenth_percentage") else None,
            "twelfth_percentage": float(stu["twelfth_percentage"]) if stu.get("twelfth_percentage") else None,
            "sgpas": sgpas,
            "is_placed": (len(placements) > 0),
            "student_status": stu.get("student_status") or "ACTIVE"
        }

        return jsonify({
            "success": True,
            "student": student_data,
            "placements": placements,
            "applications": applications,
            "requests": requests
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching student profile: {e}")
        return jsonify({"success": False, "message": "Failed to load student profile"}), 500


@tutor_bp.route("/api/tutor/academic-progress", methods=["GET"])
@tutor_required
def api_tutor_academic_progress():
    """
    Retrieve batch academic performance metrics, CGPA trajectories, and risk rosters.
    """
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({
                "success": True,
                "summary": {"avg_cgpa": 0.0, "clear_pct": 0.0, "at_risk_count": 0, "distinction_count": 0, "total": 0},
                "cgpa_distribution": {"distinction": 0, "first_div": 0, "second_div": 0, "at_risk": 0},
                "backlog_distribution": {"zero": 0, "one": 0, "two_plus": 0},
                "semester_averages": {},
                "roster": []
            })

        fmt = ','.join(['%s'] * len(mentee_ids))

        rows = fetch_all(f"""
            SELECT s.student_id, s.enrollment_no, s.roll_no, s.first_name, s.last_name, s.student_name,
                   s.cgpa, s.backlogs, s.tenth_percentage, s.twelfth_percentage,
                   s.sgpa_sem_1, s.sgpa_sem_2, s.sgpa_sem_3, s.sgpa_sem_4,
                   s.sgpa_sem_5, s.sgpa_sem_6, s.sgpa_sem_7, s.sgpa_sem_8,
                   s.student_status, b.branch_code
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.student_id IN ({fmt})
            ORDER BY s.enrollment_no ASC
        """, tuple(mentee_ids))

        total = len(rows)
        cgpa_sum = 0.0
        cgpa_count = 0
        clear_count = 0
        at_risk_count = 0
        distinction_count = 0
        first_div_count = 0
        second_div_count = 0

        # Semester averages accumulator
        sem_sums = {i: 0.0 for i in range(1, 9)}
        sem_counts = {i: 0 for i in range(1, 9)}

        roster = []
        for r in rows:
            name = r.get("student_name") or f"{r.get('first_name', '')} {r.get('last_name', '')}".strip()
            cgpa_val = float(r["cgpa"]) if r.get("cgpa") is not None else None
            bl_val = r.get("backlogs") or 0

            if cgpa_val is not None:
                cgpa_sum += cgpa_val
                cgpa_count += 1
                if cgpa_val >= 8.5:
                    distinction_count += 1
                elif cgpa_val >= 7.0:
                    first_div_count += 1
                elif cgpa_val >= 6.0:
                    second_div_count += 1

            if bl_val == 0:
                clear_count += 1
            else:
                at_risk_count += 1

            if (cgpa_val is not None and cgpa_val < 6.0) or bl_val > 0:
                risk_level = "High Risk"
            elif cgpa_val is not None and cgpa_val < 7.0:
                risk_level = "Watchlist"
            else:
                risk_level = "Good Standing"

            # Check SGPAs
            sgpas = {}
            for i in range(1, 9):
                val = r.get(f"sgpa_sem_{i}")
                if val is not None:
                    fv = float(val)
                    sgpas[f"sem_{i}"] = fv
                    sem_sums[i] += fv
                    sem_counts[i] += 1
                else:
                    sgpas[f"sem_{i}"] = None

            roster.append({
                "student_id": r["student_id"],
                "student_name": name,
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "cgpa": cgpa_val,
                "backlogs": bl_val,
                "tenth_percentage": float(r["tenth_percentage"]) if r.get("tenth_percentage") else None,
                "twelfth_percentage": float(r["twelfth_percentage"]) if r.get("twelfth_percentage") else None,
                "sgpas": sgpas,
                "risk_level": risk_level,
                "status": r.get("student_status") or "ACTIVE"
            })

        avg_cgpa = round(cgpa_sum / cgpa_count, 2) if cgpa_count > 0 else 0.0
        clear_pct = round((clear_count / total * 100), 1) if total > 0 else 0.0

        sem_averages = {}
        for i in range(1, 9):
            if sem_counts[i] > 0:
                sem_averages[f"Semester {i}"] = round(sem_sums[i] / sem_counts[i], 2)

        return jsonify({
            "success": True,
            "summary": {
                "total": total,
                "avg_cgpa": avg_cgpa,
                "clear_pct": clear_pct,
                "at_risk_count": at_risk_count,
                "distinction_count": distinction_count
            },
            "cgpa_distribution": {
                "distinction": distinction_count,
                "first_div": first_div_count,
                "second_div": second_div_count,
                "at_risk": (total - distinction_count - first_div_count - second_div_count)
            },
            "backlog_distribution": {
                "zero": clear_count,
                "one": sum(1 for r in roster if r["backlogs"] == 1),
                "two_plus": sum(1 for r in roster if r["backlogs"] >= 2)
            },
            "semester_averages": sem_averages,
            "roster": roster
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching academic progress: {e}")
        return jsonify({"success": False, "message": "Failed to load academic metrics"}), 500


@tutor_bp.route("/api/tutor/placement-drives", methods=["GET"])
@tutor_required
def api_tutor_placement_drives():
    """Retrieve placement drives with mentee engagement metrics."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        status_filter = request.args.get("status")
        search = request.args.get("search", "").strip()

        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        if not mentee_ids:
            sql = """
                SELECT pd.drive_id, pd.drive_name, pd.job_role, pd.package_lpa, pd.drive_status,
                       pd.drive_date, pd.application_deadline, pd.work_location,
                       pd.minimum_cgpa, pd.minimum_backlogs,
                       c.company_name,
                       0 as mentee_applicants,
                       0 as mentee_shortlisted,
                       0 as mentee_placed
                FROM placement_drives pd
                LEFT JOIN companies c ON pd.company_id = c.company_id
                WHERE pd.campus_id = %s
            """
            params = [campus_id]
        else:
            fmt = ','.join(['%s'] * len(mentee_ids))
            sql = f"""
                SELECT pd.drive_id, pd.drive_name, pd.job_role, pd.package_lpa, pd.drive_status,
                       pd.drive_date, pd.application_deadline, pd.work_location,
                       pd.minimum_cgpa, pd.minimum_backlogs,
                       c.company_name,
                       COALESCE(app_agg.mentee_applicants, 0) as mentee_applicants,
                       COALESCE(app_agg.mentee_shortlisted, 0) as mentee_shortlisted,
                       COALESCE(plc_agg.mentee_placed, 0) as mentee_placed
                FROM placement_drives pd
                LEFT JOIN companies c ON pd.company_id = c.company_id
                LEFT JOIN (
                    SELECT a.drive_id,
                           COUNT(*) as mentee_applicants,
                           SUM(CASE WHEN a.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as mentee_shortlisted
                    FROM placement_applications a
                    JOIN students sa ON sa.student_id = a.student_id
                    WHERE sa.campus_id = %s AND a.student_id IN ({fmt})
                    GROUP BY a.drive_id
                ) app_agg ON app_agg.drive_id = pd.drive_id
                LEFT JOIN (
                    SELECT p.drive_id, COUNT(*) as mentee_placed
                    FROM placements p
                    JOIN students sp ON sp.student_id = p.student_id
                    WHERE sp.campus_id = %s AND p.student_id IN ({fmt})
                    GROUP BY p.drive_id
                ) plc_agg ON plc_agg.drive_id = pd.drive_id
                WHERE pd.campus_id = %s
            """
            params = [campus_id] + list(mentee_ids) + [campus_id] + list(mentee_ids) + [campus_id]

        if status_filter and status_filter.upper() != "ALL":
            sql += " AND pd.drive_status = %s"
            params.append(status_filter.upper())

        if search:
            sql += " AND (pd.drive_name LIKE %s OR pd.job_role LIKE %s OR c.company_name LIKE %s)"
            p = f"%{search}%"
            params.extend([p, p, p])

        sql += " ORDER BY pd.drive_date DESC, pd.created_at DESC LIMIT 200"
        rows = fetch_all(sql, tuple(params) if params else ())

        drives = []
        for r in rows:
            drives.append({
                "drive_id": r["drive_id"],
                "drive_name": r.get("drive_name") or "Placement Drive",
                "company_name": r.get("company_name") or "Recruitment Partner",
                "job_role": r.get("job_role") or "Role",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "work_location": r.get("work_location") or "Pan India",
                "minimum_cgpa": float(r["minimum_cgpa"]) if r.get("minimum_cgpa") else None,
                "minimum_backlogs": r.get("minimum_backlogs", 0),
                "drive_status": r.get("drive_status") or "OPEN",
                "drive_date_formatted": r["drive_date"].strftime("%d %b %Y") if r.get("drive_date") else "-",
                "deadline_formatted": r["application_deadline"].strftime("%d %b %Y") if r.get("application_deadline") else "-",
                "mentee_applicants": r.get("mentee_applicants") or 0,
                "mentee_shortlisted": r.get("mentee_shortlisted") or 0,
                "mentee_placed": r.get("mentee_placed") or 0
            })

        return jsonify({"success": True, "drives": drives})
    except Exception as e:
        current_app.logger.exception(f"Error fetching placement drives: {e}")
        return jsonify({"success": False, "message": "Failed to load placement drives"}), 500


@tutor_bp.route("/api/tutor/placement-drives/<drive_id>", methods=["GET"])
@tutor_required
def api_tutor_drive_details(drive_id):
    """Retrieve detailed drive information and list of assigned mentees who applied."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)

        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        drive = fetch_one("""
            SELECT pd.*, c.company_name, c.website, c.industry
            FROM placement_drives pd
            LEFT JOIN companies c ON pd.company_id = c.company_id
            WHERE pd.drive_id = %s AND pd.campus_id=%s
            LIMIT 1
        """, (drive_id, campus_id))

        if not drive:
            return jsonify({"success": False, "message": "Placement drive not found"}), 404

        drive_data = {
            "drive_id": drive["drive_id"],
            "drive_name": drive.get("drive_name") or "Placement Drive",
            "company_name": drive.get("company_name") or "Recruitment Partner",
            "job_role": drive.get("job_role") or "Role",
            "job_description": drive.get("job_description") or "",
            "package_lpa": float(drive["package_lpa"]) if drive.get("package_lpa") else None,
            "work_location": drive.get("work_location") or "Pan India",
            "minimum_cgpa": float(drive["minimum_cgpa"]) if drive.get("minimum_cgpa") else None,
            "minimum_backlogs": drive.get("minimum_backlogs", 0),
            "graduation_year": drive.get("graduation_year"),
            "drive_status": drive.get("drive_status") or "OPEN",
            "drive_date_formatted": drive["drive_date"].strftime("%d %b %Y") if drive.get("drive_date") else "-",
            "deadline_formatted": drive["application_deadline"].strftime("%d %b %Y") if drive.get("application_deadline") else "-"
        }

        # Rounds for this drive
        rounds_rows = fetch_all("""
            SELECT round_id, round_number, round_name, scheduled_at, status
            FROM placement_rounds
            WHERE drive_id = %s
            ORDER BY round_number ASC
        """, (drive_id,))

        # Mentee applicants for this drive
        mentees_applied = []
        if mentee_ids:
            fmt = ','.join(['%s'] * len(mentee_ids))
            mentee_app_rows = fetch_all(f"""
                SELECT a.application_id, a.student_id, a.application_status, a.applied_at,
                       s.first_name, s.last_name, s.student_name, s.enrollment_no, s.cgpa, s.backlogs,
                       b.branch_code
                FROM placement_applications a
                JOIN students s ON a.student_id = s.student_id
                LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE a.drive_id = %s AND a.student_id IN ({fmt})
              AND s.campus_id=%s
                ORDER BY s.enrollment_no ASC
            """, tuple([drive_id] + list(mentee_ids) + [campus_id]))

            for ma in mentee_app_rows:
                # Check results
                round_results = fetch_all("""
                    SELECT r.result_status, r.score, pr.round_name, pr.round_number
                    FROM application_round_results r
                    JOIN placement_rounds pr ON r.round_id = pr.round_id
                    WHERE r.application_id = %s AND pr.drive_id = %s
                    ORDER BY pr.round_number ASC
                """, (ma["application_id"], drive_id))

                # Check if placed
                placement_check = fetch_one("""
                    SELECT p.placement_id, p.package_lpa FROM placements p
                    JOIN students s ON s.student_id=p.student_id
                    JOIN placement_drives pd ON pd.drive_id=p.drive_id
                    WHERE p.drive_id = %s AND p.student_id = %s
                      AND s.campus_id=%s AND pd.campus_id=%s
                    LIMIT 1
                """, (drive_id, ma["student_id"], campus_id, campus_id))

                s_name = ma.get("student_name") or f"{ma.get('first_name', '')} {ma.get('last_name', '')}".strip()
                mentees_applied.append({
                    "student_id": ma["student_id"],
                    "student_name": s_name,
                    "enrollment_no": ma.get("enrollment_no", ""),
                    "branch_code": ma.get("branch_code", ""),
                    "cgpa": float(ma["cgpa"]) if ma.get("cgpa") is not None else None,
                    "backlogs": ma.get("backlogs", 0),
                    "application_status": ma.get("application_status") or "APPLIED",
                    "applied_at_formatted": ma["applied_at"].strftime("%d %b %Y") if ma.get("applied_at") else "-",
                    "is_placed": bool(placement_check),
                    "rounds": [{
                        "round_name": rr.get("round_name") or f"Round {rr.get('round_number')}",
                        "status": rr.get("result_status") or "PENDING",
                        "score": float(rr["score"]) if rr.get("score") is not None else None
                    } for rr in round_results]
                })

        return jsonify({
            "success": True,
            "drive": drive_data,
            "rounds": rounds_rows,
            "mentees_applied": mentees_applied
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching drive details: {e}")
        return jsonify({"success": False, "message": "Failed to load drive details"}), 500


@tutor_bp.route("/api/tutor/placement-progress", methods=["GET"])
@tutor_required
def api_tutor_placement_progress():
    """Retrieve placement funnel and mentee stage roster."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({
                "success": True,
                "funnel": {"total": 0, "eligible": 0, "applied": 0, "shortlisted": 0, "placed": 0},
                "roster": []
            })

        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        fmt = ','.join(['%s'] * len(mentee_ids))

        # 1. Mentee pipeline roster with pre-aggregated applications and placements
        roster_rows = fetch_all(f"""
            SELECT s.student_id, s.enrollment_no, s.roll_no, s.first_name, s.last_name, s.student_name,
                   s.cgpa, s.backlogs, b.branch_code,
                   COALESCE(app_agg.drives_applied, 0) as drives_applied,
                   COALESCE(app_agg.drives_shortlisted, 0) as drives_shortlisted,
                   COALESCE(plc_agg.offers_count, 0) as offers_count,
                   plc_agg.highest_package
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN (
                SELECT a.student_id,
                       COUNT(*) as drives_applied,
                       SUM(CASE WHEN a.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as drives_shortlisted
                FROM placement_applications a
                JOIN placement_drives apd ON apd.drive_id = a.drive_id
                WHERE a.student_id IN ({fmt}) AND apd.campus_id = %s
                GROUP BY a.student_id
            ) app_agg ON app_agg.student_id = s.student_id
            LEFT JOIN (
                SELECT p.student_id,
                       COUNT(*) as offers_count,
                       MAX(p.package_lpa) as highest_package
                FROM placements p
                LEFT JOIN placement_drives pd ON pd.drive_id = p.drive_id
                WHERE p.student_id IN ({fmt}) AND (p.drive_id IS NULL OR pd.campus_id = %s)
                GROUP BY p.student_id
            ) plc_agg ON plc_agg.student_id = s.student_id
            WHERE s.student_id IN ({fmt})
            ORDER BY offers_count DESC, s.enrollment_no ASC
        """, tuple(list(mentee_ids) + [campus_id] + list(mentee_ids) + [campus_id] + list(mentee_ids)))

        placed_company_map = {}
        placed_ids = [r["student_id"] for r in roster_rows if (r.get("offers_count") or 0) > 0]
        if placed_ids:
            pmarks = ",".join(["%s"] * len(placed_ids))
            for cr in fetch_all(f"""
                SELECT p.student_id, c.company_name
                FROM placements p
                JOIN companies c ON p.company_id = c.company_id
                LEFT JOIN placement_drives pd ON pd.drive_id = p.drive_id
                WHERE p.student_id IN ({pmarks}) AND (p.drive_id IS NULL OR pd.campus_id = %s)
                ORDER BY p.package_lpa DESC
            """, tuple(placed_ids + [campus_id])):
                placed_company_map.setdefault(cr["student_id"], cr.get("company_name") or "-")

        total_mentees = len(roster_rows)
        eligible_mentees = sum(
            1 for r in roster_rows
            if (r.get("cgpa") is None or float(r["cgpa"]) >= 6.0)
            and (r.get("backlogs") is None or int(r["backlogs"]) == 0)
        )
        applied_mentees = sum(1 for r in roster_rows if (r.get("drives_applied") or 0) > 0)
        shortlisted_mentees = sum(1 for r in roster_rows if (r.get("drives_shortlisted") or 0) > 0)
        placed_mentees = sum(1 for r in roster_rows if (r.get("offers_count") or 0) > 0)

        roster = []
        for r in roster_rows:
            name = r.get("student_name") or f"{r.get('first_name', '')} {r.get('last_name', '')}".strip()
            offers = r.get("offers_count") or 0
            shortlisted = r.get("drives_shortlisted") or 0
            applied = r.get("drives_applied") or 0

            if offers > 0:
                stage = "Placed"
                stage_badge = "success"
            elif shortlisted > 0:
                stage = "Shortlisted"
                stage_badge = "warning"
            elif applied > 0:
                stage = "Applied"
                stage_badge = "info"
            else:
                stage = "Not Applied"
                stage_badge = "secondary"

            roster.append({
                "student_id": r["student_id"],
                "student_name": name,
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "cgpa": float(r["cgpa"]) if r.get("cgpa") is not None else None,
                "backlogs": r.get("backlogs", 0),
                "drives_applied": applied,
                "drives_shortlisted": shortlisted,
                "offers_count": offers,
                "stage": stage,
                "stage_badge": stage_badge,
                "placed_company": placed_company_map.get(r["student_id"], "-"),
                "highest_package": float(r["highest_package"]) if r.get("highest_package") else None
            })

        return jsonify({
            "success": True,
            "funnel": {
                "total": total_mentees,
                "eligible": eligible_mentees,
                "applied": applied_mentees,
                "shortlisted": shortlisted_mentees,
                "placed": placed_mentees
            },
            "roster": roster
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching placement progress: {e}")
        return jsonify({"success": False, "message": "Failed to load placement progress"}), 500


@tutor_bp.route("/api/tutor/placement-records", methods=["GET"])
@tutor_bp.route("/api/tutor/placements", methods=["GET"])
@tutor_required
def api_tutor_placement_records():
    """Retrieve confirmed placement records for students in mentee batch."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({
                "success": True,
                "summary": {"total_placements": 0, "avg_package": 0.0, "max_package": 0.0, "placed_students_count": 0},
                "placements": []
            })

        fmt = ','.join(['%s'] * len(mentee_ids))
        branch_id = request.args.get("branch_id")
        placement_type = request.args.get("placement_type")
        search = request.args.get("search", "").strip()

        filter_sql = ""
        filter_params = []
        if branch_id and branch_id != "ALL":
            filter_sql += " AND s.branch_id = %s"
            filter_params.append(branch_id)
        if placement_type and placement_type != "ALL":
            filter_sql += " AND p.placement_type = %s"
            filter_params.append(placement_type)
        if search:
            filter_sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR c.company_name LIKE %s OR pd.job_role LIKE %s)"
            term = f"%{search}%"
            filter_params.extend([term] * 5)

        # Summary KPIs
        sum_row = fetch_one(f"""
            SELECT
                COUNT(p.placement_id) as total_placements,
                COUNT(DISTINCT p.student_id) as placed_students_count,
                COALESCE(AVG(p.package_lpa), 0) as avg_package,
                COALESCE(MAX(p.package_lpa), 0) as max_package
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            LEFT JOIN companies c ON p.company_id = c.company_id
            LEFT JOIN placement_drives pd ON pd.drive_id=p.drive_id
            WHERE s.student_id IN ({fmt})
              AND (p.drive_id IS NULL OR pd.campus_id=%s)
              {filter_sql}
        """, tuple(mentee_ids) + (g.pce_campus_id,) + tuple(filter_params))

        sql = f"""
            SELECT p.placement_id, p.company_id, pd.job_role as designation, p.package_lpa, p.placement_type,
                   COALESCE(p.joining_date, p.created_at) as placed_date,
                   c.company_name,
                   s.student_id, s.enrollment_no, s.first_name, s.last_name, s.student_name,
                   b.branch_code, b.branch_name
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            LEFT JOIN companies c ON p.company_id = c.company_id
            LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.student_id IN ({fmt})
              AND (p.drive_id IS NULL OR pd.campus_id=%s)
              {filter_sql}
        """
        params = list(mentee_ids) + [g.pce_campus_id] + filter_params

        sql += " ORDER BY COALESCE(p.joining_date, p.created_at) DESC, p.created_at DESC LIMIT 300"
        rows = fetch_all(sql, tuple(params))

        placements = []
        for r in rows:
            name = r.get("student_name") or f"{r.get('first_name', '')} {r.get('last_name', '')}".strip()
            placements.append({
                "placement_id": r["placement_id"],
                "company_id": r.get("company_id"),
                "student_id": r["student_id"],
                "student_name": name,
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "company_name": r.get("company_name") or "Corporate Partner",
                "designation": r.get("designation") or "Associate Engineer",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "placement_type": r.get("placement_type") or "CAMPUS",
                "placed_date_formatted": r["placed_date"].strftime("%d %b %Y") if r.get("placed_date") else "-"
            })

        return jsonify({
            "success": True,
            "summary": {
                "total_placements": sum_row["total_placements"] if sum_row else 0,
                "placed_students_count": sum_row["placed_students_count"] if sum_row else 0,
                "avg_package": round(float(sum_row["avg_package"]), 2) if sum_row else 0.0,
                "max_package": round(float(sum_row["max_package"]), 2) if sum_row else 0.0
            },
            "placements": placements
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching Tutor placements: {e}")
        return jsonify({"success": False, "message": "Failed to load placements"}), 500


@tutor_bp.route("/api/tutor/requests", methods=["GET"])
@tutor_required
def api_tutor_get_requests():
    """Retrieve mentee student requests with filtering."""
    try:
        user_id = session.get("user_id")
        mentee_ids = get_tutor_mentee_ids(user_id)
        if not mentee_ids:
            return jsonify({"success": True, "data": []})

        fmt = ','.join(['%s'] * len(mentee_ids))

        r_type = request.args.get("type") or request.args.get("request_type")
        status = request.args.get("status")
        branch_id = request.args.get("branch_id")
        search = request.args.get("search", "").strip()

        sql = f"""
            SELECT r.*,
                   s.enrollment_no, s.first_name, s.last_name, s.student_name, s.cgpa,
                   b.branch_name, b.branch_code, c.campus_name
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN campuses c ON s.campus_id = c.campus_id
            WHERE s.student_id IN ({fmt})
        """
        params = list(mentee_ids)

        if branch_id and branch_id != "ALL":
            sql += " AND s.branch_id = %s"
            params.append(branch_id)

        if r_type and r_type.upper() != "ALL":
            sql += " AND r.request_type = %s"
            params.append(r_type.upper())

        if status and status.upper() != "ALL":
            if status.upper() == "PENDING":
                sql += " AND r.final_status IN ('PENDING', 'HOD_PENDING', 'AUTHORITY_PENDING', 'TPO_PENDING')"
            elif status.upper() == "APPROVED":
                sql += " AND r.final_status = 'APPROVED'"
            elif status.upper() == "REJECTED":
                sql += " AND r.final_status = 'REJECTED'"
            else:
                sql += " AND r.status = %s"
                params.append(status.upper())

        if search:
            sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR r.title LIKE %s OR r.company_name LIKE %s)"
            p = f"%{search}%"
            params.extend([p, p, p, p, p])

        sql += " ORDER BY r.submitted_at DESC"
        rows = fetch_all(sql, tuple(params))

        for item in rows:
            name = item.get("student_name") or f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
            item["package_lpa"] = float(item["package_lpa"]) if item.get("package_lpa") else None
            item["student_name"] = name
            item["submitted_at_formatted"] = item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if item.get("submitted_at") else ""

        return jsonify({"success": True, "data": rows})
    except Exception as e:
        current_app.logger.exception(f"Error fetching Tutor requests: {e}")
        return jsonify({"success": False, "message": "Failed to load requests"}), 500


@tutor_bp.route("/api/tutor/requests/<request_id>", methods=["GET"])
@tutor_required
def api_tutor_get_request_details(request_id):
    """
    Retrieve full request dossier for mentee academic monitoring.
    STRICT SECURITY CHECK: Request must be submitted by an officially assigned mentee.
    """
    try:
        user_id = session.get("user_id")
        if not is_request_assigned_to_tutor(user_id, request_id):
            return jsonify({
                "success": False,
                "message": "Access Denied: Request is not from your officially assigned mentee list."
            }), 403

        req_item = fetch_one("""
            SELECT r.*,
                   s.enrollment_no, s.first_name, s.last_name, s.student_name, s.cgpa, s.backlogs,
                   s.phone, s.email,
                   b.branch_name, b.branch_code, c.campus_name
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN campuses c ON s.campus_id = c.campus_id
            WHERE r.request_id = %s AND s.campus_id = %s
              AND EXISTS (
                  SELECT 1 FROM tutor_mentees tm
                  JOIN faculty tf ON tf.faculty_id = tm.faculty_id
                  WHERE tm.student_id = s.student_id AND tf.user_id = %s
                    AND tf.faculty_type = 'TUTOR' AND tf.campus_id = %s
              )
            LIMIT 1
        """, (request_id, g.pce_campus_id, user_id, g.pce_campus_id))

        if not req_item:
            return jsonify({"success": False, "message": "Request record not found"}), 404

        req_data = {
            "request_id": req_item["request_id"],
            "request_type": req_item["request_type"],
            "title": req_item.get("title") or "",
            "description": req_item.get("description") or "",
            "company_name": req_item.get("company_name") or "",
            "job_role": req_item.get("job_role") or "",
            "package_lpa": float(req_item["package_lpa"]) if req_item.get("package_lpa") else None,
            "stipend_amount": float(req_item["stipend_amount"]) if req_item.get("stipend_amount") else None,
            "location": req_item.get("location") or "",
            "start_date": req_item["start_date"].strftime("%d %b %Y") if req_item.get("start_date") else "",
            "end_date": req_item["end_date"].strftime("%d %b %Y") if req_item.get("end_date") else "",
            "document_path": req_item.get("document_path") or "",
            "hod_status": req_item.get("hod_status", "PENDING"),
            "hod_remarks": req_item.get("hod_remarks") or "",
            "hod_action_at_formatted": req_item["hod_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("hod_action_at") else "",
            "tpo_status": req_item.get("tpo_status", "PENDING"),
            "tpo_remarks": req_item.get("tpo_remarks") or "",
            "tpo_action_at_formatted": req_item["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("tpo_action_at") else "",
            "authority_status": req_item.get("authority_status", "PENDING"),
            "authority_remarks": req_item.get("authority_remarks") or "",
            "authority_action_at_formatted": req_item["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("authority_action_at") else "",
            "final_status": req_item.get("final_status", "PENDING"),
            "submitted_at_formatted": req_item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if req_item.get("submitted_at") else ""
        }

        s_name = req_item.get("student_name") or f"{req_item.get('first_name', '')} {req_item.get('last_name', '')}".strip()
        student_data = {
            "student_id": req_item["student_id"],
            "student_name": s_name,
            "enrollment_no": req_item.get("enrollment_no", ""),
            "branch_name": req_item.get("branch_name") or "",
            "branch_code": req_item.get("branch_code") or "",
            "campus_name": req_item.get("campus_name") or "",
            "cgpa": float(req_item["cgpa"]) if req_item.get("cgpa") is not None else None,
            "backlogs": req_item.get("backlogs", 0),
            "phone": req_item.get("phone") or "",
            "email": req_item.get("email") or ""
        }

        history_rows = fetch_all("""
            SELECT h.*, u.username as actor_username
            FROM request_approval_history h
            LEFT JOIN users u ON h.actor_user_id = u.user_id
            WHERE h.request_id = %s
            ORDER BY h.created_at ASC
        """, (request_id,))

        history = []
        for h in history_rows:
            history.append({
                "history_id": h["history_id"],
                "action": h["action"],
                "actor_role": h["actor_role"],
                "actor_username": h.get("actor_username") or "System",
                "status_before": h.get("status_before"),
                "status_after": h.get("status_after"),
                "remarks": h.get("remarks") or "",
                "created_at_formatted": h["created_at"].strftime("%d %b %Y, %I:%M %p") if h.get("created_at") else ""
            })

        return jsonify({
            "success": True,
            "request": req_data,
            "student": student_data,
            "history": history
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching Tutor dossier: {e}")
        return jsonify({"success": False, "message": "Failed to load request dossier"}), 500


@tutor_bp.route("/api/tutor/announcements", methods=["GET"])
@tutor_required
def api_tutor_announcements():
    """Retrieve published announcements in the verified PCE campus scope."""
    try:
        campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503

        sql = """
            SELECT a.announcement_id, a.title, a.description, a.publish_from, a.publish_until,
                   a.status, a.created_at, u.username as author_name
            FROM announcements a
            LEFT JOIN users u ON a.created_by = u.user_id
            WHERE a.status = 'PUBLISHED'
              AND a.campus_id = %s
            ORDER BY a.created_at DESC
            LIMIT 50
        """
        rows = fetch_all(sql, (campus_id,))

        announcements = []
        for r in rows:
            announcements.append({
                "announcement_id": r["announcement_id"],
                "title": r.get("title") or "",
                "description": r.get("description") or "",
                "author_name": r.get("author_name") or "Placement Office",
                "published_at": r["created_at"].strftime("%d %b %Y") if r.get("created_at") else ""
            })

        return jsonify({"success": True, "announcements": announcements})
    except Exception as e:
        current_app.logger.exception(f"Error fetching announcements: {e}")
        return jsonify({"success": False, "message": "Failed to load announcements"}), 500


@tutor_bp.route("/api/tutor/notifications", methods=["GET"])
@tutor_required
def api_tutor_notifications():
    """Retrieve notifications directed to current Tutor user."""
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


@tutor_bp.route("/api/tutor/notifications/read-all", methods=["POST"])
@tutor_required
def api_tutor_notifications_read_all():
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


@tutor_bp.route("/api/tutor/profile", methods=["GET"])
@tutor_required
def api_tutor_get_profile():
    """Retrieve profile details for current Tutor user."""
    try:
        user = get_current_tutor()
        if not user:
            return jsonify({"success": False, "message": "User not found"}), 404

        mentee_ids = get_tutor_mentee_ids(user["user_id"])

        return jsonify({
            "success": True,
            "profile": {
                "user_id": user["user_id"],
                "username": user.get("username", ""),
                "email": user.get("email", ""),
                "employee_id": user.get("employee_id") or "FAC-TUT-CSE-01",
                "designation": user.get("designation") or "Assistant Professor & Class Tutor",
                "campus_name": user.get("campus_name") or "Poornima College of Engineering",
                "campus_code": user.get("campus_code") or "PCE",
                "joining_date": user["joining_date"].strftime("%d %b %Y") if user.get("joining_date") else "-",
                "assigned_mentees_count": len(mentee_ids),
                "last_login": user["last_login_at"].strftime("%d %b %Y, %I:%M %p") if user.get("last_login_at") else "-"
            }
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching profile: {e}")
        return jsonify({"success": False, "message": "Failed to load profile"}), 500


@tutor_bp.route("/api/tutor/profile", methods=["POST"])
@tutor_required
def api_tutor_update_profile():
    """Update contact email for current Tutor user."""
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
