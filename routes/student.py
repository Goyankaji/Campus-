"""
=========================================================
CAMPUS PLACEMENT MANAGEMENT SYSTEM
STUDENT PORTAL ROUTES & APIS
=========================================================
"""

import os
import re
import uuid
from functools import wraps
from datetime import datetime
from decimal import Decimal

from flask import (
    Blueprint,
    g,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify,
    send_from_directory,
    current_app,
)
from werkzeug.utils import secure_filename

from database.db_helper import fetch_one, fetch_all, execute_query, transaction
from routes.pce_scope import resolve_pce_campus_id


student_bp = Blueprint("student", __name__, url_prefix="")

# Upload configuration for student resumes
ALLOWED_RESUME_EXTENSIONS = {"pdf"}
MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024  # 5MB


# =========================================================
# RBAC DECORATOR & HELPERS
# =========================================================

def student_required(f):
    """Require a student profile belonging to the verified PCE campus."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Authentication required."}), 401
            flash("Please login to access the student portal.", "error")
            return redirect(url_for("index"))

        role_name = session.get("role_name", "")
        if not role_name or role_name.lower() != "student":
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Student privileges required."}), 403
            flash("Access denied. Student privileges required.", "error")
            return redirect(url_for("dashboard_redirect"))

        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE placement services are unavailable."}), 503
        g.pce_campus_id = campus_id
        student = get_current_student()
        if not student:
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "PCE student profile not found."}), 403
            flash("PCE student profile not found. Please contact administration.", "error")
            return redirect(url_for("index"))

        return f(*args, **kwargs)
    return decorated_function


def get_current_student():
    """Fetch current student record joined with campus, course, and branch."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    cached = getattr(g, "pce_student", None)
    if cached and str(cached.get("user_id")) == str(user_id):
        return cached
    campus_id = getattr(g, "pce_campus_id", None) or resolve_pce_campus_id()
    if not campus_id:
        return None

    # First lookup by direct user_id link
    student = fetch_one("""
        SELECT 
            s.*,
            c.campus_name,
            c.campus_code,
            co.course_name,
            co.course_code,
            b.branch_name,
            b.branch_code,
            sec.section_name
        FROM students s
        LEFT JOIN campuses c ON s.campus_id = c.campus_id
        LEFT JOIN courses co ON s.course_id = co.course_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN sections sec ON s.section_id = sec.section_id
        WHERE s.user_id = %s AND s.campus_id = %s
        LIMIT 1
    """, (user_id, campus_id))

    # Fallback lookup by email or username if user_id wasn't set yet
    if not student:
        user = fetch_one("SELECT user_id, email, username FROM users WHERE user_id = %s LIMIT 1", (user_id,))
        if user:
            candidates = fetch_all("""
                SELECT 
                    s.*,
                    c.campus_name,
                    c.campus_code,
                    co.course_name,
                    co.course_code,
                    b.branch_name,
                    b.branch_code,
                    sec.section_name
                FROM students s
                LEFT JOIN campuses c ON s.campus_id = c.campus_id
                LEFT JOIN courses co ON s.course_id = co.course_id
                LEFT JOIN branches b ON s.branch_id = b.branch_id
                LEFT JOIN sections sec ON s.section_id = sec.section_id
                WHERE s.campus_id = %s
                  AND ((%s IS NOT NULL AND s.email = %s)
                       OR (%s IS NOT NULL AND s.enrollment_no = %s))
            """, (campus_id, user.get("email"), user.get("email"), user.get("username"), user.get("username")))
            # The legacy fallback is read-only and accepted only when unambiguous.
            student = candidates[0] if len(candidates) == 1 else None

    if student:
        if str(student.get("last_name") or "").strip().lower() == "none":
            student["last_name"] = ""
        elif student.get("last_name") is None:
            student["last_name"] = ""
        g.pce_student = student
        g.pce_campus_id = campus_id

    return student


def _student_excel_offers(student):
    """Return authoritative Batch 2027 Excel offers for the signed-in student."""
    reg = str(student.get("enrollment_no") or student.get("registration_no") or "").strip().upper()
    if not reg:
        return None
    from services.pce_excel_source import load_hod_excel_department_data
    excel_data = load_hod_excel_department_data(None)
    matched = [
        p for p in (excel_data.get("placements") or [])
        if str(p.get("enrollment_no") or "").strip().upper() == reg
    ]
    offers = []
    for p in matched:
        offers.append({
            "placement_id": p.get("placement_id"),
            "placement_type": p.get("placement_type") or "ON_CAMPUS",
            "package_lpa": float(p["package_lpa"]) if p.get("package_lpa") is not None else None,
            "joining_date": None,
            "joining_date_formatted": "To be announced",
            "placement_status": "CONFIRMED",
            "created_at": None,
            "created_at_formatted": p.get("placed_date_formatted") or "Batch 2027",
            "company_name": p.get("company_name") or "",
            "industry": "",
            "company_location": "",
            "company_website": "",
            "drive_name": p.get("company_name") or "",
            "job_role": p.get("designation") or "—",
        })
    return offers


def get_moodle_base_url():
    """Resolve configured Moodle URL from system_settings or env."""
    moodle_setting = fetch_one(
        "SELECT setting_value FROM system_settings WHERE setting_key = 'moodle_base_url' LIMIT 1"
    )
    if moodle_setting and moodle_setting.get("setting_value"):
        return moodle_setting["setting_value"].strip()
    return os.environ.get("MOODLE_BASE_URL", "https://moodle.poornima.org")


