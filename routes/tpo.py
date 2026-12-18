"""
=========================================================
CAMPUS PLACEMENT MANAGEMENT SYSTEM
TRAINING & PLACEMENT OFFICER (TPO) PORTAL
ROUTES & CONTROLLER
Poornima College of Engineering
=========================================================
"""

import os
import re
import csv
import io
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
    Response,
    make_response,
    current_app,
    g,
    abort,
)

from database.db_helper import (
    fetch_one, fetch_all, execute_query, transaction, get_db_connection,
    company_creation_lock, CompanyCreationLockTimeoutError,
)
from routes.pce_scope import pce_user_access, resolve_pce_campus_id


tpo_bp = Blueprint("tpo", __name__, url_prefix="")


@tpo_bp.before_request
def _enforce_pce_portal_boundary():
    if not session.get("user_id"):
        return None  # Existing route decorators return the authentication response.
    role = str(session.get("role_name") or "").upper()
    if role not in ("TPO", "ADMIN"):
        return None  # Preserve the existing role decorator's response.
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return (jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503) if request.path.startswith("/api/") else ("PCE campus scope is unavailable", 503)
    if not pce_user_access("ADMIN" if role == "ADMIN" else "TPO", session.get("user_id")):
        return (jsonify({"success": False, "message": "Access is restricted to the PCE placement scope"}), 403) if request.path.startswith("/api/") else ("Access is restricted to the PCE placement scope", 403)
    g.pce_campus_id = campus_id


# =========================================================
# RBAC DECORATOR & HELPERS
# =========================================================

def tpo_required(f):
    """Ensure user is logged in with TPO or ADMIN role."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Authentication required"}), 401
            flash("Please login to access the TPO portal.", "error")
            return redirect(url_for("index"))

        role_name = str(session.get("role_name", "")).upper()
        if role_name not in ("TPO", "ADMIN"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Access denied. TPO privileges required."}), 403
            flash("Access denied. TPO privileges required.", "error")
            return redirect(url_for("dashboard_redirect"))

        return f(*args, **kwargs)
    return decorated_function


def pce_tpo_scope_required(f):
    """PCE is a hard project boundary, including TPO Admin-compatibility routes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
            abort(503)
        role = str(session.get("role_name") or "").upper()
        access_role = "ADMIN" if role == "ADMIN" else "TPO"
        if not pce_user_access(access_role, session.get("user_id")):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Access is restricted to the PCE placement scope"}), 403
            abort(403)
        g.pce_campus_id = campus_id
        return f(*args, **kwargs)
    return decorated_function


def get_current_tpo():
    """Fetch current TPO user details."""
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


def _pce_company_exists(company_id):
    """Check that a company is already associated with authorized PCE work."""
    if not company_id:
        return False
    return bool(fetch_one("""
        SELECT c.company_id
        FROM companies c
        WHERE c.company_id=%s AND (
            EXISTS (SELECT 1 FROM placement_drives pd
                    WHERE pd.company_id=c.company_id AND pd.campus_id=%s)
            OR EXISTS (SELECT 1 FROM placements p
                       JOIN students s ON s.student_id=p.student_id
                       WHERE p.company_id=c.company_id AND s.campus_id=%s
                         AND (p.drive_id IS NULL OR EXISTS (
                             SELECT 1 FROM placement_drives pd2
                             WHERE pd2.drive_id=p.drive_id AND pd2.campus_id=%s
                         )))
            OR EXISTS (SELECT 1 FROM users creator
                       WHERE creator.user_id=c.created_by AND creator.campus_id=%s)
        ) LIMIT 1
    """, (company_id, g.pce_campus_id, g.pce_campus_id,
          g.pce_campus_id, g.pce_campus_id)))


def _validate_pce_drive_mappings(course_ids, branch_ids):
    """Reject submitted eligibility IDs that do not belong to PCE masters."""
    course_ids = list(dict.fromkeys(course_ids or []))
    branch_ids = list(dict.fromkeys(branch_ids or []))
    if any(not isinstance(value, str) or not value.strip() for value in course_ids + branch_ids):
        return False
    if course_ids:
        marks = ",".join(["%s"] * len(course_ids))
        rows = fetch_all(
            f"SELECT course_id FROM courses WHERE campus_id=%s AND course_id IN ({marks})",
            tuple([g.pce_campus_id] + course_ids),
        )
        if {str(row["course_id"]) for row in rows} != set(course_ids):
            return False
    if branch_ids:
        marks = ",".join(["%s"] * len(branch_ids))
        rows = fetch_all(f"""
            SELECT b.branch_id FROM branches b
            JOIN courses c ON c.course_id=b.course_id
            WHERE c.campus_id=%s AND b.branch_id IN ({marks})
        """, tuple([g.pce_campus_id] + branch_ids))
        if {str(row["branch_id"]) for row in rows} != set(branch_ids):
            return False
    return True


def notify_student(student_id, title, message, entity_type="PLACEMENT", entity_id=None):
    """Send notification to the user account linked to the given student_id."""
    try:
        student = fetch_one("SELECT user_id FROM students WHERE student_id = %s LIMIT 1", (student_id,))
        if student and student.get("user_id"):
            notification_id = str(uuid.uuid4())
            execute_query("""
                INSERT INTO notifications (
                    notification_id, user_id, title, message,
                    notification_type, related_entity_type, related_entity_id, is_read,
                    created_by, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, CURRENT_TIMESTAMP)
            """, (
                notification_id,
                student["user_id"],
                title,
                message,
                entity_type,
                entity_type,
                entity_id,
                session.get("user_id")
            ))
    except Exception as e:
        current_app.logger.error(f"Error sending notification to student {student_id}: {e}")


def evaluate_student_for_drive(student, drive):
    """
    Check whether a student meets the drive eligibility criteria.
    Returns: (is_eligible: bool, reasons: list[str])
    """
    reasons = []
    if not student:
        return False, ["Student profile not found."]
    campus_id = resolve_pce_campus_id()
    if not campus_id or student.get("campus_id") != campus_id or drive.get("campus_id") != campus_id:
        return False, ["Student and drive must both belong to the active PCE campus."]

    # 1. Drive Status
    if drive.get("drive_status") not in ("OPEN", "DRAFT"):
        reasons.append(f"Drive is currently {drive.get('drive_status')}.")

    # 2. Application Deadline
    if drive.get("application_deadline"):
        try:
            deadline = drive["application_deadline"]
            if isinstance(deadline, str):
                deadline = datetime.fromisoformat(deadline)
            if datetime.now() > deadline:
                reasons.append("Application deadline has passed.")
        except Exception:
            pass

    # 3. CGPA Requirement
    if drive.get("minimum_cgpa") is not None and student.get("cgpa") is not None:
        min_cgpa = float(drive["minimum_cgpa"])
        student_cgpa = float(student["cgpa"])
        if student_cgpa < min_cgpa:
            reasons.append(f"Requires min {min_cgpa:.2f} CGPA (Student has {student_cgpa:.2f}).")

    # 4. Backlogs Requirement
    if drive.get("minimum_backlogs") is not None and student.get("backlogs") is not None:
        max_backlogs = int(drive["minimum_backlogs"])
        student_backlogs = int(student["backlogs"])
        if student_backlogs > max_backlogs:
            reasons.append(f"Max {max_backlogs} backlogs allowed (Student has {student_backlogs}).")

    # 5. 10th Percentage
    if drive.get("minimum_tenth_percentage") is not None and student.get("tenth_percentage") is not None:
        min_10 = float(drive["minimum_tenth_percentage"])
        student_10 = float(student["tenth_percentage"])
        if student_10 < min_10:
            reasons.append(f"Requires min {min_10:.1f}% in 10th (Student has {student_10:.1f}%).")

    # 6. 12th Percentage
    if drive.get("minimum_twelfth_percentage") is not None and student.get("twelfth_percentage") is not None:
        min_12 = float(drive["minimum_twelfth_percentage"])
        student_12 = float(student["twelfth_percentage"])
        if student_12 < min_12:
            reasons.append(f"Requires min {min_12:.1f}% in 12th (Student has {student_12:.1f}%).")

    # 7. Eligible Courses
    drive_courses = fetch_all(
        "SELECT course_id FROM drive_eligible_courses WHERE drive_id = %s",
        (drive["drive_id"],)
    )
    if drive_courses:
        allowed_course_ids = {c["course_id"] for c in drive_courses}
        if student.get("course_id") not in allowed_course_ids:
            reasons.append("Course not eligible for this drive.")

    # 8. Eligible Branches
    drive_branches = fetch_all(
        "SELECT branch_id FROM drive_eligible_branches WHERE drive_id = %s",
        (drive["drive_id"],)
    )
    if drive_branches:
        allowed_branch_ids = {b["branch_id"] for b in drive_branches}
        if student.get("branch_id") not in allowed_branch_ids:
            reasons.append("Branch not eligible for this drive.")

    is_eligible = (len(reasons) == 0)
    return is_eligible, reasons


# =========================================================
# 1. TPO DASHBOARD VIEWS & APIS
# =========================================================

@tpo_bp.route("/tpo/dashboard")
@tpo_required
def tpo_dashboard():
    tpo_user = get_current_tpo()
    return render_template("tpo/dashboard.html", user=tpo_user)


@tpo_bp.route("/api/tpo/dashboard-stats")
@tpo_required
def api_tpo_dashboard_stats():
    """Aggregate live real-time metrics for TPO Dashboard."""
    try:
        # 1. Total Drives
        drives_row = fetch_one("""
            SELECT 
                COUNT(*) as total_drives,
                SUM(CASE WHEN drive_status = 'OPEN' THEN 1 ELSE 0 END) as active_drives,
                SUM(CASE WHEN drive_status = 'DRAFT' OR (drive_date IS NOT NULL AND drive_date > CURRENT_TIMESTAMP) THEN 1 ELSE 0 END) as upcoming_drives
            FROM placement_drives
            WHERE campus_id = %s
        """, (g.pce_campus_id,)) or {}

        # 2. Total Companies
        companies_row = fetch_one("SELECT COUNT(DISTINCT c.company_id) as total_companies FROM companies c JOIN placement_drives pd ON pd.company_id=c.company_id WHERE c.status='ACTIVE' AND pd.campus_id=%s", (g.pce_campus_id,)) or {}

        # 3. Applications Breakdown
        apps_row = fetch_one("""
            SELECT 
                COUNT(*) as total_applications,
                SUM(CASE WHEN application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as shortlisted_students,
                SUM(CASE WHEN application_status = 'APPLIED' THEN 1 ELSE 0 END) as pending_applications,
                SUM(CASE WHEN application_status = 'REJECTED' THEN 1 ELSE 0 END) as rejected_applications,
                SUM(CASE WHEN application_status = 'WITHDRAWN' THEN 1 ELSE 0 END) as withdrawn_applications
            FROM placement_applications pa JOIN placement_drives pd ON pd.drive_id=pa.drive_id JOIN students s ON s.student_id=pa.student_id
            WHERE pd.campus_id=%s AND s.campus_id=%s
        """, (g.pce_campus_id, g.pce_campus_id)) or {}

        # 4. Placed & Selected Students
        placements_row = fetch_one("""
            SELECT 
                COUNT(DISTINCT student_id) as placed_students,
                COUNT(*) as total_placements,
                AVG(package_lpa) as avg_package,
                MAX(package_lpa) as max_package
            FROM placements
            WHERE placement_status IN ('CONFIRMED','JOINED') AND EXISTS (SELECT 1 FROM students s WHERE s.student_id=placements.student_id AND s.campus_id=%s)
              AND (drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.drive_id=placements.drive_id AND pd.campus_id=%s))
        """, (g.pce_campus_id, g.pce_campus_id)) or {}

        # A round pass is not final selection; use recorded placements only.
        selected_count = int(placements_row.get("placed_students") or 0)

        # 6. Branch-wise Placement Statistics (pre-aggregated per branch to avoid Cartesian joins)
        branch_stats = fetch_all("""
            SELECT 
                b.branch_name,
                b.branch_code,
                stu_b.total_students,
                stu_b.eligible_students,
                COALESCE(app_b.applied_students, 0) as applied_students,
                COALESCE(app_b.shortlisted_students, 0) as shortlisted_students,
                COALESCE(plc_b.placed_students, 0) as placed_students
            FROM branches b
            JOIN (
                SELECT s.branch_id,
                       COUNT(DISTINCT s.student_id) as total_students,
                       COUNT(DISTINCT CASE WHEN s.cgpa >= 6.0 AND s.backlogs = 0 THEN s.student_id END) as eligible_students
                FROM students s
                WHERE s.campus_id = %s AND s.branch_id IS NOT NULL
                GROUP BY s.branch_id
            ) stu_b ON stu_b.branch_id = b.branch_id
            LEFT JOIN (
                SELECT s.branch_id,
                       COUNT(DISTINCT pa.student_id) as applied_students,
                       COUNT(DISTINCT CASE WHEN pa.application_status = 'SHORTLISTED' THEN pa.student_id END) as shortlisted_students
                FROM placement_applications pa
                JOIN students s ON s.student_id = pa.student_id
                JOIN placement_drives pdx ON pdx.drive_id = pa.drive_id
                WHERE s.campus_id = %s AND pdx.campus_id = %s AND s.branch_id IS NOT NULL
                GROUP BY s.branch_id
            ) app_b ON app_b.branch_id = b.branch_id
            LEFT JOIN (
                SELECT s.branch_id,
                       COUNT(DISTINCT p.student_id) as placed_students
                FROM placements p
                JOIN students s ON s.student_id = p.student_id
                LEFT JOIN placement_drives ppd ON ppd.drive_id = p.drive_id
                WHERE s.campus_id = %s
                  AND p.placement_status IN ('CONFIRMED','JOINED')
                  AND (p.drive_id IS NULL OR ppd.campus_id = %s)
                  AND s.branch_id IS NOT NULL
                GROUP BY s.branch_id
            ) plc_b ON plc_b.branch_id = b.branch_id
            ORDER BY stu_b.total_students DESC
            LIMIT 10
        """, (g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))

        for bs in branch_stats:
            tot = bs["total_students"] or 1
            pl = bs["placed_students"] or 0
            bs["placement_rate"] = round((pl / tot) * 100, 1)

        # 7. Company-wise Placement Statistics (pre-aggregated per company)
        company_stats = fetch_all("""
            SELECT 
                c.company_name,
                COALESCE(drv_c.drives_count, 0) as drives_count,
                COALESCE(app_c.applications_count, 0) as applications_count,
                COALESCE(app_c.shortlisted_count, 0) as shortlisted_count,
                COALESCE(plc_c.placed_count, 0) as placed_count,
                plc_c.highest_package
            FROM companies c
            LEFT JOIN (
                SELECT pd.company_id, COUNT(*) as drives_count
                FROM placement_drives pd
                WHERE pd.campus_id = %s
                GROUP BY pd.company_id
            ) drv_c ON drv_c.company_id = c.company_id
            LEFT JOIN (
                SELECT pd.company_id,
                       COUNT(*) as applications_count,
                       SUM(CASE WHEN pa.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as shortlisted_count
                FROM placement_applications pa
                JOIN placement_drives pd ON pd.drive_id = pa.drive_id
                JOIN students sx ON sx.student_id = pa.student_id
                WHERE pd.campus_id = %s AND sx.campus_id = %s
                GROUP BY pd.company_id
            ) app_c ON app_c.company_id = c.company_id
            LEFT JOIN (
                SELECT p.company_id,
                       COUNT(*) as placed_count,
                       MAX(p.package_lpa) as highest_package
                FROM placements p
                JOIN students sp ON sp.student_id = p.student_id
                LEFT JOIN placement_drives pdrive ON pdrive.drive_id = p.drive_id
                WHERE p.placement_status IN ('CONFIRMED','JOINED')
                  AND sp.campus_id = %s
                  AND (p.drive_id IS NULL OR pdrive.campus_id = %s)
                GROUP BY p.company_id
            ) plc_c ON plc_c.company_id = c.company_id
            WHERE COALESCE(drv_c.drives_count, 0) > 0
               OR COALESCE(app_c.applications_count, 0) > 0
               OR COALESCE(plc_c.placed_count, 0) > 0
            ORDER BY applications_count DESC
            LIMIT 10
        """, (g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))

        # 8. Graduation Year Trends
        year_stats = fetch_all("""
            SELECT 
                COALESCE(pd.graduation_year, YEAR(CURRENT_TIMESTAMP)) as grad_year,
                COALESCE(SUM(pdp.placed_count), 0) as placed_count,
                CASE WHEN COALESCE(SUM(pdp.pkg_count), 0) > 0
                     THEN SUM(pdp.pkg_sum) / SUM(pdp.pkg_count)
                     ELSE 0 END as avg_package
            FROM placement_drives pd
            LEFT JOIN (
                SELECT p.drive_id,
                       COUNT(*) as placed_count,
                       SUM(COALESCE(p.package_lpa, 0)) as pkg_sum,
                       COUNT(p.package_lpa) as pkg_count
                FROM placements p
                JOIN students sp ON sp.student_id = p.student_id
                WHERE p.placement_status IN ('CONFIRMED','JOINED') AND sp.campus_id = %s AND p.drive_id IS NOT NULL
                GROUP BY p.drive_id
            ) pdp ON pdp.drive_id = pd.drive_id
            WHERE pd.campus_id = %s
            GROUP BY grad_year
            ORDER BY grad_year DESC
            LIMIT 5
        """, (g.pce_campus_id, g.pce_campus_id))

        # 9. Recent Applications
        recent_applications = fetch_all("""
            SELECT 
                pa.application_id,
                pa.application_status,
                pa.applied_at,
                s.student_name,
                s.enrollment_no,
                b.branch_code,
                pd.drive_name,
                c.company_id,
                c.company_name
            FROM placement_applications pa
            JOIN students s ON pa.student_id = s.student_id
            JOIN placement_drives pd ON pa.drive_id = pd.drive_id
            JOIN companies c ON pd.company_id = c.company_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE pd.campus_id=%s AND s.campus_id=%s
            ORDER BY pa.applied_at DESC
            LIMIT 6
        """, (g.pce_campus_id, g.pce_campus_id))
        for ra in recent_applications:
            if isinstance(ra.get("applied_at"), datetime):
                ra["applied_at_formatted"] = ra["applied_at"].strftime("%d %b %Y, %I:%M %p")
            else:
                ra["applied_at_formatted"] = str(ra.get("applied_at") or "")

        return jsonify({
            "success": True,
            "kpis": {
                "total_drives": drives_row.get("total_drives") or 0,
                "active_drives": drives_row.get("active_drives") or 0,
                "upcoming_drives": drives_row.get("upcoming_drives") or 0,
                "total_companies": companies_row.get("total_companies") or 0,
                "total_applications": apps_row.get("total_applications") or 0,
                "shortlisted_students": apps_row.get("shortlisted_students") or 0,
                "selected_students": selected_count,
                "placed_students": placements_row.get("placed_students") or 0,
                "avg_package": round(float(placements_row.get("avg_package") or 0), 2),
                "max_package": round(float(placements_row.get("max_package") or 0), 2)
            },
            "status_distribution": {
                "applied": apps_row.get("pending_applications") or 0,
                "shortlisted": apps_row.get("shortlisted_students") or 0,
                "selected": selected_count,
                "rejected": apps_row.get("rejected_applications") or 0,
                "withdrawn": apps_row.get("withdrawn_applications") or 0
            },
            "branch_stats": branch_stats,
            "company_stats": company_stats,
            "year_stats": year_stats,
            "recent_applications": recent_applications
        })

    except Exception:
        current_app.logger.exception("Error fetching TPO dashboard stats")
        return jsonify({"success": False, "message": "Unable to load TPO dashboard statistics"}), 500


# =========================================================
# 2. PLACEMENT DRIVES MANAGEMENT
# =========================================================

@tpo_bp.route("/tpo/drives")
@tpo_required
def tpo_drives():
    return render_template("tpo/drives.html")


@tpo_bp.route("/tpo/drives/create")
@tpo_required
def tpo_create_drive():
    companies = fetch_all("""SELECT c.company_id,c.company_name FROM companies c
        WHERE c.status='ACTIVE' AND (
            EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=c.company_id AND pd.campus_id=%s)
            OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                       WHERE p.company_id=c.company_id AND s.campus_id=%s
                         AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pd2 WHERE pd2.drive_id=p.drive_id AND pd2.campus_id=%s)))
            OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=c.created_by AND creator.campus_id=%s)
        ) ORDER BY c.company_name""", (g.pce_campus_id,g.pce_campus_id,g.pce_campus_id,g.pce_campus_id))
    courses = fetch_all("SELECT course_id,course_name,course_code FROM courses WHERE campus_id=%s ORDER BY course_name", (g.pce_campus_id,))
    branches = fetch_all("SELECT b.branch_id,b.branch_name,b.branch_code FROM branches b JOIN courses c ON c.course_id=b.course_id WHERE c.campus_id=%s ORDER BY b.branch_name", (g.pce_campus_id,))
    sessions = fetch_all("SELECT session_id,session_name FROM academic_sessions a WHERE EXISTS (SELECT 1 FROM students s WHERE s.session_id=a.session_id AND s.campus_id=%s) ORDER BY session_name DESC", (g.pce_campus_id,))
    return render_template(
        "tpo/create_drive.html",
        companies=companies,
        courses=courses,
        branches=branches,
        sessions=sessions
    )


@tpo_bp.route("/tpo/drives/<drive_id>")
@tpo_required
def tpo_drive_details(drive_id):
    return render_template("tpo/drive_details.html", drive_id=drive_id)


@tpo_bp.route("/tpo/drives/<drive_id>/edit")
@tpo_required
def tpo_edit_drive(drive_id):
    if not fetch_one("SELECT drive_id FROM placement_drives WHERE drive_id=%s AND campus_id=%s", (drive_id,g.pce_campus_id)):
        return ("Drive not found in PCE scope", 404)
    companies = fetch_all("""SELECT c.company_id,c.company_name FROM companies c
        WHERE c.status='ACTIVE' AND (
            EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=c.company_id AND pd.campus_id=%s)
            OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                       WHERE p.company_id=c.company_id AND s.campus_id=%s
                         AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pd2 WHERE pd2.drive_id=p.drive_id AND pd2.campus_id=%s)))
            OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=c.created_by AND creator.campus_id=%s)
        ) ORDER BY c.company_name""", (g.pce_campus_id,g.pce_campus_id,g.pce_campus_id,g.pce_campus_id))
    courses = fetch_all("SELECT course_id,course_name,course_code FROM courses WHERE campus_id=%s ORDER BY course_name", (g.pce_campus_id,))
    branches = fetch_all("SELECT b.branch_id,b.branch_name,b.branch_code FROM branches b JOIN courses c ON c.course_id=b.course_id WHERE c.campus_id=%s ORDER BY b.branch_name", (g.pce_campus_id,))
    sessions = fetch_all("SELECT session_id,session_name FROM academic_sessions a WHERE EXISTS (SELECT 1 FROM students s WHERE s.session_id=a.session_id AND s.campus_id=%s) ORDER BY session_name DESC", (g.pce_campus_id,))
    return render_template(
        "tpo/edit_drive.html",
        drive_id=drive_id,
        companies=companies,
        courses=courses,
        branches=branches,
        sessions=sessions
    )