def check_student_eligibility(student, drive, allowed_course_ids=None, allowed_branch_ids=None):
    """
    Check if a student meets all eligibility criteria for a drive.
    Returns: (is_eligible: bool, failure_reasons: list[str])
    """
    reasons = []

    if not student:
        return False, ["Student profile not found."]

    if (not getattr(g, "pce_campus_id", None)
            or student.get("campus_id") != g.pce_campus_id
            or drive.get("campus_id") != g.pce_campus_id):
        return False, ["This placement drive is not available to your campus."]

    # 1. Drive Status
    if drive.get("drive_status") != "OPEN":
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

    # 3. CGPA
    if drive.get("minimum_cgpa") is not None and float(drive["minimum_cgpa"]) > 0:
        min_cgpa = float(drive["minimum_cgpa"])
        if student.get("cgpa") is None:
            reasons.append("Your CGPA is not available to verify this drive's minimum requirement.")
        else:
            student_cgpa = float(student["cgpa"])
            if student_cgpa < min_cgpa:
                reasons.append(f"Minimum CGPA required is {min_cgpa:.2f} (Your CGPA: {student_cgpa:.2f}).")

    # 4. Backlogs
    if drive.get("minimum_backlogs") is not None:
        max_backlogs = int(drive["minimum_backlogs"])
        if student.get("backlogs") is None:
            reasons.append("Your backlog information is not available to verify this drive's requirement.")
        else:
            student_backlogs = int(student["backlogs"])
            if student_backlogs > max_backlogs:
                reasons.append(f"Maximum active backlogs allowed is {max_backlogs} (You have {student_backlogs}).")

    # 5. 10th Percentage
    if drive.get("minimum_tenth_percentage") is not None and float(drive["minimum_tenth_percentage"]) > 0:
        min_10 = float(drive["minimum_tenth_percentage"])
        if student.get("tenth_percentage") is None:
            reasons.append("Your 10th percentage is not available to verify this drive's requirement.")
        else:
            student_10 = float(student["tenth_percentage"])
            if student_10 < min_10:
                reasons.append(f"Minimum 10th percentage required is {min_10:.1f}% (Your score: {student_10:.1f}%).")

    # 6. 12th Percentage
    if drive.get("minimum_twelfth_percentage") is not None and float(drive["minimum_twelfth_percentage"]) > 0:
        min_12 = float(drive["minimum_twelfth_percentage"])
        if student.get("twelfth_percentage") is None:
            reasons.append("Your 12th percentage is not available to verify this drive's requirement.")
        else:
            student_12 = float(student["twelfth_percentage"])
            if student_12 < min_12:
                reasons.append(f"Minimum 12th percentage required is {min_12:.1f}% (Your score: {student_12:.1f}%).")

    # 7. Eligible Courses
    if allowed_course_ids is None:
        drive_courses = fetch_all(
            "SELECT course_id FROM drive_eligible_courses WHERE drive_id = %s",
            (drive["drive_id"],)
        )
        allowed_course_ids = {c["course_id"] for c in drive_courses}
    if allowed_course_ids and student.get("course_id") not in allowed_course_ids:
        reasons.append("Your academic course is not eligible for this drive.")

    # 8. Eligible Branches
    if allowed_branch_ids is None:
        drive_branches = fetch_all(
            "SELECT branch_id FROM drive_eligible_branches WHERE drive_id = %s",
            (drive["drive_id"],)
        )
        allowed_branch_ids = {b["branch_id"] for b in drive_branches}
    if allowed_branch_ids and student.get("branch_id") not in allowed_branch_ids:
        reasons.append("Your engineering branch is not eligible for this drive.")

    is_eligible = (len(reasons) == 0)
    return is_eligible, reasons


# =========================================================
# VIEW ROUTES
# =========================================================

@student_bp.route("/student/dashboard")
@student_required
def student_dashboard():
    student = get_current_student()
    if not student:
        flash("Student record not found. Please contact administration.", "error")
        return redirect(url_for("index"))

    moodle_url = get_moodle_base_url()
    return render_template("student/dashboard.html", student=student, moodle_url=moodle_url)


@student_bp.route("/student/placements")
@student_required
def student_placements():
    student = get_current_student()
    return render_template("student/placements.html", student=student)


@student_bp.route("/student/placements/<drive_id>")
@student_required
def student_placement_details(drive_id):
    student = get_current_student()
    drive = fetch_one("""
        SELECT 
            d.*,
            c.company_name,
            c.industry,
            c.location AS company_location,
            c.website AS company_website,
            c.company_code
        FROM placement_drives d
        JOIN companies c ON d.company_id = c.company_id
        WHERE d.drive_id = %s AND d.campus_id = %s
        LIMIT 1
    """, (drive_id, getattr(g, "pce_campus_id", None)))

    if not drive:
        flash("Placement drive not found.", "error")
        return redirect(url_for("student_placements"))

    # Check eligibility
    is_eligible, failure_reasons = check_student_eligibility(student, drive)

    # Check if already applied
    existing_app = fetch_one("""
        SELECT * FROM placement_applications 
        WHERE drive_id = %s AND student_id = %s 
        LIMIT 1
    """, (drive_id, student["student_id"]))

    # Rounds
    rounds = fetch_all("""
        SELECT * FROM placement_rounds 
        WHERE drive_id = %s 
        ORDER BY round_number ASC
    """, (drive_id,))

    # Resume check
    resume = fetch_one("""
        SELECT * FROM student_documents 
        WHERE student_id = %s AND document_type = 'RESUME' AND is_current = 1 
        LIMIT 1
    """, (student["student_id"],))

    eligible_courses = fetch_all("""
        SELECT co.course_id, co.course_name, co.course_code
        FROM drive_eligible_courses dec
        JOIN courses co ON co.course_id = dec.course_id
        WHERE dec.drive_id = %s AND co.campus_id = %s
        ORDER BY co.course_name
    """, (drive_id, g.pce_campus_id))
    eligible_branches = fetch_all("""
        SELECT b.branch_id, b.branch_name, b.branch_code
        FROM drive_eligible_branches deb
        JOIN branches b ON b.branch_id = deb.branch_id
        JOIN courses co ON co.course_id = b.course_id
        WHERE deb.drive_id = %s AND co.campus_id = %s
        ORDER BY b.branch_name
    """, (drive_id, g.pce_campus_id))

    return render_template(
        "student/placement_details.html",
        student=student,
        drive=drive,
        is_eligible=is_eligible,
        failure_reasons=failure_reasons,
        existing_app=existing_app,
        rounds=rounds,
        resume=resume,
        eligible_courses=eligible_courses,
        eligible_branches=eligible_branches
    )