@tpo_bp.route("/api/tpo/drives")
@tpo_required
def api_tpo_list_drives():
    """List drives with search, status filters, and applicant counts."""
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "ALL").strip().upper()
    company_id = request.args.get("company_id", "").strip()

    sql = """
        SELECT 
            pd.*,
            c.company_name,
            c.location as company_location,
            COALESCE(app_agg.total_applicants, 0) as total_applicants,
            COALESCE(app_agg.shortlisted_count, 0) as shortlisted_count
        FROM placement_drives pd
        JOIN companies c ON pd.company_id = c.company_id
        LEFT JOIN (
            SELECT pa.drive_id,
                   COUNT(*) as total_applicants,
                   SUM(CASE WHEN pa.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as shortlisted_count
            FROM placement_applications pa
            JOIN students sx ON sx.student_id = pa.student_id
            WHERE sx.campus_id = %s
            GROUP BY pa.drive_id
        ) app_agg ON app_agg.drive_id = pd.drive_id
        WHERE pd.campus_id=%s
    """
    params = [g.pce_campus_id, g.pce_campus_id]

    if status and status != "ALL":
        sql += " AND pd.drive_status = %s"
        params.append(status)

    if company_id:
        sql += " AND pd.company_id = %s"
        params.append(company_id)

    if search:
        sql += " AND (pd.drive_name LIKE %s OR pd.job_role LIKE %s OR c.company_name LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern])

    sql += " ORDER BY pd.created_at DESC"

    drives = fetch_all(sql, tuple(params))
    for d in drives:
        if isinstance(d.get("application_deadline"), (datetime, date)):
            d["deadline_formatted"] = d["application_deadline"].strftime("%d %b %Y")
        else:
            d["deadline_formatted"] = "N/A"
        if isinstance(d.get("drive_date"), (datetime, date)):
            d["drive_date_formatted"] = d["drive_date"].strftime("%d %b %Y")
        else:
            d["drive_date_formatted"] = "N/A"

    return jsonify({"success": True, "drives": drives})


@tpo_bp.route("/api/tpo/drives/<drive_id>")
@tpo_required
def api_tpo_get_drive(drive_id):
    """Retrieve full details of a placement drive including eligible branches and courses."""
    drive = fetch_one("""
        SELECT pd.*, c.company_name, c.website, c.contact_email, c.location as company_location
        FROM placement_drives pd
        JOIN companies c ON pd.company_id = c.company_id
        WHERE pd.drive_id = %s AND pd.campus_id=%s
        LIMIT 1
    """, (drive_id, g.pce_campus_id))

    if not drive:
        return jsonify({"success": False, "message": "Drive not found"}), 404

    # Format dates
    if isinstance(drive.get("application_deadline"), (datetime, date)):
        drive["application_deadline_iso"] = drive["application_deadline"].isoformat()
        drive["deadline_formatted"] = drive["application_deadline"].strftime("%d %b %Y, %I:%M %p")
    else:
        drive["application_deadline_iso"] = ""
        drive["deadline_formatted"] = "N/A"

    if isinstance(drive.get("drive_date"), (datetime, date)):
        drive["drive_date_iso"] = drive["drive_date"].isoformat()
        drive["drive_date_formatted"] = drive["drive_date"].strftime("%d %b %Y, %I:%M %p")
    else:
        drive["drive_date_iso"] = ""
        drive["drive_date_formatted"] = "N/A"

    # Eligible courses
    courses = fetch_all("""
        SELECT c.course_id, c.course_name, c.course_code
        FROM drive_eligible_courses dec_c
        JOIN courses c ON dec_c.course_id = c.course_id
        WHERE dec_c.drive_id = %s AND c.campus_id=%s
    """, (drive_id, g.pce_campus_id))

    # Eligible branches
    branches = fetch_all("""
        SELECT b.branch_id, b.branch_name, b.branch_code
        FROM drive_eligible_branches deb
        JOIN branches b ON deb.branch_id = b.branch_id
        JOIN courses c ON c.course_id=b.course_id
        WHERE deb.drive_id = %s AND c.campus_id=%s
    """, (drive_id, g.pce_campus_id))

    # Rounds
    rounds = fetch_all("""
        SELECT * FROM placement_rounds
        WHERE drive_id = %s
        ORDER BY round_number ASC
    """, (drive_id,))
    for r in rounds:
        if isinstance(r.get("scheduled_at"), (datetime, date)):
            r["scheduled_at_formatted"] = r["scheduled_at"].strftime("%d %b %Y, %I:%M %p")

    # Counts
    stats = fetch_one("""
        SELECT 
            COUNT(DISTINCT application_id) as total_applicants,
            COUNT(DISTINCT CASE WHEN application_status = 'SHORTLISTED' THEN application_id END) as shortlisted,
            COUNT(DISTINCT CASE WHEN application_status = 'REJECTED' THEN application_id END) as rejected
        FROM placement_applications pa JOIN students s ON s.student_id=pa.student_id
        WHERE drive_id = %s AND s.campus_id=%s
    """, (drive_id, g.pce_campus_id)) or {}

    return jsonify({
        "success": True,
        "drive": drive,
        "eligible_courses": courses,
        "eligible_branches": branches,
        "rounds": rounds,
        "stats": stats
    })


@tpo_bp.route("/api/tpo/drives", methods=["POST"])
@tpo_required
def api_tpo_create_drive():
    """Create a new placement drive."""
    data = request.get_json() or {}
    company_id = data.get("company_id")
    drive_name = (data.get("drive_name") or "").strip()
    job_role = (data.get("job_role") or "").strip()

    if not company_id or not drive_name or not job_role:
        return jsonify({"success": False, "message": "Company, drive name, and job role are required"}), 400

    if not _pce_company_exists(company_id):
        return jsonify({"success": False, "message": "Company not found in PCE scope"}), 404

    course_ids = data.get("course_ids") or []
    branch_ids = data.get("branch_ids") or []
    if not isinstance(course_ids, list) or not isinstance(branch_ids, list):
        return jsonify({"success": False, "message": "Course and branch eligibility must be lists"}), 400
    if not _validate_pce_drive_mappings(course_ids, branch_ids):
        return jsonify({"success": False, "message": "Eligibility includes an invalid or out-of-scope PCE course or branch"}), 400
    requested_status = str(data.get("drive_status", "OPEN")).strip().upper()
    if requested_status not in ("DRAFT", "OPEN", "CLOSED", "COMPLETED", "CANCELLED"):
        return jsonify({"success": False, "message": "Invalid placement drive status"}), 400

    user_id = session.get("user_id")
    campus_id = g.pce_campus_id

    drive_id = str(uuid.uuid4())
    package_lpa = data.get("package_lpa") or None
    work_location = (data.get("work_location") or "").strip() or None
    job_description = (data.get("job_description") or "").strip() or None
    min_cgpa = data.get("minimum_cgpa") or None
    min_backlogs = data.get("minimum_backlogs") if data.get("minimum_backlogs") is not None else 0
    min_10 = data.get("minimum_tenth_percentage") or None
    min_12 = data.get("minimum_twelfth_percentage") or None
    grad_year = data.get("graduation_year") or datetime.now().year
    deadline = data.get("application_deadline") or None
    drive_date = data.get("drive_date") or None
    drive_status = requested_status

    try:
        with transaction():
            execute_query("""
                INSERT INTO placement_drives (
                    drive_id, company_id, campus_id, drive_name, job_role,
                    job_description, package_lpa, work_location, minimum_cgpa,
                    minimum_backlogs, minimum_tenth_percentage, minimum_twelfth_percentage,
                    graduation_year, application_deadline, drive_date, drive_status,
                    created_by, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, CURRENT_TIMESTAMP
                )
            """, (
                drive_id, company_id, campus_id, drive_name, job_role,
                job_description, package_lpa, work_location, min_cgpa,
                min_backlogs, min_10, min_12,
                grad_year, deadline, drive_date, drive_status,
                user_id
            ))

            for cid in course_ids:
                execute_query("""
                    INSERT IGNORE INTO drive_eligible_courses (drive_id, course_id, created_by, created_at)
                    VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                """, (drive_id, cid, user_id))

            for bid in branch_ids:
                execute_query("""
                    INSERT IGNORE INTO drive_eligible_branches (drive_id, branch_id, created_by, created_at)
                    VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                """, (drive_id, bid, user_id))

        return jsonify({
            "success": True,
            "message": "Placement drive created successfully!",
            "drive_id": drive_id
        })

    except Exception as e:
        current_app.logger.exception("Error creating drive")
        return jsonify({"success": False, "message": "Unable to create placement drive"}), 500


@tpo_bp.route("/api/tpo/drives/<drive_id>", methods=["PUT"])
@tpo_required
def api_tpo_update_drive(drive_id):
    """Update placement drive fields and eligible mappings."""
    data = request.get_json() or {}
    user_id = session.get("user_id")

    if not fetch_one("SELECT drive_id FROM placement_drives WHERE drive_id=%s AND campus_id=%s", (drive_id, g.pce_campus_id)):
        return jsonify({"success": False, "message": "Drive not found in PCE scope"}), 404

    company_id = data.get("company_id")
    if not company_id:
        return jsonify({"success": False, "message": "Company is required"}), 400
    if not _pce_company_exists(company_id):
        return jsonify({"success": False, "message": "Company not found in PCE scope"}), 404
    course_ids = data.get("course_ids") if "course_ids" in data else None
    branch_ids = data.get("branch_ids") if "branch_ids" in data else None
    if course_ids is not None and not isinstance(course_ids, list):
        return jsonify({"success": False, "message": "Course eligibility must be a list"}), 400
    if branch_ids is not None and not isinstance(branch_ids, list):
        return jsonify({"success": False, "message": "Branch eligibility must be a list"}), 400
    if not _validate_pce_drive_mappings(course_ids or [], branch_ids or []):
        return jsonify({"success": False, "message": "Eligibility includes an invalid or out-of-scope PCE course or branch"}), 400
    requested_status = str(data.get("drive_status", "OPEN")).strip().upper()
    if requested_status not in ("DRAFT", "OPEN", "CLOSED", "COMPLETED", "CANCELLED"):
        return jsonify({"success": False, "message": "Invalid placement drive status"}), 400

    try:
        with transaction():
            execute_query("""
                UPDATE placement_drives
                SET company_id = %s,
                    drive_name = %s,
                    job_role = %s,
                    job_description = %s,
                    package_lpa = %s,
                    work_location = %s,
                    minimum_cgpa = %s,
                    minimum_backlogs = %s,
                    minimum_tenth_percentage = %s,
                    minimum_twelfth_percentage = %s,
                    graduation_year = %s,
                    application_deadline = %s,
                    drive_date = %s,
                    drive_status = %s,
                    updated_by = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE drive_id = %s AND campus_id=%s
            """, (
                data.get("company_id"),
                (data.get("drive_name") or "").strip(),
                (data.get("job_role") or "").strip(),
                (data.get("job_description") or "").strip() or None,
                data.get("package_lpa") or None,
                (data.get("work_location") or "").strip() or None,
                data.get("minimum_cgpa") or None,
                data.get("minimum_backlogs") if data.get("minimum_backlogs") is not None else 0,
                data.get("minimum_tenth_percentage") or None,
                data.get("minimum_twelfth_percentage") or None,
                data.get("graduation_year") or datetime.now().year,
                data.get("application_deadline") or None,
                data.get("drive_date") or None,
                requested_status,
                user_id,
                drive_id, g.pce_campus_id
            ))

            if course_ids is not None:
                execute_query("DELETE FROM drive_eligible_courses WHERE drive_id = %s", (drive_id,))
                for cid in course_ids:
                    execute_query("""
                        INSERT INTO drive_eligible_courses (drive_id, course_id, created_by, created_at)
                        VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                    """, (drive_id, cid, user_id))

            if branch_ids is not None:
                execute_query("DELETE FROM drive_eligible_branches WHERE drive_id = %s", (drive_id,))
                for bid in branch_ids:
                    execute_query("""
                        INSERT INTO drive_eligible_branches (drive_id, branch_id, created_by, created_at)
                        VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                    """, (drive_id, bid, user_id))

        return jsonify({"success": True, "message": "Placement drive updated successfully!"})

    except Exception as e:
        current_app.logger.exception("Error updating drive")
        return jsonify({"success": False, "message": "Unable to update placement drive"}), 500


@tpo_bp.route("/api/tpo/drives/<drive_id>/status", methods=["POST"])
@tpo_required
def api_tpo_change_drive_status(drive_id):
    """Change drive status (DRAFT, OPEN, CLOSED, COMPLETED, CANCELLED)."""
    data = request.get_json() or {}
    status = (data.get("status") or "").strip().upper()
    valid_statuses = ("DRAFT", "OPEN", "CLOSED", "COMPLETED", "CANCELLED")

    if status not in valid_statuses:
        return jsonify({"success": False, "message": f"Invalid status. Must be one of {valid_statuses}"}), 400

    drive = fetch_one("SELECT drive_id FROM placement_drives WHERE drive_id=%s AND campus_id=%s", (drive_id, g.pce_campus_id))
    if not drive:
        return jsonify({"success": False, "message": "Drive not found in PCE scope"}), 404
    execute_query("""
        UPDATE placement_drives
        SET drive_status = %s, updated_by = %s, updated_at = CURRENT_TIMESTAMP
        WHERE drive_id = %s AND campus_id=%s
    """, (status, session.get("user_id"), drive_id, g.pce_campus_id))

    return jsonify({"success": True, "message": f"Drive status updated to {status}"})