@student_bp.route("/student/applications")
@student_required
def student_applications():
    student = get_current_student()
    return render_template("student/applications.html", student=student)


@student_bp.route("/student/history")
@student_required
def student_history():
    student = get_current_student()
    return render_template("student/placement_history.html", student=student)


@student_bp.route("/student/offers")
@student_required
def student_offers():
    student = get_current_student()
    return render_template("student/offers.html", student=student)


@student_bp.route("/student/practice")
@student_bp.route("/student/practice-questions")
@student_required
def student_practice():
    student = get_current_student()
    moodle_url = get_moodle_base_url()
    return render_template("student/practice_questions.html", student=student, moodle_url=moodle_url)


@student_bp.route("/student/profile")
@student_required
def student_profile():
    student = get_current_student()
    documents = fetch_all("""
        SELECT * FROM student_documents 
        WHERE student_id = %s 
        ORDER BY is_current DESC, uploaded_at DESC
    """, (student["student_id"],))

    current_resume = next((d for d in documents if d["document_type"] == "RESUME" and d["is_current"] == 1), None)

    return render_template(
        "student/profile.html",
        student=student,
        documents=documents,
        current_resume=current_resume
    )


@student_bp.route("/student/profile/edit")
@student_required
def student_profile_edit():
    student = get_current_student()
    return render_template("student/edit_profile.html", student=student)


@student_bp.route("/student/resources")
@student_required
def student_resources():
    student = get_current_student()
    return render_template("student/resources.html", student=student)


@student_bp.route("/student/announcements")
@student_required
def student_announcements():
    student = get_current_student()
    return render_template("student/announcements.html", student=student)


@student_bp.route("/student/notifications")
@student_required
def student_notifications():
    student = get_current_student()
    return render_template("student/notifications.html", student=student)


@student_bp.route("/student/feedback")
@student_required
def student_feedback():
    student = get_current_student()
    return render_template("student/feedback.html", student=student)


@student_bp.route("/student/complaints")
@student_required
def student_complaints():
    student = get_current_student()
    return render_template("student/complaints.html", student=student)


@student_bp.route("/student/settings")
@student_required
def student_settings():
    student = get_current_student()
    return render_template("student/settings.html", student=student)


# =========================================================
# JSON API ENDPOINTS
# =========================================================

@student_bp.route("/api/student/dashboard-stats")
@student_required
def api_dashboard_stats():
    student = get_current_student()
    if not student:
        return jsonify({"success": False, "message": "Student not found"}), 404

    # 1. Total Active Drives
    drives = fetch_all("SELECT * FROM placement_drives WHERE drive_status = 'OPEN' AND campus_id = %s", (g.pce_campus_id,))
    eligible_count = 0
    for d in drives:
        is_el, _ = check_student_eligibility(student, d)
        if is_el:
            eligible_count += 1

    # 2. Total Applications
    apps = fetch_all("""
        SELECT pa.application_status FROM placement_applications pa
        JOIN placement_drives d ON d.drive_id = pa.drive_id
        WHERE pa.student_id = %s AND d.campus_id = %s
    """, (student["student_id"], g.pce_campus_id))
    total_apps = len(apps)
    active_apps = sum(1 for a in apps if a["application_status"] in ("APPLIED", "SHORTLISTED"))

    # 3. Offers Received (authoritative Excel offers when registration/enrollment is present)
    excel_offers = _student_excel_offers(student)
    if excel_offers is not None:
        offers_count = len(excel_offers)
    else:
        offers = fetch_all("""
            SELECT COUNT(*) as count FROM placements p
            LEFT JOIN placement_drives pd ON pd.drive_id = p.drive_id
            WHERE p.student_id = %s AND p.placement_status IN ('CONFIRMED', 'JOINED')
              AND (p.drive_id IS NULL OR pd.campus_id = %s)
        """, (student["student_id"], g.pce_campus_id))
        offers_count = offers[0]["count"] if offers else 0

    # 4. Upcoming Rounds / Interviews
    upcoming_rounds = fetch_all("""
        SELECT 
            r.round_name,
            r.scheduled_at,
            d.drive_name,
            c.company_name
        FROM application_round_results arr
        JOIN placement_rounds r ON arr.round_id = r.round_id
        JOIN placement_applications pa ON arr.application_id = pa.application_id
        JOIN placement_drives d ON pa.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        WHERE pa.student_id = %s AND d.campus_id = %s AND r.drive_id = pa.drive_id
          AND arr.result_status IN ('SCHEDULED', 'PENDING')
          AND r.scheduled_at >= NOW()
        ORDER BY r.scheduled_at ASC
        LIMIT 5
    """, (student["student_id"], g.pce_campus_id))

    # 5. Recent Applications
    recent_apps = fetch_all("""
        SELECT 
            pa.application_id,
            pa.application_status,
            pa.applied_at,
            d.drive_id,
            d.drive_name,
            d.job_role,
            d.package_lpa,
            c.company_name
        FROM placement_applications pa
        JOIN placement_drives d ON pa.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        WHERE pa.student_id = %s AND d.campus_id = %s
        ORDER BY pa.applied_at DESC
        LIMIT 5
    """, (student["student_id"], g.pce_campus_id))

    for r in upcoming_rounds:
        if r.get("scheduled_at"):
            r["scheduled_at_formatted"] = r["scheduled_at"].strftime("%d %b %Y, %I:%M %p")
    for a in recent_apps:
        if a.get("applied_at"):
            a["applied_at_formatted"] = a["applied_at"].strftime("%d %b %Y")
        if a.get("package_lpa"):
            a["package_lpa"] = float(a["package_lpa"])

    return jsonify({
        "success": True,
        "data": {
            "eligible_drives": eligible_count,
            "total_drives": len(drives),
            "active_applications": active_apps,
            "total_applications": total_apps,
            "offers_count": offers_count,
            "cgpa": float(student["cgpa"]) if student.get("cgpa") is not None else None,
            "backlogs": student.get("backlogs", 0),
            "upcoming_rounds": upcoming_rounds,
            "recent_applications": recent_apps,
        }
    })