@tpo_bp.route("/api/tpo/drives/<drive_id>/eligible-students")
@tpo_required
def api_tpo_drive_eligible_students(drive_id):
    """Evaluate all active students against the drive's criteria."""
    drive = fetch_one("SELECT * FROM placement_drives WHERE drive_id = %s AND campus_id=%s LIMIT 1", (drive_id, g.pce_campus_id))
    if not drive:
        return jsonify({"success": False, "message": "Drive not found"}), 404

    # Fetch all active students
    students = fetch_all("""
        SELECT 
            s.*,
            b.branch_name, b.branch_code,
            c.course_name, c.course_code,
            pa.application_id, pa.application_status
        FROM students s
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN courses c ON s.course_id = c.course_id
        LEFT JOIN placement_applications pa ON pa.student_id = s.student_id AND pa.drive_id = %s
        WHERE s.status = 'ACTIVE' AND s.campus_id=%s
        ORDER BY s.student_name ASC
    """, (drive_id, g.pce_campus_id))

    evaluated_list = []
    eligible_count = 0
    applied_count = 0

    for stu in students:
        is_eligible, reasons = evaluate_student_for_drive(stu, drive)
        has_applied = bool(stu.get("application_id"))
        if is_eligible:
            eligible_count += 1
        if has_applied:
            applied_count += 1

        evaluated_list.append({
            "student_id": stu["student_id"],
            "student_name": stu["student_name"],
            "enrollment_no": stu["enrollment_no"],
            "email": stu["email"],
            "phone": stu["phone"],
            "branch_code": stu.get("branch_code") or "N/A",
            "course_code": stu.get("course_code") or "N/A",
            "cgpa": float(stu["cgpa"]) if stu.get("cgpa") is not None else 0.0,
            "backlogs": stu.get("backlogs") or 0,
            "is_eligible": is_eligible,
            "reasons": reasons,
            "application_status": stu.get("application_status") or "NOT_APPLIED",
            "has_applied": has_applied
        })

    return jsonify({
        "success": True,
        "eligible_count": eligible_count,
        "applied_count": applied_count,
        "total_evaluated": len(students),
        "students": evaluated_list
    })


# =========================================================
# 3. APPLICATION MANAGEMENT & SHORTLISTING
# =========================================================

@tpo_bp.route("/tpo/applications")
@tpo_required
def tpo_applications():
    return render_template("tpo/applications.html")


@tpo_bp.route("/tpo/applications/<application_id>")
@tpo_required
def tpo_application_details(application_id):
    return render_template("tpo/application_details.html", application_id=application_id)


@tpo_bp.route("/tpo/shortlisting")
@tpo_required
def tpo_shortlisting():
    return render_template("tpo/shortlisting.html")


@tpo_bp.route("/api/tpo/applications")
@tpo_required
def api_tpo_list_applications():
    """List applications with search, drive, company, branch, and status filters."""
    drive_id = request.args.get("drive_id", "").strip()
    company_id = request.args.get("company_id", "").strip()
    branch_id = request.args.get("branch_id", "").strip()
    status = request.args.get("status", "ALL").strip().upper()
    search = request.args.get("search", "").strip()

    sql = """
        SELECT 
            pa.application_id,
            pa.drive_id,
            pa.student_id,
            pa.application_status,
            pa.applied_at,
            s.student_name,
            s.enrollment_no,
            s.email as student_email,
            s.phone as student_phone,
            s.cgpa,
            s.backlogs,
            b.branch_name,
            b.branch_code,
            c.course_name,
            pd.drive_name,
            pd.job_role,
            pd.package_lpa,
            co.company_id,
            co.company_name
        FROM placement_applications pa
        JOIN students s ON pa.student_id = s.student_id
        JOIN placement_drives pd ON pa.drive_id = pd.drive_id
        JOIN companies co ON pd.company_id = co.company_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN courses c ON s.course_id = c.course_id
        WHERE pd.campus_id=%s AND s.campus_id=%s
    """
    params = [g.pce_campus_id, g.pce_campus_id]

    if drive_id:
        sql += " AND pa.drive_id = %s"
        params.append(drive_id)

    if company_id:
        sql += " AND pd.company_id = %s"
        params.append(company_id)

    if branch_id:
        sql += " AND s.branch_id = %s"
        params.append(branch_id)

    if status and status != "ALL":
        sql += " AND pa.application_status = %s"
        params.append(status)

    if search:
        sql += " AND (s.student_name LIKE %s OR s.enrollment_no LIKE %s OR co.company_name LIKE %s OR pd.job_role LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern, pattern])

    sql += " ORDER BY pa.applied_at DESC"

    apps = fetch_all(sql, tuple(params))
    for a in apps:
        if isinstance(a.get("applied_at"), datetime):
            a["applied_at_formatted"] = a["applied_at"].strftime("%d %b %Y, %I:%M %p")
        else:
            a["applied_at_formatted"] = str(a.get("applied_at") or "")

    return jsonify({"success": True, "applications": apps})


@tpo_bp.route("/api/tpo/applications/<application_id>")
@tpo_required
def api_tpo_get_application(application_id):
    """Retrieve applicant dossier."""
    app_data = fetch_one("""
        SELECT 
            pa.*,
            s.student_name, s.enrollment_no, s.roll_no, s.email, s.phone,
            s.gender, s.date_of_birth, s.tenth_percentage, s.twelfth_percentage,
            s.cgpa, s.backlogs, s.sgpa_sem_1, s.sgpa_sem_2, s.sgpa_sem_3, s.sgpa_sem_4,
            s.sgpa_sem_5, s.sgpa_sem_6, s.sgpa_sem_7, s.sgpa_sem_8,
            b.branch_name, b.branch_code,
            c.course_name, c.course_code,
            sec.section_name,
            pd.drive_name, pd.job_role, pd.job_description, pd.package_lpa,
            pd.work_location, pd.drive_date, pd.application_deadline, pd.drive_status,
            pd.minimum_cgpa, pd.minimum_backlogs,
            co.company_name, co.website, co.location as company_location
        FROM placement_applications pa
        JOIN students s ON pa.student_id = s.student_id
        JOIN placement_drives pd ON pa.drive_id = pd.drive_id
        JOIN companies co ON pd.company_id = co.company_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN courses c ON s.course_id = c.course_id
        LEFT JOIN sections sec ON s.section_id = sec.section_id
        WHERE pa.application_id = %s AND pd.campus_id=%s AND s.campus_id=%s
        LIMIT 1
    """, (application_id, g.pce_campus_id, g.pce_campus_id))

    if not app_data:
        return jsonify({"success": False, "message": "Application not found"}), 404

    # Format dates
    if isinstance(app_data.get("applied_at"), datetime):
        app_data["applied_at_formatted"] = app_data["applied_at"].strftime("%d %b %Y, %I:%M %p")

    # Round results for this application
    round_results = fetch_all("""
        SELECT arr.*, pr.round_name, pr.round_number, pr.scheduled_at
        FROM application_round_results arr
        JOIN placement_rounds pr ON arr.round_id = pr.round_id
        JOIN placement_applications pa ON pa.application_id=arr.application_id
        JOIN students s ON s.student_id=pa.student_id
        JOIN placement_drives pd ON pd.drive_id=pa.drive_id
        WHERE arr.application_id = %s AND pd.campus_id=%s AND s.campus_id=%s
        ORDER BY pr.round_number ASC
    """, (application_id, g.pce_campus_id, g.pce_campus_id))

    for rr in round_results:
        if isinstance(rr.get("scheduled_at"), datetime):
            rr["scheduled_at_formatted"] = rr["scheduled_at"].strftime("%d %b %Y, %I:%M %p")

    # Check student documents (resume)
    resume = fetch_one("""
        SELECT * FROM student_documents
        WHERE student_id = %s AND (document_type = 'RESUME' OR title LIKE '%%resume%%' OR file_path LIKE '%%resume%%')
        ORDER BY is_current DESC, created_at DESC LIMIT 1
    """, (app_data["student_id"],))

    return jsonify({
        "success": True,
        "application": app_data,
        "round_results": round_results,
        "resume": resume
    })


@tpo_bp.route("/api/tpo/applications/<application_id>/shortlist", methods=["POST"])
@tpo_required
def api_tpo_shortlist_application(application_id):
    """Mark an application as SHORTLISTED."""
    data = request.get_json() or {}
    remarks = (data.get("remarks") or "").strip()
    user_id = session.get("user_id")

    app_rec = fetch_one("""
        SELECT pa.*, s.student_id, pd.drive_name, c.company_name
        FROM placement_applications pa
        JOIN students s ON pa.student_id = s.student_id
        JOIN placement_drives pd ON pa.drive_id = pd.drive_id
        JOIN companies c ON pd.company_id = c.company_id
        WHERE pa.application_id = %s AND pd.campus_id=%s AND s.campus_id=%s
        LIMIT 1
    """, (application_id, g.pce_campus_id, g.pce_campus_id))

    if not app_rec:
        return jsonify({"success": False, "message": "Application not found"}), 404

    try:
        with transaction():
            execute_query("""
                UPDATE placement_applications
                SET application_status = 'SHORTLISTED', updated_by = %s, updated_at = CURRENT_TIMESTAMP
                WHERE application_id = %s
            """, (user_id, application_id))
            notify_student(
                student_id=app_rec["student_id"],
                title="Application Shortlisted!",
                message=f"Congratulations! You have been shortlisted for {app_rec['drive_name']} ({app_rec['company_name']}). {remarks}",
                entity_type="PLACEMENT",
                entity_id=application_id
            )
    except Exception:
        current_app.logger.exception("Unable to shortlist PCE application")
        return jsonify({"success": False, "message": "Unable to update application status"}), 500

    return jsonify({"success": True, "message": "Candidate shortlisted successfully!"})


@tpo_bp.route("/api/tpo/applications/<application_id>/reject", methods=["POST"])
@tpo_required
def api_tpo_reject_application(application_id):
    """Mark an application as REJECTED."""
    data = request.get_json() or {}
    remarks = (data.get("remarks") or "").strip()
    user_id = session.get("user_id")

    app_rec = fetch_one("""
        SELECT pa.*, s.student_id, pd.drive_name, c.company_name
        FROM placement_applications pa
        JOIN students s ON pa.student_id = s.student_id
        JOIN placement_drives pd ON pa.drive_id = pd.drive_id
        JOIN companies c ON pd.company_id = c.company_id
        WHERE pa.application_id = %s AND pd.campus_id=%s AND s.campus_id=%s
        LIMIT 1
    """, (application_id, g.pce_campus_id, g.pce_campus_id))

    if not app_rec:
        return jsonify({"success": False, "message": "Application not found"}), 404

    try:
        with transaction():
            execute_query("""
                UPDATE placement_applications
                SET application_status = 'REJECTED', updated_by = %s, updated_at = CURRENT_TIMESTAMP
                WHERE application_id = %s
            """, (user_id, application_id))
            notify_student(
                student_id=app_rec["student_id"],
                title="Application Status Update",
                message=f"Update regarding your application for {app_rec['drive_name']} ({app_rec['company_name']}): Not selected at this stage. {remarks}",
                entity_type="PLACEMENT",
                entity_id=application_id
            )
    except Exception:
        current_app.logger.exception("Unable to reject PCE application")
        return jsonify({"success": False, "message": "Unable to update application status"}), 500

    return jsonify({"success": True, "message": "Candidate status updated to Rejected."})


@tpo_bp.route("/api/tpo/applications/bulk-action", methods=["POST"])
@tpo_required
def api_tpo_bulk_application_action():
    """Bulk shortlist or reject applications."""
    data = request.get_json() or {}
    application_ids = data.get("application_ids") or []
    action = (data.get("action") or "").strip().lower()
    remarks = (data.get("remarks") or "").strip()
    user_id = session.get("user_id")

    if not application_ids:
        return jsonify({"success": False, "message": "No applications selected"}), 400

    if action not in ("shortlist", "reject"):
        return jsonify({"success": False, "message": "Action must be shortlist or reject"}), 400

    if not isinstance(application_ids, list) or any(not isinstance(value, str) or not value for value in application_ids):
        return jsonify({"success": False, "message": "Application IDs must be a list of IDs"}), 400
    application_ids = list(dict.fromkeys(application_ids))

    target_status = "SHORTLISTED" if action == "shortlist" else "REJECTED"

    try:
        with transaction():
            app_records = []
            for app_id in application_ids:
                app_rec = fetch_one("""
                    SELECT pa.application_id, pa.student_id, pd.drive_name, c.company_name
                    FROM placement_applications pa
                    JOIN students s ON pa.student_id = s.student_id
                    JOIN placement_drives pd ON pa.drive_id = pd.drive_id
                    JOIN companies c ON pd.company_id = c.company_id
                    WHERE pa.application_id = %s AND pd.campus_id=%s AND s.campus_id=%s
                    LIMIT 1 FOR UPDATE
                """, (app_id, g.pce_campus_id, g.pce_campus_id))
                if not app_rec:
                    return jsonify({"success": False, "message": "One or more applications were not found in PCE scope"}), 404
                app_records.append(app_rec)

            for app_rec in app_records:
                app_id = app_rec["application_id"]
                execute_query("""
                    UPDATE placement_applications
                    SET application_status = %s, updated_by = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE application_id = %s
                """, (target_status, user_id, app_id))
                notify_student(
                    student_id=app_rec["student_id"],
                    title=f"Application {target_status.capitalize()}",
                    message=f"Your application for {app_rec['drive_name']} ({app_rec['company_name']}) has been marked as {target_status}. {remarks}",
                    entity_type="PLACEMENT",
                    entity_id=app_id
                )
    except Exception:
        current_app.logger.exception("Unable to process PCE bulk application action")
        return jsonify({"success": False, "message": "Unable to update selected applications"}), 500

    return jsonify({
        "success": True,
        "message": f"Successfully updated {len(application_ids)} applications to {target_status}."
    })


# =========================================================
# 4. INTERVIEWS & SELECTIONS MANAGEMENT
# =========================================================

@tpo_bp.route("/tpo/interviews")
@tpo_required
def tpo_interviews():
    return render_template("tpo/interviews.html")


@tpo_bp.route("/tpo/selections")
@tpo_required
def tpo_selections():
    return render_template("tpo/selections.html")


@tpo_bp.route("/api/tpo/rounds")
@tpo_required
def api_tpo_list_rounds():
    """List rounds across drives or for a specific drive."""
    drive_id = request.args.get("drive_id", "").strip()

    sql = """
        SELECT 
            pr.*,
            pd.drive_name,
            c.company_name,
            COUNT(DISTINCT arr.application_id) as candidates_count,
            COUNT(DISTINCT CASE WHEN arr.result_status IN ('PASSED', 'QUALIFIED') THEN arr.application_id END) as qualified_count
        FROM placement_rounds pr
        JOIN placement_drives pd ON pr.drive_id = pd.drive_id
        JOIN companies c ON pd.company_id = c.company_id
        LEFT JOIN application_round_results arr ON arr.round_id = pr.round_id AND EXISTS (
            SELECT 1 FROM placement_applications ax JOIN students sx ON sx.student_id=ax.student_id
            WHERE ax.application_id=arr.application_id AND sx.campus_id=%s
        )
        WHERE pd.campus_id=%s
    """
    params = [g.pce_campus_id, g.pce_campus_id]
    if drive_id:
        sql += " AND pr.drive_id = %s"
        params.append(drive_id)

    sql += " GROUP BY pr.round_id, pd.drive_name, c.company_name ORDER BY pr.scheduled_at DESC, pr.round_number ASC"
    rounds = fetch_all(sql, tuple(params))

    for r in rounds:
        if isinstance(r.get("scheduled_at"), datetime):
            r["scheduled_at_formatted"] = r["scheduled_at"].strftime("%d %b %Y, %I:%M %p")
        else:
            r["scheduled_at_formatted"] = "TBD"

    return jsonify({"success": True, "rounds": rounds})


@tpo_bp.route("/api/tpo/rounds", methods=["POST"])
@tpo_required
def api_tpo_create_round():
    """Schedule a new interview round for a placement drive."""
    data = request.get_json() or {}
    drive_id = data.get("drive_id")
    round_name = (data.get("round_name") or "").strip()
    round_number = data.get("round_number") or 1
    scheduled_at = data.get("scheduled_at") or None
    description = (data.get("description") or "").strip() or None
    user_id = session.get("user_id")

    if not drive_id or not round_name:
        return jsonify({"success": False, "message": "Drive and round name are required"}), 400
    if not fetch_one("SELECT drive_id FROM placement_drives WHERE drive_id=%s AND campus_id=%s", (drive_id, g.pce_campus_id)):
        return jsonify({"success": False, "message": "Drive not found in PCE scope"}), 404

    round_id = str(uuid.uuid4())
    try:
        with transaction():
            execute_query("""
                INSERT INTO placement_rounds (
                    round_id, drive_id, round_number, round_name,
                    description, scheduled_at, status, created_by, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, 'SCHEDULED', %s, CURRENT_TIMESTAMP)
            """, (round_id, drive_id, round_number, round_name, description, scheduled_at, user_id))

            shortlisted_apps = fetch_all("""
                SELECT pa.application_id, pa.student_id FROM placement_applications pa
                JOIN students s ON s.student_id=pa.student_id
                WHERE pa.drive_id = %s AND pa.application_status = 'SHORTLISTED' AND s.campus_id=%s
            """, (drive_id, g.pce_campus_id))

            for app in shortlisted_apps:
                res_id = str(uuid.uuid4())
                execute_query("""
                    INSERT IGNORE INTO application_round_results (
                        result_id, round_id, application_id, result_status, created_by, created_at
                    ) VALUES (%s, %s, %s, 'PENDING', %s, CURRENT_TIMESTAMP)
                """, (res_id, round_id, app["application_id"], user_id))

                notify_student(
                    student_id=app["student_id"],
                    title="Interview Round Scheduled",
                    message=f"Round {round_number} ({round_name}) has been scheduled. Check your schedule.",
                    entity_type="INTERVIEW",
                    entity_id=round_id
                )
    except Exception:
        current_app.logger.exception("Error scheduling PCE interview round")
        return jsonify({"success": False, "message": "Unable to schedule interview round"}), 500

    return jsonify({"success": True, "message": "Round scheduled successfully!", "round_id": round_id})


@tpo_bp.route("/api/tpo/rounds/<round_id>/candidates")
@tpo_required
def api_tpo_round_candidates(round_id):
    """Retrieve candidates and their results for a round."""
    candidates = fetch_all("""
        SELECT 
            arr.result_id,
            arr.round_id,
            arr.application_id,
            arr.result_status as round_status,
            arr.score,
            arr.remarks,
            arr.result_date,
            s.student_id,
            s.student_name,
            s.enrollment_no,
            s.email,
            s.phone,
            s.cgpa,
            b.branch_code
        FROM application_round_results arr
        JOIN placement_applications pa ON arr.application_id = pa.application_id
        JOIN students s ON pa.student_id = s.student_id
        JOIN placement_rounds pr ON pr.round_id=arr.round_id
        JOIN placement_drives pd ON pd.drive_id=pr.drive_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        WHERE arr.round_id = %s AND pd.campus_id=%s AND s.campus_id=%s
        ORDER BY s.student_name ASC
    """, (round_id, g.pce_campus_id, g.pce_campus_id))

    return jsonify({"success": True, "candidates": candidates})


@tpo_bp.route("/api/tpo/rounds/<round_id>/candidate-result", methods=["POST"])
@tpo_required
def api_tpo_update_candidate_round_result(round_id):
    """Record evaluation for candidate in a round (QUALIFIED/PASSED, DISQUALIFIED, ABSENT)."""
    data = request.get_json() or {}
    application_id = data.get("application_id")
    raw_status = (data.get("status") or "").strip().upper()
    score = data.get("score") or None
    remarks = (data.get("remarks") or "").strip() or None
    user_id = session.get("user_id")

    status_map = {
        "QUALIFIED": "PASSED",
        "PASSED": "PASSED",
        "DISQUALIFIED": "DISQUALIFIED",
        "FAILED": "FAILED",
        "ABSENT": "ABSENT",
        "ON_HOLD": "ON_HOLD",
        "SCHEDULED": "SCHEDULED",
        "PENDING": "PENDING"
    }
    status = status_map.get(raw_status)

    if not application_id or not status:
        return jsonify({"success": False, "message": "Valid application_id and status are required"}), 400

    candidate = fetch_one("""
        SELECT arr.result_id FROM application_round_results arr
        JOIN placement_rounds pr ON pr.round_id=arr.round_id
        JOIN placement_drives pd ON pd.drive_id=pr.drive_id
        JOIN placement_applications pa ON pa.application_id=arr.application_id
        JOIN students s ON s.student_id=pa.student_id
        WHERE arr.round_id=%s AND arr.application_id=%s AND pd.campus_id=%s AND s.campus_id=%s
        LIMIT 1
    """, (round_id, application_id, g.pce_campus_id, g.pce_campus_id))
    if not candidate:
        return jsonify({"success": False, "message": "Round candidate not found in PCE scope"}), 404

    execute_query("""
        UPDATE application_round_results
        SET result_status = %s, score = %s, remarks = %s, evaluator_user_id = %s,
            result_date = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
        WHERE round_id = %s AND application_id = %s
    """, (status, score, remarks, user_id, round_id, application_id))

    return jsonify({"success": True, "message": "Round evaluation saved."})


@tpo_bp.route("/api/tpo/selections/confirm", methods=["POST"])
@tpo_required
def api_tpo_confirm_selection():
    """Finalize student selection and record confirmed placement."""
    data = request.get_json() or {}
    application_id = data.get("application_id")
    package_lpa = data.get("package_lpa")
    joining_date = data.get("joining_date") or None
    user_id = session.get("user_id")

    if not application_id:
        return jsonify({"success": False, "message": "Application ID is required"}), 400

    try:
        with transaction():
            app_rec = fetch_one("""
                SELECT pa.*, pd.company_id, pd.package_lpa as drive_package,
                       pd.drive_name, c.company_name
                FROM placement_applications pa
                JOIN placement_drives pd ON pa.drive_id = pd.drive_id
                JOIN companies c ON pd.company_id = c.company_id
                JOIN students s ON s.student_id=pa.student_id
                WHERE pa.application_id = %s AND pd.campus_id=%s AND s.campus_id=%s
                LIMIT 1 FOR UPDATE
            """, (application_id, g.pce_campus_id, g.pce_campus_id))

            if not app_rec:
                return jsonify({"success": False, "message": "Application not found"}), 404

            existing_placement = fetch_one(
                "SELECT placement_id FROM placements WHERE application_id=%s LIMIT 1 FOR UPDATE",
                (application_id,),
            )
            if existing_placement:
                return jsonify({"success": False, "message": "A placement is already recorded for this application"}), 409

            final_package = package_lpa or app_rec.get("drive_package") or 0.0
            execute_query("""
                UPDATE placement_applications
                SET application_status = 'SHORTLISTED', updated_by = %s, updated_at = CURRENT_TIMESTAMP
                WHERE application_id = %s
            """, (user_id, application_id))

            placement_id = str(uuid.uuid4())
            execute_query("""
                INSERT INTO placements (
                    placement_id, student_id, placement_type, application_id,
                    drive_id, company_id, package_lpa, joining_date,
                    placement_status, created_by, created_at
                ) VALUES (
                    %s, %s, 'CAMPUS', %s,
                    %s, %s, %s, %s,
                    'CONFIRMED', %s, CURRENT_TIMESTAMP
                )
            """, (
                placement_id, app_rec["student_id"], application_id, app_rec["drive_id"],
                app_rec["company_id"], final_package, joining_date, user_id
            ))

            notify_student(
                student_id=app_rec["student_id"],
                title="Congratulations! Offer Received",
                message=f"You have been selected for {app_rec['drive_name']} at {app_rec['company_name']} with a package of {final_package} LPA!",
                entity_type="PLACEMENT",
                entity_id=placement_id
            )
    except Exception:
        current_app.logger.exception("Error confirming PCE placement selection")
        return jsonify({"success": False, "message": "Unable to confirm placement selection"}), 500

    return jsonify({
        "success": True,
        "message": f"Selection confirmed and placement offer registered for {app_rec['company_name']}!"
    })