@student_bp.route("/api/student/placements")
@student_required
def api_placements():
    student = get_current_student()
    status_filter = request.args.get("status", "OPEN")
    search = request.args.get("search", "").strip().lower()

    query = """
        SELECT 
            d.*,
            c.company_name,
            c.industry,
            c.location AS company_location,
            c.website AS company_website,
            c.company_code
        FROM placement_drives d
        JOIN companies c ON d.company_id = c.company_id
    """
    params = [g.pce_campus_id]
    conditions = ["d.campus_id = %s"]

    if status_filter and status_filter != "ALL":
        conditions.append("d.drive_status = %s")
        params.append(status_filter)
    else:
        conditions.append("d.drive_status != 'DRAFT'")

    if search:
        conditions.append("(LOWER(d.drive_name) LIKE %s OR LOWER(d.job_role) LIKE %s OR LOWER(c.company_name) LIKE %s)")
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard, wildcard])

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY d.drive_date ASC, d.created_at DESC"

    drives = fetch_all(query, tuple(params))

    applied_drives = fetch_all(
        """SELECT pa.drive_id, pa.application_status FROM placement_applications pa
           JOIN placement_drives d ON d.drive_id=pa.drive_id
           WHERE pa.student_id = %s AND d.campus_id = %s""",
        (student["student_id"], g.pce_campus_id)
    )
    applied_map = {a["drive_id"]: a["application_status"] for a in applied_drives}

    courses_by_drive = {}
    branches_by_drive = {}
    if drives:
        drive_ids = [d["drive_id"] for d in drives]
        marks = ",".join(["%s"] * len(drive_ids))
        for row in fetch_all(
            f"SELECT drive_id, course_id FROM drive_eligible_courses WHERE drive_id IN ({marks})",
            tuple(drive_ids),
        ):
            courses_by_drive.setdefault(row["drive_id"], set()).add(row["course_id"])
        for row in fetch_all(
            f"SELECT drive_id, branch_id FROM drive_eligible_branches WHERE drive_id IN ({marks})",
            tuple(drive_ids),
        ):
            branches_by_drive.setdefault(row["drive_id"], set()).add(row["branch_id"])

    results = []
    for d in drives:
        is_eligible, reasons = check_student_eligibility(
            student,
            d,
            allowed_course_ids=courses_by_drive.get(d["drive_id"], set()),
            allowed_branch_ids=branches_by_drive.get(d["drive_id"], set()),
        )
        results.append({
            "drive_id": d["drive_id"],
            "company_name": d["company_name"],
            "company_code": d.get("company_code", ""),
            "drive_name": d["drive_name"],
            "job_role": d["job_role"],
            "job_description": d.get("job_description", ""),
            "package_lpa": float(d["package_lpa"]) if d.get("package_lpa") else None,
            "work_location": d.get("work_location", ""),
            "minimum_cgpa": float(d["minimum_cgpa"]) if d.get("minimum_cgpa") else None,
            "minimum_backlogs": d.get("minimum_backlogs", 0),
            "application_deadline": d["application_deadline"].strftime("%d %b %Y, %I:%M %p") if d.get("application_deadline") else None,
            "drive_date": d["drive_date"].strftime("%d %b %Y") if d.get("drive_date") else None,
            "drive_status": d["drive_status"],
            "is_eligible": is_eligible,
            "failure_reasons": reasons,
            "has_applied": d["drive_id"] in applied_map,
            "application_status": applied_map.get(d["drive_id"]),
        })

    return jsonify({"success": True, "data": results})