# =========================================================
# 5. STUDENT REQUESTS (DUAL APPROVAL INTEGRATION)
# =========================================================

@tpo_bp.route("/tpo/requests")
@tpo_required
def tpo_requests():
    user = get_current_tpo()
    req_type = request.args.get("type", "ALL").strip().upper()
    return render_template("tpo/requests.html", user=user, initial_type=req_type)


# =========================================================
# 6. PLACEMENT HISTORY & PLACED STUDENTS
# =========================================================

@tpo_bp.route("/tpo/placement-history")
@tpo_required
def tpo_placement_history():
    return render_template("tpo/placement_history.html")


@tpo_bp.route("/tpo/placed-students")
@tpo_required
def tpo_placed_students():
    return render_template("tpo/placed_students.html")


@tpo_bp.route("/api/tpo/placement-history")
@tpo_required
def api_tpo_list_placement_history():
    """List historical placements with search, branch, year, company, and package filters."""
    year = request.args.get("year", "").strip()
    branch_id = request.args.get("branch_id", "").strip()
    company_id = request.args.get("company_id", "").strip()
    status = request.args.get("status", "ALL").strip().upper()
    search = request.args.get("search", "").strip()

    sql = """
        SELECT 
            p.placement_id,
            p.placement_type,
            p.package_lpa,
            p.joining_date,
            p.placement_status,
            p.created_at,
            s.student_id,
            s.student_name,
            s.enrollment_no,
            s.email,
            b.branch_name,
            b.branch_code,
            c.company_name,
            c.location as company_location,
            pd.drive_name,
            pd.job_role,
            pd.graduation_year
        FROM placements p
        JOIN students s ON p.student_id = s.student_id
        JOIN companies c ON p.company_id = c.company_id
        LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        WHERE s.campus_id=%s AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pdc WHERE pdc.drive_id=p.drive_id AND pdc.campus_id=%s))
    """
    params = [g.pce_campus_id, g.pce_campus_id]

    if year:
        sql += " AND (pd.graduation_year = %s OR YEAR(p.created_at) = %s)"
        params.extend([year, year])

    if branch_id:
        sql += " AND s.branch_id = %s"
        params.append(branch_id)

    if company_id:
        sql += " AND p.company_id = %s"
        params.append(company_id)

    if status and status != "ALL":
        sql += " AND p.placement_status = %s"
        params.append(status)

    if search:
        sql += " AND (s.student_name LIKE %s OR s.enrollment_no LIKE %s OR c.company_name LIKE %s OR pd.job_role LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern, pattern])

    sql += " ORDER BY p.created_at DESC"

    records = fetch_all(sql, tuple(params))
    for r in records:
        if isinstance(r.get("created_at"), datetime):
            r["offer_date_formatted"] = r["created_at"].strftime("%d %b %Y")
        else:
            r["offer_date_formatted"] = "N/A"
        if isinstance(r.get("joining_date"), (datetime, date)):
            r["joining_date_formatted"] = r["joining_date"].strftime("%d %b %Y")
        else:
            r["joining_date_formatted"] = "Pending"

    return jsonify({"success": True, "placements": records})


@tpo_bp.route("/api/tpo/placed-students")
@tpo_required
def api_tpo_list_placed_students():
    """List placed students roster."""
    search = request.args.get("search", "").strip()
    branch_id = request.args.get("branch_id", "").strip()

    sql = """
        SELECT 
            s.student_id,
            s.student_name,
            s.enrollment_no,
            s.email,
            s.phone,
            s.cgpa,
            b.branch_name,
            b.branch_code,
            c.company_name,
            p.package_lpa,
            p.placement_status,
            p.joining_date,
            p.created_at as placed_at
        FROM placements p
        JOIN students s ON p.student_id = s.student_id
        JOIN companies c ON p.company_id = c.company_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        WHERE p.placement_status IN ('CONFIRMED','JOINED') AND s.campus_id=%s
          AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pdc WHERE pdc.drive_id=p.drive_id AND pdc.campus_id=%s))
    """
    params = [g.pce_campus_id, g.pce_campus_id]

    if branch_id:
        sql += " AND s.branch_id = %s"
        params.append(branch_id)

    if search:
        sql += " AND (s.student_name LIKE %s OR s.enrollment_no LIKE %s OR c.company_name LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern])

    sql += " ORDER BY p.package_lpa DESC, p.created_at DESC"
    placed = fetch_all(sql, tuple(params))

    for p in placed:
        if isinstance(p.get("placed_at"), datetime):
            p["placed_at_formatted"] = p["placed_at"].strftime("%d %b %Y")
        if isinstance(p.get("joining_date"), (datetime, date)):
            p["joining_date_formatted"] = p["joining_date"].strftime("%d %b %Y")
        else:
            p["joining_date_formatted"] = "TBD"

    return jsonify({"success": True, "placed_students": placed})


# =========================================================
# 6. STUDENTS DIRECTORY
# =========================================================

@tpo_bp.route("/tpo/students")
@tpo_required
def tpo_students():
    return render_template("tpo/students.html")


@tpo_bp.route("/tpo/students/eligible")
@tpo_required
def tpo_eligible_students():
    drives = fetch_all("""
        SELECT drive_id, drive_name, job_role FROM placement_drives
        WHERE drive_status='OPEN' AND campus_id=%s ORDER BY created_at DESC
    """, (g.pce_campus_id,))
    return render_template("tpo/eligible_students.html", drives=drives)


@tpo_bp.route("/api/tpo/students")
@tpo_required
def api_tpo_list_students():
    """List students directory with academic details, placement status, and filters."""
    branch_id = request.args.get("branch_id", "").strip()
    course_id = request.args.get("course_id", "").strip()
    placement_filter = request.args.get("placement_status", "ALL").strip().upper()
    min_cgpa = request.args.get("min_cgpa", "").strip()
    search = request.args.get("search", "").strip()

    sql = """
        SELECT 
            s.student_id,
            s.student_name,
            s.enrollment_no,
            s.roll_no,
            s.email,
            s.phone,
            s.cgpa,
            s.backlogs,
            s.tenth_percentage,
            s.twelfth_percentage,
            b.branch_name,
            b.branch_code,
            c.course_name,
            c.course_code,
            COUNT(DISTINCT p.placement_id) as placement_count,
            MAX(p.package_lpa) as highest_package
        FROM students s
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN courses c ON s.course_id = c.course_id
        LEFT JOIN placements p ON p.student_id = s.student_id AND p.placement_status IN ('CONFIRMED','JOINED')
            AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pce_pd WHERE pce_pd.drive_id=p.drive_id AND pce_pd.campus_id=%s))
        WHERE s.status = 'ACTIVE' AND s.campus_id=%s
    """
    params = [g.pce_campus_id, g.pce_campus_id]

    if branch_id:
        sql += " AND s.branch_id = %s"
        params.append(branch_id)

    if course_id:
        sql += " AND s.course_id = %s"
        params.append(course_id)

    if min_cgpa:
        try:
            sql += " AND s.cgpa >= %s"
            params.append(float(min_cgpa))
        except ValueError:
            pass

    if search:
        sql += " AND (s.student_name LIKE %s OR s.enrollment_no LIKE %s OR s.email LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern])

    sql += " GROUP BY s.student_id, b.branch_name, b.branch_code, c.course_name, c.course_code"

    if placement_filter == "PLACED":
        sql += " HAVING placement_count > 0"
    elif placement_filter == "UNPLACED":
        sql += " HAVING placement_count = 0"

    sql += " ORDER BY s.cgpa DESC, s.student_name ASC LIMIT 100"

    students = fetch_all(sql, tuple(params))
    for s in students:
        s["is_placed"] = (s.get("placement_count") or 0) > 0

    return jsonify({"success": True, "students": students})


@tpo_bp.route("/api/tpo/students/<student_id>")
@tpo_required
def api_tpo_get_student_dossier(student_id):
    """Retrieve full placement dossier for a student."""
    stu = fetch_one("""
        SELECT 
            s.*,
            b.branch_name, b.branch_code,
            c.course_name, c.course_code,
            sec.section_name,
            cam.campus_name
        FROM students s
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN courses c ON s.course_id = c.course_id
        LEFT JOIN sections sec ON s.section_id = sec.section_id
        LEFT JOIN campuses cam ON s.campus_id = cam.campus_id
        WHERE s.student_id = %s AND s.campus_id=%s
        LIMIT 1
    """, (student_id,g.pce_campus_id))

    if not stu:
        return jsonify({"success": False, "message": "Student not found"}), 404

    # Placements
    placements = fetch_all("""
        SELECT p.*, c.company_name, pd.job_role
        FROM placements p
        JOIN companies c ON p.company_id = c.company_id
        LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
        WHERE p.student_id = %s AND EXISTS (SELECT 1 FROM students s WHERE s.student_id=p.student_id AND s.campus_id=%s)
          AND (p.drive_id IS NULL OR pd.campus_id=%s)
        ORDER BY p.created_at DESC
    """, (student_id,g.pce_campus_id,g.pce_campus_id))

    # Applications
    applications = fetch_all("""
        SELECT pa.*, pd.drive_name, pd.job_role, c.company_name
        FROM placement_applications pa
        JOIN students s ON s.student_id=pa.student_id
        JOIN placement_drives pd ON pa.drive_id = pd.drive_id
        JOIN companies c ON pd.company_id = c.company_id
        WHERE pa.student_id = %s AND s.campus_id=%s AND pd.campus_id=%s
        ORDER BY pa.applied_at DESC
    """, (student_id,g.pce_campus_id,g.pce_campus_id))

    return jsonify({
        "success": True,
        "student": stu,
        "placements": placements,
        "applications": applications
    })


# =========================================================
# 7. COMPANY MANAGEMENT
# =========================================================

@tpo_bp.route("/tpo/companies")
@tpo_required
def tpo_companies():
    return render_template("tpo/companies.html")


@tpo_bp.route("/tpo/companies/history")
@tpo_required
def tpo_company_history():
    return render_template("tpo/company_history.html")


@tpo_bp.route("/tpo/companies/<company_id>")
@tpo_required
def tpo_company_details(company_id):
    return redirect(f"/tpo/company-progress/{company_id}")