@student_bp.route("/api/student/apply", methods=["POST"])
@student_required
def api_apply_drive():
    student = get_current_student()
    data = request.get_json() or {}
    drive_id = data.get("drive_id") or request.form.get("drive_id")

    if not drive_id:
        return jsonify({"success": False, "message": "Drive ID is required"}), 400

    drive = fetch_one("SELECT * FROM placement_drives WHERE drive_id = %s AND campus_id = %s LIMIT 1", (drive_id, g.pce_campus_id))
    if not drive:
        return jsonify({"success": False, "message": "Placement drive not found"}), 404

    is_eligible, reasons = check_student_eligibility(student, drive)
    if not is_eligible:
        return jsonify({
            "success": False,
            "message": "You are not eligible for this drive: " + "; ".join(reasons)
        }), 400

    existing = fetch_one("""
        SELECT application_id FROM placement_applications 
        WHERE drive_id = %s AND student_id = %s LIMIT 1
    """, (drive_id, student["student_id"]))
    if existing:
        return jsonify({"success": False, "message": "You have already applied for this drive."}), 400

    resume = fetch_one("""
        SELECT document_id FROM student_documents 
        WHERE student_id = %s AND document_type = 'RESUME' AND is_current = 1 LIMIT 1
    """, (student["student_id"],))
    if not resume:
        return jsonify({
            "success": False, 
            "message": "Please upload a verified resume on your profile before applying."
        }), 400

    app_id = str(uuid.uuid4())
    notif_id = str(uuid.uuid4())
    try:
        with transaction():
            execute_query("""
                INSERT INTO placement_applications (
                    application_id, drive_id, student_id, application_status, created_by, applied_at
                ) VALUES (
                    %s, %s, %s, 'APPLIED', %s, NOW()
                )
            """, (app_id, drive_id, student["student_id"], session["user_id"]))

            execute_query("""
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notification_type,
                    related_entity_type, related_entity_id, is_read, created_by, created_at
                ) VALUES (
                    %s, %s, %s, %s, 'APPLICATION', 'DRIVE', %s, 0, %s, NOW()
                )
            """, (
                notif_id, session["user_id"], "Application Submitted Successfully",
                f"You have successfully applied for {drive['drive_name']}. Stay tuned for round updates.",
                drive_id, session["user_id"]
            ))
    except Exception:
        current_app.logger.exception("Student placement application submission failed")
        # A unique (drive_id, student_id) constraint protects concurrent
        # submissions. Return the same actionable result when a competing
        # request wins that race, rather than reporting a server failure.
        try:
            duplicate = fetch_one("""
                SELECT application_id FROM placement_applications
                WHERE drive_id = %s AND student_id = %s LIMIT 1
            """, (drive_id, student["student_id"]))
        except Exception:
            duplicate = None
        if duplicate:
            return jsonify({"success": False, "message": "You have already applied for this drive."}), 409
        return jsonify({"success": False, "message": "Application could not be submitted. Please try again."}), 500

    return jsonify({
        "success": True,
        "message": f"Successfully applied for {drive['drive_name']}!",
        "application_id": app_id
    })


@student_bp.route("/api/student/applications")
@student_required
def api_applications():
    student = get_current_student()

    apps = fetch_all("""
        SELECT 
            pa.application_id,
            pa.application_status,
            pa.applied_at,
            d.drive_id,
            d.drive_name,
            d.job_role,
            d.package_lpa,
            d.drive_status,
            d.drive_date,
            c.company_name,
            c.location AS company_location
        FROM placement_applications pa
        JOIN placement_drives d ON pa.drive_id = d.drive_id
        JOIN companies c ON d.company_id = c.company_id
        WHERE pa.student_id = %s AND d.campus_id = %s
        ORDER BY pa.applied_at DESC
    """, (student["student_id"], g.pce_campus_id))

    for a in apps:
        rounds = fetch_all("""
            SELECT 
                r.round_number,
                r.round_name,
                r.scheduled_at,
                arr.result_status,
                arr.score,
                arr.remarks
            FROM placement_rounds r
            LEFT JOIN application_round_results arr 
            ON r.round_id = arr.round_id AND arr.application_id = %s AND r.drive_id = %s
            WHERE r.drive_id = %s
            ORDER BY r.round_number ASC
        """, (a["application_id"], a["drive_id"], a["drive_id"]))

        a["rounds"] = rounds
        a["package_lpa"] = float(a["package_lpa"]) if a.get("package_lpa") else None
        a["applied_at_formatted"] = a["applied_at"].strftime("%d %b %Y, %I:%M %p") if a.get("applied_at") else ""
        a["drive_date_formatted"] = a["drive_date"].strftime("%d %b %Y") if a.get("drive_date") else ""

    return jsonify({"success": True, "data": apps})


@student_bp.route("/api/student/offers")
@student_required
def api_offers():
    student = get_current_student()
    excel_offers = _student_excel_offers(student)
    if excel_offers is not None:
        return jsonify({"success": True, "data": excel_offers})

    offers = fetch_all("""
        SELECT 
            p.placement_id,
            p.placement_type,
            p.package_lpa,
            p.joining_date,
            p.placement_status,
            p.created_at,
            c.company_name,
            c.industry,
            c.location AS company_location,
            c.website AS company_website,
            d.drive_name,
            d.job_role
        FROM placements p
        JOIN companies c ON p.company_id = c.company_id
        LEFT JOIN placement_drives d ON p.drive_id = d.drive_id
        WHERE p.student_id = %s AND (p.drive_id IS NULL OR d.campus_id = %s)
        ORDER BY p.created_at DESC
    """, (student["student_id"], g.pce_campus_id))

    for o in offers:
        o["package_lpa"] = float(o["package_lpa"]) if o.get("package_lpa") else None
        o["joining_date_formatted"] = o["joining_date"].strftime("%d %B %Y") if o.get("joining_date") else "To be announced"
        o["created_at_formatted"] = o["created_at"].strftime("%d %b %Y") if o.get("created_at") else ""

    return jsonify({"success": True, "data": offers})


@student_bp.route("/api/student/resume/upload", methods=["POST"])
@student_required
def api_upload_resume():
    student = get_current_student()

    file = request.files.get("resume_file") or request.files.get("resume")
    if not file:
        return jsonify({"success": False, "message": "No resume file provided"}), 400
    if file.filename == "":
        return jsonify({"success": False, "message": "No selected file"}), 400

    filename = secure_filename(file.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        return jsonify({"success": False, "message": "Only PDF files are allowed (.pdf)"}), 400
    try:
        file.stream.seek(0, os.SEEK_END)
        file_size = file.stream.tell()
        file.stream.seek(0)
    except (AttributeError, OSError):
        return jsonify({"success": False, "message": "Unable to validate the uploaded file size."}), 400
    if file_size > MAX_RESUME_SIZE_BYTES:
        return jsonify({"success": False, "message": "Resume file must be 5 MB or smaller."}), 413

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    upload_folder = os.path.join(base_dir, "uploads", "resumes")
    os.makedirs(upload_folder, exist_ok=True)

    latest_doc = fetch_one("""
        SELECT MAX(version) AS max_v FROM student_documents 
        WHERE student_id = %s AND document_type = 'RESUME'
    """, (student["student_id"],))
    next_version = (latest_doc["max_v"] or 0) + 1 if latest_doc else 1

    student_filename_prefix = secure_filename(str(student.get("enrollment_no") or "student")) or "student"
    unique_filename = f"{student_filename_prefix}_resume_v{next_version}_{uuid.uuid4().hex[:6]}.pdf"
    file_full_path = os.path.join(upload_folder, unique_filename)
    file_rel_path = f"uploads/resumes/{unique_filename}"

    file.save(file_full_path)

    doc_id = str(uuid.uuid4())
    clean_parts = [
        str(p).strip()
        for p in (student.get("first_name"), student.get("last_name"))
        if p is not None and str(p).strip() and str(p).strip().lower() != "none"
    ]
    safe_name = "_".join(clean_parts) or "Student"
    title = f"{safe_name}_Resume_v{next_version}.pdf"
    try:
        with transaction():
            execute_query("""
                UPDATE student_documents
                SET is_current = 0
                WHERE student_id = %s AND document_type = 'RESUME'
            """, (student["student_id"],))

            execute_query("""
                INSERT INTO student_documents (
                    document_id, student_id, document_type, title, file_path,
                    mime_type, description, item_status, version, is_current,
                    created_by, uploaded_at
                ) VALUES (
                    %s, %s, 'RESUME', %s, %s,
                    'application/pdf', 'Uploaded via Student Portal', 'APPROVED', %s, 1,
                    %s, NOW()
                )
            """, (doc_id, student["student_id"], title, file_rel_path, next_version, session["user_id"]))
    except Exception:
        current_app.logger.exception("Student resume metadata update failed")
        try:
            os.remove(file_full_path)
        except OSError:
            current_app.logger.warning("Unable to remove resume file after database rollback")
        return jsonify({"success": False, "message": "Resume could not be saved. Please try again."}), 500

    return jsonify({
        "success": True,
        "message": f"Resume v{next_version} uploaded successfully!",
        "document_id": doc_id,
        "title": title,
        "version": next_version,
        "uploaded_at": datetime.now().strftime("%d %b %Y, %I:%M %p")
    })


@student_bp.route("/api/student/resume/download/<doc_id>")
@student_required
def api_download_resume(doc_id):
    student = get_current_student()
    doc = fetch_one("""
        SELECT * FROM student_documents 
        WHERE document_id = %s AND student_id = %s AND document_type = 'RESUME'
        LIMIT 1
    """, (doc_id, student["student_id"]))

    if not doc:
        return "Document not found or access unauthorized", 404

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    resume_root = os.path.realpath(os.path.join(base_dir, "uploads", "resumes"))
    full_path = os.path.realpath(os.path.join(base_dir, doc.get("file_path") or ""))
    try:
        inside_resume_root = os.path.commonpath([resume_root, full_path]) == resume_root
    except ValueError:
        inside_resume_root = False

    if not inside_resume_root or not os.path.isfile(full_path):
        return "File not found on disk", 404

    directory = os.path.dirname(full_path)
    filename = os.path.basename(full_path)
    return send_from_directory(directory, filename, as_attachment=False)


@student_bp.route("/api/student/profile/update", methods=["POST"])
@student_required
def api_update_profile():
    student = get_current_student()
    data = request.get_json() or {}

    phone_raw = data.get("phone") or data.get("mobile")
    if phone_raw is not None:
        clean_phone = re.sub(r'[\s\-()]', '', str(phone_raw).strip())
        if clean_phone and not re.fullmatch(r'\+?[0-9]{7,15}', clean_phone):
            return jsonify({"success": False, "message": "Invalid phone number format. Must be 7 to 15 digits."}), 400
        phone = clean_phone or student.get("phone", "")
    else:
        phone = student.get("phone", "")

    address = data.get("address") or data.get("current_address") or student.get("address", "")

    father_raw = data.get("father_mobile") or data.get("alternate_mobile")
    if father_raw is not None:
        clean_father = re.sub(r'[\s\-()]', '', str(father_raw).strip())
        if clean_father and not re.fullmatch(r'\+?[0-9]{7,15}', clean_father):
            return jsonify({"success": False, "message": "Invalid father mobile format. Must be 7 to 15 digits."}), 400
        father_mobile = clean_father or student.get("father_mobile", "")
    else:
        father_mobile = student.get("father_mobile", "")

    mother_raw = data.get("mother_mobile")
    if mother_raw is not None:
        clean_mother = re.sub(r'[\s\-()]', '', str(mother_raw).strip())
        if clean_mother and not re.fullmatch(r'\+?[0-9]{7,15}', clean_mother):
            return jsonify({"success": False, "message": "Invalid mother mobile format. Must be 7 to 15 digits."}), 400
        mother_mobile = clean_mother or student.get("mother_mobile", "")
    else:
        mother_mobile = student.get("mother_mobile", "")

    try:
        execute_query("""
            UPDATE students
            SET 
                phone = %s,
                address = %s,
                father_mobile = %s,
                mother_mobile = %s,
                updated_by = %s,
                updated_at = NOW()
            WHERE student_id = %s
        """, (
            phone, address, father_mobile, mother_mobile,
            session["user_id"], student["student_id"]
        ))
        return jsonify({"success": True, "message": "Profile contact details updated successfully!"})
    except Exception:
        current_app.logger.exception("Student contact profile update failed")
        return jsonify({"success": False, "message": "Profile could not be updated. Please try again."}), 500


@student_bp.route("/api/student/community/posts")
@student_required
def api_community_posts():
    student = get_current_student()
    category = request.args.get("category", "").strip().upper()
    search = request.args.get("search", "").strip().lower()

    query = """
        SELECT 
            p.*,
            u.username,
            r.role_name,
            COUNT(c.comment_id) AS comment_count
        FROM community_posts p
        JOIN users u ON p.user_id = u.user_id
        JOIN roles r ON u.role_id = r.role_id
        LEFT JOIN community_comments c ON p.post_id = c.post_id AND c.status = 'VISIBLE'
        WHERE p.status = 'PUBLISHED' AND p.campus_id = %s
    """
    params = [student["campus_id"]]

    if category and category != "ALL":
        query += " AND p.category = %s"
        params.append(category)

    if search:
        query += " AND (LOWER(p.title) LIKE %s OR LOWER(p.content) LIKE %s)"
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard])

    query += " GROUP BY p.post_id ORDER BY p.is_pinned DESC, p.created_at DESC"

    posts = fetch_all(query, tuple(params))
    for p in posts:
        p["created_at_formatted"] = p["created_at"].strftime("%d %b %Y, %I:%M %p") if p.get("created_at") else ""

    return jsonify({"success": True, "data": posts})