@tpo_bp.route("/api/tpo/companies")
@tpo_required
def api_tpo_list_companies():
    """List companies with active drive counts and total placements."""
    search = request.args.get("search", "").strip()
    industry = request.args.get("industry", "").strip()

    campus_id = g.pce_campus_id
    params = [campus_id, campus_id, campus_id, campus_id, campus_id, campus_id]

    sql = """
        SELECT 
            c.*,
            COALESCE(drv_agg.total_drives, 0) as total_drives,
            COALESCE(drv_agg.active_drives, 0) as active_drives,
            COALESCE(app_agg.total_nominations, 0) as total_nominations,
            COALESCE(plc_agg.total_placed, 0) as total_placed,
            plc_agg.max_package
        FROM companies c
        LEFT JOIN (
            SELECT pd.company_id,
                   COUNT(*) as total_drives,
                   SUM(CASE WHEN pd.drive_status = 'OPEN' THEN 1 ELSE 0 END) as active_drives
            FROM placement_drives pd
            WHERE pd.campus_id = %s
            GROUP BY pd.company_id
        ) drv_agg ON drv_agg.company_id = c.company_id
        LEFT JOIN (
            SELECT pd.company_id,
                   COUNT(DISTINCT pa.student_id) as total_nominations
            FROM placement_applications pa
            JOIN placement_drives pd ON pd.drive_id = pa.drive_id
            JOIN students sx ON sx.student_id = pa.student_id
            WHERE pd.campus_id = %s AND sx.campus_id = %s
            GROUP BY pd.company_id
        ) app_agg ON app_agg.company_id = c.company_id
        LEFT JOIN (
            SELECT p.company_id,
                   COUNT(*) as total_placed,
                   MAX(p.package_lpa) as max_package
            FROM placements p
            JOIN students s ON s.student_id = p.student_id
            LEFT JOIN placement_drives p2 ON p2.drive_id = p.drive_id
            WHERE p.placement_status IN ('CONFIRMED','JOINED')
              AND s.campus_id = %s
              AND (p.drive_id IS NULL OR p2.campus_id = %s)
            GROUP BY p.company_id
        ) plc_agg ON plc_agg.company_id = c.company_id
        WHERE c.status = 'ACTIVE'
          AND (
              COALESCE(drv_agg.total_drives, 0) > 0
              OR COALESCE(plc_agg.total_placed, 0) > 0
              OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=c.created_by AND creator.campus_id = %s)
          )
    """

    if industry:
        sql += " AND c.industry = %s"
        params.append(industry)

    if search:
        sql += " AND (c.company_name LIKE %s OR c.location LIKE %s OR c.industry LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern])

    sql += " ORDER BY c.company_name ASC"

    companies = fetch_all(sql, tuple(params))
    return jsonify({"success": True, "companies": companies})