@student_bp.route("/api/student/community/post", methods=["POST"])
@student_required
def api_create_community_post():
    student = get_current_student()
    data = request.get_json() or {}

    title = data.get("title", "").strip()
    content = data.get("content", "").strip()
    category = data.get("category", "PLACEMENT").strip().upper()

    if not title or not content:
        return jsonify({"success": False, "message": "Title and content are required"}), 400

    if category not in ("GENERAL", "PLACEMENT", "ACADEMIC", "CAREER", "EVENT"):
        category = "PLACEMENT"

    post_id = str(uuid.uuid4())
    execute_query("""
        INSERT INTO community_posts (
            post_id, user_id, campus_id, title, content, category, status, is_pinned, created_at
        ) VALUES (
            %s, %s, %s, %s, %s, %s, 'PUBLISHED', 0, NOW()
        )
    """, (post_id, session["user_id"], student["campus_id"], title, content, category))

    return jsonify({"success": True, "message": "Resource post published successfully!", "post_id": post_id})


@student_bp.route("/api/student/community/post/<post_id>/comments")
@student_required
def api_get_post_comments(post_id):
    student = get_current_student()
    comments = fetch_all("""
        SELECT 
            c.*,
            u.username,
            r.role_name
        FROM community_comments c
        JOIN users u ON c.user_id = u.user_id
        JOIN roles r ON u.role_id = r.role_id
        JOIN community_posts p ON p.post_id = c.post_id
             AND p.campus_id = %s AND p.status = 'PUBLISHED'
        WHERE c.post_id = %s AND c.status = 'VISIBLE'
        ORDER BY c.created_at ASC
    """, (student["campus_id"], post_id))

    for c in comments:
        c["created_at_formatted"] = c["created_at"].strftime("%d %b %Y, %I:%M %p") if c.get("created_at") else ""

    return jsonify({"success": True, "data": comments})


@student_bp.route("/api/student/community/comment", methods=["POST"])
@student_required
def api_create_comment():
    student = get_current_student()
    data = request.get_json() or {}
    post_id = data.get("post_id")
    comment_text = data.get("comment", "").strip()

    if not post_id or not comment_text:
        return jsonify({"success": False, "message": "Post ID and comment text are required"}), 400

    post = fetch_one("""
        SELECT post_id FROM community_posts
        WHERE post_id = %s AND campus_id = %s AND status = 'PUBLISHED'
        LIMIT 1
    """, (post_id, student["campus_id"]))
    if not post:
        return jsonify({"success": False, "message": "Post not found"}), 404

    comment_id = str(uuid.uuid4())
    execute_query("""
        INSERT INTO community_comments (
            comment_id, post_id, user_id, comment, status, created_at
        ) VALUES (
            %s, %s, %s, %s, 'VISIBLE', NOW()
        )
    """, (comment_id, post_id, session["user_id"], comment_text))

    return jsonify({
        "success": True,
        "message": "Comment posted!",
        "comment_id": comment_id,
        "username": session.get("username", "Student"),
        "role_name": session.get("role_name", "Student"),
        "created_at_formatted": datetime.now().strftime("%d %b %Y, %I:%M %p")
    })


@student_bp.route("/api/student/announcements")
@student_required
def api_announcements():
    student = get_current_student()

    announcements = fetch_all("""
        SELECT DISTINCT
            a.*,
            u.username AS author_name
        FROM announcements a
        LEFT JOIN announcement_targets at ON a.announcement_id = at.announcement_id
        LEFT JOIN users u ON a.created_by = u.user_id
        WHERE a.status = 'PUBLISHED'
          AND a.campus_id = %s
          AND (a.publish_until IS NULL OR a.publish_until >= NOW())
          AND (
              at.target_type IS NULL
              OR (at.target_type = 'ROLE' AND at.target_id IN ('2', 'STUDENT'))
              OR (at.target_type = 'CAMPUS' AND at.target_id = %s)
              OR (at.target_type = 'COURSE' AND at.target_id = %s)
              OR (at.target_type = 'BRANCH' AND at.target_id = %s)
          )
        ORDER BY a.publish_from DESC, a.created_at DESC
    """, (student["campus_id"], student["campus_id"], student["course_id"], student["branch_id"]))

    for a in announcements:
        a["publish_from_formatted"] = a["publish_from"].strftime("%d %b %Y") if a.get("publish_from") else ""

    return jsonify({"success": True, "data": announcements})


@student_bp.route("/api/student/notifications")
@student_required
def api_notifications():
    user_id = session.get("user_id")

    notifs = fetch_all("""
        SELECT * FROM notifications
        WHERE user_id = %s
        ORDER BY created_at DESC
        LIMIT 30
    """, (user_id,))

    unread_count = sum(1 for n in notifs if not n.get("is_read"))

    for n in notifs:
        n["created_at_formatted"] = n["created_at"].strftime("%d %b %Y, %I:%M %p") if n.get("created_at") else ""

    return jsonify({
        "success": True,
        "unread_count": unread_count,
        "data": notifs
    })


@student_bp.route("/api/student/notifications/<notif_id>/read", methods=["PUT"])
@student_required
def api_mark_notification_read(notif_id):
    user_id = session.get("user_id")
    execute_query("""
        UPDATE notifications 
        SET is_read = 1 
        WHERE notification_id = %s AND user_id = %s
    """, (notif_id, user_id))

    return jsonify({"success": True, "message": "Notification marked as read"})


@student_bp.route("/api/student/notifications/read-all", methods=["PUT"])
@student_required
def api_mark_all_notifications_read():
    user_id = session.get("user_id")
    execute_query("""
        UPDATE notifications 
        SET is_read = 1 
        WHERE user_id = %s
    """, (user_id,))

    return jsonify({"success": True, "message": "All notifications marked as read"})


@student_bp.route("/api/student/feedback", methods=["POST"])
@student_required
def api_submit_feedback():
    student = get_current_student()
    data = request.get_json() or {}

    subject = data.get("subject", "").strip()
    message = data.get("message", "").strip()
    rating = data.get("rating", 5)

    if not subject or not message:
        return jsonify({"success": False, "message": "Subject and message are required"}), 400

    feedback_id = str(uuid.uuid4())
    execute_query("""
        INSERT INTO feedback (
            feedback_id, user_id, campus_id, category, subject, message,
            priority, rating, status, created_at
        ) VALUES (
            %s, %s, %s, 'GENERAL', %s, %s,
            'MEDIUM', %s, 'OPEN', NOW()
        )
    """, (feedback_id, session["user_id"], student["campus_id"], subject, message, rating))

    return jsonify({"success": True, "message": "Feedback submitted successfully! Thank you for helping us improve."})


@student_bp.route("/api/student/complaints", methods=["POST"])
@student_required
def api_submit_complaint():
    student = get_current_student()
    data = request.get_json() or {}

    subject = data.get("subject", "").strip()
    message = data.get("message", "").strip()
    priority = data.get("priority", "MEDIUM").strip().upper()

    if priority not in ("LOW", "MEDIUM", "HIGH"):
        priority = "MEDIUM"

    if not subject or not message:
        return jsonify({"success": False, "message": "Subject and detailed description are required"}), 400

    feedback_id = str(uuid.uuid4())
    execute_query("""
        INSERT INTO feedback (
            feedback_id, user_id, campus_id, category, subject, message,
            priority, rating, status, created_at
        ) VALUES (
            %s, %s, %s, 'GRIEVANCE', %s, %s,
            %s, NULL, 'OPEN', NOW()
        )
    """, (feedback_id, session["user_id"], student["campus_id"], subject, message, priority))

    return jsonify({
        "success": True,
        "message": "Grievance registered successfully. Your ticket will be reviewed by the administration.",
        "ticket_id": feedback_id
    })


@student_bp.route("/api/student/my-tickets")
@student_required
def api_my_tickets():
    user_id = session.get("user_id")
    tickets = fetch_all("""
        SELECT * FROM feedback 
        WHERE user_id = %s 
        ORDER BY created_at DESC
    """, (user_id,))

    for t in tickets:
        t["created_at_formatted"] = t["created_at"].strftime("%d %b %Y, %I:%M %p") if t.get("created_at") else ""
        t["resolved_at_formatted"] = t["resolved_at"].strftime("%d %b %Y") if t.get("resolved_at") else None

    return jsonify({"success": True, "data": tickets})


@student_bp.route("/api/student/moodle-url")
@student_required
def api_moodle_url():
    url = get_moodle_base_url()
    return jsonify({"success": True, "moodle_url": url})


# =========================================================
# STUDENT APPROVAL REQUEST ROUTES
# =========================================================

@student_bp.route("/student/requests")
@student_required
def student_my_requests():
    student = get_current_student()
    return render_template("student/requests.html", student=student)


@student_bp.route("/student/requests/off-campus")
@student_required
def student_request_off_campus():
    student = get_current_student()
    return render_template("student/request_off_campus.html", student=student)


@student_bp.route("/student/requests/noc")
@student_required
def student_request_noc():
    student = get_current_student()
    return render_template("student/request_noc.html", student=student)


@student_bp.route("/student/requests/pre-placement")
@student_required
def student_request_pre_placement():
    student = get_current_student()
    return render_template("student/request_pre_placement.html", student=student)


@student_bp.route("/student/requests/startup")
@student_required
def student_request_startup():
    student = get_current_student()
    return render_template("student/request_startup.html", student=student)