@tpo_bp.route("/api/tpo/companies", methods=["POST"])
@tpo_required
def api_tpo_create_company():
    """Register a new recruitment partner company."""
    data = request.get_json() or {}
    name = (data.get("company_name") or "").strip()

    if not name:
        return jsonify({"success": False, "message": "Company name is required"}), 400

    user_id = session.get("user_id")
    conn = cursor = None
    try:
        conn = get_db_connection()
        if conn is None:
            return jsonify({"success": False, "message": "Unable to connect to the database"}), 503
        cursor = conn.cursor(dictionary=True, buffered=True)
        if hasattr(conn, "start_transaction"):
            conn.start_transaction()
        with company_creation_lock(conn):
            cursor.execute("""
                SELECT company_id FROM companies
                WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
                LIMIT 1 FOR UPDATE
            """, (name,))
            if cursor.fetchone():
                conn.rollback()
                return jsonify({"success": False, "message": "A company with this name already exists"}), 400

            cid = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO companies (
                    company_id, company_name, industry, website, location,
                    contact_person, contact_email, contact_phone, status,
                    created_by, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, 'ACTIVE',
                    %s, CURRENT_TIMESTAMP
                )
            """, (
                cid, name,
                (data.get("industry") or "").strip() or None,
                (data.get("website") or "").strip() or None,
                (data.get("location") or "").strip() or None,
                (data.get("contact_person") or "").strip() or None,
                (data.get("contact_email") or "").strip() or None,
                (data.get("contact_phone") or "").strip() or None,
                user_id
            ))
            conn.commit()
        return jsonify({"success": True, "message": "Company registered successfully!", "company_id": cid})
    except CompanyCreationLockTimeoutError:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": "Company creation is busy. Please retry shortly."}), 503
    except Exception:
        if conn:
            conn.rollback()
        current_app.logger.error("TPO company creation failed")
        return jsonify({"success": False, "message": "Unable to create company."}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@tpo_bp.route("/api/tpo/companies/<company_id>")
@tpo_required
def api_tpo_get_company(company_id):
    """Retrieve company details along with past placement drives and selections."""
    from routes.company_progress import api_company_progress
    return api_company_progress("tpo", company_id)
    company = fetch_one("SELECT * FROM companies WHERE company_id = %s LIMIT 1", (company_id,))
    if not company:
        return jsonify({"success": False, "message": "Company not found"}), 404

    drives = fetch_all("""
        SELECT pd.*,
               COUNT(DISTINCT pa.application_id) as total_applicants,
               COUNT(DISTINCT CASE WHEN pa.application_status = 'SHORTLISTED' THEN pa.application_id END) as shortlisted_count
        FROM placement_drives pd
        LEFT JOIN placement_applications pa ON pa.drive_id = pd.drive_id{application_filter}
        WHERE pd.company_id = %s
        GROUP BY pd.drive_id
        ORDER BY pd.created_at DESC
    """, (company_id,))

    for d in drives:
        if isinstance(d.get("drive_date"), (datetime, date)):
            d["drive_date_formatted"] = d["drive_date"].strftime("%d %b %Y")

    placements = fetch_all("""
        SELECT p.*, s.student_name, s.enrollment_no, b.branch_code
        FROM placements p
        JOIN students s ON p.student_id = s.student_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        WHERE p.company_id = %s AND p.placement_status IN ('CONFIRMED','JOINED')
        ORDER BY p.created_at DESC
    """, (company_id,))

    return jsonify({
        "success": True,
        "company": company,
        "drives": drives,
        "placements": placements
    })


@tpo_bp.route("/api/tpo/companies/<company_id>", methods=["PUT"])
@tpo_required
def api_tpo_update_company(company_id):
    """Update company details."""
    data = request.get_json() or {}
    name = (data.get("company_name") or "").strip()

    if not name:
        return jsonify({"success": False, "message": "Company name is required"}), 400

    pce_company = fetch_one("""
        SELECT c.company_id FROM companies c
        WHERE c.company_id=%s AND (
            EXISTS (SELECT 1 FROM placement_drives pd
                    WHERE pd.company_id=c.company_id AND pd.campus_id=%s)
            OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                       WHERE p.company_id=c.company_id AND s.campus_id=%s
                         AND (p.drive_id IS NULL OR EXISTS (
                             SELECT 1 FROM placement_drives pd2
                             WHERE pd2.drive_id=p.drive_id AND pd2.campus_id=%s
                         )))
            OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=c.created_by AND creator.campus_id=%s)
        ) LIMIT 1
    """, (company_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))
    if not pce_company:
        return jsonify({"success": False, "message": "Company not found in PCE scope"}), 404

    execute_query("""
        UPDATE companies
        SET company_name = %s,
            industry = %s,
            website = %s,
            location = %s,
            contact_person = %s,
            contact_email = %s,
            contact_phone = %s,
            updated_by = %s,
            updated_at = CURRENT_TIMESTAMP
        WHERE company_id = %s AND (
            EXISTS (SELECT 1 FROM placement_drives pd
                    WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
            OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                       WHERE p.company_id=companies.company_id AND s.campus_id=%s
                         AND (p.drive_id IS NULL OR EXISTS (
                             SELECT 1 FROM placement_drives pd2
                             WHERE pd2.drive_id=p.drive_id AND pd2.campus_id=%s
                         )))
            OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s)
        )
    """, (
        name,
        (data.get("industry") or "").strip() or None,
        (data.get("website") or "").strip() or None,
        (data.get("location") or "").strip() or None,
        (data.get("contact_person") or "").strip() or None,
        (data.get("contact_email") or "").strip() or None,
        (data.get("contact_phone") or "").strip() or None,
        session.get("user_id"),
        company_id,
        g.pce_campus_id,
        g.pce_campus_id,
        g.pce_campus_id,
        g.pce_campus_id
    ))

    return jsonify({"success": True, "message": "Company details updated successfully!"})


# =========================================================
# 8. COMMUNICATION (ANNOUNCEMENTS & NOTIFICATIONS)
# =========================================================

@tpo_bp.route("/tpo/announcements")
@tpo_required
def tpo_announcements():
    return render_template("tpo/announcements.html")


@tpo_bp.route("/tpo/notifications")
@tpo_required
def tpo_notifications():
    return render_template("tpo/notifications.html")


@tpo_bp.route("/api/tpo/announcements")
@tpo_required
def api_tpo_list_announcements():
    """List announcements published by TPO or general campus."""
    announcements = fetch_all("""
        SELECT a.*, u.username as author_name
        FROM announcements a
        LEFT JOIN users u ON a.created_by = u.user_id
        WHERE a.status = 'PUBLISHED' AND a.campus_id=%s
        ORDER BY a.created_at DESC
        LIMIT 50
    """, (g.pce_campus_id,))
    for a in announcements:
        if isinstance(a.get("created_at"), datetime):
            a["created_at_formatted"] = a["created_at"].strftime("%d %b %Y, %I:%M %p")

    return jsonify({"success": True, "announcements": announcements})


@tpo_bp.route("/api/tpo/announcements", methods=["POST"])
@tpo_required
def api_tpo_create_announcement():
    """Publish a new placement announcement."""
    data = request.get_json() or {}
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()

    if not title or not description:
        return jsonify({"success": False, "message": "Title and description are required"}), 400

    aid = str(uuid.uuid4())
    user_id = session.get("user_id")
    campus_id = g.pce_campus_id

    execute_query("""
        INSERT INTO announcements (
            announcement_id, campus_id, title, description,
            publish_from, status, created_by, created_at
        ) VALUES (
            %s, %s, %s, %s,
            CURRENT_TIMESTAMP, 'PUBLISHED', %s, CURRENT_TIMESTAMP
        )
    """, (aid, campus_id, title, description, user_id))

    return jsonify({"success": True, "message": "Announcement published successfully!"})


@tpo_bp.route("/api/tpo/announcements/<announcement_id>", methods=["DELETE"])
@tpo_required
def api_tpo_delete_announcement(announcement_id):
    """Archive or remove announcement."""
    result = execute_query("""
        UPDATE announcements SET status = 'ARCHIVED', updated_at = CURRENT_TIMESTAMP
        WHERE announcement_id = %s AND campus_id = %s
    """, (announcement_id, g.pce_campus_id))
    if not result.get("rowcount"):
        return jsonify({"success": False, "message": "Announcement not found in PCE scope"}), 404
    return jsonify({"success": True, "message": "Announcement archived."})


@tpo_bp.route("/api/tpo/notifications")
@tpo_required
def api_tpo_list_notifications():
    """Retrieve notifications for current TPO user."""
    user_id = session.get("user_id")
    notifications = fetch_all("""
        SELECT * FROM notifications
        WHERE user_id = %s
        ORDER BY created_at DESC
        LIMIT 30
    """, (user_id,))

    unread_count = sum(1 for n in notifications if not n.get("is_read"))

    for n in notifications:
        if isinstance(n.get("created_at"), datetime):
            n["created_at_formatted"] = n["created_at"].strftime("%d %b %Y, %I:%M %p")

    return jsonify({
        "success": True,
        "unread_count": unread_count,
        "notifications": notifications
    })


@tpo_bp.route("/api/tpo/notifications/read-all", methods=["POST"])
@tpo_required
def api_tpo_mark_all_notifications_read():
    """Mark all notifications as read for current user."""
    user_id = session.get("user_id")
    execute_query("UPDATE notifications SET is_read = 1 WHERE user_id = %s", (user_id,))
    return jsonify({"success": True, "message": "All notifications marked as read."})


# =========================================================
# 9. REPORTS & EXPORT
# =========================================================

@tpo_bp.route("/tpo/reports")
@tpo_required
def tpo_reports():
    return render_template("tpo/reports.html")


@tpo_bp.route("/api/tpo/reports/placement-stats")
@tpo_required
def api_tpo_report_placement_stats():
    """Placement high-level summary metrics for reporting."""
    stats = fetch_one("""
        SELECT 
            COUNT(DISTINCT s.student_id) as total_students,
            COUNT(DISTINCT CASE WHEN s.cgpa >= 6.0 AND s.backlogs = 0 THEN s.student_id END) as eligible_students,
            COUNT(DISTINCT pa.student_id) as applied_students,
            COUNT(DISTINCT CASE WHEN pa.application_status = 'SHORTLISTED' THEN pa.student_id END) as shortlisted_students,
            COUNT(DISTINCT p.student_id) as placed_students,
            COALESCE(AVG(p.package_lpa), 0) as avg_package,
            COALESCE(MAX(p.package_lpa), 0) as max_package
        FROM students s
        LEFT JOIN placement_applications pa ON pa.student_id = s.student_id AND EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.drive_id=pa.drive_id AND pd.campus_id=%s)
            LEFT JOIN placements p ON p.student_id = s.student_id AND p.placement_status IN ('CONFIRMED','JOINED')
            AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.drive_id=p.drive_id AND pd.campus_id=%s))
        WHERE s.status = 'ACTIVE' AND s.campus_id=%s
    """, (g.pce_campus_id, g.pce_campus_id, g.pce_campus_id)) or {}

    return jsonify({"success": True, "stats": stats})


@tpo_bp.route("/api/tpo/reports/branch")
@tpo_required
def api_tpo_report_branch():
    """Branch-wise breakdown report."""
    rows = fetch_all("""
        SELECT 
            b.branch_name,
            b.branch_code,
            COUNT(DISTINCT s.student_id) as total_students,
            COUNT(DISTINCT CASE WHEN s.cgpa >= 6.0 AND s.backlogs = 0 THEN s.student_id END) as eligible_students,
            COUNT(DISTINCT pa.student_id) as applied_students,
            COUNT(DISTINCT CASE WHEN pa.application_status = 'SHORTLISTED' THEN pa.student_id END) as shortlisted_students,
            COUNT(DISTINCT p.student_id) as placed_students,
            COALESCE(AVG(p.package_lpa), 0) as avg_package
        FROM branches b JOIN courses co ON co.course_id=b.course_id AND co.campus_id=%s
        LEFT JOIN students s ON s.branch_id = b.branch_id AND s.status = 'ACTIVE' AND s.campus_id=%s
        LEFT JOIN placement_applications pa ON pa.student_id = s.student_id AND EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.drive_id=pa.drive_id AND pd.campus_id=%s)
        LEFT JOIN placements p ON p.student_id = s.student_id AND p.placement_status IN ('CONFIRMED','JOINED')
            AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.drive_id=p.drive_id AND pd.campus_id=%s))
        GROUP BY b.branch_id, b.branch_name, b.branch_code
        ORDER BY total_students DESC
    """, (g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))
    for r in rows:
        tot = r["total_students"] or 1
        pl = r["placed_students"] or 0
        r["placement_rate"] = round((pl / tot) * 100, 1)
        r["avg_package"] = round(float(r["avg_package"]), 2)

    return jsonify({"success": True, "branches": rows})


@tpo_bp.route("/api/tpo/reports/company")
@tpo_required
def api_tpo_report_company():
    """Company-wise recruitment report (pre-aggregated to avoid multi-JOIN blowups)."""
    cid = g.pce_campus_id
    rows = fetch_all("""
        SELECT 
            c.company_id,
            c.company_name,
            c.industry,
            COALESCE(drv_agg.total_drives, 0) as total_drives,
            COALESCE(app_agg.total_applications, 0) as total_applications,
            COALESCE(app_agg.shortlisted_count, 0) as shortlisted_count,
            COALESCE(plc_agg.total_placed, 0) as total_placed,
            COALESCE(plc_agg.avg_package, 0) as avg_package,
            COALESCE(plc_agg.max_package, 0) as max_package
        FROM companies c
        JOIN (
            SELECT pd.company_id, COUNT(*) as total_drives
            FROM placement_drives pd
            WHERE pd.campus_id = %s
            GROUP BY pd.company_id
        ) drv_agg ON drv_agg.company_id = c.company_id
        LEFT JOIN (
            SELECT pd.company_id,
                   COUNT(*) as total_applications,
                   SUM(CASE WHEN pa.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as shortlisted_count
            FROM placement_applications pa
            JOIN placement_drives pd ON pd.drive_id = pa.drive_id
            JOIN students sx ON sx.student_id = pa.student_id
            WHERE pd.campus_id = %s AND sx.campus_id = %s
            GROUP BY pd.company_id
        ) app_agg ON app_agg.company_id = c.company_id
        LEFT JOIN (
            SELECT p.company_id,
                   COUNT(*) as total_placed,
                   AVG(p.package_lpa) as avg_package,
                   MAX(p.package_lpa) as max_package
            FROM placements p
            JOIN students sx ON sx.student_id = p.student_id
            LEFT JOIN placement_drives p2 ON p2.drive_id = p.drive_id
            WHERE p.placement_status IN ('CONFIRMED','JOINED')
              AND sx.campus_id = %s
              AND (p.drive_id IS NULL OR p2.campus_id = %s)
            GROUP BY p.company_id
        ) plc_agg ON plc_agg.company_id = c.company_id
        WHERE c.status = 'ACTIVE'
        ORDER BY total_placed DESC, total_applications DESC
    """, (cid, cid, cid, cid, cid))
    for r in rows:
        r["avg_package"] = round(float(r["avg_package"]), 2)
        r["max_package"] = round(float(r["max_package"]), 2)

    return jsonify({"success": True, "companies": rows})


@tpo_bp.route("/api/tpo/reports/drive")
@tpo_required
def api_tpo_report_drive():
    """Drive performance report (pre-aggregated per drive)."""
    cid = g.pce_campus_id
    rows = fetch_all("""
        SELECT 
            pd.drive_id,
            pd.drive_name,
            c.company_id,
            c.company_name,
            pd.job_role,
            pd.package_lpa,
            pd.drive_status,
            COALESCE(app_agg.applications_count, 0) as applications_count,
            COALESCE(app_agg.shortlisted_count, 0) as shortlisted_count,
            COALESCE(app_agg.rejected_count, 0) as rejected_count,
            COALESCE(plc_agg.placed_count, 0) as placed_count
        FROM placement_drives pd
        JOIN companies c ON pd.company_id = c.company_id
        LEFT JOIN (
            SELECT pa.drive_id,
                   COUNT(*) as applications_count,
                   SUM(CASE WHEN pa.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as shortlisted_count,
                   SUM(CASE WHEN pa.application_status = 'REJECTED' THEN 1 ELSE 0 END) as rejected_count
            FROM placement_applications pa
            JOIN students sx ON sx.student_id = pa.student_id
            WHERE sx.campus_id = %s
            GROUP BY pa.drive_id
        ) app_agg ON app_agg.drive_id = pd.drive_id
        LEFT JOIN (
            SELECT p.drive_id, COUNT(*) as placed_count
            FROM placements p
            JOIN students sx ON sx.student_id = p.student_id
            WHERE p.placement_status IN ('CONFIRMED','JOINED')
              AND sx.campus_id = %s AND p.drive_id IS NOT NULL
            GROUP BY p.drive_id
        ) plc_agg ON plc_agg.drive_id = pd.drive_id
        WHERE pd.campus_id = %s
        ORDER BY pd.created_at DESC
    """, (cid, cid, cid))
    return jsonify({"success": True, "drives": rows})


@tpo_bp.route("/api/tpo/export/<report_type>")
@tpo_required
def api_tpo_export_csv(report_type):
    """Export selected report data as CSV file."""
    si = io.StringIO()
    writer = csv.writer(si)

    if report_type == "students":
        students = fetch_all("""
            SELECT s.student_name, s.enrollment_no, s.roll_no, s.email, s.phone,
                   s.cgpa, s.backlogs, b.branch_code, c.course_code
            FROM students s
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN courses c ON s.course_id = c.course_id
            WHERE s.status = 'ACTIVE'
              AND s.campus_id=%s
            ORDER BY s.student_name ASC
        """, (g.pce_campus_id,))
        writer.writerow(["Student Name", "Enrollment No", "Roll No", "Email", "Phone", "CGPA", "Backlogs", "Branch", "Course"])
        for s in students:
            writer.writerow([
                s["student_name"], s["enrollment_no"], s.get("roll_no") or "",
                s["email"], s["phone"], s.get("cgpa") or "", s.get("backlogs") or 0,
                s.get("branch_code") or "", s.get("course_code") or ""
            ])
        filename = f"Students_Directory_{datetime.now().strftime('%Y%m%d')}.csv"

    elif report_type == "placed":
        placed = fetch_all("""
            SELECT s.student_name, s.enrollment_no, b.branch_code,
                   c.company_name, pd.job_role, p.package_lpa, p.joining_date, p.created_at
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            JOIN companies c ON p.company_id = c.company_id
            LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE p.placement_status IN ('CONFIRMED','JOINED') AND s.campus_id=%s
              AND (p.drive_id IS NULL OR pd.campus_id=%s)
            ORDER BY p.created_at DESC
        """, (g.pce_campus_id,g.pce_campus_id))
        writer.writerow(["Student Name", "Enrollment No", "Branch", "Company", "Job Role", "Package (LPA)", "Joining Date", "Offer Date"])
        for p in placed:
            writer.writerow([
                p["student_name"], p["enrollment_no"], p.get("branch_code") or "",
                p["company_name"], p.get("job_role") or "N/A", p.get("package_lpa") or "",
                p.get("joining_date") or "TBD", str(p.get("created_at") or "")
            ])
        filename = f"Placed_Students_{datetime.now().strftime('%Y%m%d')}.csv"

    elif report_type == "applications":
        apps = fetch_all("""
            SELECT s.student_name, s.enrollment_no, b.branch_code,
                   c.company_name, pd.drive_name, pa.application_status, pa.applied_at
            FROM placement_applications pa
            JOIN students s ON pa.student_id = s.student_id
            JOIN placement_drives pd ON pa.drive_id = pd.drive_id
            JOIN companies c ON pd.company_id = c.company_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE pd.campus_id=%s AND s.campus_id=%s
            ORDER BY pa.applied_at DESC
        """, (g.pce_campus_id,g.pce_campus_id))
        writer.writerow(["Student Name", "Enrollment No", "Branch", "Company", "Drive Name", "Status", "Applied At"])
        for a in apps:
            writer.writerow([
                a["student_name"], a["enrollment_no"], a.get("branch_code") or "",
                a["company_name"], a["drive_name"], a["application_status"], str(a.get("applied_at") or "")
            ])
        filename = f"Applications_{datetime.now().strftime('%Y%m%d')}.csv"

    else:
        # Default Drives report
        drives = fetch_all("""
            SELECT pd.drive_name, c.company_name, pd.job_role, pd.package_lpa,
                   pd.minimum_cgpa, pd.drive_status, pd.drive_date, pd.application_deadline
            FROM placement_drives pd
            JOIN companies c ON pd.company_id = c.company_id
            WHERE pd.campus_id=%s
            ORDER BY pd.created_at DESC
        """, (g.pce_campus_id,))
        writer.writerow(["Drive Name", "Company", "Job Role", "Package (LPA)", "Min CGPA", "Status", "Drive Date", "Deadline"])
        for d in drives:
            writer.writerow([
                d["drive_name"], d["company_name"], d["job_role"], d.get("package_lpa") or "",
                d.get("minimum_cgpa") or "", d["drive_status"], str(d.get("drive_date") or ""), str(d.get("application_deadline") or "")
            ])
        filename = f"Placement_Drives_{datetime.now().strftime('%Y%m%d')}.csv"

    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = f"attachment; filename={filename}"
    output.headers["Content-type"] = "text/csv"
    return output


# =========================================================
# 10. PROFILE & SETTINGS
# =========================================================

@tpo_bp.route("/tpo/profile")
@tpo_required
def tpo_profile():
    user = get_current_tpo()
    return render_template("tpo/profile.html", user=user)


@tpo_bp.route("/tpo/settings")
@tpo_required
def tpo_settings():
    user = get_current_tpo()
    return render_template("tpo/settings.html", user=user)


@tpo_bp.route("/api/tpo/profile", methods=["GET"])
@tpo_required
def api_tpo_get_profile():
    user = get_current_tpo()
    return jsonify({"success": True, "profile": user})


@tpo_bp.route("/api/tpo/profile", methods=["PUT"])
@tpo_required
def api_tpo_update_profile():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip()
    user_id = session.get("user_id")

    if not email:
        return jsonify({"success": False, "message": "Email is required"}), 400

    execute_query("""
        UPDATE users
        SET email = %s, updated_by = %s, updated_at = CURRENT_TIMESTAMP
        WHERE user_id = %s
    """, (email, user_id, user_id))

    session["email"] = email
    return jsonify({"success": True, "message": "Profile updated successfully!"})


@tpo_bp.route("/api/tpo/settings", methods=["POST"])
@tpo_required
def api_tpo_save_settings():
    return jsonify({"success": True, "message": "Settings saved successfully!"})
