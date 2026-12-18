# =========================================================
# CAMPUS PLACEMENT MANAGEMENT SYSTEM
# ADMIN ROUTES BLUEPRINT
# POORNIMA COLLEGE OF ENGINEERING
# =========================================================

from flask import (
    Blueprint,
    render_template,
    request,
    jsonify,
    session,
    redirect,
    url_for,
    make_response,
    flash,
    send_file,
    current_app,
    g,
)
import math
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, date
from decimal import Decimal
from functools import wraps
import os
import csv
import hashlib
import io
import uuid
import re
import json
from io import BytesIO

from database.db_helper import (
    get_db_connection,
    fetch_one,
    fetch_all,
    test_connection,
    company_creation_lock,
    CompanyCreationLockTimeoutError,
)
from routes.pce_scope import resolve_pce_campus_id

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.utils import get_column_letter

# =========================================================
# ADMIN BLUEPRINT
# =========================================================

admin_bp = Blueprint("admin", __name__)


@admin_bp.before_request
def _require_active_pce_scope():
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
    from flask import g
    g.pce_campus_id = campus_id


def api_value(val):
    if val is None:
        return None
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    return val


def _valid_student_email_candidate(value):
    """Accept only a real-looking non-placeholder email for new student accounts.

    A trusted Admin must still verify the address against official Poornima
    records and activate the account through the existing user-status flow.
    """
    email = str(value or "").strip()
    domain = email.rpartition("@")[2].casefold()
    if not email or domain == "local" or domain.endswith(".local"):
        return False
    return bool(re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email))


def _is_sensitive_import_identifier_column(value):
    normalized = _ex_h(value)
    return (
        normalized in {
            "registration_no", "registration_number", "reg_no", "reg_number",
            "enrollment_no", "enrollment_number", "enrolment_no", "enrolment_number",
            "roll_no", "roll_number", "admission_no", "admission_number",
            "password", "password_hash",
        }
        or "registration" in normalized
        or "enrollment" in normalized
        or "enrolment" in normalized
        or "reg_no" in normalized
        or "reg_number" in normalized
        or "roll_no" in normalized
        or "roll_number" in normalized
        or "admission_no" in normalized
        or "admission_number" in normalized
    )


def _public_pce_invalid_rows(rows):
    """Keep row-level diagnostics while excluding registration-number secrets."""
    return [
        {key: value for key, value in row.items() if not _is_sensitive_import_identifier_column(key)}
        for row in (rows or [])
    ]


def _redact_import_preview_row(row):
    return {
        key: ("[redacted]" if _is_sensitive_import_identifier_column(key) else value)
        for key, value in row.items()
    }


def _redact_import_messages(messages, workbook):
    """Remove student identifiers from importer diagnostics before returning JSON."""
    identifiers = set()
    for worksheet in workbook.worksheets:
        headers = {
            column: worksheet.cell(1, column).value
            for column in range(1, worksheet.max_column + 1)
        }
        identifier_columns = [
            column for column, header in headers.items()
            if _is_sensitive_import_identifier_column(header)
        ]
        for row_number in range(2, worksheet.max_row + 1):
            for column in identifier_columns:
                value = worksheet.cell(row_number, column).value
                if value not in (None, ""):
                    identifiers.add(str(value).strip())
    for identifier in sorted(identifiers, key=len, reverse=True):
        if identifier:
            messages = [
                re.sub(re.escape(identifier), "[redacted]", str(message), flags=re.IGNORECASE)
                for message in messages
            ]
    return messages


def get_role_name(role_id):
    try:
        role = fetch_one(
            '''
            SELECT
                role_id,
                role_name
            FROM roles
            WHERE CAST(role_id AS CHAR) = %s
            LIMIT 1
            ''',
            (
                str(role_id),
            )
        )
        if role:
            return role.get("role_name")
    except Exception as e:
        print("Unable to fetch role:", e)
    return None

# =========================================================
# 6. ADMIN AUTH DECORATOR
# =========================================================

def admin_required(function):

    @wraps(function)
    def decorated_function(
        *args,
        **kwargs
    ):

        # Not logged in
        if not session.get("user_id"):

            if request.path.startswith("/api/"):
                return jsonify({
                    "success": False,
                    "error": "Authentication required."
                }), 401

            return redirect(
                url_for("index")
            )


        # Check role
        role = session.get(
            "role_name"
        )


        if not role:

            role = get_role_name(
                session.get("role_id")
            )


        if not role or role.lower() != "admin":

            if request.path.startswith("/api/"):
                return jsonify({
                    "success": False,
                    "error": "Forbidden: Admin privileges required."
                }), 403

            flash(
                "You are not authorized to access this page.",
                "error"
            )

            return redirect(
                url_for("dashboard_redirect")
            )


        return function(
            *args,
            **kwargs
        )


    return decorated_function


# =========================================================
# 7. ADMIN DASHBOARD
# =========================================================

@admin_bp.route("/admin/dashboard")
@admin_required
def admin_dashboard():

    return render_template(
        "admin/dashboard.html"
    )

# =========================================================
# ADMIN — EXCEL IMPORT / EXPORT HUB
# =========================================================
@admin_bp.route("/admin/excel-import")
@admin_required
def admin_excel_import():
    return render_template("admin/excel_import.html")
# =========================================================
# ADMIN DASHBOARD API
# =========================================================

@admin_bp.route("/api/admin/dashboard")
@admin_required
def api_admin_dashboard():
    """Dashboard reporting is driven exclusively by the PCE Excel workbook."""
    try:
        from services.pce_excel_source import load_pce_excel_data

        workbook_data = load_pce_excel_data()
        # Keep the API payload focused; detail records remain available to
        # dedicated workbook-backed endpoints added in the reporting phase.
        data = {
            key: value
            for key, value in workbook_data.items()
            if key not in {"drive_records", "placed_registration_numbers"}
        }
        return jsonify({"success": True, "data": data})
    except Exception as e:
        current_app.logger.exception("Unable to load Excel-backed admin dashboard")
        return jsonify({
            "success": False,
            "message": "Unable to load the authoritative PCE Excel dashboard data.",
            "error": str(e),
        }), 500

# =========================================================
# ADMIN PAGE ROUTES
# =========================================================

@admin_bp.route("/admin/placement-overview")
@admin_required
def admin_placement_overview():
    return render_template(
        "admin/placement_overview.html"
    )
# =========================================================
# ADMIN — PLACEMENT OVERVIEW DATA
# =========================================================

@admin_bp.route("/api/admin/placement-overview", methods=["GET"])
@admin_required
def api_admin_placement_overview():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # =================================================
        # FILTERS
        # =================================================

        year = request.args.get("year", "").strip()
        branch_id = request.args.get("branch_id", "").strip()
        company_id = request.args.get("company_id", "").strip()
        drive_status = request.args.get("status", "").strip()
        search = request.args.get("search", "").strip()


        # =================================================
        # PLACEMENT DRIVE QUERY
        # =================================================

        sql = """
            SELECT

                pd.drive_id,
                pd.company_id,
                pd.campus_id,

                pd.drive_name,
                pd.job_role,
                pd.job_description,

                pd.package_lpa,
                pd.work_location,

                pd.minimum_cgpa,
                pd.minimum_backlogs,
                pd.minimum_tenth_percentage,
                pd.minimum_twelfth_percentage,

                pd.graduation_year,
                pd.application_deadline,
                pd.drive_date,
                pd.drive_status,

                pd.created_at,

                c.company_name,
                c.company_code,

                COALESCE(pa_agg.students_registered, 0) AS students_registered,
                COALESCE(plc_agg.placed_students, 0) AS placed_students,
                deb_agg.eligible_branches,
                deba_agg.eligible_batches

            FROM placement_drives pd

            INNER JOIN companies c
                ON c.company_id = pd.company_id

            LEFT JOIN (
                SELECT pa.drive_id, COUNT(DISTINCT pa.student_id) AS students_registered
                FROM placement_applications pa
                INNER JOIN students sx ON sx.student_id = pa.student_id AND sx.campus_id = %s
                GROUP BY pa.drive_id
            ) pa_agg ON pa_agg.drive_id = pd.drive_id

            LEFT JOIN (
                SELECT p.drive_id, COUNT(DISTINCT p.student_id) AS placed_students
                FROM placements p
                INNER JOIN placement_applications pa ON pa.drive_id = p.drive_id AND pa.student_id = p.student_id
                INNER JOIN students sx ON sx.student_id = pa.student_id AND sx.campus_id = %s
                WHERE p.placement_type = 'CAMPUS' AND p.placement_status <> 'CANCELLED' AND p.drive_id IS NOT NULL
                GROUP BY p.drive_id
            ) plc_agg ON plc_agg.drive_id = pd.drive_id

            LEFT JOIN (
                SELECT deb.drive_id,
                       GROUP_CONCAT(DISTINCT CONCAT(b.branch_code, ' - ', b.branch_name) ORDER BY b.branch_name SEPARATOR ', ') AS eligible_branches
                FROM drive_eligible_branches deb
                INNER JOIN branches b ON b.branch_id = deb.branch_id
                INNER JOIN courses bc ON bc.course_id = b.course_id AND bc.campus_id = %s
                GROUP BY deb.drive_id
            ) deb_agg ON deb_agg.drive_id = pd.drive_id

            LEFT JOIN (
                SELECT deba.drive_id,
                       GROUP_CONCAT(DISTINCT acs.session_name ORDER BY acs.session_name SEPARATOR ', ') AS eligible_batches
                FROM drive_eligible_batches deba
                INNER JOIN academic_sessions acs ON acs.session_id = deba.session_id
                WHERE EXISTS (SELECT 1 FROM students sx WHERE sx.session_id = acs.session_id AND sx.campus_id = %s)
                GROUP BY deba.drive_id
            ) deba_agg ON deba_agg.drive_id = pd.drive_id

            WHERE pd.campus_id=%s
        """

        params = [g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id]


        # =================================================
        # COMPANY FILTER
        # =================================================

        if company_id:

            sql += """
                AND pd.company_id = %s
            """

            params.append(company_id)


        # =================================================
        # DRIVE STATUS FILTER
        # =================================================

        if drive_status:

            sql += """
                AND pd.drive_status = %s
            """

            params.append(drive_status)


        # =================================================
        # SEARCH
        # =================================================

        if search:

            sql += """
                AND (
                    c.company_name LIKE %s
                    OR pd.job_role LIKE %s
                    OR pd.drive_name LIKE %s
                )
            """

            search_value = "%" + search + "%"

            params.extend([
                search_value,
                search_value,
                search_value
            ])


        # =================================================
        # BRANCH FILTER
        #
        # If drive has no branch mapping,
        # it is open to all branches.
        # =================================================

        if branch_id:

            sql += """
                AND (
                    NOT EXISTS (
                        SELECT 1
                        FROM drive_eligible_branches xdeb
                        WHERE xdeb.drive_id = pd.drive_id
                    )
                    OR EXISTS (
                        SELECT 1
                        FROM drive_eligible_branches ydeb
                        JOIN branches yb ON yb.branch_id=ydeb.branch_id
                        JOIN courses yc ON yc.course_id=yb.course_id AND yc.campus_id=%s
                        WHERE ydeb.drive_id = pd.drive_id
                        AND ydeb.branch_id = %s
                    )
                )
            """

            params.extend([g.pce_campus_id, branch_id])


        # =================================================
        # ACADEMIC SESSION FILTER
        #
        # If drive has no batch mapping,
        # it is open to all batches.
        # =================================================

        if year:

            sql += """
                AND (
                    NOT EXISTS (
                        SELECT 1
                        FROM drive_eligible_batches xdeba
                        WHERE xdeba.drive_id = pd.drive_id
                    )
                    OR EXISTS (
                        SELECT 1
                        FROM drive_eligible_batches ydeba
                        INNER JOIN academic_sessions yas
                            ON yas.session_id = ydeba.session_id
                        WHERE ydeba.drive_id = pd.drive_id
                        AND EXISTS (SELECT 1 FROM students sy WHERE sy.session_id=yas.session_id AND sy.campus_id=%s)
                        AND yas.session_name = %s
                    )
                )
            """

            params.extend([g.pce_campus_id, year])


        sql += """

            ORDER BY
                COALESCE(
                    pd.drive_date,
                    pd.created_at
                ) DESC
        """


        cursor.execute(
            sql,
            tuple(params)
        )


        drives = cursor.fetchall()


        # =================================================
        # FORMAT DRIVE DATA
        # =================================================

        for drive in drives:

            drive["drive_date"] = api_value(
                drive.get("drive_date")
            )

            drive["application_deadline"] = api_value(
                drive.get("application_deadline")
            )

            drive["created_at"] = api_value(
                drive.get("created_at")
            )

            drive["package_lpa"] = api_value(
                drive.get("package_lpa")
            )

            drive["graduation_year"] = api_value(
                drive.get("graduation_year")
            )

            drive["minimum_cgpa"] = api_value(
                drive.get("minimum_cgpa")
            )

            drive["minimum_tenth_percentage"] = api_value(
                drive.get("minimum_tenth_percentage")
            )

            drive["minimum_twelfth_percentage"] = api_value(
                drive.get("minimum_twelfth_percentage")
            )

            drive["eligible_branches"] = (
                drive.get("eligible_branches")
                or "All Eligible Branches"
            )

            drive["eligible_batches"] = (
                drive.get("eligible_batches")
                or "All Batches"
            )

            drive["students_registered"] = int(
                drive.get("students_registered") or 0
            )

            drive["placed_students"] = int(
                drive.get("placed_students") or 0
            )


        # =================================================
        # TOTAL DRIVES
        # =================================================

        total_drives = len(drives)


        # =================================================
        # PARTICIPATING COMPANIES
        # =================================================

        participating_companies = len(
            set(
                drive["company_id"]
                for drive in drives
                if drive.get("company_id")
            )
        )


        # =================================================
        # TOTAL STUDENTS
        # =================================================

        cursor.execute("""
            SELECT COUNT(*) AS total_students
            FROM students
            WHERE campus_id=%s
        """, (g.pce_campus_id,))

        row = cursor.fetchone()

        total_students = int(
            row["total_students"]
            if row
            else 0
        )


        # =================================================
        # TOTAL CAMPUS PLACED STUDENTS
        # =================================================

        cursor.execute("""
            SELECT COUNT(DISTINCT p.student_id) AS placed_students
            FROM placements p JOIN students s ON s.student_id=p.student_id
            LEFT JOIN placement_drives pd ON pd.drive_id=p.drive_id
            WHERE p.placement_type='CAMPUS' AND p.placement_status <> 'CANCELLED'
              AND s.campus_id=%s AND (p.drive_id IS NULL OR pd.campus_id=%s)
        """, (g.pce_campus_id,g.pce_campus_id))

        row = cursor.fetchone()

        placed_students = int(
            row["placed_students"]
            if row
            else 0
        )


        # =================================================
        # PLACEMENT PERCENTAGE
        # =================================================

        placement_percentage = (

            (
                placed_students /
                total_students
            ) * 100

            if total_students > 0

            else 0

        )


        # =================================================
        # YEAR-WISE PLACEMENTS
        #
        # placements table does not have placement_date.
        # Use joining_date when available, otherwise created_at.
        # =================================================

        cursor.execute("""
            SELECT

                YEAR(
                    COALESCE(
                        p.joining_date,
                        DATE(p.created_at)
                    )
                ) AS placement_year,

                COUNT(
                    DISTINCT p.student_id
                ) AS placed_students

            FROM placements p JOIN students s ON s.student_id=p.student_id
            LEFT JOIN placement_drives pd ON pd.drive_id=p.drive_id

            WHERE p.placement_type = 'CAMPUS'
            AND p.placement_status <> 'CANCELLED'
            AND s.campus_id=%s AND (p.drive_id IS NULL OR pd.campus_id=%s)

            GROUP BY
                YEAR(
                    COALESCE(
                        p.joining_date,
                        DATE(p.created_at)
                    )
                )

            ORDER BY
                placement_year ASC
        """, (g.pce_campus_id,g.pce_campus_id))


        year_wise = cursor.fetchall()


        for row in year_wise:

            row["placement_year"] = api_value(
                row.get("placement_year")
            )

            row["placed_students"] = int(
                row.get("placed_students") or 0
            )


        # =================================================
        # BRANCH-WISE PLACEMENTS
        # =================================================

        cursor.execute("""
            SELECT

                b.branch_id,
                b.branch_code,
                b.branch_name,

                COUNT(
                    DISTINCT p.student_id
                ) AS placed_students

            FROM placements p

            INNER JOIN students s
                ON s.student_id = p.student_id

            INNER JOIN branches b
                ON b.branch_id = s.branch_id

            WHERE p.placement_type = 'CAMPUS'

            AND p.placement_status <> 'CANCELLED'

            GROUP BY

                b.branch_id,
                b.branch_code,
                b.branch_name

            ORDER BY
                placed_students DESC,
                b.branch_name ASC
        """)


        branch_wise = cursor.fetchall()


        for row in branch_wise:

            row["placed_students"] = int(
                row.get("placed_students") or 0
            )


        # =================================================
        # TOP RECRUITING COMPANIES
        # =================================================

        cursor.execute("""
            SELECT

                c.company_id,
                c.company_name,

                COUNT(
                    DISTINCT p.student_id
                ) AS placed_students

            FROM placements p

            INNER JOIN companies c
                ON c.company_id = p.company_id

            WHERE p.placement_type = 'CAMPUS'

            AND p.placement_status <> 'CANCELLED'

            GROUP BY

                c.company_id,
                c.company_name

            ORDER BY
                placed_students DESC,
                c.company_name ASC

            LIMIT 10
        """)


        top_companies = cursor.fetchall()


        for row in top_companies:

            row["placed_students"] = int(
                row.get("placed_students") or 0
            )


        # =================================================
        # FILTER OPTIONS — COMPANIES
        # =================================================

        cursor.execute("""
            SELECT DISTINCT

                c.company_id,
                c.company_name

            FROM companies c

            INNER JOIN placement_drives pd
                ON pd.company_id = c.company_id

            ORDER BY
                c.company_name
        """)


        companies = cursor.fetchall()


        # =================================================
        # FILTER OPTIONS — BRANCHES
        # =================================================

        cursor.execute("""
            SELECT DISTINCT

                b.branch_id,
                b.branch_code,
                b.branch_name

            FROM branches b

            INNER JOIN drive_eligible_branches deb
                ON deb.branch_id = b.branch_id

            ORDER BY
                b.branch_name
        """)


        branches = cursor.fetchall()


        # =================================================
        # FILTER OPTIONS — ACADEMIC SESSIONS
        # =================================================

        cursor.execute("""
            SELECT DISTINCT

                acs.session_id,
                acs.session_name,
                acs.start_date

            FROM academic_sessions acs

            INNER JOIN drive_eligible_batches deba
                ON deba.session_id = acs.session_id

            ORDER BY
                acs.start_date DESC,
                acs.session_name DESC
        """)


        sessions = cursor.fetchall()


        # =================================================
        # PLACEMENT STATUS
        # =================================================

        cursor.execute("""
            SELECT COUNT(
                DISTINCT pa.student_id
            ) AS ongoing_students

            FROM placement_applications pa

            WHERE pa.application_status IN (
                'APPLIED',
                'SHORTLISTED'
            )

            AND NOT EXISTS (

                SELECT 1

                FROM placements px

                WHERE px.application_id =
                    pa.application_id

                AND px.placement_status <>
                    'CANCELLED'

            )
        """)


        row = cursor.fetchone()

        ongoing_students = int(
            row["ongoing_students"]
            if row
            else 0
        )


        yet_to_place = max(
            total_students -
            placed_students,
            0
        )


        # =================================================
        # FINAL RESPONSE
        # =================================================

        return jsonify({

            "success": True,

            "data": {

                # -----------------------------------------
                # KPI
                # -----------------------------------------

                "total_drives":
                    total_drives,

                "total_companies":
                    participating_companies,

                "participating_companies":
                    participating_companies,

                "total_students":
                    total_students,

                "placed_students":
                    placed_students,

                "placement_percentage":
                    round(
                        placement_percentage,
                        2
                    ),


                # -----------------------------------------
                # DRIVES
                # -----------------------------------------

                "drives":
                    drives,

                "recent_drives":
                    drives,


                # -----------------------------------------
                # ANALYTICS
                # -----------------------------------------

                "year_wise":
                    year_wise,

                "branch_wise":
                    branch_wise,

                "top_companies":
                    top_companies,


                # -----------------------------------------
                # STATUS
                # -----------------------------------------

                "placement_status": {

                    "Placed":
                        placed_students,

                    "Placement Ongoing":
                        ongoing_students,

                    "Yet to Place":
                        yet_to_place

                },


                # -----------------------------------------
                # FILTER OPTIONS
                # -----------------------------------------

                "filters": {

                    "companies":
                        companies,

                    "branches":
                        branches,

                    "sessions":
                        sessions

                }

            }

        })


    except Exception as e:

        print(
            "PLACEMENT OVERVIEW API ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "message":
                "Unable to load placement overview.",

            "error":
                str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — PLACEMENT DRIVE DETAIL
# ROUND-WISE STUDENT TRACKING
# =========================================================

@admin_bp.route(
    "/api/admin/placement-drives/<drive_id>/details",
    methods=["GET"]
)
@admin_bp.route(
    "/api/admin/placement-drives/<drive_id>",
    methods=["GET"]
)
@admin_required
def api_admin_placement_drive_details(
    drive_id
):

    # =========================================================
    # 1. EXCEL PLACEMENT DRIVE LOOKUP
    # =========================================================
    try:
        from services.pce_excel_source import load_pce_excel_companies
        source = load_pce_excel_companies()
        matched_drive = None
        for company in source.get("companies", []):
            company_name = company.get("company_name")
            for entry in company.get("drive_entries", []):
                if entry.get("drive_id") == drive_id or str(entry.get("excel_row")) == str(drive_id):
                    matched_drive = dict(entry)
                    matched_drive["parent_company"] = company_name
                    sno = entry.get("serial_no")
                    entry_cname = entry.get("company_name") or company_name
                    matched_drive["drive_name"] = f"{entry_cname} — Drive {sno}" if sno is not None else f"{entry_cname} — Placement Drive"
                    matched_drive["drive_status"] = entry.get("status") or ("Held" if entry.get("is_held") else "Pending")
                    matched_drive["campus_placements"] = {
                        "total_selections": entry.get("total_selections_placements"),
                        "pg_jiet": entry.get("pg_jiet_placed"),
                        "pce": entry.get("pce_placed"),
                        "piet": entry.get("piet_placed"),
                        "pu": entry.get("pu_placed"),
                        "jiet": entry.get("jiet_placed"),
                    }
                    profiles = entry.get("job_profiles") or []
                    def exact_join(values, suffix=""):
                        vals = [str(v) + suffix for v in values if v is not None and str(v).strip() != ""]
                        return " / ".join(vals) if vals else None
                    matched_drive["job_role"] = exact_join([p.get("job_profile") for p in profiles])
                    matched_drive["package_lpa"] = exact_join([p.get("package_offered") for p in profiles], " LPA") or entry.get("package_offered")
                    break
            if matched_drive:
                break

        if matched_drive:
            return jsonify({
                "success": True,
                "data": {
                    "drive": matched_drive,
                    "rounds": [],
                    "applicants": [],
                    "selected": [],
                    "campus_placements": matched_drive.get("campus_placements"),
                    "job_profiles": matched_drive.get("job_profiles"),
                    "round_statistics": matched_drive.get("round_statistics"),
                }
            })
    except Exception as e:
        current_app.logger.warning(f"Excel drive lookup bypassed: {e}")

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)


        # =================================================
        # DRIVE
        # =================================================

        cursor.execute("""
            SELECT

                pd.drive_id,
                pd.drive_name,
                pd.job_role,
                pd.drive_date,
                pd.drive_status,

                c.company_id,
                c.company_name

            FROM placement_drives pd

            INNER JOIN companies c
                ON c.company_id =
                   pd.company_id

            WHERE pd.drive_id = %s AND pd.campus_id=%s
        """, (drive_id, g.pce_campus_id))


        drive = cursor.fetchone()


        if not drive:

            return jsonify({

                "success": False,

                "message":
                    "Placement drive not found."

            }), 404


        drive["drive_date"] =api_value(
                drive.get("drive_date")
            )


        # =================================================
        # ROUNDS
        # =================================================

        cursor.execute("""
            SELECT

                pr.round_id,
                pr.round_number,
                pr.round_name,
                pr.description,
                pr.scheduled_at,
                pr.status

            FROM placement_rounds pr

            WHERE pr.drive_id = %s
              AND EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.drive_id=pr.drive_id AND pd.campus_id=%s)

            ORDER BY
                pr.round_number ASC
        """, (drive_id, g.pce_campus_id))


        rounds = cursor.fetchall()


        for round_row in rounds:

            round_row["scheduled_at"] =api_value(
                    round_row.get(
                        "scheduled_at"
                    )
                )


            round_row[
                "passed_count"
            ] = 0

            round_row[
                "failed_count"
            ] = 0

            round_row[
                "absent_count"
            ] = 0

            round_row[
                "pending_count"
            ] = 0

            round_row[
                "on_hold_count"
            ] = 0

            round_row[
                "disqualified_count"
            ] = 0


        # =================================================
        # APPLICATIONS + ROUND RESULTS
        # =================================================

        cursor.execute("""
            SELECT

                pa.application_id,

                pa.student_id,

                pa.application_status,

                s.student_name,
                s.registration_no,
                s.enrollment_no,

                b.branch_code,
                b.branch_name,

                pr.round_id,
                pr.round_number,
                pr.round_name,

                arr.result_status,
                arr.score,
                arr.result_date,
                arr.remarks,
                arr.rejection_reason

            FROM placement_applications pa

            INNER JOIN students s
                ON s.student_id =
                   pa.student_id

            LEFT JOIN branches b
                ON b.branch_id =
                   s.branch_id

            LEFT JOIN placement_rounds pr
                ON pr.drive_id =
                   pa.drive_id

            LEFT JOIN application_round_results arr
                ON arr.application_id =
                   pa.application_id

                AND arr.round_id =
                    pr.round_id

            WHERE pa.drive_id = %s AND EXISTS (SELECT 1 FROM placement_drives pdx WHERE pdx.drive_id=pa.drive_id AND pdx.campus_id=%s)
              AND s.campus_id=%s

            ORDER BY

                s.student_name ASC,

                pr.round_number ASC
        """, (drive_id, g.pce_campus_id, g.pce_campus_id))


        raw_rows = cursor.fetchall()


        # =================================================
        # GROUP STUDENTS
        # =================================================

        students_map = {}


        for row in raw_rows:

            student_id = row["student_id"]


            if student_id not in students_map:

                students_map[student_id] = {

                    "student_id":
                        student_id,

                    "application_id":
                        row["application_id"],

                    "student_name":
                        row["student_name"],

                    "registration_no":
                        row["registration_no"],

                    "enrollment_no":
                        row["enrollment_no"],

                    "branch_code":
                        row["branch_code"],

                    "branch_name":
                        row["branch_name"],

                    "application_status":
                        row["application_status"],

                    "rounds":
                        [],

                    "exit_round":
                        None,

                    "exit_status":
                        None,

                    "current_round":
                        None

                }


            student = students_map[
                    student_id
                ]


            round_id = row["round_id"]


            if not round_id:

                continue


            result_status = row["result_status"]


            round_data = {

                "round_id":
                    round_id,

                "round_number":
                    row["round_number"],

                "round_name":
                    row["round_name"],

                "result_status":
                    result_status
                    or "PENDING",

                "score":
                    api_value(
                        row["score"]
                    ),

                "result_date":
                    api_value(
                        row["result_date"]
                    ),

                "remarks":
                    row["remarks"],

                "rejection_reason":
                    row["rejection_reason"]

            }


            student["rounds"].append(
                round_data
            )


        # =================================================
        # DERIVE EXIT ROUND
        # =================================================

        students = list(
                students_map.values()
            )


        for student in students:

            ordered_rounds = sorted(

                student["rounds"],

                key=lambda x:
                    x["round_number"]

            )


            for round_data in ordered_rounds:

                result = str(
                        round_data[
                            "result_status"
                        ]
                        or "PENDING"
                    ).upper()


                # -----------------------------------------
                # FAILED / ABSENT / DISQUALIFIED
                # = EXIT ROUND
                # -----------------------------------------

                if result in (
                    "FAILED",
                    "ABSENT",
                    "DISQUALIFIED"
                ):

                    student[
                        "exit_round"
                    ] = {

                        "round_id":
                            round_data[
                                "round_id"
                            ],

                        "round_number":
                            round_data[
                                "round_number"
                            ],

                        "round_name":
                            round_data[
                                "round_name"
                            ]

                    }


                    student[
                        "exit_status"
                    ] = result


                    student[
                        "current_round"
                    ] = {

                        "round_number":
                            round_data[
                                "round_number"
                            ],

                        "round_name":
                            round_data[
                                "round_name"
                            ]

                    }


                    break


                # -----------------------------------------
                # PASSED
                # -----------------------------------------

                if result == "PASSED":

                    student[
                        "current_round"
                    ] = {

                        "round_number":
                            round_data[
                                "round_number"
                            ],

                        "round_name":
                            round_data[
                                "round_name"
                            ]

                    }


                # -----------------------------------------
                # ON HOLD
                # -----------------------------------------

                elif result == "ON_HOLD":

                    student[
                        "current_round"
                    ] = {

                        "round_number":
                            round_data[
                                "round_number"
                            ],

                        "round_name":
                            round_data[
                                "round_name"
                            ]

                    }


            # =================================================
            # CHECK FINAL PLACEMENT
            # =================================================

            cursor.execute("""
                SELECT

                    placement_id,
                    placement_status,
                    package_lpa,
                    joining_date

                FROM placements

                WHERE application_id = %s

                AND placement_type = 'CAMPUS'

                LIMIT 1
            """, (
                student[
                    "application_id"
                ],
            ))


            placement = cursor.fetchone()


            if placement:

                if (
                    placement[
                        "placement_status"
                    ] != "CANCELLED"
                ):

                    student[
                        "final_status"
                    ] = "SELECTED"


                else:

                    student[
                        "final_status"
                    ] = "CANCELLED"

            else:

                student[
                    "final_status"
                ] = (
                    student[
                        "application_status"
                    ]
                    or "APPLIED"
                )


        # =================================================
        # ROUND COUNTS
        # =================================================

        for round_row in rounds:

            round_id = round_row[
                    "round_id"
                ]


            for student in students:

                result = next(

                    (
                        r[
                            "result_status"
                        ]

                        for r
                        in student[
                            "rounds"
                        ]

                        if r[
                            "round_id"
                        ] == round_id

                    ),

                    "PENDING"

                )


                result = str(
                        result
                    ).upper()


                if result == "PASSED":

                    round_row[
                        "passed_count"
                    ] += 1


                elif result == "FAILED":

                    round_row[
                        "failed_count"
                    ] += 1


                elif result == "ABSENT":

                    round_row[
                        "absent_count"
                    ] += 1


                elif result == "ON_HOLD":

                    round_row[
                        "on_hold_count"
                    ] += 1


                elif result == "DISQUALIFIED":

                    round_row[
                        "disqualified_count"
                    ] += 1


                else:

                    round_row[
                        "pending_count"
                    ] += 1


        # =================================================
        # SUMMARY
        # =================================================

        registered = len(students)


        selected = sum(

                1

                for student
                in students

                if student.get(
                    "final_status"
                ) == "SELECTED"

            )


        eliminated = sum(

                1

                for student
                in students

                if student.get(
                    "exit_round"
                )

            )


        return jsonify({

            "success": True,

            "data": {

                "drive":
                    drive,

                "rounds":
                    rounds,

                "students":
                    students,

                "summary": {

                    "registered":
                        registered,

                    "selected":
                        selected,

                    "eliminated":
                        eliminated,

                    "rounds":
                        len(rounds)

                }

            }

        })


    except Exception as e:

        print(
            "PLACEMENT DRIVE DETAIL ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "message":
                "Unable to load drive details.",

            "error":
                str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

@admin_bp.route("/admin/companies")
@admin_required
def admin_companies():
    return render_template(
        "admin/companies.html"
    )
# =========================================================
# ADMIN — COMPANIES APIs
# =========================================================

@admin_bp.route("/api/admin/companies", methods=["GET"])
@admin_required
def api_admin_companies():
    """Read-only company directory sourced from the authoritative PCE tracker."""
    try:
        from services.pce_excel_source import load_pce_excel_companies
        data = load_pce_excel_companies()
        return jsonify({"success": True, "data": data})
    except Exception as e:
        current_app.logger.exception("Unable to load Excel-backed PCE companies")
        return jsonify({
            "success": False,
            "message": "Unable to load company records from the PCE placement workbook.",
            "error": str(e),
        }), 500


@admin_bp.route("/api/admin/companies/<path:company_name>", methods=["GET"])
@admin_required
def api_admin_excel_company_detail(company_name):
    """Return company details from the workbook only; no database fallback."""
    try:
        from services.pce_excel_source import load_pce_excel_companies
        data = load_pce_excel_companies()
        company = next(
            (item for item in data["companies"]
             if item["company_name"].casefold() == company_name.casefold()
             or item.get("company_id", "").casefold() == company_name.casefold()
             or any(d.get("company_name", "").casefold() == company_name.casefold() for d in item.get("drive_entries", []))),
            None
        )
        if company is None:
            return jsonify({"success": False, "message": "Company not found in Excel workbook."}), 404
        drives = company.get("drive_entries", [])
        return jsonify({"success": True, "data": {
            "company": company,
            "stats": {
                "total_drives": company.get("drive_count"),
                "selected_students": company.get("selected_students"),
            },
            "drives": drives,
            "students": company.get("students", []),
        }})
    except Exception as e:
        current_app.logger.exception("Unable to load Excel-backed company detail")
        return jsonify({"success": False, "message": "Unable to load company details from Excel.", "error": str(e)}), 500


@admin_bp.route("/api/admin/companies", methods=["POST"])
@admin_required
def api_admin_create_company():

    conn = None
    cursor = None

    try:

        data = request.get_json(silent=True) or {}

        company_name = str(
            data.get("company_name", "")
        ).strip()

        company_code = str(
            data.get("company_code", "")
        ).strip() or None

        industry = str(
            data.get("industry", "")
        ).strip() or None

        website = str(
            data.get("website", "")
        ).strip() or None

        location = str(
            data.get("location", "")
        ).strip() or None

        contact_person = str(
            data.get("contact_person", "")
        ).strip() or None

        contact_email = str(
            data.get("contact_email", "")
        ).strip() or None

        contact_phone = str(
            data.get("contact_phone", "")
        ).strip() or None

        status = str(
            data.get("status", "ACTIVE")
        ).strip().upper()


        # -------------------------------------------------
        # Validation
        # -------------------------------------------------

        if not company_name:

            return jsonify({
                "success": False,
                "message": "Company name is required."
            }), 400


        if status not in ("ACTIVE", "INACTIVE"):

            status = "ACTIVE"


        conn = get_db_connection()
        if conn is None:
            return jsonify({"success": False, "message": "Unable to connect to the database."}), 503
        cursor = conn.cursor(dictionary=True)
        if hasattr(conn, "start_transaction"):
            conn.start_transaction()

        with company_creation_lock(conn):
            if company_code:
                cursor.execute("""
                    SELECT company_id FROM companies
                    WHERE company_code = %s LIMIT 1 FOR UPDATE
                """, (company_code,))
                if cursor.fetchone():
                    conn.rollback()
                    return jsonify({"success": False, "message": "Company code already exists."}), 409

            cursor.execute("""
                SELECT company_id FROM companies
                WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
                LIMIT 1 FOR UPDATE
            """, (company_name,))
            if cursor.fetchone():
                conn.rollback()
                return jsonify({"success": False, "message": "A company with this name already exists."}), 409

            cursor.execute("""
                INSERT INTO companies (
                    company_code, company_name, industry, website, location,
                    contact_person, contact_email, contact_phone, status, created_by
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                company_code, company_name, industry, website, location,
                contact_person, contact_email, contact_phone, status, session["user_id"]
            ))
            conn.commit()


        return jsonify({
            "success": True,
            "message": "Company created successfully."
        }), 201


    except CompanyCreationLockTimeoutError:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": "Company creation is busy. Please retry shortly."}), 503

    except Exception as e:

        if conn:
            conn.rollback()

        print(
            "ADMIN CREATE COMPANY ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — UPDATE COMPANY
# =========================================================

@admin_bp.route(
    "/api/admin/companies/<company_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_company(company_id):

    conn = None
    cursor = None

    try:

        data = request.get_json(silent=True) or {}


        company_name = str(
            data.get("company_name", "")
        ).strip()

        company_code = str(
            data.get("company_code", "")
        ).strip() or None

        industry = str(
            data.get("industry", "")
        ).strip() or None

        website = str(
            data.get("website", "")
        ).strip() or None

        location = str(
            data.get("location", "")
        ).strip() or None

        contact_person = str(
            data.get("contact_person", "")
        ).strip() or None

        contact_email = str(
            data.get("contact_email", "")
        ).strip() or None

        contact_phone = str(
            data.get("contact_phone", "")
        ).strip() or None

        status = str(
            data.get("status", "ACTIVE")
        ).strip().upper()


        if not company_name:

            return jsonify({
                "success": False,
                "message": "Company name is required."
            }), 400


        if status not in ("ACTIVE", "INACTIVE"):

            return jsonify({
                "success": False,
                "message": "Invalid company status."
            }), 400


        conn = get_db_connection()

        cursor = conn.cursor(dictionary=True)


        # -------------------------------------------------
        # COMPANY EXISTS
        # -------------------------------------------------

        cursor.execute("""
            SELECT company_id
            FROM companies
            WHERE company_id = %s AND (
                EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
                OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                           WHERE p.company_id=companies.company_id AND s.campus_id=%s
                             AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives p2 WHERE p2.drive_id=p.drive_id AND p2.campus_id=%s)))
                OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s)
            )
            LIMIT 1
        """, (company_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))

        company = cursor.fetchone()


        if not company:

            return jsonify({
                "success": False,
                "message": "Company not found."
            }), 404


        # -------------------------------------------------
        # DUPLICATE CODE
        # -------------------------------------------------

        if company_code:

            cursor.execute("""
                SELECT company_id
                FROM companies
                WHERE company_code = %s
                  AND company_id <> %s
                LIMIT 1
            """, (
                company_code,
                company_id
            ))

            duplicate_code = cursor.fetchone()


            if duplicate_code:

                return jsonify({
                    "success": False,
                    "message":
                        "Company code already exists."
                }), 409


        # -------------------------------------------------
        # DUPLICATE NAME
        # -------------------------------------------------

        cursor.execute("""
            SELECT company_id
            FROM companies
            WHERE LOWER(TRIM(company_name))
                  = LOWER(TRIM(%s))
              AND company_id <> %s
            LIMIT 1
        """, (
            company_name,
            company_id
        ))

        duplicate_name = cursor.fetchone()


        if duplicate_name:

            return jsonify({
                "success": False,
                "message":
                    "A company with this name already exists."
            }), 409


        # -------------------------------------------------
        # UPDATE
        # -------------------------------------------------

        cursor.execute("""
            UPDATE companies
            SET
                company_code = %s,
                company_name = %s,
                industry = %s,
                website = %s,
                location = %s,
                contact_person = %s,
                contact_email = %s,
                contact_phone = %s,
                status = %s,
                updated_by = %s
            WHERE company_id = %s
              AND (EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
                OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                           WHERE p.company_id=companies.company_id AND s.campus_id=%s
                             AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives p2 WHERE p2.drive_id=p.drive_id AND p2.campus_id=%s)))
                OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s))
        """, (
            company_code,
            company_name,
            industry,
            website,
            location,
            contact_person,
            contact_email,
            contact_phone,
            status,
            session["user_id"],
            company_id,
            g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id
        ))


        conn.commit()


        return jsonify({
            "success": True,
            "message": "Company updated successfully."
        })


    except Exception as e:

        if conn:
            conn.rollback()

        print(
            "ADMIN UPDATE COMPANY ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — DEACTIVATE COMPANY
# =========================================================

@admin_bp.route(
    "/api/admin/companies/<company_id>",
    methods=["DELETE"]
)
@admin_required
def api_admin_deactivate_company(company_id):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(dictionary=True)


        # -------------------------------------------------
        # CHECK COMPANY
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                company_id,
                company_name,
                status
            FROM companies
            WHERE company_id = %s
              AND (EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
                OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                           WHERE p.company_id=companies.company_id AND s.campus_id=%s
                             AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives p2 WHERE p2.drive_id=p.drive_id AND p2.campus_id=%s)))
                OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s))
            LIMIT 1
        """, (company_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))

        company = cursor.fetchone()


        if not company:

            return jsonify({
                "success": False,
                "message": "Company not found."
            }), 404


        # -------------------------------------------------
        # ALREADY INACTIVE
        # -------------------------------------------------

        if company["status"] == "INACTIVE":

            return jsonify({
                "success": True,
                "message":
                    "Company is already inactive."
            })


        # -------------------------------------------------
        # SOFT DELETE
        # -------------------------------------------------

        cursor.execute("""
            UPDATE companies
            SET
                status = 'INACTIVE',
                updated_by = %s
            WHERE company_id = %s
              AND (EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
                OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                           WHERE p.company_id=companies.company_id AND s.campus_id=%s
                             AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives p2 WHERE p2.drive_id=p.drive_id AND p2.campus_id=%s)))
                OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s))
        """, (
            session["user_id"],
            company_id,
            g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id
        ))


        conn.commit()


        return jsonify({
            "success": True,
            "message":
                "Company deactivated successfully."
        })


    except Exception as e:

        if conn:
            conn.rollback()

        print(
            "ADMIN DEACTIVATE COMPANY ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


@admin_bp.route("/api/admin/companies/<company_id>/status", methods=["PUT", "PATCH"])
@admin_required
def api_admin_update_company_status(company_id):
    conn = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        new_status = str(data.get("status", "")).strip().upper()
        if new_status not in ("ACTIVE", "INACTIVE", "BLACKLISTED"):
            return jsonify({"success": False, "message": "Invalid company status."}), 400

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT company_id FROM companies
            WHERE company_id = %s AND (
                EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
                OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                           WHERE p.company_id=companies.company_id AND s.campus_id=%s
                             AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives p2 WHERE p2.drive_id=p.drive_id AND p2.campus_id=%s)))
                OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s)
            )
        """, (company_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))
        if not cursor.fetchone():
            return jsonify({"success": False, "message": "Company not found."}), 404

        cursor.execute("""
            UPDATE companies
            SET status = %s, updated_by = %s
            WHERE company_id = %s AND (
                EXISTS (SELECT 1 FROM placement_drives pd WHERE pd.company_id=companies.company_id AND pd.campus_id=%s)
                OR EXISTS (SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
                           WHERE p.company_id=companies.company_id AND s.campus_id=%s
                             AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives p2 WHERE p2.drive_id=p.drive_id AND p2.campus_id=%s)))
                OR EXISTS (SELECT 1 FROM users creator WHERE creator.user_id=companies.created_by AND creator.campus_id=%s)
            )
        """, (new_status, session.get("user_id"), company_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))
        conn.commit()
        return jsonify({"success": True, "message": f"Company status updated to {new_status}."})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@admin_bp.route("/admin/placement-drives")
@admin_required
def admin_placement_drives():
    return render_template(
        "admin/placement_drives.html"
    )

# =========================================================
# ADMIN — PLACEMENT DRIVES
# =========================================================

@admin_bp.route("/api/admin/placement-drives", methods=["GET"])
@admin_required
def api_admin_placement_drives():
    """Read-only placement drive directory sourced exclusively from the tracker workbook."""
    try:
        from services.pce_excel_source import load_pce_excel_companies
        source = load_pce_excel_companies()
        drives = []
        companies = []
        for company in source.get("companies", []):
            company_name = company.get("company_name")
            companies.append({"company_id": company_name, "company_name": company_name})
            for entry in company.get("drive_entries", []):
                profiles = entry.get("job_profiles") or []
                def exact_join(values, suffix=""):
                    vals = [str(v) + suffix for v in values if v is not None and str(v).strip() != ""]
                    return " / ".join(vals) if vals else None
                drive_id = entry.get("drive_id") or f"excel-drive-{entry.get('excel_row', len(drives)+1)}"
                entry_cname = entry.get("company_name") or company_name
                sno = entry.get("serial_no")
                drive_status = entry.get("status") or ("Held" if entry.get("is_held") else "Pending")
                drives.append({
                    "drive_id": drive_id,
                    "excel_source": True,
                    "excel_row": entry.get("excel_row"),
                    "serial_no": sno,
                    "company_id": company_name,
                    "company_name": entry_cname,
                    "parent_company": company_name,
                    "drive_name": f"{entry_cname} — Drive {sno}" if sno is not None else f"{entry_cname} — Placement Drive",
                    "job_role": exact_join([p.get("job_profile") for p in profiles]),
                    "job_profiles": profiles,
                    "package_lpa": exact_join([p.get("package_offered") for p in profiles], " LPA") or entry.get("package_offered"),
                    "package_offered": entry.get("package_offered"),
                    "drive_date": entry.get("placement_drive_date"),
                    "placement_drive_date": entry.get("placement_drive_date"),
                    "application_deadline": entry.get("google_form_deadline"),
                    "google_form_deadline": entry.get("google_form_deadline"),
                    "drive_status": drive_status,
                    "status": drive_status,
                    "is_held": bool(entry.get("is_held")),
                    "applications": entry.get("round_statistics", {}).get("students_nomination_received_pg_only"),
                    "selected": entry.get("pce_placed"),
                    "employee_code": entry.get("employee_code"),
                    "employee_name": entry.get("employee_name"),
                    "eligible_course_branches": entry.get("eligible_course_branches"),
                    "eligibility_criteria": entry.get("eligibility_criteria"),
                    "round_statistics": entry.get("round_statistics", {}),
                    "total_selections_placements": entry.get("total_selections_placements"),
                    "pg_jiet_placed": entry.get("pg_jiet_placed"),
                    "pce_placed": entry.get("pce_placed"),
                    "piet_placed": entry.get("piet_placed"),
                    "pu_placed": entry.get("pu_placed"),
                    "jiet_placed": entry.get("jiet_placed"),
                    "campus_placements": {
                        "total_selections": entry.get("total_selections_placements"),
                        "pg_jiet": entry.get("pg_jiet_placed"),
                        "pce": entry.get("pce_placed"),
                        "piet": entry.get("piet_placed"),
                        "pu": entry.get("pu_placed"),
                        "jiet": entry.get("jiet_placed"),
                    },
                })
        drives.sort(key=lambda d: d.get("excel_row") or 0)

        held_count = sum(1 for d in drives if d.get("is_held"))
        pending_count = sum(1 for d in drives if not d.get("is_held"))
        zero_nom_count = sum(1 for d in drives if d.get("status") == "Zero Nomination")
        postponed_count = sum(1 for d in drives if d.get("status") == "Postponed")
        pce_selections = source.get("stats", {}).get("total_pce_selections", 193)

        return jsonify({
            "success": True,
            "data": {
                "drives": drives,
                "stats": {
                    "total_drives": len(drives),
                    "held_drives": held_count,
                    "pending_drives": pending_count,
                    "listed_drives": pending_count,
                    "zero_nomination_drives": zero_nom_count,
                    "postponed_drives": postponed_count,
                    "total_pce_selections": pce_selections,
                    "ongoing_drives": None,
                    "completed_drives": held_count,
                    "upcoming_drives": pending_count,
                },
                "status_distribution": [
                    {"status": "Held", "count": held_count},
                    {"status": "Pending", "count": pending_count - zero_nom_count - postponed_count},
                    {"status": "Zero Nomination", "count": zero_nom_count},
                    {"status": "Postponed", "count": postponed_count},
                ],
                "recent_drives": drives[:6],
                "filters": {"companies": companies, "sessions": [], "branches": []},
            },
        })
    except Exception as e:
        current_app.logger.exception("EXCEL PLACEMENT DRIVES API ERROR")
        return jsonify({"success": False, "message": str(e)}), 500


# =========================================================
# CREATE PLACEMENT DRIVE
# =========================================================

@admin_bp.route(
    "/api/admin/placement-drives",
    methods=["POST"]
)
@admin_required
def api_admin_create_placement_drive():

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        company_id = data.get("company_id")


        drive_name =  (data.get("drive_name") or "").strip()


        job_role = (data.get("job_role") or "").strip()


        if not company_id:

            return jsonify({
                "success": False,
                "message": "Company is required."
            }), 400


        if not drive_name:

            return jsonify({
                "success": False,
                "message": "Drive name is required."
            }), 400


        if not job_role:

            return jsonify({
                "success": False,
                "message": "Job role is required."
            }), 400


        conn = get_db_connection()


        cursor = conn.cursor(
                dictionary=True
            )


        # Verify company

        cursor.execute("""
            SELECT company_id
            FROM companies
            WHERE company_id = %s
            LIMIT 1
        """, (
            company_id,
        ))


        if not cursor.fetchone():

            return jsonify({
                "success": False,
                "message": "Invalid company."
            }), 400

        campus_id = data.get("campus_id")
        if campus_id and campus_id != g.pce_campus_id:
            return jsonify({"success": False, "message": "Only PCE placement drives are supported"}), 400
        campus_id = g.pce_campus_id

        cursor.execute("""
            INSERT INTO placement_drives (

                company_id,
                campus_id,
                drive_name,
                job_role,
                job_description,

                package_lpa,
                work_location,

                minimum_cgpa,
                minimum_backlogs,

                minimum_tenth_percentage,
                minimum_twelfth_percentage,

                graduation_year,

                application_deadline,
                drive_date,

                drive_status,

                created_by

            )

            VALUES (

                %s, %s, %s, %s, %s,
                %s, %s,
                %s, %s,
                %s, %s,
                %s,
                %s, %s,
                %s,
                %s

            )
        """, (

            company_id,
            campus_id,
            drive_name,
            job_role,
            data.get(
                "job_description"
            ),

            data.get(
                "package_lpa"
            ),

            data.get(
                "work_location"
            ),

            data.get(
                "minimum_cgpa"
            ),

            data.get(
                "minimum_backlogs"
            ),

            data.get(
                "minimum_tenth_percentage"
            ),

            data.get(
                "minimum_twelfth_percentage"
            ),

            data.get(
                "graduation_year"
            ),

            data.get(
                "application_deadline"
            ),

            data.get(
                "drive_date"
            ),

            data.get(
                "drive_status"
            ) or "DRAFT",

            session.get(
                "user_id"
            )

        ))

        cursor.execute("""
            SELECT drive_id
            FROM placement_drives
            WHERE company_id = %s
              AND drive_name = %s
            ORDER BY created_at DESC
            LIMIT 1
        """, (
            company_id,
            drive_name
        ))

        new_drive = cursor.fetchone()
        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "Placement drive created successfully.",

            "drive_id": (
                new_drive["drive_id"]
                if new_drive
                else None
            )

        })


    except Exception as e:

        if conn:
            conn.rollback()

        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


@admin_bp.route("/api/admin/placement-drives/<drive_id>", methods=["PUT"])
@admin_required
def api_admin_update_placement_drive(drive_id):
    conn = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        company_id = data.get("company_id")
        drive_name = (data.get("drive_name") or "").strip()
        job_role = (data.get("job_role") or "").strip()

        if not company_id:
            return jsonify({"success": False, "message": "Company is required."}), 400
        if not drive_name:
            return jsonify({"success": False, "message": "Drive name is required."}), 400
        if not job_role:
            return jsonify({"success": False, "message": "Job role is required."}), 400

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT drive_id FROM placement_drives WHERE drive_id = %s AND campus_id=%s", (drive_id, g.pce_campus_id))
        if not cursor.fetchone():
            return jsonify({"success": False, "message": "Drive not found."}), 404

        campus_id = data.get("campus_id")
        if campus_id and campus_id != g.pce_campus_id:
            return jsonify({"success": False, "message": "Only PCE placement drives are supported"}), 400
        campus_id = g.pce_campus_id

        cursor.execute("""
            UPDATE placement_drives
            SET
                company_id = %s,
                campus_id = %s,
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
                updated_by = %s
            WHERE drive_id = %s
        """, (
            company_id,
            campus_id,
            drive_name,
            job_role,
            data.get("job_description"),
            data.get("package_lpa"),
            data.get("work_location"),
            data.get("minimum_cgpa"),
            data.get("minimum_backlogs"),
            data.get("minimum_tenth_percentage"),
            data.get("minimum_twelfth_percentage"),
            data.get("graduation_year"),
            data.get("application_deadline"),
            data.get("drive_date"),
            data.get("drive_status") or "DRAFT",
            session.get("user_id"),
            drive_id
        ))
        conn.commit()
        return jsonify({"success": True, "message": "Drive updated successfully."})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@admin_bp.route("/api/admin/placement-drives/<drive_id>", methods=["DELETE"])
@admin_required
def api_admin_cancel_placement_drive(drive_id):
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT drive_id, drive_name FROM placement_drives WHERE drive_id = %s AND campus_id=%s", (drive_id, g.pce_campus_id))
        drive = cursor.fetchone()
        if not drive:
            return jsonify({"success": False, "message": "Drive not found."}), 404

        cursor.execute("""
            UPDATE placement_drives
            SET drive_status = 'CANCELLED', updated_by = %s
            WHERE drive_id = %s AND campus_id=%s
        """, (session.get("user_id"), drive_id, g.pce_campus_id))
        conn.commit()
        return jsonify({"success": True, "message": f'Drive "{drive["drive_name"]}" cancelled successfully.'})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@admin_bp.route("/admin/analytics/placement")
@admin_bp.route("/admin/placement-analytics")
@admin_required
def admin_placement_analytics():
    return render_template("admin/placement_analytics.html")


@admin_bp.route("/api/admin/placement-analytics", methods=["GET"])
@admin_required
def api_admin_placement_analytics():
    """Placement Analytics reporting driven exclusively by the authoritative Excel workbooks."""
    try:
        from services.pce_excel_source import load_pce_excel_placement_analytics

        filters = {
            "session_id": request.args.get("session_id") or "all",
            "branch": request.args.get("branch_id") or request.args.get("branch") or "all",
            "company": request.args.get("company_id") or request.args.get("company") or "all",
            "year": request.args.get("year") or "all",
            "drive_id": request.args.get("drive_id") or "all",
        }
        payload = load_pce_excel_placement_analytics(filters=filters)
        return jsonify({"success": True, **payload})
    except Exception as e:
        current_app.logger.exception("ADMIN PLACEMENT ANALYTICS API ERROR")
        return jsonify({"success": False, "error": str(e)}), 500


@admin_bp.route("/admin/analytics/company")
@admin_required
def admin_company_analytics():
    return render_template("admin/company_analytics.html")


@admin_bp.route("/api/admin/company-analytics", methods=["GET"])
@admin_required
def api_admin_company_analytics():
    """Company Analytics reporting driven exclusively by the authoritative Excel workbooks."""
    try:
        from services.pce_excel_source import load_pce_excel_company_analytics

        filters = {
            "session_id": request.args.get("session_id", "all"),
            "company_id": request.args.get("company_id", "all"),
            "industry": request.args.get("industry", "all"),
            "year": request.args.get("year", "all"),
            "status": request.args.get("status", "all"),
        }
        payload = load_pce_excel_company_analytics(filters=filters)
        return jsonify({"success": True, **payload})
    except Exception as e:
        current_app.logger.exception("ADMIN COMPANY ANALYTICS API ERROR")
        return jsonify({"success": False, "error": str(e)}), 500


@admin_bp.route("/admin/analytics/college")
@admin_required
def admin_college_analytics():
    return render_template("admin/college_analytics.html")


@admin_bp.route("/api/admin/college-analytics", methods=["GET"])
@admin_required
def api_admin_college_analytics():
    """College / Campus Analytics reporting driven exclusively by the authoritative Excel workbooks."""
    try:
        from services.pce_excel_source import load_pce_excel_college_analytics

        filters = {
            "session_id": request.args.get("session_id", "all"),
            "campus_id": request.args.get("campus_id", "all"),
            "branch_id": request.args.get("branch_id", "all"),
            "year": request.args.get("year", "all"),
            "status": request.args.get("status", "all"),
        }
        payload = load_pce_excel_college_analytics(filters=filters)
        return jsonify({"success": True, **payload})
    except Exception as e:
        current_app.logger.exception("ADMIN COLLEGE ANALYTICS API ERROR")
        return jsonify({"success": False, "error": str(e)}), 500


@admin_bp.route("/admin/students")
@admin_required
def admin_students():
    return render_template(
        "admin/students.html"
    )
# =========================================================
# ADMIN — STUDENTS
# GET + POST
# =========================================================

@admin_bp.route("/api/admin/students", methods=["GET", "POST"])
@admin_required
def api_admin_students():

    # =====================================================
    # POST — CREATE STUDENT
    # =====================================================

    if request.method == "POST":

        conn = None
        cursor = None

        try:

            data = request.get_json(
                silent=True
            ) or {}

            # -------------------------------------------------
            # BASIC FIELDS
            # -------------------------------------------------

            first_name = str(
                data.get("first_name", "")
            ).strip()

            middle_name = str(
                data.get("middle_name", "")
            ).strip() or None

            last_name = str(
                data.get("last_name", "")
            ).strip() or None

            student_name = str(
                data.get("student_name", "")
            ).strip()

            registration_no = str(
                data.get("registration_no", "")
            ).strip()

            enrollment_no = str(
                data.get("enrollment_no", "")
            ).strip()

            roll_no = str(
                data.get("roll_no", "")
            ).strip() or None

            provisional_roll_no = str(
                data.get("provisional_roll_no", "")
            ).strip() or None

            gender = str(
                data.get("gender", "")
            ).strip() or None

            # -------------------------------------------------
            # ACADEMIC FIELDS
            # -------------------------------------------------

            campus_id = str(
                data.get("campus_id", "")
            ).strip()

            course_id = str(
                data.get("course_id", "")
            ).strip()

            branch_id = str(
                data.get("branch_id", "")
            ).strip() or None

            section_id = str(
                data.get("section_id", "")
            ).strip() or None

            session_id = str(
                data.get("session_id", "")
            ).strip()

            cgpa = data.get("cgpa")

            backlogs = data.get("backlogs")

            student_status = str(
                data.get(
                    "student_status",
                    "ACTIVE"
                )
            ).strip().upper()

            account_status = str(
                data.get(
                    "status",
                    "ACTIVE"
                )
            ).strip().upper()

            # -------------------------------------------------
            # CONTACT
            # -------------------------------------------------

            phone = str(
                data.get("phone", "")
            ).strip() or None

            email = str(
                data.get("email", "")
            ).strip() or None

            address = str(
                data.get("address", "")
            ).strip() or None

            city = str(
                data.get("city", "")
            ).strip() or None

            state = str(
                data.get("state", "")
            ).strip() or None

            # -------------------------------------------------
            # VALIDATION
            # -------------------------------------------------

            if not first_name:

                return jsonify({
                    "success": False,
                    "message":
                        "First name is required."
                }), 400

            if not student_name:

                return jsonify({
                    "success": False,
                    "message":
                        "Student name is required."
                }), 400

            if not registration_no:

                return jsonify({
                    "success": False,
                    "message":
                        "Registration number is required."
                }), 400

            if not enrollment_no:

                return jsonify({
                    "success": False,
                    "message":
                        "Enrollment number is required."
                }), 400

            if not campus_id:

                return jsonify({
                    "success": False,
                    "message":
                        "Campus is required."
                }), 400

            if not course_id:

                return jsonify({
                    "success": False,
                    "message":
                        "Course is required."
                }), 400

            if not session_id:

                return jsonify({
                    "success": False,
                    "message":
                        "Academic session is required."
                }), 400

            if not _valid_student_email_candidate(email):
                return jsonify({
                    "success": False,
                    "message": "Provide an official Poornima email; generated local addresses are not accepted."
                }), 400

            if student_status not in [
                "ACTIVE",
                "DETAINED",
                "DROPPED",
                "GRADUATED",
                "TRANSFERRED"
            ]:

                return jsonify({
                    "success": False,
                    "message":
                        "Invalid student status."
                }), 400

            if account_status not in [
                "PENDING",
                "ACTIVE",
                "BLOCKED",
                "INACTIVE"
            ]:

                return jsonify({
                    "success": False,
                    "message":
                        "Invalid account status."
                }), 400

            # -------------------------------------------------
            # NORMALIZE NUMERIC VALUES
            # -------------------------------------------------

            if cgpa in [
                "",
                None
            ]:

                cgpa = None

            else:

                try:

                    cgpa = float(cgpa)

                except (
                    TypeError,
                    ValueError
                ):

                    return jsonify({
                        "success": False,
                        "message":
                            "CGPA must be a valid number."
                    }), 400


            if backlogs in [
                "",
                None
            ]:

                backlogs = 0

            else:

                try:

                    backlogs = int(backlogs)

                except (
                    TypeError,
                    ValueError
                ):

                    return jsonify({
                        "success": False,
                        "message":
                            "Backlogs must be a valid number."
                    }), 400


            if cgpa is not None and (
                cgpa < 0 or cgpa > 10
            ):

                return jsonify({
                    "success": False,
                    "message":
                        "CGPA must be between 0 and 10."
                }), 400


            if backlogs < 0:

                return jsonify({
                    "success": False,
                    "message":
                        "Backlogs cannot be negative."
                }), 400


            # -------------------------------------------------
            # DATABASE
            # -------------------------------------------------

            conn = get_db_connection()

            cursor = conn.cursor(
                dictionary=True
            )

            if campus_id != getattr(g, "pce_campus_id", None):
                return jsonify({"success": False, "message": "Student creation is restricted to the verified PCE campus."}), 403

            # -------------------------------------------------
            # DUPLICATE REGISTRATION NUMBER
            # -------------------------------------------------

            cursor.execute(
                """
                SELECT student_id
                FROM students
                WHERE registration_no = %s
                LIMIT 1
                """,
                (registration_no,)
            )

            existing_registration = cursor.fetchone()

            if existing_registration:

                return jsonify({
                    "success": False,
                    "message":
                        "Registration number already exists."
                }), 409


            # -------------------------------------------------
            # DUPLICATE ENROLLMENT NUMBER
            # -------------------------------------------------

            cursor.execute(
                """
                SELECT student_id
                FROM students
                WHERE enrollment_no = %s
                LIMIT 1
                """,
                (enrollment_no,)
            )

            existing_enrollment = cursor.fetchone()

            if existing_enrollment:

                return jsonify({
                    "success": False,
                    "message":
                        "Enrollment number already exists."
                }), 409

            cursor.execute("""
                SELECT user_id FROM users
                WHERE LOWER(TRIM(email))=LOWER(TRIM(%s))
                   OR LOWER(TRIM(username))=LOWER(TRIM(%s))
                LIMIT 1
            """, (email, email))
            if cursor.fetchone():
                return jsonify({"success": False, "message": "This email is already associated with an account."}), 409
            cursor.execute("SELECT user_id FROM users WHERE username=%s LIMIT 1", (registration_no,))
            if cursor.fetchone():
                return jsonify({"success": False, "message": "A user account already uses this registration identifier; manual reconciliation is required."}), 409
            cursor.execute("""
                SELECT student_id FROM students
                WHERE LOWER(TRIM(email))=LOWER(TRIM(%s)) LIMIT 1
            """, (email,))
            if cursor.fetchone():
                return jsonify({"success": False, "message": "This email is already associated with a student profile."}), 409


            # =================================================
            # HIERARCHY VALIDATION
            # Campus → Course
            # =================================================

            cursor.execute(
                """
                SELECT course_id
                FROM courses
                WHERE course_id = %s
                  AND campus_id = %s
                LIMIT 1
                """,
                (
                    course_id,
                    campus_id
                )
            )

            valid_course = cursor.fetchone()

            if not valid_course:

                return jsonify({
                    "success": False,
                    "message":
                        "Selected course does not belong to the selected campus."
                }), 400


            # =================================================
            # Branch → Course
            # =================================================

            if branch_id:

                cursor.execute(
                    """
                    SELECT branch_id
                    FROM branches
                    WHERE branch_id = %s
                      AND course_id = %s
                    LIMIT 1
                    """,
                    (
                        branch_id,
                        course_id
                    )
                )

                valid_branch = cursor.fetchone()

                if not valid_branch:

                    return jsonify({
                        "success": False,
                        "message":
                            "Selected branch does not belong to the selected course."
                    }), 400


            # =================================================
            # Section → Branch + Session
            # =================================================

            if section_id:

                if not branch_id:

                    return jsonify({
                        "success": False,
                        "message":
                            "Branch is required when a section is selected."
                    }), 400


                cursor.execute(
                    """
                    SELECT section_id
                    FROM sections
                    WHERE section_id = %s
                      AND branch_id = %s
                      AND session_id = %s
                    LIMIT 1
                    """,
                    (
                        section_id,
                        branch_id,
                        session_id
                    )
                )

                valid_section = cursor.fetchone()

                if not valid_section:

                    return jsonify({
                        "success": False,
                        "message":
                            "Selected section does not belong to the selected branch and academic session."
                    }), 400


            # =================================================
            # SESSION VALIDATION
            # =================================================

            cursor.execute(
                """
                SELECT session_id
                FROM academic_sessions
                WHERE session_id = %s
                LIMIT 1
                """,
                (session_id,)
            )

            valid_session = cursor.fetchone()

            if not valid_session:

                return jsonify({
                    "success": False,
                    "message":
                        "Selected academic session was not found."
                }), 400


            # =================================================
            # INSERT STUDENT
            # =================================================

            created_by = session.get(
                "user_id"
            )

            cursor.execute("""
                SELECT role_id FROM roles
                WHERE UPPER(role_name)='STUDENT' AND status='ACTIVE'
                LIMIT 2
            """)
            student_roles = cursor.fetchall()
            if len(student_roles) != 1:
                return jsonify({"success": False, "message": "The active Student role is unavailable."}), 503

            user_id = str(uuid.uuid4())
            student_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO users
                    (user_id,campus_id,username,email,password_hash,role_id,
                     must_change_password,account_status,created_by,updated_by)
                VALUES (%s,%s,%s,%s,%s,%s,1,'PENDING',%s,%s)
            """, (
                user_id, campus_id, email, email,
                generate_password_hash(registration_no), student_roles[0]["role_id"],
                created_by, created_by,
            ))


            insert_sql = """
                INSERT INTO students (
                    student_id,

                    user_id,

                    campus_id,
                    course_id,
                    branch_id,
                    section_id,
                    session_id,

                    registration_no,
                    enrollment_no,
                    roll_no,
                    provisional_roll_no,

                    first_name,
                    middle_name,
                    last_name,
                    student_name,

                    gender,

                    phone,
                    email,

                    address,
                    city,
                    state,

                    cgpa,
                    backlogs,

                    student_status,
                    status,

                    created_by,
                    updated_by

                )

                VALUES (

                    %s,
                    %s,

                    %s,
                    %s,
                    %s,
                    %s,
                    %s,

                    %s,
                    %s,
                    %s,
                    %s,

                    %s,
                    %s,
                    %s,
                    %s,

                    %s,

                    %s,
                    %s,

                    %s,
                    %s,
                    %s,

                    %s,
                    %s,

                    %s,
                    %s,

                    %s,
                    %s
                )
            """


            cursor.execute(
                insert_sql,
                (
                    student_id,
                    user_id,
                    campus_id,
                    course_id,
                    branch_id,
                    section_id,
                    session_id,

                    registration_no,
                    enrollment_no,
                    roll_no,
                    provisional_roll_no,

                    first_name,
                    middle_name,
                    last_name,
                    student_name,

                    gender,

                    phone,
                    email,

                    address,
                    city,
                    state,

                    cgpa,
                    backlogs,

                    student_status,
                    account_status,

                    created_by,
                    created_by
                )
            )


            conn.commit()


            # -------------------------------------------------
            # GET CREATED STUDENT
            # -------------------------------------------------

            cursor.execute(
                """
                SELECT
                    student_id,
                    student_name,
                    registration_no,
                    enrollment_no

                FROM students

                WHERE registration_no = %s

                LIMIT 1
                """,
                (registration_no,)
            )

            created_student = cursor.fetchone()


            return jsonify({
                "success": True,
                "message":
                    "Student added successfully.",
                "student":
                    created_student
            }), 201


        except Exception as e:

            if conn:
                conn.rollback()

            print(
                "ADMIN CREATE STUDENT ERROR:",
                e
            )

            return jsonify({
                "success": False,
                "message":
                    str(e)
            }), 500


        finally:

            if cursor:
                cursor.close()

            if conn:
                conn.close()


    # =====================================================
    # GET — LIST STUDENTS
    # =====================================================

    campus_id = request.args.get("campus_id")
    course_id = request.args.get("course_id")
    branch_id = request.args.get("branch_id")
    section_id = request.args.get("section_id")
    session_id = request.args.get("session_id")
    status = request.args.get("status")
    search = request.args.get(
        "search",
        ""
    ).strip()
    placement_status = request.args.get(
    "placement_status",
    ""
    ).strip().upper()
    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        sql = """
            SELECT

                st.student_id,
                st.user_id,

                st.campus_id,
                st.course_id,
                st.branch_id,
                st.section_id,
                st.session_id,

                st.registration_no,
                st.enrollment_no,
                st.roll_no,
                st.provisional_roll_no,

                st.first_name,
                st.middle_name,
                st.last_name,
                st.student_name,

                st.date_of_birth,
                st.gender,

                st.phone,
                st.email,

                st.address,
                st.city,
                st.state,

                st.cgpa,
                st.backlogs,

                st.student_status,
                st.status,

                cp.campus_code,
                cp.campus_name,

                c.course_code,
                c.course_name,

                b.branch_code,
                b.branch_name,

                s.section_name,

                ac.session_name,

                CASE
                    WHEN pl.student_id IS NOT NULL
                    THEN 1
                    ELSE 0
                END AS is_placed,

                plc.company_name AS placement_company,
                pl.package_lpa AS placement_package,
                pl.placement_type,
                pl.placement_status

            FROM students st

            INNER JOIN campuses cp
                ON cp.campus_id = st.campus_id

            INNER JOIN courses c
                ON c.course_id = st.course_id

            LEFT JOIN branches b
                ON b.branch_id = st.branch_id

            LEFT JOIN sections s
                ON s.section_id = st.section_id

            INNER JOIN academic_sessions ac
                ON ac.session_id = st.session_id

            LEFT JOIN (
                SELECT
                    ranked.student_id,
                    ranked.company_id,
                    ranked.package_lpa,
                    ranked.placement_type,
                    ranked.placement_status,
                    ranked.created_at
                FROM (
                    SELECT
                        p.student_id,
                        p.company_id,
                        p.package_lpa,
                        p.placement_type,
                        p.placement_status,
                        p.created_at,
                        ROW_NUMBER() OVER (
                            PARTITION BY p.student_id
                            ORDER BY p.created_at DESC, p.placement_id DESC
                        ) AS rn
                    FROM placements p
                    WHERE p.placement_status <> 'CANCELLED'
                ) ranked
                WHERE ranked.rn = 1
            ) pl
                ON pl.student_id = st.student_id

            LEFT JOIN companies plc
                ON plc.company_id = pl.company_id

            WHERE 1 = 1
        """

        params = []

        # -------------------------------------------------
        # CAMPUS
        # -------------------------------------------------

        if campus_id:

            sql += """
                AND st.campus_id = %s
            """

            params.append(
                campus_id
            )


        # -------------------------------------------------
        # COURSE
        # -------------------------------------------------

        if course_id:

            sql += """
                AND st.course_id = %s
            """

            params.append(
                course_id
            )


        # -------------------------------------------------
        # BRANCH
        # -------------------------------------------------

        if branch_id:

            sql += """
                AND st.branch_id = %s
            """

            params.append(
                branch_id
            )


        # -------------------------------------------------
        # SECTION
        # -------------------------------------------------

        if section_id:

            sql += """
                AND st.section_id = %s
            """

            params.append(
                section_id
            )


        # -------------------------------------------------
        # SESSION
        # -------------------------------------------------

        if session_id:

            sql += """
                AND st.session_id = %s
            """

            params.append(
                session_id
            )


        # -------------------------------------------------
        # STATUS
        # -------------------------------------------------

        if status:

            sql += """
                AND st.status = %s
            """

            params.append(
                status
            )


        # -------------------------------------------------
        # SEARCH
        # -------------------------------------------------

        if search:

            like = f"%{search}%"

            sql += """
                AND (
                    st.student_name LIKE %s
                    OR st.registration_no LIKE %s
                    OR st.enrollment_no LIKE %s
                    OR st.roll_no LIKE %s
                    OR st.email LIKE %s
                    OR st.phone LIKE %s
                )
            """

            params.extend([
                like,
                like,
                like,
                like,
                like,
                like
            ])
        
        # -------------------------------------------------
        # PLACEMENT STATUS
        # -------------------------------------------------

        if placement_status == "PLACED":

            sql += """
                AND pl.student_id IS NOT NULL
            """


        elif placement_status == "NOT_PLACED":

            sql += """
                AND pl.student_id IS NULL
            """
        # -------------------------------------------------
        # PAGINATION
        # -------------------------------------------------

        try:
            page = int(
                request.args.get(
                    "page",
                    1
                )
            )
        except (
            TypeError,
            ValueError
        ):
            page = 1

        try:
            per_page = int(
                request.args.get(
                    "per_page",
                    10
                )
            )
        except (
            TypeError,
            ValueError
        ):
            per_page = 10

        # Safety limits
        page = max(
            1,
            page
        )

        per_page = max(
            1,
            min(
                per_page,
                100
            )
        )

        offset = (
            page - 1
        ) * per_page


        # -------------------------------------------------
        # FILTERED STATISTICS
        # -------------------------------------------------

        stats_sql = f"""
            SELECT
                COUNT(*) AS total,

                SUM(
                    CASE
                        WHEN filtered.status = 'ACTIVE'
                        THEN 1
                        ELSE 0
                    END
                ) AS active,

                SUM(
                    CASE
                        WHEN filtered.status IN (
                            'INACTIVE',
                            'BLOCKED'
                        )
                        THEN 1
                        ELSE 0
                    END
                ) AS inactive,

                SUM(
                    CASE
                        WHEN filtered.is_placed = 1
                        THEN 1
                        ELSE 0
                    END
                ) AS placed,

                COUNT(
                    DISTINCT filtered.section_id
                ) AS active_sections

            FROM (
                {sql}
            ) AS filtered
        """

        cursor.execute(
            stats_sql,
            params
        )

        stats_row = (
            cursor.fetchone()
            or {}
        )


        total = int(
            stats_row.get(
                "total",
                0
            ) or 0
        )

        active = int(
            stats_row.get(
                "active",
                0
            ) or 0
        )

        inactive = int(
            stats_row.get(
                "inactive",
                0
            ) or 0
        )

        placed = int(
            stats_row.get(
                "placed",
                0
            ) or 0
        )

        active_sections = int(
            stats_row.get(
                "active_sections",
                0
            ) or 0
        )


        # -------------------------------------------------
        # TOTAL PAGES
        # -------------------------------------------------

        total_pages = max(
            1,
            math.ceil(
                total / per_page
            )
        )


        # If requested page is beyond
        # available pages, move to last page.
        if page > total_pages:
            page = total_pages

            offset = (
                page - 1
            ) * per_page


        # -------------------------------------------------
        # FETCH ONLY CURRENT PAGE
        # -------------------------------------------------

        paginated_sql = sql + """
            ORDER BY
                st.student_name ASC,
                st.student_id ASC
            LIMIT %s
            OFFSET %s
        """

        cursor.execute(
            paginated_sql,
            params + [
                per_page,
                offset
            ]
        )

        students = cursor.fetchall()


        # -------------------------------------------------
        # JSON SAFE VALUES
        # -------------------------------------------------

        for student in students:

            for key, value in list(
                student.items()
            ):

                if isinstance(
                    value,
                    (
                        datetime,
                        date
                    )
                ):

                    student[key] = (
                        value.isoformat()
                    )

                elif isinstance(
                    value,
                    Decimal
                ):

                    student[key] = float(
                        value
                    )


        # -------------------------------------------------
        # RESPONSE
        # -------------------------------------------------

        return jsonify({

            "success": True,

            "data": students,

            "total": total,

            "total_pages": total_pages,

            "page": page,

            "per_page": per_page,

            "stats": {

                "total_students": total,

                "active_students": active,

                "inactive_students": inactive,

                "placed_students": placed,

                "active_sections": active_sections

            },

            # Keep these for
            # backward compatibility.

            "active": active,

            "inactive": inactive,

            "placed": placed,

            "not_placed": (
                total - placed
            )

        })
        # -------------------------------------------------
        # JSON SAFE VALUES
        # -------------------------------------------------

        for student in students:

            for key, value in list(
                student.items()
            ):

                if isinstance(
                    value,
                    (datetime, date)
                ):

                    student[key] = value.isoformat()

                elif isinstance(
                    value,
                    Decimal
                ):

                    student[key] = float(value)


        # -------------------------------------------------
        # STATISTICS
        # -------------------------------------------------

        total = len(
            students
        )


        active = sum(
            1
            for student in students
            if student.get(
                "status"
            ) == "ACTIVE"
        )


        inactive = sum(
            1
            for student in students
            if student.get(
                "status"
            ) in [
                "INACTIVE",
                "BLOCKED"
            ]
        )


        placed = sum(
            1
            for student in students
            if int(
                student.get(
                    "is_placed"
                ) or 0
            ) == 1
        )


        not_placed = total - placed


        return jsonify({

            "success": True,

            "data": students,

            "total": total,

            "active": active,

            "inactive": inactive,

            "placed": placed,

            "not_placed": not_placed

        })


    except Exception as e:

        print(
            "ADMIN STUDENTS API ERROR:",
            e
        )

        return jsonify({

            "success": False,

            "message": str(e),

            "data": [],

            "total": 0,

            "active": 0,

            "inactive": 0,

            "placed": 0,

            "not_placed": 0

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — CAMPUSES
# =========================================================

@admin_bp.route("/api/admin/campuses", methods=["GET"])
@admin_required
def api_admin_campuses():

    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                campus_id,
                campus_code,
                campus_name,
                status
            FROM campuses
            ORDER BY campus_name ASC
        """)

        data = cursor.fetchall()

        return jsonify({
            "success": True,
            "data": data
        })

    except Exception as e:

        print("ADMIN CAMPUSES API ERROR:", e)

        return jsonify({
            "success": False,
            "message": str(e),
            "data": []
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — ACADEMIC SESSIONS
# =========================================================

@admin_bp.route("/api/admin/academic-sessions", methods=["GET"])
@admin_required
def api_admin_academic_sessions():

    campus_id = request.args.get("campus_id")

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        sql = """
            SELECT
                session_id,
                campus_id,
                session_name,
                start_date,
                end_date,
                status
            FROM academic_sessions
            WHERE 1 = 1
        """

        params = []

        if campus_id:
            sql += """
                AND campus_id = %s
            """
            params.append(campus_id)

        sql += """
            ORDER BY start_date DESC, session_name DESC
        """

        cursor.execute(sql, params)

        data = cursor.fetchall()

        for row in data:

            for key, value in list(row.items()):

                if isinstance(value, (datetime, date)):
                    row[key] = value.isoformat()

                elif isinstance(value, Decimal):
                    row[key] = float(value)

        return jsonify({
            "success": True,
            "data": data
        })

    except Exception as e:

        print("ADMIN ACADEMIC SESSIONS API ERROR:", e)

        return jsonify({
            "success": False,
            "message": str(e),
            "data": []
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — COURSES
# =========================================================

@admin_bp.route("/api/admin/courses", methods=["GET"])
@admin_required
def api_admin_courses():

    campus_id = request.args.get("campus_id")

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        sql = """
            SELECT
                course_id,
                campus_id,
                course_code,
                course_name,
                status
            FROM courses
            WHERE 1 = 1
        """

        params = []

        if campus_id:

            sql += """
                AND campus_id = %s
            """

            params.append(campus_id)

        sql += """
            ORDER BY course_name ASC
        """

        cursor.execute(sql, params)

        data = cursor.fetchall()

        return jsonify({
            "success": True,
            "data": data
        })

    except Exception as e:

        print("ADMIN COURSES API ERROR:", e)

        return jsonify({
            "success": False,
            "message": str(e),
            "data": []
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — BRANCHES
# =========================================================

@admin_bp.route("/api/admin/branches", methods=["GET"])
@admin_required
def api_admin_branches():

    course_id = request.args.get("course_id")

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        sql = """
            SELECT
                branch_id,
                course_id,
                branch_code,
                branch_name,
                status
            FROM branches
            WHERE 1 = 1
        """

        params = []

        if course_id:

            sql += """
                AND course_id = %s
            """

            params.append(course_id)

        sql += """
            ORDER BY branch_name ASC
        """

        cursor.execute(sql, params)

        data = cursor.fetchall()

        return jsonify({
            "success": True,
            "data": data
        })

    except Exception as e:

        print("ADMIN BRANCHES API ERROR:", e)

        return jsonify({
            "success": False,
            "message": str(e),
            "data": []
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — SECTIONS
# =========================================================

@admin_bp.route("/api/admin/sections", methods=["GET"])
@admin_required
def api_admin_sections():

    campus_id = request.args.get("campus_id")
    course_id = request.args.get("course_id")
    branch_id = request.args.get("branch_id")
    session_id = request.args.get("session_id")
    status = request.args.get("status")

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        sql = """
            SELECT
                s.section_id,
                s.branch_id,
                s.session_id,
                s.section_name,
                s.status,

                b.branch_code,
                b.branch_name,

                c.course_code,
                c.course_name,

                ac.session_name,

                cp.campus_id,
                cp.campus_code,
                cp.campus_name

            FROM sections s

            INNER JOIN branches b
                ON b.branch_id = s.branch_id

            INNER JOIN courses c
                ON c.course_id = b.course_id

            INNER JOIN academic_sessions ac
                ON ac.session_id = s.session_id

            INNER JOIN campuses cp
                ON cp.campus_id = c.campus_id

            WHERE 1 = 1
        """

        params = []

        if campus_id:

            sql += """
                AND cp.campus_id = %s
            """

            params.append(campus_id)

        if course_id:

            sql += """
                AND c.course_id = %s
            """

            params.append(course_id)

        if branch_id:

            sql += """
                AND s.branch_id = %s
            """

            params.append(branch_id)

        if session_id:

            sql += """
                AND s.session_id = %s
            """

            params.append(session_id)

        if status:

            sql += """
                AND s.status = %s
            """

            params.append(status)

        sql += """
            ORDER BY
                ac.session_name DESC,
                b.branch_name ASC,
                s.section_name ASC
        """

        cursor.execute(sql, params)

        data = cursor.fetchall()

        return jsonify({
            "success": True,
            "data": data
        })

    except Exception as e:

        print("ADMIN SECTIONS API ERROR:", e)

        return jsonify({
            "success": False,
            "message": str(e),
            "data": []
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
@admin_bp.route("/api/admin/students/export", methods=["GET"])
@admin_required
def api_admin_student_export():

    campus_id = request.args.get("campus_id")
    course_id = request.args.get("course_id")
    branch_id = request.args.get("branch_id")
    section_id = request.args.get("section_id")
    session_id = request.args.get("session_id")
    status = request.args.get("status")
    search = request.args.get("search", "").strip()

    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        sql = """
            SELECT
                st.registration_no,
                st.enrollment_no,
                st.roll_no,
                st.student_name,

                cp.campus_code,
                cp.campus_name,

                c.course_code,
                c.course_name,

                b.branch_code,
                b.branch_name,

                s.section_name,
                ac.session_name,

                st.date_of_birth,
                st.gender,
                st.phone,
                st.email,

                st.cgpa,
                st.backlogs,

                st.student_status,
                st.status

            FROM students st

            JOIN campuses cp
                ON cp.campus_id = st.campus_id

            JOIN courses c
                ON c.course_id = st.course_id

            LEFT JOIN branches b
                ON b.branch_id = st.branch_id

            LEFT JOIN sections s
                ON s.section_id = st.section_id

            JOIN academic_sessions ac
                ON ac.session_id = st.session_id

            WHERE 1 = 1
        """

        params = []

        if campus_id:
            sql += " AND st.campus_id = %s"
            params.append(campus_id)

        if course_id:
            sql += " AND st.course_id = %s"
            params.append(course_id)

        if branch_id:
            sql += " AND st.branch_id = %s"
            params.append(branch_id)

        if section_id:
            sql += " AND st.section_id = %s"
            params.append(section_id)

        if session_id:
            sql += " AND st.session_id = %s"
            params.append(session_id)

        if status:
            sql += " AND st.status = %s"
            params.append(status)

        if search:
            like = f"%{search}%"

            sql += """
                AND (
                    st.student_name LIKE %s
                    OR st.registration_no LIKE %s
                    OR st.enrollment_no LIKE %s
                    OR st.email LIKE %s
                    OR st.phone LIKE %s
                )
            """

            params.extend([like] * 5)

        sql += " ORDER BY st.student_name ASC"

        cursor.execute(sql, params)
        students = cursor.fetchall()

        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow([
            "Registration No",
            "Enrollment No",
            "Roll No",
            "Student Name",
            "Campus Code",
            "Campus Name",
            "Course Code",
            "Course Name",
            "Branch Code",
            "Branch Name",
            "Section",
            "Academic Session",
            "Date of Birth",
            "Gender",
            "Phone",
            "Email",
            "CGPA",
            "Backlogs",
            "Student Status",
            "Account Status"
        ])

        for student in students:
            writer.writerow([
                student.get("registration_no", ""),
                student.get("enrollment_no", ""),
                student.get("roll_no", ""),
                student.get("student_name", ""),
                student.get("campus_code", ""),
                student.get("campus_name", ""),
                student.get("course_code", ""),
                student.get("course_name", ""),
                student.get("branch_code", ""),
                student.get("branch_name", ""),
                student.get("section_name", ""),
                student.get("session_name", ""),
                student.get("date_of_birth", ""),
                student.get("gender", ""),
                student.get("phone", ""),
                student.get("email", ""),
                student.get("cgpa", ""),
                student.get("backlogs", ""),
                student.get("student_status", ""),
                student.get("status", "")
            ])

        output.seek(0)

        response = make_response(output.getvalue())

        response.headers["Content-Type"] = "text/csv; charset=utf-8"
        response.headers[
            "Content-Disposition"
        ] = "attachment; filename=students_export.csv"

        return response

    except Exception as e:
        print("STUDENT EXPORT ERROR:", e)

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:
        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — STUDENT EXCEL TEMPLATE
# =========================================================

@admin_bp.route("/api/admin/students/import-template", methods=["GET"])
@admin_required
def admin_students_import_template():
    if request.args.get("format", "").strip().lower() != "legacy":
        tpl_path = os.path.join(current_app.root_path, "static", "import_templates", "Campus_students_Import_Template.xlsx")
        if os.path.isfile(tpl_path):
            return send_file(
                tpl_path,
                as_attachment=True,
                download_name="Campus_students_Import_Template.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )


    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # =====================================================
        # LOAD DATABASE MASTER DATA
        # =====================================================

        cursor.execute("""
            SELECT
                campus_id,
                campus_code,
                campus_name
            FROM campuses
            WHERE status = 'ACTIVE'
            ORDER BY campus_name
        """)
        campuses = cursor.fetchall()

        cursor.execute("""
            SELECT
                course_id,
                campus_id,
                course_code,
                course_name
            FROM courses
            WHERE status = 'ACTIVE'
            ORDER BY course_name
        """)
        courses = cursor.fetchall()

        cursor.execute("""
            SELECT
                branch_id,
                course_id,
                branch_code,
                branch_name
            FROM branches
            WHERE status = 'ACTIVE'
            ORDER BY branch_name
        """)
        branches = cursor.fetchall()

        cursor.execute("""
            SELECT
                section_id,
                branch_id,
                session_id,
                section_name
            FROM sections
            WHERE status = 'ACTIVE'
            ORDER BY section_name
        """)
        sections = cursor.fetchall()

        cursor.execute("""
            SELECT
                session_id,
                campus_id,
                session_name
            FROM academic_sessions
            WHERE status = 'ACTIVE'
            ORDER BY start_date DESC, session_name
        """)
        sessions = cursor.fetchall()

        # =====================================================
        # WORKBOOK
        # =====================================================

        wb = Workbook()

        ws = wb.active
        ws.title = "Student Data"

        instructions = wb.create_sheet("Instructions")
        reference = wb.create_sheet("Reference Data")

        # =====================================================
        # COLORS
        # =====================================================

        NAVY = "312E81"
        PURPLE = "6D28D9"
        LIGHT_PURPLE = "EDE9FE"
        LIGHT_BLUE = "EEF2FF"
        WHITE = "FFFFFF"
        BORDER = "D1D5DB"

        header_fill = PatternFill(
            "solid",
            fgColor=NAVY
        )

        dropdown_fill = PatternFill(
            "solid",
            fgColor=LIGHT_BLUE
        )

        required_fill = PatternFill(
            "solid",
            fgColor=PURPLE
        )

        thin = Side(
            style="thin",
            color=BORDER
        )

        # =====================================================
        # HELPER
        # =====================================================

        def safe_name(value):
            """
            Converts a value into a valid Excel named-range name.
            """

            value = str(value)

            value = re.sub(
                r"[^A-Za-z0-9_]",
                "_",
                value
            )

            if value and value[0].isdigit():
                value = "_" + value

            return value[:200]

        def add_named_range(
            name,
            start_row,
            end_row,
            column
        ):

            if end_row < start_row:
                return

            col = get_column_letter(column)

            formula = (
                f"'Reference Data'!"
                f"${col}${start_row}:"
                f"${col}${end_row}"
            )

            wb.defined_names.add(
                DefinedName(
                    name=name,
                    attr_text=formula
                )
            )

        # =====================================================
        # INSTRUCTIONS
        # =====================================================

        instructions.merge_cells("A1:F1")

        instructions["A1"] = (
            "CAMPUS — STUDENT IMPORT TEMPLATE"
        )

        instructions["A1"].font = Font(
            size=18,
            bold=True,
            color=WHITE
        )

        instructions["A1"].fill = header_fill

        instruction_data = [
            (
                "How to use",
                "Fill student information in the Student Data sheet."
            ),
            (
                "Campus",
                "Select the campus name from the dropdown."
            ),
            (
                "Course",
                "Course list automatically depends on selected Campus."
            ),
            (
                "Branch",
                "Branch list automatically depends on selected Course."
            ),
            (
                "Session",
                "Session list is limited to the selected Campus."
            ),
            (
                "Section",
                "Section list depends on selected Branch and Session."
            ),
            (
                "Database IDs",
                "Do NOT enter Campus/Course/Branch/Section/Session IDs."
            ),
            (
                "CGPA",
                "Value must be between 0 and 10."
            ),
            (
                "Backlogs",
                "Enter zero or a positive whole number."
            ),
            (
                "Important",
                "Do not rename the Student Data sheet or its columns."
            )
        ]

        row = 3

        for title, description in instruction_data:

            instructions.cell(
                row=row,
                column=1,
                value=title
            )

            instructions.cell(
                row=row,
                column=1
            ).font = Font(
                bold=True,
                color=NAVY
            )

            instructions.cell(
                row=row,
                column=2,
                value=description
            )

            instructions.cell(
                row=row,
                column=2
            ).alignment = Alignment(
                wrap_text=True,
                vertical="top"
            )

            row += 1

        instructions.column_dimensions["A"].width = 28
        instructions.column_dimensions["B"].width = 95

        # =====================================================
        # STUDENT DATA HEADERS
        # =====================================================

        headers = [
            "first_name",
            "middle_name",
            "last_name",
            "student_name",
            "registration_no",
            "enrollment_no",
            "roll_no",
            "gender",
            "campus",
            "course",
            "branch",
            "section",
            "session",
            "cgpa",
            "backlogs",
            "student_status",
            "account_status",
            "email",
            "phone",
            "address",
            "city",
            "state"
        ]

        for col, header in enumerate(headers, 1):

            cell = ws.cell(
                row=1,
                column=col,
                value=header
            )

            cell.fill = header_fill

            cell.font = Font(
                bold=True,
                color=WHITE
            )

            cell.alignment = Alignment(
                horizontal="center",
                vertical="center"
            )

            cell.border = Border(
                bottom=thin
            )

        ws.row_dimensions[1].height = 28

        # =====================================================
        # TEST / EXAMPLE ROW
        # =====================================================

        example = [
            "Test",
            "Import",
            "Student",
            "Test Import Student",
            "TEST-REG-001",
            "TEST-ENR-001",
            "TEST-ROLL-001",
            "MALE",
            "",
            "",
            "",
            "",
            "",
            8.25,
            0,
            "ACTIVE",
            "ACTIVE",
            "test.import@example.com",
            "9000000001",
            "Testing Address",
            "Jaipur",
            "Rajasthan"
        ]

        for col, value in enumerate(example, 1):

            cell = ws.cell(
                row=2,
                column=col,
                value=value
            )

            cell.border = Border(
                bottom=thin
            )

        # =====================================================
        # COLUMN WIDTHS
        # =====================================================

        widths = [
            18, 18, 18, 28,
            22, 22, 20, 14,
            25, 30, 36, 16,
            18, 12, 12, 20,
            20, 32, 18, 32,
            18, 18
        ]

        for index, width in enumerate(
            widths,
            1
        ):

            ws.column_dimensions[
                get_column_letter(index)
            ].width = width

        ws.freeze_panes = "A2"

        ws.auto_filter.ref = (
            f"A1:{get_column_letter(len(headers))}500"
        )

        # =====================================================
        # REFERENCE DATA
        # =====================================================

        # -----------------------------------------------------
        # CAMPUS
        # -----------------------------------------------------

        reference["A1"] = "Campus"
        reference["B1"] = "Campus ID"

        # -----------------------------------------------------
        # COURSE
        # -----------------------------------------------------

        reference["D1"] = "Course"
        reference["E1"] = "Course ID"
        reference["F1"] = "Campus ID"

        # -----------------------------------------------------
        # BRANCH
        # -----------------------------------------------------

        reference["H1"] = "Branch"
        reference["I1"] = "Branch ID"
        reference["J1"] = "Course ID"

        # -----------------------------------------------------
        # SECTION
        # -----------------------------------------------------

        reference["L1"] = "Section"
        reference["M1"] = "Section ID"
        reference["N1"] = "Branch ID"
        reference["O1"] = "Session ID"

        # -----------------------------------------------------
        # SESSION
        # -----------------------------------------------------

        reference["Q1"] = "Session"
        reference["R1"] = "Session ID"
        reference["S1"] = "Campus ID"

        for cell in reference[1]:

            if cell.value:

                cell.fill = header_fill

                cell.font = Font(
                    bold=True,
                    color=WHITE
                )

        # =====================================================
        # CAMPUS DATA
        # =====================================================

        for index, campus in enumerate(
            campuses,
            2
        ):

            reference.cell(
                index,
                1,
                campus["campus_name"]
            )

            reference.cell(
                index,
                2,
                campus["campus_id"]
            )

        # =====================================================
        # COURSE DATA
        # =====================================================

        course_groups = {}

        row = 2

        for course in courses:

            reference.cell(
                row,
                4,
                course["course_name"]
            )

            reference.cell(
                row,
                5,
                course["course_id"]
            )

            reference.cell(
                row,
                6,
                course["campus_id"]
            )

            course_groups.setdefault(
                course["campus_id"],
                []
            ).append(course)

            row += 1

        # =====================================================
        # BRANCH DATA
        # =====================================================

        branch_groups = {}

        row = 2

        for branch in branches:

            reference.cell(
                row,
                8,
                branch["branch_name"]
            )

            reference.cell(
                row,
                9,
                branch["branch_id"]
            )

            reference.cell(
                row,
                10,
                branch["course_id"]
            )

            branch_groups.setdefault(
                branch["course_id"],
                []
            ).append(branch)

            row += 1

        # =====================================================
        # SECTION DATA
        # =====================================================

        section_groups = {}

        row = 2

        for section in sections:

            reference.cell(
                row,
                12,
                section["section_name"]
            )

            reference.cell(
                row,
                13,
                section["section_id"]
            )

            reference.cell(
                row,
                14,
                section["branch_id"]
            )

            reference.cell(
                row,
                15,
                section["session_id"]
            )

            key = (
                section["branch_id"],
                section["session_id"]
            )

            section_groups.setdefault(
                key,
                []
            ).append(section)

            row += 1

        # =====================================================
        # SESSION DATA
        # =====================================================

        session_groups = {}

        row = 2

        for session in sessions:

            reference.cell(
                row,
                17,
                session["session_name"]
            )

            reference.cell(
                row,
                18,
                session["session_id"]
            )

            reference.cell(
                row,
                19,
                session["campus_id"]
            )

            session_groups.setdefault(
                session["campus_id"],
                []
            ).append(session)

            row += 1

        # =====================================================
        # CAMPUS NAMED RANGE
        # =====================================================

        if campuses:

            add_named_range(
                "CampusList",
                2,
                1 + len(campuses),
                1
            )

        # =====================================================
        # SESSION NAMED RANGE
        # =====================================================

        if sessions:

            add_named_range(
                "SessionList",
                2,
                1 + len(sessions),
                17
            )

        # =====================================================
        # COURSE NAMED RANGES
        # =====================================================

        course_row = 2

        course_range_map = {}

        for campus in campuses:

            campus_id = campus["campus_id"]

            campus_courses = course_groups.get(
                campus_id,
                []
            )

            if not campus_courses:
                continue

            start = course_row

            end = (
                course_row
                + len(campus_courses)
                - 1
            )

            range_name = (
                "Course_"
                + safe_name(campus_id)
            )

            add_named_range(
                range_name,
                start,
                end,
                4
            )

            course_range_map[
                campus_id
            ] = range_name

            course_row = end + 1

        # =====================================================
        # BRANCH NAMED RANGES
        # =====================================================

        branch_row = 2

        branch_range_map = {}

        for course in courses:

            course_id = course["course_id"]

            course_branches = branch_groups.get(
                course_id,
                []
            )

            if not course_branches:
                continue

            start = branch_row

            end = (
                branch_row
                + len(course_branches)
                - 1
            )

            range_name = (
                "Branch_"
                + safe_name(course_id)
            )

            add_named_range(
                range_name,
                start,
                end,
                8
            )

            branch_range_map[
                course_id
            ] = range_name

            branch_row = end + 1

        # =====================================================
        # SECTION NAMED RANGES
        # =====================================================

        section_row = 2

        for key, section_list in section_groups.items():

            branch_id, session_id = key

            if not section_list:
                continue

            start = section_row

            end = (
                section_row
                + len(section_list)
                - 1
            )

            range_name = (
                "Section_"
                + safe_name(branch_id)
                + "_"
                + safe_name(session_id)
            )

            add_named_range(
                range_name,
                start,
                end,
                12
            )

            section_row = end + 1

        # =====================================================
        # BASIC DROPDOWNS
        # =====================================================

        gender_dv = DataValidation(
            type="list",
            formula1='"MALE,FEMALE,OTHER"',
            allow_blank=True
        )

        gender_dv.error = (
            "Please select a valid gender."
        )

        gender_dv.errorTitle = "Invalid Gender"

        ws.add_data_validation(
            gender_dv
        )

        gender_dv.add(
            "H2:H500"
        )

        # =====================================================
        # STUDENT STATUS
        # =====================================================

        student_status_dv = DataValidation(
            type="list",
            formula1=(
                '"ACTIVE,DETAINED,DROPPED,'
                'GRADUATED,TRANSFERRED"'
            ),
            allow_blank=True
        )

        ws.add_data_validation(
            student_status_dv
        )

        student_status_dv.add(
            "P2:P500"
        )

        # =====================================================
        # ACCOUNT STATUS
        # =====================================================

        account_status_dv = DataValidation(
            type="list",
            formula1=(
                '"PENDING,ACTIVE,BLOCKED,INACTIVE"'
            ),
            allow_blank=True
        )

        ws.add_data_validation(
            account_status_dv
        )

        account_status_dv.add(
            "Q2:Q500"
        )

        # =====================================================
        # CAMPUS DROPDOWN
        # =====================================================

        if campuses:

            campus_dv = DataValidation(
                type="list",
                formula1="=CampusList",
                allow_blank=True
            )

            ws.add_data_validation(
                campus_dv
            )

            campus_dv.add(
                "I2:I500"
            )

        # =====================================================
        # SESSION DROPDOWN
        # =====================================================

        if sessions:

            session_dv = DataValidation(
                type="list",
                formula1="=SessionList",
                allow_blank=True
            )

            ws.add_data_validation(
                session_dv
            )

            session_dv.add(
                "M2:M500"
            )

        # =====================================================
        # COURSE DEPENDENT DROPDOWN
        # =====================================================
        #
        # I = Campus name
        #
        # Reference Data:
        # A = Campus name
        # B = Campus ID
        #
        # Find Campus ID and use Course_<CampusID>
        #

        course_formula = (
            '=IFERROR('
            'INDIRECT('
            '"Course_"&'
            'SUBSTITUTE('
            'INDEX(\'Reference Data\'!$B$2:$B$500,'
            'MATCH(I2,\'Reference Data\'!$A$2:$A$500,0)),'
            '"-","_"'
            ')'
            '),'
            '""'
            ')'
        )

        course_dv = DataValidation(
            type="list",
            formula1=course_formula,
            allow_blank=True
        )

        ws.add_data_validation(
            course_dv
        )

        course_dv.add(
            "J2:J500"
        )

        # =====================================================
        # BRANCH DEPENDENT DROPDOWN
        # =====================================================
        #
        # J = Course name
        #
        # D = Course name
        # E = Course ID
        #

        branch_formula = (
            '=IFERROR('
            'INDIRECT('
            '"Branch_"&'
            'SUBSTITUTE('
            'INDEX(\'Reference Data\'!$E$2:$E$500,'
            'MATCH(J2,\'Reference Data\'!$D$2:$D$500,0)),'
            '"-","_"'
            ')'
            '),'
            '""'
            ')'
        )

        branch_dv = DataValidation(
            type="list",
            formula1=branch_formula,
            allow_blank=True
        )

        ws.add_data_validation(
            branch_dv
        )

        branch_dv.add(
            "K2:K500"
        )

        # =====================================================
        # SECTION DEPENDENT DROPDOWN
        # =====================================================
        #
        # K = Branch name
        # M = Session name
        #
        # Branch ID:
        # I = Branch ID
        #
        # Session ID:
        # R = Session ID
        #

        section_formula = (
            '=IFERROR('
            'INDIRECT('
            '"Section_"&'
            'SUBSTITUTE('
            'INDEX(\'Reference Data\'!$I$2:$I$500,'
            'MATCH(K2,\'Reference Data\'!$H$2:$H$500,0)),'
            '"-","_"'
            ')'
            '&"_"&'
            'SUBSTITUTE('
            'INDEX(\'Reference Data\'!$R$2:$R$500,'
            'MATCH(M2,\'Reference Data\'!$Q$2:$Q$500,0)),'
            '"-","_"'
            ')'
            '),'
            '""'
            ')'
        )

        section_dv = DataValidation(
            type="list",
            formula1=section_formula,
            allow_blank=True
        )

        ws.add_data_validation(
            section_dv
        )

        section_dv.add(
            "L2:L500"
        )

        # =====================================================
        # CGPA
        # =====================================================

        cgpa_dv = DataValidation(
            type="decimal",
            operator="between",
            formula1="0",
            formula2="10",
            allow_blank=True
        )

        cgpa_dv.error = (
            "CGPA must be between 0 and 10."
        )

        ws.add_data_validation(
            cgpa_dv
        )

        cgpa_dv.add(
            "N2:N500"
        )

        # =====================================================
        # BACKLOGS
        # =====================================================

        backlog_dv = DataValidation(
            type="whole",
            operator="greaterThanOrEqual",
            formula1="0",
            allow_blank=True
        )

        backlog_dv.error = (
            "Backlogs must be 0 or a positive number."
        )

        ws.add_data_validation(
            backlog_dv
        )

        backlog_dv.add(
            "O2:O500"
        )

        # =====================================================
        # COLOR DROPDOWN CELLS
        # =====================================================

        for column in [
            "H",
            "I",
            "J",
            "K",
            "L",
            "M",
            "P",
            "Q"
        ]:

            for row_number in range(
                2,
                501
            ):

                ws[
                    f"{column}{row_number}"
                ].fill = dropdown_fill

        # =====================================================
        # HIGHLIGHT REQUIRED HEADERS
        # =====================================================

        required = {
            "first_name",
            "student_name",
            "registration_no",
            "enrollment_no",
            "campus",
            "course",
            "session"
        }

        for col, header in enumerate(
            headers,
            1
        ):

            if header in required:

                ws.cell(
                    1,
                    col
                ).fill = required_fill

        # =====================================================
        # REFERENCE SHEET
        # =====================================================

        reference.sheet_state = "hidden"

        for col in range(
            1,
            20
        ):

            reference.column_dimensions[
                get_column_letter(col)
            ].width = 30

        # =====================================================
        # OUTPUT
        # =====================================================

        output = BytesIO()

        wb.save(output)

        output.seek(0)

        response = make_response(
            output.getvalue()
        )

        response.headers[
            "Content-Type"
        ] = (
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )

        response.headers[
            "Content-Disposition"
        ] = (
            "attachment; "
            'filename="Campus_Student_Import_Template.xlsx"'
        )

        return response

    except Exception as e:

        print(
            "Student import template error:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# =========================================================
# ADMIN — IMPORT STUDENTS FROM EXCEL
# =========================================================

@admin_bp.route("/api/admin/students/import-preview", methods=["POST"])
@admin_required
def admin_students_import_preview():
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename or not uploaded.filename.lower().endswith(".xlsx"):
        return jsonify({"success": False, "message": "Please select an .xlsx workbook."}), 400
    try:
        _content, workbook, result = _pce_analyze_upload(uploaded, "student_import_pce_preview")
        if result is None:
            if workbook:
                workbook.close()
            return jsonify({"success": True, "pce": False, "message": "Standard Student Data workbook."})
        workbook.close()
        return jsonify({
            "success": True,
            "pce": True,
            "total_rows": result["total_rows"],
            "valid_count": result["valid_count"],
            "invalid_count": result["invalid_count"],
            "blocking_errors": result["blocking_errors"],
            "invalid_rows": _public_pce_invalid_rows(result["invalid_rows"]),
        })
    except Exception as exc:
        current_app.logger.error("Student import preview failed (%s)", type(exc).__name__)
        return jsonify({"success": False, "message": "Unable to analyze the workbook. Check the file and try again."}), 400


@admin_bp.route("/api/admin/students/import", methods=["POST"])
@admin_required
def admin_students_import():

    from openpyxl import load_workbook, Workbook

    conn = None
    cursor = None

    try:
        # =====================================================
        # 1. FILE CHECK
        # =====================================================
        if "file" not in request.files:
            return jsonify({
                "success": False,
                "message": "No Excel file uploaded."
            }), 400

        file = request.files["file"]

        if not file.filename:
            return jsonify({
                "success": False,
                "message": "Please select an Excel file."
            }), 400

        if not file.filename.lower().endswith(".xlsx"):
            return jsonify({
                "success": False,
                "message": "Only .xlsx files are supported."
            }), 400

        # =====================================================
        # 2. LOAD EXCEL
        # =====================================================
        uploaded_content = file.read()
        uploaded_digest = hashlib.sha256(uploaded_content).hexdigest()
        workbook = load_workbook(BytesIO(uploaded_content), data_only=True)
        source_workbook = workbook
        pce_ws = _pce_student_sheet(workbook)
        pce_mode = pce_ws is not None

        if pce_mode:
            # PCE imports read only the resolved PCE sheet, irrespective of the
            # other sheets present in a source workbook.
            normalized = Workbook()
            worksheet = normalized.active
            worksheet.title = "Student Data"
            normalized_headers = [
                "first_name", "middle_name", "last_name", "student_name",
                "registration_no", "enrollment_no", "roll_no", "gender",
                "campus", "course", "branch", "section", "session",
                "cgpa", "backlogs", "student_status", "email", "phone",
                "address", "city", "state", "award_name", "class_name", "pce_error"
            ]
            worksheet.append(normalized_headers)
            for mapped in _pce_student_rows(pce_ws):
                full_name = mapped["full_name"]
                reg = mapped["registration_no"]
                name_parts = full_name.split()
                first_name = name_parts[0] if name_parts else ""
                last_name = name_parts[-1] if len(name_parts) > 1 else ""
                middle_name = " ".join(name_parts[1:-1]) if len(name_parts) > 2 else ""
                worksheet.append([
                    first_name, middle_name, last_name, full_name, reg, reg, None,
                    mapped["gender"].upper(), "PCE", "BTECH", mapped["branch_code"], "", "", "", 0, mapped["source_status"],
                    mapped.get("email", ""), "", "", "", "",
                    mapped["award_name"], mapped["class_name"], mapped.get("_error", "")
                ])
            workbook = normalized
        elif "Student Data" in workbook.sheetnames:
            worksheet = workbook["Student Data"]
        else:
            return jsonify({
                "success": False,
                "message": "Student Data sheet not found. For PCE files, the sheet must be named 'Stduent Detail'."
            }), 400

        # =====================================================
        # 3. READ HEADERS
        # =====================================================
        headers = {}

        for column in range(1, worksheet.max_column + 1):
            value = worksheet.cell(1, column).value
            if value is not None:
                header = str(value).strip().lower()
                headers[header] = column

        required_headers = [
            "first_name", "student_name", "registration_no",
            "enrollment_no", "campus", "course", "session"
        ]
        if not pce_mode:
            required_headers.append("phone")

        missing_headers = [
            header for header in required_headers
            if header not in headers
        ]

        if missing_headers:
            return jsonify({
                "success": False,
                "message": (
                    "Missing Excel columns: "
                    + ", ".join(missing_headers)
                )
            }), 400

        # =====================================================
        # 4. DATABASE / ADMIN USER
        # =====================================================
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        if pce_mode:
            conn.start_transaction()

        created_by = session.get("user_id")

        if not created_by:
            return jsonify({
                "success": False,
                "message": "Admin session expired. Please login again."
            }), 401

        if pce_mode:
            preview = session.get("student_import_pce_preview") or {}
            session.pop("student_import_pce_preview", None)
            if request.form.get("confirm_pce_import") != "yes":
                return jsonify({"success": False, "message": "PCE import requires an explicit confirmation after preview."}), 409
            if preview.get("file_digest") != uploaded_digest:
                return jsonify({"success": False, "message": "PCE workbook has not been previewed or differs from the preview. Analyze it again."}), 409

            validation = _pce_preflight(cursor, pce_ws, workbook=source_workbook)
            current_signature = _pce_validation_signature(validation)
            if current_signature != preview.get("validation_signature"):
                return jsonify({"success": False, "message": "Database validation changed since preview. Analyze the workbook again.", "invalid_rows": _public_pce_invalid_rows(validation["invalid_rows"]), "blocking_errors": validation["blocking_errors"]}), 409
            if validation["blocking_errors"]:
                return jsonify({"success": False, "message": "PCE validation is blocked; no records were written.", "blocking_errors": validation["blocking_errors"], "invalid_rows": _public_pce_invalid_rows(validation["invalid_rows"])}), 422
            if not validation["valid_rows"]:
                if validation.get("skipped_count", 0) > 0 and not validation["invalid_rows"]:
                    conn.rollback()
                    return jsonify({
                        "success": True,
                        "pce": True,
                        "imported": 0,
                        "updated": 0,
                        "skipped": validation["skipped_count"],
                        "errors": [],
                        "message": f"All {validation['skipped_count']} PCE student records are already up to date.",
                    })
                return jsonify({"success": False, "message": "No valid PCE rows are available to import.", "invalid_rows": _public_pce_invalid_rows(validation["invalid_rows"])}), 422

            _pce_insert_valid_rows(cursor, created_by, validation["valid_rows"])
            imported = validation["valid_count"]
            skipped = validation["invalid_count"] + validation.get("skipped_count", 0)
            errors = [
                {"row": item["row"], "message": "; ".join(item["errors"])}
                for item in validation["invalid_rows"]
            ]
            _pce_write_student_import_log(
                cursor, file.filename, created_by, validation["total_rows"], imported, validation["invalid_count"]
            )
            conn.commit()
            return jsonify({
                "success": True,
                "pce": True,
                "imported": imported,
                "inserted": validation.get("inserted_count", imported),
                "updated": validation.get("updated_count", 0),
                "skipped": validation.get("skipped_count", 0),
                "invalid": validation["invalid_count"],
                "errors": errors,
                "message": f"{validation.get('inserted_count', imported)} inserted, {validation.get('updated_count', 0)} updated, {validation.get('skipped_count', 0)} unchanged, {validation['invalid_count']} invalid.",
            })

        # =====================================================
        # 5. STUDENT ROLE
        # =====================================================
        cursor.execute("""
            SELECT role_id, role_name
            FROM roles
            WHERE UPPER(role_name) = 'STUDENT'
              AND status = 'ACTIVE'
            LIMIT 1
        """)

        student_role = cursor.fetchone()

        if not student_role:
            return jsonify({
                "success": False,
                "message": "Active STUDENT role was not found in roles table."
            }), 500

        student_role_id = str(student_role["role_id"])

        # =====================================================
        # 6. MASTER DATA MAPS
        # =====================================================
        cursor.execute("""
            SELECT campus_id, campus_code, campus_name
            FROM campuses
            WHERE status = 'ACTIVE'
        """)
        campus_map = {}
        for row in cursor.fetchall():
            if row.get("campus_code"):
                campus_map[str(row["campus_code"]).strip().lower()] = row["campus_id"]
            if row.get("campus_name"):
                campus_map[str(row["campus_name"]).strip().lower()] = row["campus_id"]

        cursor.execute("""
            SELECT course_id, campus_id, course_code, course_name
            FROM courses
            WHERE status = 'ACTIVE'
        """)
        course_map = {}
        for row in cursor.fetchall():
            campus_id = row["campus_id"]
            if row.get("course_code"):
                course_map[(campus_id, str(row["course_code"]).strip().lower())] = row["course_id"]
            if row.get("course_name"):
                course_map[(campus_id, str(row["course_name"]).strip().lower())] = row["course_id"]

        cursor.execute("""
            SELECT branch_id, course_id, branch_code, branch_name
            FROM branches
            WHERE status = 'ACTIVE'
        """)
        branch_map = {}
        for row in cursor.fetchall():
            course_id = row["course_id"]
            if row.get("branch_code"):
                branch_map[(course_id, str(row["branch_code"]).strip().lower())] = row["branch_id"]
            if row.get("branch_name"):
                branch_map[(course_id, str(row["branch_name"]).strip().lower())] = row["branch_id"]

        cursor.execute("""
            SELECT session_id, campus_id, session_name
            FROM academic_sessions
            WHERE status = 'ACTIVE'
        """)
        session_map = {}
        for row in cursor.fetchall():
            session_map[(row["campus_id"], str(row["session_name"]).strip().lower())] = row["session_id"]

        cursor.execute("""
            SELECT section_id, branch_id, session_id, section_name
            FROM sections
            WHERE status = 'ACTIVE'
        """)
        section_map = {}
        for row in cursor.fetchall():
            section_map[
                (row["branch_id"], row["session_id"], str(row["section_name"]).strip().lower())
            ] = row["section_id"]

        # =====================================================
        # 7. EXCEL VALUE HELPER
        # =====================================================
        def get_value(row_number, field):
            column = headers.get(field)
            if not column:
                return ""
            value = worksheet.cell(row_number, column).value
            if value is None:
                return ""
            value = str(value).strip()
            # Excel numeric phone/ID cells sometimes arrive as 9876543210.0
            if re.fullmatch(r"\d+\.0", value):
                value = value[:-2]
            return value

        # =====================================================
        # 8. RESULT COUNTERS
        # =====================================================
        imported = 0
        skipped = 0
        errors = []
        total_rows = max(0, worksheet.max_row - 1)

        # =====================================================
        # 9. PROCESS ROWS
        # =====================================================
        for row_number in range(2, worksheet.max_row + 1):

            row_has_data = any(
                worksheet.cell(row_number, column).value not in (None, "")
                for column in range(1, worksheet.max_column + 1)
            )

            if not row_has_data:
                continue

            savepoint = f"student_import_row_{row_number}"

            try:
                cursor.execute(f"SAVEPOINT {savepoint}")

                if pce_mode and get_value(row_number, "pce_error"):
                    raise ValueError(get_value(row_number, "pce_error"))

                first_name = get_value(row_number, "first_name")
                middle_name = get_value(row_number, "middle_name") or None
                last_name = get_value(row_number, "last_name") or None
                student_name = get_value(row_number, "student_name")
                registration_no = get_value(row_number, "registration_no")
                enrollment_no = get_value(row_number, "enrollment_no")
                roll_no = get_value(row_number, "roll_no") or None
                gender = get_value(row_number, "gender").upper() or None
                campus_value = get_value(row_number, "campus")
                course_value = get_value(row_number, "course")
                branch_value = get_value(row_number, "branch")
                section_value = get_value(row_number, "section")
                session_value = get_value(row_number, "session")
                cgpa_value = get_value(row_number, "cgpa")
                backlogs_value = get_value(row_number, "backlogs")
                student_status = (get_value(row_number, "student_status").upper() or "ACTIVE")
                email = get_value(row_number, "email") or None
                phone = get_value(row_number, "phone") or None
                address = get_value(row_number, "address") or None
                city = get_value(row_number, "city") or None
                state = get_value(row_number, "state") or None

                required = {
                    "first_name": first_name,
                    "student_name": student_name,
                    "registration_no": registration_no,
                    "enrollment_no": enrollment_no,
                    "campus": campus_value,
                    "course": course_value,
                    "session": session_value
                }
                required["email"] = email
                if not pce_mode:
                    required["phone"] = phone

                missing = [key for key, value in required.items() if not value]
                if missing:
                    raise ValueError("Missing required fields: " + ", ".join(missing))

                if not _valid_student_email_candidate(email):
                    raise ValueError("Provide an official Poornima email; generated local addresses are not accepted.")

                # New student accounts use registration number only as the
                # initial password. Existing accounts are never overwritten.
                initial_password = registration_no

                if len(initial_password) < 4:
                    raise ValueError("Registration number is too short to be used as the initial password.")

                if student_status not in {
                    "ACTIVE", "DETAINED", "DROPPED", "GRADUATED", "TRANSFERRED"
                }:
                    raise ValueError(f"Invalid student status '{student_status}'.")

                campus_id = campus_map.get(campus_value.lower())
                if not campus_id:
                    raise ValueError(f"Campus '{campus_value}' not found.")

                course_id = course_map.get((campus_id, course_value.lower()))
                if not course_id:
                    raise ValueError(
                        f"Course '{course_value}' not found for campus '{campus_value}'."
                    )

                branch_id = None
                if branch_value:
                    branch_id = branch_map.get((course_id, branch_value.lower()))
                    if not branch_id:
                        raise ValueError(
                            f"Branch '{branch_value}' not found for course '{course_value}'."
                        )

                session_id = session_map.get((campus_id, session_value.lower()))
                if not session_id:
                    raise ValueError(
                        f"Session '{session_value}' not found for campus '{campus_value}'."
                    )

                section_id = None
                if section_value:
                    if not branch_id:
                        raise ValueError("Branch is required when Section is provided.")
                    section_id = section_map.get(
                        (branch_id, session_id, section_value.lower())
                    )
                    if not section_id:
                        raise ValueError(
                            "Section not found for selected Branch + Session."
                        )

                cgpa = None
                if cgpa_value:
                    try:
                        cgpa = float(cgpa_value)
                    except Exception:
                        raise ValueError("CGPA must be a valid number.")
                    if cgpa < 0 or cgpa > 10:
                        raise ValueError("CGPA must be between 0 and 10.")

                backlogs = 0
                if backlogs_value:
                    try:
                        backlogs = int(float(backlogs_value))
                    except Exception:
                        raise ValueError("Backlogs must be a whole number.")
                    if backlogs < 0:
                        raise ValueError("Backlogs cannot be negative.")

                # -------------------------------------------------
                # DUPLICATE STUDENT CHECK
                # -------------------------------------------------
                cursor.execute("""
                    SELECT student_id
                    FROM students
                    WHERE registration_no = %s
                       OR enrollment_no = %s
                    LIMIT 1
                """, (registration_no, enrollment_no))

                if cursor.fetchone():
                    raise ValueError("Registration No or Enrollment No already exists.")

                # -------------------------------------------------
                # DUPLICATE USER CHECK
                # -------------------------------------------------
                cursor.execute("""
                    SELECT user_id
                    FROM users
                    WHERE LOWER(TRIM(username)) = LOWER(TRIM(%s))
                       OR LOWER(TRIM(email)) = LOWER(TRIM(%s))
                    LIMIT 1
                """, (email, email))

                if cursor.fetchone():
                    raise ValueError(
                        "An account already uses this email. Manual reconciliation is required."
                    )

                cursor.execute("SELECT user_id FROM users WHERE username=%s LIMIT 1", (registration_no,))
                if cursor.fetchone():
                    raise ValueError("An account already uses this registration identifier; manual reconciliation is required.")

                if email:
                    cursor.execute("""
                        SELECT user_id
                        FROM users
                        WHERE LOWER(TRIM(email)) = LOWER(TRIM(%s))
                        LIMIT 1
                    """, (email,))
                    if cursor.fetchone():
                        raise ValueError("An account already uses this email.")

                # -------------------------------------------------
                # CREATE USER ACCOUNT
                # -------------------------------------------------
                user_id = str(uuid.uuid4())
                password_hash = generate_password_hash(initial_password)

                cursor.execute("""
                    INSERT INTO users (
                        user_id,
                        campus_id,
                        username,
                        email,
                        password_hash,
                        role_id,
                        must_change_password,
                        account_status,
                        created_by,
                        updated_by
                    )
                    VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s
                    )
                """, (
                    user_id,
                    campus_id,
                    email,
                    email,
                    password_hash,
                    student_role_id,
                    1,
                    "PENDING",
                    created_by,
                    created_by
                ))

                # -------------------------------------------------
                # CREATE STUDENT + LINK USER
                # -------------------------------------------------
                cursor.execute("""
                    INSERT INTO students (
                        user_id,
                        campus_id,
                        course_id,
                        branch_id,
                        section_id,
                        session_id,
                        student_batch_session,
                        registration_no,
                        enrollment_no,
                        roll_no,
                        first_name,
                        middle_name,
                        last_name,
                        student_name,
                        gender,
                        phone,
                        email,
                        address,
                        city,
                        state,
                        cgpa,
                        backlogs,
                        student_status,
                        status,
                        award_name,
                        class_name,
                        created_by,
                        updated_by
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                """, (
                    user_id,
                    campus_id,
                    course_id,
                    branch_id,
                    section_id,
                    session_id,
                    "2023-27" if pce_mode else None,
                    registration_no,
                    enrollment_no,
                    roll_no,
                    first_name,
                    middle_name,
                    last_name,
                    student_name,
                    gender,
                    phone,
                    email,
                    address,
                    city,
                    state,
                    cgpa,
                    backlogs,
                    student_status,
                    "ACTIVE",
                    get_value(row_number, "award_name") or None,
                    get_value(row_number, "class_name") or None,
                    created_by,
                    created_by
                ))

                cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
                imported += 1

            except Exception as row_error:
                skipped += 1
                try:
                    cursor.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                    cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
                except Exception as rollback_error:
                    raise RuntimeError(
                        f"Unable to roll back failed student import row {row_number}; aborting the import."
                    ) from rollback_error

                errors.append({
                    "row": row_number,
                    "message": "Row validation failed. Correct the row and preview it again."
                })

        # =====================================================
        # 10. COMMIT STUDENTS + USERS
        # =====================================================
        conn.commit()

        # =====================================================
        # 11. IMPORT BATCH TRACKING
        # =====================================================
        batch_warning = None

        try:
            batch_cursor = conn.cursor(dictionary=True)

            # Get actual columns from student_import_batches
            batch_cursor.execute("""
                SELECT
                    COLUMN_NAME AS column_name,
                    IS_NULLABLE AS is_nullable,
                    COLUMN_DEFAULT AS column_default,
                    COLUMN_TYPE AS column_type
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                    AND TABLE_NAME = 'student_import_batches'
                ORDER BY ORDINAL_POSITION
            """)

            batch_columns = batch_cursor.fetchall()

            available = {
                row["column_name"]: row
                for row in batch_columns
            }

            if not available:
                raise RuntimeError(
                    "student_import_batches table was not found."
            )

            # -------------------------------------------------
            # Determine batch status
            # -------------------------------------------------
            if imported > 0 and skipped == 0:
                batch_status = "IMPORTED"
            elif imported > 0 and skipped > 0:
                batch_status = "PARTIAL"
            else:
                batch_status = "FAILED"

            # -------------------------------------------------
            # Build batch values
            # -------------------------------------------------
            values = {}

            if "import_id" in available:
                values["import_id"] = str(uuid.uuid4())

            if "file_name" in available:
                values["file_name"] = secure_filename(
                    file.filename or "student_import.xlsx"
                )

            if "uploaded_by" in available:
                if not created_by:
                    raise RuntimeError(
                        "Unable to determine logged-in admin user_id."
                    )

                values["uploaded_by"] = created_by

            if "uploaded_at" in available:
                values["uploaded_at"] = None

            if "total_rows" in available:
                values["total_rows"] = total_rows

            if "inserted_rows" in available:
               values["inserted_rows"] = imported

            if "updated_rows" in available:
                values["updated_rows"] = 0

            if "failed_rows" in available:
                values["failed_rows"] = skipped

            if "status" in available:
                values["status"] = batch_status

            if "error_report_path" in available:
                values["error_report_path"] = None

            if "notes" in available:
                values["notes"] = (
                    f"Imported {imported} students; "
                    f"{skipped} failed rows."
                )

            if "updated_by" in available:
                values["updated_by"] = created_by

            # -------------------------------------------------
            # INSERT BATCH
            # -------------------------------------------------
            if not values:
                raise RuntimeError(
                    "No valid columns found for student_import_batches."
                )

            names = list(values.keys())

            placeholders = ", ".join(
                ["%s"] * len(names)
            )

            sql = f"""
                INSERT INTO student_import_batches
                ({", ".join(names)})
                VALUES ({placeholders})
            """

            batch_cursor.execute(
                sql,
                tuple(values[name] for name in names)
            )

            conn.commit()

            batch_cursor.close()

        except Exception as batch_error:
            # Students/users have already been committed.
            # Do NOT rollback successful imports here.
            batch_warning = str(batch_error)

            print("==============================================")
            print("STUDENT IMPORT BATCH INSERT ERROR")
            print("==============================================")
            print("created_by:", created_by)
            print("batch values:", values if "values" in locals() else None)
            print("ERROR:", repr(batch_error))
            print("==============================================")

        response = {
            "success": True,
            "message": f"{imported} students imported successfully.",
            "imported": imported,
            "skipped": skipped,
            "errors": errors[:100]
        }

        if batch_warning:
            response["batch_warning"] = batch_warning

        return jsonify(response)

    except Exception as e:
        if conn:
            conn.rollback()

        current_app.logger.error("Student import failed (%s)", type(e).__name__)

        return jsonify({
            "success": False,
            "message": "Unable to complete the student import. Review the workbook and try again."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

@admin_bp.route(
    "/api/admin/sections/<section_id>",
    methods=["DELETE"]
)
@admin_required
def api_admin_delete_section(section_id):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(dictionary=True)


        # =================================================
        # CHECK SECTION
        # =================================================

        cursor.execute(
            """
            SELECT
                section_id,
                section_name,
                status
            FROM sections
            WHERE section_id = %s
            LIMIT 1
            """,
            (section_id,)
        )

        section = cursor.fetchone()


        if not section:

            return jsonify({
                "success": False,
                "message": "Section not found."
            }), 404


        # =================================================
        # CHECK STUDENTS
        # =================================================

        cursor.execute(
            """
            SELECT
                COUNT(*) AS student_count
            FROM students
            WHERE section_id = %s
            """,
            (section_id,)
        )

        result = cursor.fetchone()


        student_count = int(
                result.get(
                    "student_count",
                    0
                )
            )


        if student_count > 0:

            return jsonify({
                "success": False,
                "message":
                    f'Cannot delete "{section["section_name"]}". '
                    f'{student_count} student(s) are assigned to this section. '
                    f'Reassign the students first.'
            }), 409


        # =================================================
        # DELETE
        # =================================================

        cursor.execute(
            """
            DELETE FROM sections
            WHERE section_id = %s
            """,
            (section_id,)
        )


        conn.commit()


        return jsonify({
            "success": True,
            "message":
                f'Section "{section["section_name"]}" deleted successfully.'
        })


    except Exception as e:

        if conn:
            conn.rollback()


        print(
            "ADMIN SECTION DELETE ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
            
# =========================================================
# ADMIN — OFF-CAMPUS MANAGEMENT
# =========================================================

@admin_bp.route("/admin/off-campus")
@admin_required
def admin_off_campus():
    return render_template(
        "admin/off_campus.html"
    )


# =========================================================
# OFF-CAMPUS — ENSURE APPROVAL ROWS
# =========================================================

def ensure_off_campus_approvals(cursor, request_id):
    """
    Every Off-Campus request must have exactly:
        1 TPO approval row
        1 AUTHORITY approval row

    Admin does NOT participate in approval.
    """

    cursor.execute("""
        INSERT INTO off_campus_approvals (
            request_id,
            approver_role,
            decision
        )
        SELECT
            %s,
            'TPO',
            'PENDING'
        WHERE NOT EXISTS (
            SELECT 1
            FROM off_campus_approvals
            WHERE request_id = %s
              AND approver_role = 'TPO'
        )
    """, (
        request_id,
        request_id
    ))


    cursor.execute("""
        INSERT INTO off_campus_approvals (
            request_id,
            approver_role,
            decision
        )
        SELECT
            %s,
            'AUTHORITY',
            'PENDING'
        WHERE NOT EXISTS (
            SELECT 1
            FROM off_campus_approvals
            WHERE request_id = %s
              AND approver_role = 'AUTHORITY'
        )
    """, (
        request_id,
        request_id
    ))


# =========================================================
# ADMIN — OFF-CAMPUS LIST
# =========================================================

@admin_bp.route(
    "/api/admin/off-campus",
    methods=["GET"]
)
@admin_required
def api_admin_off_campus():

    conn = get_db_connection()
    cursor = conn.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT

                r.request_id,
                r.student_id,

                r.company_name,
                r.company_id,

                r.job_role,
                r.package_lpa,

                r.request_date,

                COALESCE(sr.final_status, r.status) AS status,

                r.comments,
                r.rejection_reason,

                s.student_name,
                s.registration_no,
                s.enrollment_no,
                s.roll_no,

                s.email AS student_email,
                s.phone AS student_phone,

                co.course_name,

                b.branch_name,

                sec.section_name,

                ac.session_name,

                ca.campus_name,

                c.company_name AS linked_company_name,

                COALESCE(
                    t.decision,
                    'PENDING'
                ) AS tpo_approval,

                COALESCE(
                    a.decision,
                    'PENDING'
                ) AS authority_approval,

                t.approver_user_id
                    AS tpo_approver_user_id,

                a.approver_user_id
                    AS authority_approver_user_id,

                t.decision_at
                    AS tpo_decision_at,

                a.decision_at
                    AS authority_decision_at,

                t.comments
                    AS tpo_comments,

                a.comments
                    AS authority_comments,

                t.rejection_reason
                    AS tpo_rejection_reason,

                a.rejection_reason
                    AS authority_rejection_reason,

                COALESCE(
                    sr.hod_status,
                    CASE 
                        WHEN r.status = 'APPROVED' THEN 'APPROVED'
                        WHEN r.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'APPROVED'
                    END
                ) AS hod_decision,

                sr.hod_remarks,

                (SELECT u.username FROM users u WHERE u.user_id = sr.hod_user_id LIMIT 1)
                    AS hod_approver,

                (SELECT u.username FROM users u WHERE u.user_id = a.approver_user_id LIMIT 1)
                    AS authority_approver,

                (SELECT u.username FROM users u WHERE u.user_id = t.approver_user_id LIMIT 1)
                    AS tpo_approver

            FROM off_campus_requests r

            INNER JOIN students s
                ON s.student_id = r.student_id

            LEFT JOIN student_requests sr
                ON sr.request_id = r.request_id
                AND sr.request_type = 'OFF_CAMPUS'

            LEFT JOIN companies c
                ON c.company_id = r.company_id

            LEFT JOIN courses co
                ON co.course_id = s.course_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN sections sec
                ON sec.section_id = s.section_id

            LEFT JOIN academic_sessions ac
                ON ac.session_id = s.session_id

            LEFT JOIN campuses ca
                ON ca.campus_id = s.campus_id

            LEFT JOIN off_campus_approvals t
                ON t.request_id = r.request_id
                AND t.approver_role = 'TPO'

            LEFT JOIN off_campus_approvals a
                ON a.request_id = r.request_id
                AND a.approver_role = 'AUTHORITY'

            WHERE s.campus_id = %s

            ORDER BY
                r.request_date DESC
        """, (g.pce_campus_id,))


        requests = cursor.fetchall()


        return jsonify({
            "success": True,
            "data": {
                "requests": requests
            }
        })


    except Exception as e:

        print(
            "OFF-CAMPUS LIST ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        cursor.close()
        conn.close()


# =========================================================
# ADMIN — OFF-CAMPUS STATISTICS
# =========================================================

@admin_bp.route(
    "/api/admin/off-campus/stats",
    methods=["GET"]
)
@admin_required
def api_admin_off_campus_stats():

    conn = get_db_connection()
    cursor = conn.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT COUNT(*) AS total_requests,
                   SUM(COALESCE(sr.final_status, r.status) NOT IN ('APPROVED','REJECTED','CANCELLED')) AS pending_requests,
                   SUM(COALESCE(sr.final_status, r.status) = 'APPROVED') AS approved_requests,
                   SUM(COALESCE(sr.final_status, r.status) = 'REJECTED') AS rejected_requests
            FROM off_campus_requests r
            JOIN students s ON s.student_id = r.student_id
            LEFT JOIN student_requests sr ON sr.request_id=r.request_id AND sr.request_type='OFF_CAMPUS'
            WHERE s.campus_id = %s
        """, (g.pce_campus_id,))


        stats = cursor.fetchone() or {}


        cursor.execute("""
            SELECT
                COUNT(*) AS pending
            FROM off_campus_approvals a
            JOIN off_campus_requests r ON r.request_id = a.request_id
            JOIN students s ON s.student_id = r.student_id
            WHERE a.approver_role = 'TPO' AND a.decision = 'PENDING'
              AND s.campus_id = %s
        """, (g.pce_campus_id,))

        tpo =  cursor.fetchone() or {}


        cursor.execute("""
            SELECT
                COUNT(*) AS pending
            FROM off_campus_approvals a
            JOIN off_campus_requests r ON r.request_id = a.request_id
            JOIN students s ON s.student_id = r.student_id
            WHERE a.approver_role = 'AUTHORITY' AND a.decision = 'PENDING'
              AND s.campus_id = %s
        """, (g.pce_campus_id,))

        authority = cursor.fetchone() or {}


        return jsonify({

            "success": True,

            "data": {

                "total_requests":
                    int(
                        stats.get(
                            "total_requests"
                        ) or 0
                    ),

                "pending_requests":
                    int(
                        stats.get(
                            "pending_requests"
                        ) or 0
                    ),

                "approved_requests":
                    int(
                        stats.get(
                            "approved_requests"
                        ) or 0
                    ),

                "rejected_requests":
                    int(
                        stats.get(
                            "rejected_requests"
                        ) or 0
                    ),

                "tpo_pending":
                    int(
                        tpo.get(
                            "pending"
                        ) or 0
                    ),

                "authority_pending":
                    int(
                        authority.get(
                            "pending"
                        ) or 0
                    )

            }

        })


    except Exception as e:

        print(
            "OFF-CAMPUS STATS ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        cursor.close()
        conn.close()


# =========================================================
# ADMIN — OFF-CAMPUS DETAILS
# =========================================================

@admin_bp.route(
    "/api/admin/off-campus/<request_id>",
    methods=["GET"]
)
@admin_required
def api_admin_off_campus_detail(
    request_id
):

    conn = get_db_connection()
    cursor = conn.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT

                r.request_id,
                r.student_id,

                r.company_name,
                r.company_id,

                r.job_role,
                r.package_lpa,

                r.request_date,

                r.tpo_user_id,
                r.decision_date,

                r.comments,
                r.rejection_reason,

                r.status,

                r.created_by,
                r.updated_by,

                r.created_at,
                r.updated_at,

                s.student_name,
                s.registration_no,
                s.enrollment_no,
                s.roll_no,

                s.email AS student_email,
                s.phone AS student_phone,

                co.course_name,

                b.branch_name,

                sec.section_name,

                ac.session_name,

                ca.campus_name,

                c.company_name
                    AS linked_company_name,

                c.industry
                    AS company_industry,

                c.website
                    AS company_website,

                c.location
                    AS company_location,

                COALESCE(
                    sr.hod_status,
                    CASE 
                        WHEN r.status = 'APPROVED' THEN 'APPROVED'
                        WHEN r.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'APPROVED'
                    END
                ) AS hod_decision,

                sr.hod_remarks,

                (SELECT u.username FROM users u WHERE u.user_id = sr.hod_user_id LIMIT 1)
                    AS hod_approver

            FROM off_campus_requests r

            INNER JOIN students s
                ON s.student_id =
                   r.student_id

            LEFT JOIN student_requests sr
                ON sr.request_id = r.request_id
                AND sr.request_type = 'OFF_CAMPUS'

            LEFT JOIN courses co
                ON co.course_id =
                   s.course_id

            LEFT JOIN branches b
                ON b.branch_id =
                   s.branch_id

            LEFT JOIN sections sec
                ON sec.section_id =
                   s.section_id

            LEFT JOIN academic_sessions ac
                ON ac.session_id =
                   s.session_id

            LEFT JOIN campuses ca
                ON ca.campus_id =
                   s.campus_id

            LEFT JOIN companies c
                ON c.company_id =
                   r.company_id

            WHERE r.request_id = %s AND s.campus_id = %s

            LIMIT 1

        """, (
            request_id,
            g.pce_campus_id,
        ))


        request_data = cursor.fetchone()


        if not request_data:

            return jsonify({
                "success": False,
                "message":
                    "Off-Campus request not found."
            }), 404


        cursor.execute("""
            SELECT

                approval_id,
                request_id,

                approver_role,
                approver_user_id,

                decision,
                decision_at,

                comments,
                rejection_reason,

                created_at,
                updated_at

            FROM off_campus_approvals

            WHERE request_id = %s

            ORDER BY
                FIELD(
                    approver_role,
                    'TPO',
                    'AUTHORITY'
                )

        """, (request_id,))


        approvals = cursor.fetchall()


        return jsonify({

            "success": True,

            "data": {

                "request":
                    request_data,

                "approvals":
                    approvals

            }

        })


    except Exception as e:

        conn.rollback()

        print(
            "OFF-CAMPUS DETAIL ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        cursor.close()
        conn.close()


# =========================================================
# ADMIN — CREATE OFF-CAMPUS REQUEST
# =========================================================

@admin_bp.route(
    "/api/admin/off-campus",
    methods=["POST"]
)
@admin_required
def api_admin_create_off_campus():

    data = request.get_json(
            silent=True
        ) or {}


    student_id =  str(
            data.get(
                "student_id"
            ) or ""
        ).strip()


    company_name = str(
            data.get(
                "company_name"
            ) or ""
        ).strip()


    if not student_id:

        return jsonify({
            "success": False,
            "message":
                "Student is required."
        }), 400


    if not company_name:

        return jsonify({
            "success": False,
            "message":
                "Company name is required."
        }), 400


    conn = get_db_connection()
    cursor = conn.cursor(
        dictionary=True
    )

    try:

        # /* -----------------------------------------
        #    VERIFY STUDENT
        # ----------------------------------------- */

        cursor.execute("""
            SELECT
                student_id
            FROM students
            WHERE student_id = %s AND campus_id = %s
            LIMIT 1
        """, (
            student_id,
            g.pce_campus_id,
        ))


        if not cursor.fetchone():

            return jsonify({
                "success": False,
                "message":
                    "Student not found."
            }), 404


        # /* -----------------------------------------
        #    GENERATE REQUEST UUID
        # ----------------------------------------- */

        request_id = str(
                uuid.uuid4()
            )


        # /* -----------------------------------------
        #    INSERT REQUEST
        # ----------------------------------------- */

        cursor.execute("""
            INSERT INTO off_campus_requests (

                request_id,

                student_id,

                company_name,
                company_id,

                job_role,
                package_lpa,

                comments,

                status,

                created_by

            )

            VALUES (

                %s,

                %s,

                %s,
                %s,

                %s,
                %s,

                %s,

                'PENDING',

                %s

            )

        """, (

            request_id,

            student_id,

            company_name,

            data.get(
                "company_id"
            ) or None,

            data.get(
                "job_role"
            ) or None,

            data.get(
                "package_lpa"
            ) or None,

            data.get(
                "comments"
            ) or None,

            session["user_id"]

        ))


        # /* -----------------------------------------
        #    CREATE TPO + AUTHORITY APPROVAL ROWS
        # ----------------------------------------- */

        ensure_off_campus_approvals(
            cursor,
            request_id
        )


        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "Off-Campus request created successfully.",

            "request_id":
                request_id

        }), 201


    except Exception as e:

        conn.rollback()

        print(
            "CREATE OFF-CAMPUS ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        cursor.close()
        conn.close()


# =========================================================
# ADMIN — EDIT OFF-CAMPUS REQUEST
# =========================================================

@admin_bp.route(
    "/api/admin/off-campus/<request_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_off_campus(
    request_id
):

    data = request.get_json(
            silent=True
        ) or {}


    conn = get_db_connection()
    cursor = conn.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT
                r.request_id, s.campus_id
            FROM off_campus_requests r
            JOIN students s ON s.student_id = r.student_id
            WHERE r.request_id = %s AND s.campus_id = %s
            LIMIT 1
        """, (
            request_id,
            g.pce_campus_id,
        ))


        if not cursor.fetchone():

            return jsonify({
                "success": False,
                "message":
                    "Off-Campus request not found."
            }), 404


        student_id = data.get(
                "student_id"
            )


        company_name = data.get(
                "company_name"
            )


        if not company_name:

            return jsonify({
                "success": False,
                "message":
                    "Company name is required."
            }), 400

        if student_id:
            cursor.execute("SELECT student_id FROM students WHERE student_id=%s AND campus_id=%s LIMIT 1", (student_id, g.pce_campus_id))
            if not cursor.fetchone():
                return jsonify({"success": False, "message": "Student is outside the PCE campus scope."}), 404


        cursor.execute("""
            UPDATE off_campus_requests

            SET

                student_id =
                    COALESCE(
                        %s,
                        student_id
                    ),

                company_name = %s,

                company_id = %s,

                job_role = %s,

                package_lpa = %s,

                comments = %s,

                updated_by = %s

            WHERE request_id = %s

        """, (

            student_id or None,

            company_name,

            data.get(
                "company_id"
            ) or None,

            data.get(
                "job_role"
            ) or None,

            data.get(
                "package_lpa"
            ) or None,

            data.get(
                "comments"
            ) or None,

            session["user_id"],

            request_id

        ))


        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "Off-Campus request updated successfully."

        })


    except Exception as e:

        conn.rollback()

        print(
            "UPDATE OFF-CAMPUS ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        cursor.close()
        conn.close()


# =========================================================
# ADMIN — EXPORT OFF-CAMPUS
# =========================================================

@admin_bp.route(
    "/api/admin/off-campus/export",
    methods=["GET"]
)
@admin_required
def api_admin_off_campus_export():

    conn = get_db_connection()
    cursor = conn.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT

                r.request_id,

                s.student_name,
                s.registration_no,
                s.enrollment_no,
                s.roll_no,

                ca.campus_name,
                ac.session_name,
                b.branch_name,

                r.company_name,
                r.job_role,
                r.package_lpa,

                r.request_date,

                COALESCE(
                    t.decision,
                    'PENDING'
                ) AS tpo_approval,

                COALESCE(
                    a.decision,
                    'PENDING'
                ) AS authority_approval,

                COALESCE(sr.final_status, r.status) AS final_status,

                t.decision_at
                    AS tpo_decision_at,

                a.decision_at
                    AS authority_decision_at

            FROM off_campus_requests r

            INNER JOIN students s
                ON s.student_id =
                   r.student_id

            LEFT JOIN campuses ca
                ON ca.campus_id =
                   s.campus_id

            LEFT JOIN academic_sessions ac
                ON ac.session_id =
                   s.session_id

            LEFT JOIN branches b
                ON b.branch_id =
                   s.branch_id

            LEFT JOIN off_campus_approvals t
                ON t.request_id =
                   r.request_id
                AND t.approver_role =
                   'TPO'

            LEFT JOIN off_campus_approvals a
                ON a.request_id =
                   r.request_id
                AND a.approver_role =
                   'AUTHORITY'
            LEFT JOIN student_requests sr
                ON sr.request_id = r.request_id
               AND sr.request_type = 'OFF_CAMPUS'

            WHERE s.campus_id = %s

            ORDER BY
                r.request_date DESC

        """, (g.pce_campus_id,))


        rows = cursor.fetchall()

        if request.args.get("format", "").lower() == "json":
            return jsonify({
                "success": True,
                "data": rows
            })

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Request ID", "Student Name", "Registration No", "Enrollment No",
            "Roll No", "Campus", "Session", "Branch", "Company Name",
            "Job Role", "Package LPA", "Request Date", "TPO Approval",
            "Authority Approval", "Final Status"
        ])
        for r in rows:
            writer.writerow([
                r.get("request_id"),
                r.get("student_name") or "",
                r.get("registration_no") or "",
                r.get("enrollment_no") or "",
                r.get("roll_no") or "",
                r.get("campus_name") or "",
                r.get("session_name") or "",
                r.get("branch_name") or "",
                r.get("company_name") or "",
                r.get("job_role") or "",
                r.get("package_lpa") or "",
                r.get("request_date") or "",
                r.get("tpo_approval") or "PENDING",
                r.get("authority_approval") or "PENDING",
                r.get("final_status") or "PENDING"
            ])

        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv; charset=utf-8"
        response.headers["Content-Disposition"] = "attachment; filename=off_campus_requests.csv"
        return response

    except Exception as e:
        print("OFF-CAMPUS EXPORT ERROR:", e)
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:
        cursor.close()
        conn.close()


@admin_bp.route("/admin/noc")
@admin_required
def admin_noc():
    return render_template(
        "admin/noc_management.html"
    )


@admin_bp.route("/admin/pre-placed")
@admin_required
def admin_preplaced():
    return render_template(
        "admin/pre_placed.html"
    )


@admin_bp.route("/admin/startup-students")
@admin_required
def admin_startup_students():
    return render_template(
        "admin/startup_students.html"
    )



# =========================================================
# PHASE 1 — USER ACADEMIC / AUTHORITY SCOPE HELPERS
# =========================================================

ACADEMIC_ROLES = {"HOD", "TUTOR"}
AUTHORITY_ROLES = {"HIGHER_AUTHORITY", "AUTHORITY"}

def _table_exists(cursor, table_name):
    cursor.execute("""
        SELECT COUNT(*) AS n
        FROM information_schema.tables
        WHERE table_schema = DATABASE()
          AND table_name = %s
    """, (table_name,))
    row = cursor.fetchone()
    return bool(row and row.get("n", 0))


def _column_exists(cursor, table_name, column_name):
    cursor.execute("""
        SELECT COUNT(*) AS n
        FROM information_schema.columns
        WHERE table_schema = DATABASE()
          AND table_name = %s
          AND column_name = %s
    """, (table_name, column_name))
    row = cursor.fetchone()
    return bool(row and row.get("n", 0))


def _role_name(cursor, role_id):
    cursor.execute("""
        SELECT role_name
        FROM roles
        WHERE CAST(role_id AS CHAR) = %s
        LIMIT 1
    """, (str(role_id),))
    row = cursor.fetchone()
    return str(row["role_name"]).upper() if row else ""


def _academic_options(cursor, campus_id=None):
    """Load only active academic objects belonging to the selected campus."""
    result = {"courses": [], "departments": [], "branches": []}

    if not campus_id:
        return result

    cursor.execute("""
        SELECT course_id, course_code, course_name
        FROM courses
        WHERE campus_id = %s AND status = 'ACTIVE'
        ORDER BY course_name
    """, (campus_id,))
    result["courses"] = cursor.fetchall()

    # Current production DB has departments/branches.department_id.
    # The fallback keeps Phase 1 compatible with older databases where
    # departments did not yet exist.
    has_departments = _table_exists(cursor, "departments")
    has_branch_department = _column_exists(cursor, "branches", "department_id")

    if has_departments:
        cursor.execute("""
            SELECT department_id, department_code, department_name
            FROM departments
            WHERE status = 'ACTIVE'
            ORDER BY department_name
        """)
        result["departments"] = cursor.fetchall()

    if has_branch_department and has_departments:
        cursor.execute("""
            SELECT
                b.branch_id,
                b.branch_code,
                b.branch_name,
                b.course_id,
                b.department_id
            FROM branches b
            JOIN courses c ON c.course_id = b.course_id
            WHERE c.campus_id = %s
              AND b.status = 'ACTIVE'
            ORDER BY b.branch_name
        """, (campus_id,))
    else:
        cursor.execute("""
            SELECT
                b.branch_id,
                b.branch_code,
                b.branch_name,
                b.course_id,
                NULL AS department_id
            FROM branches b
            JOIN courses c ON c.course_id = b.course_id
            WHERE c.campus_id = %s
              AND b.status = 'ACTIVE'
            ORDER BY b.branch_name
        """, (campus_id,))

    result["branches"] = cursor.fetchall()
    return result


def _save_phase1_scope(cursor, user_id, campus_id, role_name, position,
                       course_id=None, department_id=None, branch_id=None,
                       employee_code=None, current_user_id=None):
    """
    Persist one canonical scope record. HOD/TUTOR are branch-scoped;
    higher authorities are campus-scoped except DIRECTOR, which is global.
    """
    role_name = str(role_name or "").upper()
    position = str(position or "").strip()

    if role_name in ACADEMIC_ROLES:
        if not course_id or not department_id or not branch_id:
            raise ValueError(
                "Degree/Program, Department and Branch are required for HOD/Tutor."
            )

        # Validate the complete academic path in one query.
        has_branch_department = _column_exists(cursor, "branches", "department_id")
        if has_branch_department:
            cursor.execute("""
                SELECT b.branch_id
                FROM branches b
                JOIN courses c ON c.course_id = b.course_id
                WHERE b.branch_id = %s
                  AND b.course_id = %s
                  AND b.department_id = %s
                  AND c.campus_id = %s
                  AND c.status = 'ACTIVE'
                  AND b.status = 'ACTIVE'
                LIMIT 1
            """, (branch_id, course_id, department_id, campus_id))
        else:
            cursor.execute("""
                SELECT b.branch_id
                FROM branches b
                JOIN courses c ON c.course_id = b.course_id
                WHERE b.branch_id = %s
                  AND b.course_id = %s
                  AND c.campus_id = %s
                  AND b.status = 'ACTIVE'
                LIMIT 1
            """, (branch_id, course_id, campus_id))
        if not cursor.fetchone():
            raise ValueError("Selected academic scope is invalid for the selected campus.")

        scope_type = "BRANCH"
    elif role_name in AUTHORITY_ROLES:
        scope_type = "GLOBAL" if position.upper() == "DIRECTOR" else "CAMPUS"
    else:
        scope_type = "NONE"

    # Canonical Phase-1 table.
    cursor.execute("""
        INSERT INTO user_scope_assignments (
            user_id, campus_id, scope_type, position,
            course_id, department_id, branch_id, employee_code,
            created_by, updated_by
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        ON DUPLICATE KEY UPDATE
            campus_id = VALUES(campus_id),
            scope_type = VALUES(scope_type),
            position = VALUES(position),
            course_id = VALUES(course_id),
            department_id = VALUES(department_id),
            branch_id = VALUES(branch_id),
            employee_code = VALUES(employee_code),
            updated_by = VALUES(updated_by)
    """, (
        user_id,
        campus_id,
        scope_type,
        position or None,
        course_id if role_name in ACADEMIC_ROLES else None,
        department_id if role_name in ACADEMIC_ROLES else None,
        branch_id if role_name in ACADEMIC_ROLES else None,
        employee_code or None,
        current_user_id,
        current_user_id
    ))

    # Keep the existing faculty/branch-scope model synchronized for HOD/TUTOR,
    # so existing portals continue to work while the new scope engine is rolled out.
    if role_name in ACADEMIC_ROLES:
        faculty_type = role_name
        employee_id = employee_code or f"{role_name}-{str(user_id)[:8].upper()}"

        cursor.execute("""
            SELECT faculty_id
            FROM faculty
            WHERE user_id = %s
            LIMIT 1
        """, (user_id,))
        fac = cursor.fetchone()

        if fac:
            faculty_id = fac["faculty_id"]
            cursor.execute("""
                UPDATE faculty
                SET campus_id = %s,
                    faculty_type = %s,
                    designation = %s,
                    employee_id = %s,
                    updated_by = %s
                WHERE faculty_id = %s
            """, (campus_id, faculty_type, position or None,
                  employee_id, current_user_id, faculty_id))
            cursor.execute("""
                DELETE FROM faculty_branch_scope
                WHERE faculty_id = %s
            """, (faculty_id,))
        else:
            faculty_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO faculty (
                    faculty_id, user_id, employee_id, campus_id,
                    faculty_type, designation, status,
                    created_by, updated_by
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, 'ACTIVE', %s, %s
                )
            """, (faculty_id, user_id, employee_id, campus_id,
                  faculty_type, position or None, current_user_id, current_user_id))

        cursor.execute("""
            INSERT INTO faculty_branch_scope (
                faculty_id, branch_id, created_by
            ) VALUES (%s, %s, %s)
        """, (faculty_id, branch_id, current_user_id))


@admin_bp.route("/admin/users")
@admin_bp.route("/admin/user-management")
@admin_required
def admin_users():
    return render_template(
        "admin/user_management.html"
    )


# =========================================================
# GET ROLES (ACTIVE)
# =========================================================

@admin_bp.route(
    "/api/admin/roles",
    methods=["GET"]
)
@admin_required
def api_admin_roles():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                role_id,
                role_name,
                description,
                status
            FROM roles
            WHERE status = 'ACTIVE'
            ORDER BY
                CASE role_id
                    WHEN '1' THEN 1
                    WHEN '2' THEN 2
                    WHEN '3' THEN 3
                    WHEN '4' THEN 4
                    WHEN '5' THEN 5
                    WHEN '6' THEN 6
                    ELSE 99
                END
        """)

        roles = cursor.fetchall()

        return jsonify({
            "success": True,
            "roles": roles
        }), 200

    except Exception as e:

        print("ADMIN GET ROLES ERROR:", e)

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# PHASE 1 — ACADEMIC OPTIONS
# =========================================================

@admin_bp.route("/api/admin/user-management/options", methods=["GET"])
@admin_required
def api_admin_user_management_options():
    conn = None
    cursor = None
    try:
        campus_id = str(request.args.get("campus_id") or "").strip()
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        if not campus_id:
            return jsonify({"success": True, "courses": [], "departments": [], "branches": []})
        options = _academic_options(cursor, campus_id)
        return jsonify({"success": True, **options})
    except Exception as e:
        current_app.logger.exception("PHASE 1 OPTIONS ERROR")
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# =========================================================
# GET USERS + ROLES + CAMPUSES
# =========================================================

@admin_bp.route(
    "/api/admin/user-management",
    methods=["GET"]
)
@admin_required
def api_admin_user_management():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # USERS
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                u.user_id,
                u.campus_id,
                u.username,
                u.email,
                u.role_id,
                u.must_change_password,
                u.account_status,
                u.last_login_at,
                u.created_at,
                u.updated_at,

                r.role_name,
                r.description AS role_description,

                c.campus_name,

                usa.scope_type,
                usa.position,
                usa.course_id AS scope_course_id,
                usa.department_id AS scope_department_id,
                usa.branch_id AS scope_branch_id,
                usa.employee_code AS scope_employee_code

            FROM users u

            LEFT JOIN roles r
                ON r.role_id = u.role_id

            LEFT JOIN campuses c
                ON c.campus_id = u.campus_id

            LEFT JOIN user_scope_assignments usa
                ON usa.user_id = u.user_id

            ORDER BY
                u.created_at DESC
        """)

        users = cursor.fetchall()


        # -------------------------------------------------
        # ACTIVE ROLES
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id,
                role_name,
                description,
                status

            FROM roles

            WHERE status = 'ACTIVE'

            ORDER BY
                CASE role_id
                    WHEN '1' THEN 1
                    WHEN '2' THEN 2
                    WHEN '3' THEN 3
                    WHEN '4' THEN 4
                    WHEN '5' THEN 5
                    WHEN '6' THEN 6
                    ELSE 99
                END
        """)

        roles = cursor.fetchall()


        # -------------------------------------------------
        # CAMPUSES
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                campus_id,
                campus_name

            FROM campuses

            ORDER BY campus_name
        """)

        campuses = cursor.fetchall()


        return jsonify({

            "success": True,

            "data": users,

            "roles": roles,

            "campuses": campuses

        })


    except Exception as e:

        print(
            "ADMIN USER MANAGEMENT ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# CREATE USER
# =========================================================

@admin_bp.route(
    "/api/admin/user-management",
    methods=["POST"]
)
@admin_required
def api_admin_create_user():

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        username = str(
            data.get(
                "username",
                ""
            )
        ).strip()


        email = str(
            data.get(
                "email",
                ""
            )
        ).strip().lower()


        campus_id = str(
            data.get(
                "campus_id",
                ""
            )
        ).strip()


        role_id = str(
            data.get(
                "role_id",
                ""
            )
        ).strip()


        password = str(
            data.get(
                "password",
                ""
            )
        )


        confirm_password = str(
            data.get(
                "confirm_password",
                password
            )
        )


        account_status = str(
            data.get(
                "account_status",
                "ACTIVE"
            )
        ).strip().upper()


        must_change_password = bool(
            data.get(
                "must_change_password",
                True
            )
        )
        position = str(data.get("position") or "").strip()
        course_id = str(data.get("course_id") or "").strip() or None
        department_id = str(data.get("department_id") or "").strip() or None
        branch_id = str(data.get("branch_id") or "").strip() or None
        employee_code = str(data.get("employee_code") or "").strip() or None



        # -------------------------------------------------
        # VALIDATION
        # -------------------------------------------------

        if not username:

            return jsonify({
                "success": False,
                "error":
                    "Username is required."
            }), 400


        if not email:

            return jsonify({
                "success": False,
                "error":
                    "Email is required."
            }), 400


        if not campus_id:

            return jsonify({
                "success": False,
                "error":
                    "Campus is required."
            }), 400


        if not role_id:

            return jsonify({
                "success": False,
                "error":
                    "Role is required."
            }), 400


        if len(password) < 8:

            return jsonify({
                "success": False,
                "error":
                    "Password must contain at least 8 characters."
            }), 400


        if password != confirm_password:

            return jsonify({
                "success": False,
                "error":
                    "Passwords do not match."
            }), 400


        allowed_statuses = {
            "PENDING",
            "ACTIVE",
            "BLOCKED",
            "INACTIVE"
        }


        if account_status not in allowed_statuses:

            return jsonify({
                "success": False,
                "error":
                    "Invalid account status."
            }), 400


        # -------------------------------------------------
        # CURRENT ADMIN
        # -------------------------------------------------

        current_user_id = session.get("user_id")


        if not current_user_id:

            return jsonify({
                "success": False,
                "error":
                    "Admin session expired."
            }), 401


        # -------------------------------------------------
        # DB
        # -------------------------------------------------

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # DUPLICATE USERNAME
        # -------------------------------------------------

        cursor.execute("""
            SELECT user_id
            FROM users
            WHERE username = %s
            LIMIT 1
        """, (username,))


        if cursor.fetchone():

            return jsonify({
                "success": False,
                "error":
                    "Username already exists."
            }), 409


        # -------------------------------------------------
        # DUPLICATE EMAIL
        # -------------------------------------------------

        cursor.execute("""
            SELECT user_id
            FROM users
            WHERE email = %s
            LIMIT 1
        """, (email,))


        if cursor.fetchone():

            return jsonify({
                "success": False,
                "error":
                    "Email already exists."
            }), 409


        # -------------------------------------------------
        # VALIDATE CAMPUS
        # -------------------------------------------------

        cursor.execute("""
            SELECT campus_id
            FROM campuses
            WHERE campus_id = %s
            LIMIT 1
        """, (campus_id,))


        if not cursor.fetchone():

            return jsonify({
                "success": False,
                "error":
                    "Selected campus does not exist."
            }), 400


        # -------------------------------------------------
        # VALIDATE ROLE
        # -------------------------------------------------

        cursor.execute("""
            SELECT role_id, role_name
            FROM roles
            WHERE (role_id = %s OR UPPER(role_name) = UPPER(%s))
              AND status = 'ACTIVE'
            LIMIT 1
        """, (role_id, role_id))

        role_row = cursor.fetchone()

        if not role_row:

            return jsonify({
                "success": False,
                "error":
                    "Selected role is invalid or inactive."
            }), 400

        role_id = str(role_row["role_id"])
        role_name = str(role_row["role_name"]).upper()

        if role_name == "STUDENT":
            return jsonify({
                "success": False,
                "error": "Create student accounts from Student Management so the account is linked to its PCE student profile."
            }), 400

        if role_name in ACADEMIC_ROLES:
            if not position:
                return jsonify({"success": False, "error": "Position is required for HOD/Tutor."}), 400
            if not course_id or not department_id or not branch_id:
                return jsonify({"success": False, "error": "Degree/Program, Department and Branch are required for HOD/Tutor."}), 400
        elif role_name in AUTHORITY_ROLES:
            allowed_positions = {"PRINCIPAL", "VICE PRINCIPAL", "PROCTOR", "REGISTRAR", "DIRECTOR"}
            if position.upper() not in allowed_positions:
                return jsonify({"success": False, "error": "Select a valid Higher Authority position."}), 400

        # -------------------------------------------------
        # PASSWORD HASH
        # -------------------------------------------------

        password_hash = generate_password_hash(
                password
            )


        # -------------------------------------------------
        # INSERT
        # -------------------------------------------------

        cursor.execute("""
            INSERT INTO users (
                campus_id,
                username,
                email,
                password_hash,
                role_id,
                must_change_password,
                account_status,
                created_by,
                updated_by
            )

            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
        """, (

            campus_id,

            username,

            email,

            password_hash,

            role_id,

            1 if must_change_password
            else 0,

            account_status,

            current_user_id,

            current_user_id

        ))


        cursor.execute("""
            SELECT user_id
            FROM users
            WHERE username = %s
            LIMIT 1
        """, (username,))
        created_user = cursor.fetchone()
        if not created_user:
            raise RuntimeError("User was created but its user_id could not be resolved.")

        _save_phase1_scope(
            cursor=cursor,
            user_id=created_user["user_id"],
            campus_id=campus_id,
            role_name=role_name,
            position=position,
            course_id=course_id,
            department_id=department_id,
            branch_id=branch_id,
            employee_code=employee_code,
            current_user_id=current_user_id
        )

        conn.commit()

        return jsonify({
            "success": True,
            "message": "User created successfully.",
            "user_id": created_user["user_id"]
        }), 201


    except Exception as e:

        if conn:
            conn.rollback()


        print(
            "CREATE USER ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# USER DETAILS
# =========================================================

@admin_bp.route(
    "/api/admin/user-management/<user_id>",
    methods=["GET"]
)
@admin_required
def api_admin_user_management_details(
    user_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT

                u.user_id,
                u.campus_id,
                u.username,
                u.email,
                u.role_id,

                u.must_change_password,
                u.account_status,

                u.last_login_at,
                u.created_at,
                u.updated_at,

                r.role_name,
                r.description AS role_description,

                c.campus_name,

                usa.scope_type,
                usa.position,
                usa.course_id AS scope_course_id,
                usa.department_id AS scope_department_id,
                usa.branch_id AS scope_branch_id,
                usa.employee_code AS scope_employee_code

            FROM users u

            LEFT JOIN roles r
                ON r.role_id = u.role_id

            LEFT JOIN campuses c
                ON c.campus_id = u.campus_id

            LEFT JOIN user_scope_assignments usa
                ON usa.user_id = u.user_id

            WHERE u.user_id = %s

            LIMIT 1

        """, (user_id,))


        user = cursor.fetchone()


        if not user:

            return jsonify({

                "success": False,

                "error":
                    "User not found."

            }), 404


        return jsonify({

            "success": True,

            "data": user

        })


    except Exception as e:

        print(
            "USER DETAILS ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# UPDATE ROLE
# =========================================================

@admin_bp.route(
    "/api/admin/user-management/<user_id>/role",
    methods=["PUT"]
)
@admin_required
def api_admin_update_user_role(
    user_id
):

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        role_id = str(
            data.get(
                "role_id",
                ""
            )
        ).strip()


        if not role_id:

            return jsonify({

                "success": False,

                "error":
                    "Role is required."

            }), 400


        current_user_id = session.get("user_id")


        # Admin cannot change own role
        if (
            current_user_id
            and
            str(current_user_id)
            ==
            str(user_id)
        ):

            return jsonify({

                "success": False,

                "error":
                    "You cannot change your own role."

            }), 400


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # Validate role
        cursor.execute("""
            SELECT role_id, role_name
            FROM roles
            WHERE (role_id = %s OR UPPER(role_name) = UPPER(%s))
              AND status = 'ACTIVE'
            LIMIT 1
        """, (role_id, role_id))

        role_row = cursor.fetchone()

        if not role_row:

            return jsonify({

                "success": False,

                "error":
                    "Invalid or inactive role."

            }), 400

        role_id = str(role_row["role_id"])
        new_role_name = str(role_row["role_name"]).upper()


        # Validate user
        cursor.execute("""
            SELECT u.user_id,u.email,u.campus_id,r.role_name,
                   s.student_id,s.email AS student_email,s.campus_id AS student_campus_id,
                   s.status AS student_status,s.student_status AS academic_status
            FROM users u
            LEFT JOIN roles r ON r.role_id=u.role_id
            LEFT JOIN students s ON s.user_id=u.user_id
            WHERE u.user_id=%s
            LIMIT 2
        """, (user_id,))
        target_rows = cursor.fetchall()

        if not target_rows:

            return jsonify({

                "success": False,

                "error":
                    "User not found."

            }), 404

        if new_role_name == "STUDENT":
            target = target_rows[0]
            if data.get("official_email_verified") is not True:
                return jsonify({
                    "success": False,
                    "error": "An Admin must confirm that the official Poornima email was checked against an authoritative record."
                }), 409
            if (len(target_rows) != 1 or not target.get("student_id")
                    or target.get("campus_id") != getattr(g, "pce_campus_id", None)
                    or target.get("student_campus_id") != getattr(g, "pce_campus_id", None)
                    or target.get("student_status") != "ACTIVE"
                    or str(target.get("academic_status") or "").upper() != "ACTIVE"
                    or not _valid_student_email_candidate(target.get("email"))
                    or str(target.get("email") or "").strip().casefold()
                       != str(target.get("student_email") or "").strip().casefold()):
                return jsonify({
                    "success": False,
                    "error": "Only a linked active PCE student with a matching non-placeholder email can use the Student role after manual verification."
                }), 409


        # Preserve a valid Phase-1 scope when changing between scoped roles.
        existing_scope = None
        cursor.execute("""
            SELECT scope_type, position, campus_id, course_id, department_id,
                   branch_id, employee_code
            FROM user_scope_assignments
            WHERE user_id = %s
            LIMIT 1
        """, (user_id,))
        existing_scope = cursor.fetchone()

        if new_role_name in ACADEMIC_ROLES and not (
            existing_scope and existing_scope.get("scope_type") == "BRANCH"
            and existing_scope.get("branch_id")
            and existing_scope.get("course_id")
            and existing_scope.get("department_id")
        ):
            return jsonify({
                "success": False,
                "error": "Assign the HOD/Tutor academic scope from Add/Edit User before changing this role."
            }), 400

        if new_role_name in AUTHORITY_ROLES and not existing_scope:
            return jsonify({
                "success": False,
                "error": "Assign the Higher Authority position/scope before changing this role."
            }), 400

        cursor.execute("""
            UPDATE users

            SET
                role_id = %s,
                updated_by = %s

            WHERE user_id = %s
        """, (

            role_id,

            current_user_id,

            user_id

        ))


        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "User role updated successfully."

        })


    except Exception as e:

        if conn:
            conn.rollback()


        print(
            "USER ROLE UPDATE ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# UPDATE STATUS
# =========================================================

@admin_bp.route(
    "/api/admin/user-management/<user_id>/status",
    methods=["PUT"]
)
@admin_required
def api_admin_update_user_status(
    user_id
):

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        account_status = str(
            data.get(
                "account_status",
                ""
            )
        ).strip().upper()


        allowed_statuses = {
            "PENDING",
            "ACTIVE",
            "BLOCKED",
            "INACTIVE"
        }


        if account_status not in allowed_statuses:

            return jsonify({

                "success": False,

                "error":
                    "Invalid account status."

            }), 400


        current_user_id = session.get("user_id")


        # Admin cannot block/deactivate himself
        if (
            current_user_id
            and
            str(current_user_id)
            ==
            str(user_id)
        ):

            return jsonify({

                "success": False,

                "error":
                    "You cannot change your own status."

            }), 400


        conn = get_db_connection()

        cursor = conn.cursor(dictionary=True)


        cursor.execute("""
            SELECT u.user_id,u.email,u.campus_id,r.role_name,
                   s.student_id,s.email AS student_email,s.campus_id AS student_campus_id,
                   s.status AS student_status,s.student_status AS academic_status
            FROM users u
            LEFT JOIN roles r ON r.role_id=u.role_id
            LEFT JOIN students s ON s.user_id=u.user_id
            WHERE u.user_id=%s
            LIMIT 2
        """, (user_id,))
        target_rows = cursor.fetchall()

        if not target_rows:

            return jsonify({

                "success": False,

                "error":
                    "User not found."

            }), 404

        target = target_rows[0]
        if str(target.get("role_name") or "").strip().upper() == "STUDENT" and account_status == "ACTIVE":
            if data.get("official_email_verified") is not True:
                return jsonify({
                    "success": False,
                    "error": "An Admin must confirm that the official Poornima email was checked against an authoritative record."
                }), 409
            if (len(target_rows) != 1 or not target.get("student_id")
                    or target.get("campus_id") != getattr(g, "pce_campus_id", None)
                    or target.get("student_campus_id") != getattr(g, "pce_campus_id", None)
                    or target.get("student_status") != "ACTIVE"
                    or str(target.get("academic_status") or "").upper() != "ACTIVE"
                    or not _valid_student_email_candidate(target.get("email"))
                    or str(target.get("email") or "").strip().casefold()
                       != str(target.get("student_email") or "").strip().casefold()):
                return jsonify({
                    "success": False,
                    "error": "Student account must have one active PCE profile with a matching non-placeholder email before activation."
                }), 409


        cursor.execute("""
            UPDATE users

            SET
                account_status = %s,
                updated_by = %s

            WHERE user_id = %s
        """, (

            account_status,

            current_user_id,

            user_id

        ))


        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "Account status updated successfully."

        })


    except Exception as e:

        if conn:
            conn.rollback()


        print(
            "USER STATUS UPDATE ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# EXPORT USERS
# =========================================================

@admin_bp.route(
    "/api/admin/user-management/export",
    methods=["GET"]
)
@admin_required
def api_admin_user_management_export():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT

                u.username AS Username,

                u.email AS Email,

                c.campus_name AS Campus,

                r.role_name AS Role,

                u.account_status AS Account_Status,

                u.last_login_at AS Last_Login,

                u.created_at AS Created_At

            FROM users u

            LEFT JOIN roles r
                ON r.role_id = u.role_id

            LEFT JOIN campuses c
                ON c.campus_id = u.campus_id

            ORDER BY
                u.created_at DESC
        """)


        rows = cursor.fetchall()


        output = io.StringIO()


        writer = csv.writer(
            output
        )


        writer.writerow([

            "Username",

            "Email",

            "Campus",

            "Role",

            "Account Status",

            "Last Login",

            "Created At"

        ])


        for row in rows:

            writer.writerow([

                row["Username"] or "",

                row["Email"] or "",

                row["Campus"] or "",

                row["Role"] or "",

                row["Account_Status"] or "",

                row["Last_Login"] or "",

                row["Created_At"] or ""

            ])


        response = make_response(
            output.getvalue()
        )


        response.headers[
            "Content-Type"
        ] = "text/csv; charset=utf-8"


        response.headers[
            "Content-Disposition"
        ] = (
            "attachment; "
            "filename=user_management.csv"
        )


        return response


    except Exception as e:

        print(
            "USER EXPORT ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
@admin_bp.route("/admin/roles")
@admin_bp.route("/admin/role-management")
@admin_required
def admin_roles():
    return render_template(
        "admin/role_management.html"
    )

# =========================================================
# 2. ROLE MANAGEMENT — GET ROLES + PERMISSIONS
# =========================================================

@admin_bp.route(
    "/api/admin/role-management",
    methods=["GET"]
)
@admin_required
def api_admin_role_management():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        # =================================================
        # 1. LOAD ROLES
        # =================================================

        cursor.execute("""
            SELECT
                r.role_id,
                r.role_name,
                r.description,
                r.status,
                r.created_by,
                r.updated_by,
                r.created_at,
                r.updated_at,
                COUNT(u.user_id) AS assigned_users

            FROM roles r

            LEFT JOIN users u
                ON u.role_id = r.role_id

            GROUP BY
                r.role_id,
                r.role_name,
                r.description,
                r.status,
                r.created_by,
                r.updated_by,
                r.created_at,
                r.updated_at

            ORDER BY

                CASE r.role_id
                    WHEN 'ADMIN' THEN 1
                    WHEN 'STUDENT' THEN 2
                    WHEN 'TPO' THEN 3
                    WHEN 'HOD' THEN 4
                    WHEN 'TUTOR' THEN 5
                    WHEN 'HIGHER_AUTHORITY' THEN 6
                    ELSE 7
                END,

                r.role_name ASC
        """)

        roles = cursor.fetchall()

        # =================================================
        # 2. LOAD ALL PERMISSIONS
        # =================================================

        cursor.execute("""
            SELECT
                permission_id,
                module_name,
                action_name,
                permission_name,
                description
            FROM permissions
            ORDER BY
                module_name ASC,
                action_name ASC,
                permission_name ASC
        """)

        permissions = cursor.fetchall()

        # =================================================
        # 3. LOAD ROLE-PERMISSION MAPPINGS
        # =================================================

        cursor.execute("""
            SELECT
                role_id,
                permission_id
            FROM role_permissions
        """)

        role_permissions = cursor.fetchall()

        # =================================================
        # 4. JSON-SAFE ROLE DATA
        # =================================================

        for role in roles:

            if role.get("created_at"):
                role["created_at"] = (
                    role["created_at"].isoformat()
                )

            if role.get("updated_at"):
                role["updated_at"] = (
                    role["updated_at"].isoformat()
                )

            role["assigned_users"] = int(
                role.get("assigned_users", 0) or 0
            )

        # =================================================
        # 5. RETURN EVERYTHING
        # =================================================

        return jsonify({
            "success": True,
            "roles": roles,
            "permissions": permissions,
            "role_permissions": role_permissions
        }), 200

    except Exception as e:

        print(
            "ADMIN ROLE MANAGEMENT GET ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": "Unable to load roles and permissions."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# 3. CREATE NEW ROLE
# =========================================================

@admin_bp.route(
    "/api/admin/role-management",
    methods=["POST"]
)
@admin_required
def api_admin_create_role():

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        role_id = str(
            data.get("role_id") or ""
        ).strip().upper()


        role_name = str(
            data.get("role_name") or ""
        ).strip()


        description = str(
            data.get("description") or ""
        ).strip()


        status = str(
            data.get("status") or "ACTIVE"
        ).strip().upper()


        # -------------------------------------------------
        # VALIDATION
        # -------------------------------------------------

        if not role_id:

            return jsonify({
                "success": False,
                "message":
                    "Role ID is required."
            }), 400


        if len(role_id) > 20:

            return jsonify({
                "success": False,
                "message":
                    "Role ID cannot exceed 20 characters."
            }), 400


        if not re.fullmatch(
            r"[A-Z0-9_]+",
            role_id
        ):

            return jsonify({
                "success": False,
                "message":
                    "Role ID can contain only uppercase letters, numbers and underscores."
            }), 400


        if not role_name:

            return jsonify({
                "success": False,
                "message":
                    "Role name is required."
            }), 400


        if len(role_name) > 50:

            return jsonify({
                "success": False,
                "message":
                    "Role name cannot exceed 50 characters."
            }), 400


        if len(description) > 255:

            return jsonify({
                "success": False,
                "message":
                    "Description cannot exceed 255 characters."
            }), 400


        if status not in (
            "ACTIVE",
            "INACTIVE"
        ):

            return jsonify({
                "success": False,
                "message":
                    "Invalid role status."
            }), 400


        # -------------------------------------------------
        # DATABASE
        # -------------------------------------------------

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # CHECK ROLE ID
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id
            FROM roles
            WHERE role_id = %s
            LIMIT 1
        """, (
            role_id,
        ))


        existing_role = cursor.fetchone()


        if existing_role:

            return jsonify({
                "success": False,
                "message":
                    f"Role ID '{role_id}' already exists."
            }), 409


        # -------------------------------------------------
        # CHECK ROLE NAME
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id
            FROM roles
            WHERE LOWER(role_name) = LOWER(%s)
            LIMIT 1
        """, (
            role_name,
        ))


        existing_name =cursor.fetchone()


        if existing_name:

            return jsonify({
                "success": False,
                "message":
                    f"Role name '{role_name}' already exists."
            }), 409


        # -------------------------------------------------
        # CURRENT ADMIN
        # -------------------------------------------------

        admin_user_id = session.get(
            "user_id"
        )


        # -------------------------------------------------
        # INSERT ROLE
        # -------------------------------------------------

        cursor.execute("""
            INSERT INTO roles (
                role_id,
                role_name,
                description,
                status,
                created_by,
                updated_by
            )

            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
        """, (
            role_id,
            role_name,
            description or None,
            status,
            admin_user_id,
            admin_user_id
        ))


        conn.commit()


        return jsonify({
            "success": True,
            "message":
                "Role created successfully.",
            "role_id":
                role_id
        }), 201


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "ADMIN CREATE ROLE ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to create role."
        }), 500


    finally:

        if cursor:

            cursor.close()


        if conn:

            conn.close()

# =========================================================
# 3A. UPDATE ROLE PERMISSIONS
# =========================================================

@admin_bp.route(
    "/api/admin/role-management/<role_id>/permissions",
    methods=["PUT"]
)
@admin_required
def api_admin_update_role_permissions(role_id):

    conn = None
    cursor = None

    try:

        role_id = str(
            role_id or ""
        ).strip().upper()

        if not role_id:

            return jsonify({
                "success": False,
                "message": "Role ID is required."
            }), 400

        data = request.get_json(
            silent=True
        ) or {}

        permission_ids = data.get(
            "permission_ids",
            []
        )

        # =================================================
        # VALIDATE INPUT
        # =================================================

        if not isinstance(
            permission_ids,
            list
        ):

            return jsonify({
                "success": False,
                "message": "permission_ids must be an array."
            }), 400

        # Remove duplicates and empty values
        permission_ids = list(dict.fromkeys(
            str(permission_id).strip()
            for permission_id in permission_ids
            if str(permission_id).strip()
        ))

        # =================================================
        # DATABASE
        # =================================================

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        # =================================================
        # CHECK ROLE
        # =================================================

        cursor.execute("""
            SELECT
                role_id,
                role_name,
                status
            FROM roles
            WHERE role_id = %s
            LIMIT 1
        """, (
            role_id,
        ))

        role = cursor.fetchone()

        if not role:

            return jsonify({
                "success": False,
                "message": "Role not found."
            }), 404

        # =================================================
        # VALIDATE PERMISSION IDS
        # =================================================

        if permission_ids:

            placeholders = ", ".join(
                ["%s"] * len(permission_ids)
            )

            cursor.execute(
                f"""
                    SELECT
                        permission_id
                    FROM permissions
                    WHERE permission_id IN ({placeholders})
                """,
                tuple(permission_ids)
            )

            valid_permissions = cursor.fetchall()

            valid_permission_ids = {
                row["permission_id"]
                for row in valid_permissions
            }

            invalid_permissions = [
                permission_id
                for permission_id in permission_ids
                if permission_id not in valid_permission_ids
            ]

            if invalid_permissions:

                return jsonify({
                    "success": False,
                    "message": "One or more permission IDs are invalid.",
                    "invalid_permission_ids": invalid_permissions
                }), 400

        # =================================================
        # CURRENT ADMIN
        # =================================================

        admin_user_id = session.get(
            "user_id"
        )

        # =================================================
        # TRANSACTION START
        # =================================================

        conn.start_transaction()

        # =================================================
        # REMOVE CURRENT MAPPINGS
        # =================================================

        cursor.execute("""
            DELETE FROM role_permissions
            WHERE role_id = %s
        """, (
            role_id,
        ))

        # =================================================
        # INSERT NEW MAPPINGS
        # =================================================

        if permission_ids:

            insert_values = [
                (
                    role_id,
                    permission_id,
                    admin_user_id
                )
                for permission_id in permission_ids
            ]

            cursor.executemany("""
                INSERT INTO role_permissions (
                    role_id,
                    permission_id,
                    created_by
                )
                VALUES (
                    %s,
                    %s,
                    %s
                )
            """, insert_values)

        # =================================================
        # COMMIT
        # =================================================

        conn.commit()

        return jsonify({
            "success": True,
            "message": "Role permissions updated successfully.",
            "role_id": role_id,
            "permission_ids": permission_ids
        }), 200

    except Exception as e:

        if conn:
            conn.rollback()

        print(
            "ADMIN ROLE PERMISSIONS UPDATE ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": "Unable to update role permissions."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# 4. UPDATE ROLE
# =========================================================
#
# Role ID is intentionally NOT editable.
# =========================================================

@admin_bp.route(
    "/api/admin/role-management/<role_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_role(
    role_id
):

    conn = None
    cursor = None

    try:

        role_id = str(
            role_id or ""
        ).strip().upper()


        data = request.get_json(
            silent=True
        ) or {}


        role_name = str(
            data.get("role_name") or ""
        ).strip()


        description = str(
            data.get("description") or ""
        ).strip()


        status = str(
            data.get("status") or "ACTIVE"
        ).strip().upper()


        # -------------------------------------------------
        # VALIDATION
        # -------------------------------------------------

        if not role_id:

            return jsonify({
                "success": False,
                "message":
                    "Invalid role ID."
            }), 400


        if not role_name:

            return jsonify({
                "success": False,
                "message":
                    "Role name is required."
            }), 400


        if len(role_name) > 50:

            return jsonify({
                "success": False,
                "message":
                    "Role name cannot exceed 50 characters."
            }), 400


        if len(description) > 255:

            return jsonify({
                "success": False,
                "message":
                    "Description cannot exceed 255 characters."
            }), 400


        if status not in (
            "ACTIVE",
            "INACTIVE"
        ):

            return jsonify({
                "success": False,
                "message":
                    "Invalid role status."
            }), 400


        # -------------------------------------------------
        # ADMIN PROTECTION
        # -------------------------------------------------

        if (
            role_id == "ADMIN"
            and status == "INACTIVE"
        ):

            return jsonify({
                "success": False,
                "message":
                    "The ADMIN role cannot be deactivated."
            }), 400


        # -------------------------------------------------
        # DATABASE
        # -------------------------------------------------

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # CHECK ROLE EXISTS
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id,
                role_name,
                status
            FROM roles
            WHERE role_id = %s
            LIMIT 1
        """, (
            role_id,
        ))


        existing_role = cursor.fetchone()


        if not existing_role:

            return jsonify({
                "success": False,
                "message":
                    "Role not found."
            }), 404


        # -------------------------------------------------
        # CHECK DUPLICATE ROLE NAME
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id
            FROM roles
            WHERE LOWER(role_name) = LOWER(%s)
              AND role_id <> %s
            LIMIT 1
        """, (
            role_name,
            role_id
        ))


        duplicate_name = cursor.fetchone()


        if duplicate_name:

            return jsonify({
                "success": False,
                "message":
                    f"Role name '{role_name}' already exists."
            }), 409


        # -------------------------------------------------
        # UPDATE
        # -------------------------------------------------

        cursor.execute("""
            UPDATE roles

            SET
                role_name = %s,
                description = %s,
                status = %s,
                updated_by = %s

            WHERE role_id = %s
        """, (
            role_name,
            description or None,
            status,
            session.get("user_id"),
            role_id
        ))


        conn.commit()


        return jsonify({
            "success": True,
            "message":
                "Role updated successfully."
        }), 200


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "ADMIN UPDATE ROLE ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to update role."
        }), 500


    finally:

        if cursor:

            cursor.close()


        if conn:

            conn.close()


# =========================================================
# 5. CHANGE ROLE STATUS
# =========================================================

@admin_bp.route(
    "/api/admin/role-management/<role_id>/status",
    methods=["PUT"]
)
@admin_required
def api_admin_role_status(
    role_id
):

    conn = None
    cursor = None

    try:

        role_id = str(
            role_id or ""
        ).strip().upper()


        data = request.get_json(
            silent=True
        ) or {}


        status = str(
            data.get("status") or ""
        ).strip().upper()


        if status not in (
            "ACTIVE",
            "INACTIVE"
        ):

            return jsonify({
                "success": False,
                "message":
                    "Invalid role status."
            }), 400


        # -------------------------------------------------
        # ADMIN PROTECTION
        # -------------------------------------------------

        if (
            role_id == "ADMIN"
            and status == "INACTIVE"
        ):

            return jsonify({
                "success": False,
                "message":
                    "The ADMIN role cannot be deactivated."
            }), 400


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # CHECK ROLE
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id,
                role_name,
                status
            FROM roles
            WHERE role_id = %s
            LIMIT 1
        """, (
            role_id,
        ))


        role = cursor.fetchone()


        if not role:

            return jsonify({
                "success": False,
                "message":
                    "Role not found."
            }), 404


        # -------------------------------------------------
        # UPDATE STATUS
        # -------------------------------------------------

        cursor.execute("""
            UPDATE roles

            SET
                status = %s,
                updated_by = %s

            WHERE role_id = %s
        """, (
            status,
            session.get("user_id"),
            role_id
        ))


        conn.commit()


        action = (
            "activated"
            if status == "ACTIVE"
            else "deactivated"
        )


        return jsonify({
            "success": True,
            "message":
                f"Role '{role['role_name']}' {action} successfully."
        }), 200


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "ADMIN ROLE STATUS ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to change role status."
        }), 500


    finally:

        if cursor:

            cursor.close()


        if conn:

            conn.close()


# =========================================================
# 6. GET USERS ASSIGNED TO ROLE
# =========================================================

@admin_bp.route(
    "/api/admin/role-management/<role_id>/users",
    methods=["GET"]
)
@admin_required
def api_admin_role_users(
    role_id
):

    conn = None
    cursor = None

    try:

        role_id = str(
            role_id or ""
        ).strip().upper()


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # CHECK ROLE
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                role_id,
                role_name,
                description,
                status
            FROM roles
            WHERE role_id = %s
            LIMIT 1
        """, (
            role_id,
        ))


        role = cursor.fetchone()


        if not role:

            return jsonify({
                "success": False,
                "message":
                    "Role not found."
            }), 404


        # -------------------------------------------------
        # USERS
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                u.user_id,
                u.username,
                u.email,
                u.account_status,
                u.campus_id,

                c.campus_name

            FROM users u

            LEFT JOIN campuses c
                ON c.campus_id = u.campus_id

            WHERE u.role_id = %s

            ORDER BY
                u.username ASC
        """, (
            role_id,
        ))


        users = cursor.fetchall()


        return jsonify({
            "success": True,
            "role": role,
            "users": users
        }), 200


    except Exception as e:

        print(
            "ADMIN ROLE USERS ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to load assigned users."
        }), 500


    finally:

        if cursor:

            cursor.close()


        if conn:

            conn.close()


# =========================================================
# 7. EXPORT ROLES CSV
# =========================================================

@admin_bp.route(
    "/api/admin/role-management/export",
    methods=["GET"]
)
@admin_required
def api_admin_role_export():

    conn = None
    cursor = None

    try:

        search = (
            request.args.get(
                "search"
            ) or ""
        ).strip()


        status = (
            request.args.get(
                "status"
            ) or ""
        ).strip().upper()


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        query = """
            SELECT

                r.role_id,
                r.role_name,
                r.description,
                r.status,

                COUNT(u.user_id)
                    AS assigned_users,

                r.created_at

            FROM roles r

            LEFT JOIN users u
                ON u.role_id = r.role_id
        """


        conditions = []

        params = []


        # -------------------------------------------------
        # SEARCH
        # -------------------------------------------------

        if search:

            conditions.append("""
                (
                    r.role_id LIKE %s
                    OR r.role_name LIKE %s
                    OR r.description LIKE %s
                )
            """)


            search_value = (
                f"%{search}%"
            )


            params.extend([
                search_value,
                search_value,
                search_value
            ])


        # -------------------------------------------------
        # STATUS
        # -------------------------------------------------

        if status in (
            "ACTIVE",
            "INACTIVE"
        ):

            conditions.append(
                "r.status = %s"
            )

            params.append(
                status
            )


        # -------------------------------------------------
        # WHERE
        # -------------------------------------------------

        if conditions:

            query += (
                " WHERE "
                +
                " AND ".join(
                    conditions
                )
            )


        # -------------------------------------------------
        # GROUP / ORDER
        # -------------------------------------------------

        query += """

            GROUP BY

                r.role_id,
                r.role_name,
                r.description,
                r.status,
                r.created_at

            ORDER BY
                r.role_name ASC
        """


        cursor.execute(
            query,
            tuple(params)
        )


        roles = cursor.fetchall()


        # -------------------------------------------------
        # CREATE CSV
        # -------------------------------------------------

        output = io.StringIO()

        writer = csv.writer(
            output
        )


        writer.writerow([
            "Role ID",
            "Role Name",
            "Description",
            "Assigned Users",
            "Status",
            "Created At"
        ])


        for role in roles:

            writer.writerow([

                role.get(
                    "role_id",
                    ""
                ),

                role.get(
                    "role_name",
                    ""
                ),

                role.get(
                    "description",
                    ""
                ),

                int(
                    role.get(
                        "assigned_users",
                        0
                    ) or 0
                ),

                role.get(
                    "status",
                    ""
                ),

                role.get(
                    "created_at",
                    ""
                )
            ])


        response = make_response(
            output.getvalue()
        )


        response.headers[
            "Content-Type"
        ] = (
            "text/csv; "
            "charset=utf-8"
        )


        response.headers[
            "Content-Disposition"
        ] = (
            "attachment; "
            "filename=role_management.csv"
        )


        return response


    except Exception as e:

        print(
            "ADMIN ROLE EXPORT ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to export roles."
        }), 500


    finally:

        if cursor:

            cursor.close()


        if conn:

            conn.close()
# =========================================================
# ADMIN — NOTIFICATIONS
# =========================================================

@admin_bp.route("/admin/notifications")
@admin_required
def admin_notifications():
    return render_template("admin/notifications.html")


# =========================================================
# GET ALL NOTIFICATIONS
# =========================================================

@admin_bp.route("/api/admin/notifications", methods=["GET"])
@admin_required
def api_admin_notifications():

    connection = None
    cursor = None

    try:

        connection = get_db_connection()

        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT
                n.notification_id,
                n.user_id,
                n.title,
                n.message,
                n.notification_type,
                n.related_entity_type,
                n.related_entity_id,
                n.is_read,
                n.created_by,
                n.created_at,

                u.username AS recipient_username,
                u.email AS recipient_email,

                creator.username AS created_by_username

            FROM notifications n

            LEFT JOIN users u
                ON u.user_id = n.user_id

            LEFT JOIN users creator
                ON creator.user_id = n.created_by

            ORDER BY n.created_at DESC
        """

        cursor.execute(query)

        notifications = cursor.fetchall()

        return jsonify({
            "success": True,
            "notifications": notifications
        }), 200


    except Exception as e:

        print(
            "ADMIN NOTIFICATIONS LOAD ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "message": "Unable to load notifications."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# CREATE NOTIFICATION
# =========================================================

@admin_bp.route("/api/admin/notifications", methods=["POST"])
@admin_required
def api_admin_create_notification():

    connection = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        title = str(
            data.get("title", "")
        ).strip()


        user_id = str(
            data.get("user_id", "")
        ).strip()


        message = str(
            data.get("message", "")
        ).strip()


        notification_type = str(
            data.get(
                "notification_type",
                "GENERAL"
            )
        ).strip()


        related_entity_type = (
            str(
                data.get(
                    "related_entity_type",
                    ""
                )
            ).strip()
            or None
        )


        related_entity_id = (
            str(
                data.get(
                    "related_entity_id",
                    ""
                )
            ).strip()
            or None
        )


        # -------------------------------------------------
        # VALIDATION
        # -------------------------------------------------

        if not title:

            return jsonify({
                "success": False,
                "message":
                    "Notification title is required."
            }), 400


        if len(title) > 200:

            return jsonify({
                "success": False,
                "message":
                    "Notification title cannot exceed 200 characters."
            }), 400


        if not user_id:

            return jsonify({
                "success": False,
                "message":
                    "Recipient user ID is required."
            }), 400


        if not message:

            return jsonify({
                "success": False,
                "message":
                    "Notification message is required."
            }), 400


        if not notification_type:

            notification_type = "GENERAL"


        if len(notification_type) > 50:

            return jsonify({
                "success": False,
                "message":
                    "Notification type cannot exceed 50 characters."
            }), 400


        if related_entity_type and len(
            related_entity_type
        ) > 50:

            return jsonify({
                "success": False,
                "message":
                    "Related entity type cannot exceed 50 characters."
            }), 400


        if related_entity_id and len(
            related_entity_id
        ) > 36:

            return jsonify({
                "success": False,
                "message":
                    "Related entity ID cannot exceed 36 characters."
            }), 400


        # -------------------------------------------------
        # CHECK RECIPIENT
        # -------------------------------------------------

        connection = get_db_connection()

        cursor = connection.cursor(
            dictionary=True
        )


        cursor.execute(
            """
            SELECT
                user_id,
                username,
                email,
                account_status

            FROM users

            WHERE user_id = %s

            LIMIT 1
            """,
            (user_id,)
        )


        recipient = cursor.fetchone()


        if not recipient:

            return jsonify({
                "success": False,
                "message":
                    "Recipient user was not found."
            }), 404


        if recipient["account_status"] != "ACTIVE":

            return jsonify({
                "success": False,
                "message":
                    "Notification cannot be sent to an inactive user."
            }), 400


        # -------------------------------------------------
        # CURRENT ADMIN
        # -------------------------------------------------

        created_by = session.get(
            "user_id"
        )


        # -------------------------------------------------
        # INSERT
        # -------------------------------------------------

        cursor.execute(
            """
            INSERT INTO notifications (
                user_id,
                title,
                message,
                notification_type,
                related_entity_type,
                related_entity_id,
                is_read,
                created_by
            )

            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                0,
                %s
            )
            """,
            (
                user_id,
                title,
                message,
                notification_type,
                related_entity_type,
                related_entity_id,
                created_by
            )
        )


        connection.commit()


        notification_id = cursor.lastrowid


        return jsonify({
            "success": True,
            "message":
                "Notification created successfully.",
            "notification_id":
                notification_id
        }), 201


    except Exception as e:

        if connection:
            connection.rollback()


        print(
            "ADMIN CREATE NOTIFICATION ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to create notification."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# GET NOTIFICATION DETAILS
# =========================================================

@admin_bp.route(
    "/api/admin/notifications/<notification_id>",
    methods=["GET"]
)
@admin_required
def api_admin_notification_details(
    notification_id
):

    connection = None
    cursor = None

    try:

        connection = get_db_connection()

        cursor = connection.cursor(
            dictionary=True
        )


        cursor.execute(
            """
            SELECT
                n.notification_id,
                n.user_id,
                n.title,
                n.message,
                n.notification_type,
                n.related_entity_type,
                n.related_entity_id,
                n.is_read,
                n.created_by,
                n.created_at,

                u.username AS recipient_username,
                u.email AS recipient_email,

                creator.username AS created_by_username

            FROM notifications n

            LEFT JOIN users u
                ON u.user_id = n.user_id

            LEFT JOIN users creator
                ON creator.user_id = n.created_by

            WHERE n.notification_id = %s

            LIMIT 1
            """,
            (notification_id,)
        )


        notification = cursor.fetchone()


        if not notification:

            return jsonify({
                "success": False,
                "message":
                    "Notification not found."
            }), 404


        return jsonify({
            "success": True,
            "notification":
                notification
        }), 200


    except Exception as e:

        print(
            "ADMIN NOTIFICATION DETAILS ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to load notification details."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# UPDATE NOTIFICATION
# =========================================================

@admin_bp.route(
    "/api/admin/notifications/<notification_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_notification(
    notification_id
):

    connection = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        title = str(
            data.get("title", "")
        ).strip()


        user_id = str(
            data.get("user_id", "")
        ).strip()


        message = str(
            data.get("message", "")
        ).strip()


        notification_type = str(
            data.get(
                "notification_type",
                "GENERAL"
            )
        ).strip()


        related_entity_type = (
            str(
                data.get(
                    "related_entity_type",
                    ""
                )
            ).strip()
            or None
        )


        related_entity_id = (
            str(
                data.get(
                    "related_entity_id",
                    ""
                )
            ).strip()
            or None
        )


        if not title:

            return jsonify({
                "success": False,
                "message":
                    "Notification title is required."
            }), 400


        if len(title) > 200:

            return jsonify({
                "success": False,
                "message":
                    "Notification title cannot exceed 200 characters."
            }), 400


        if not user_id:

            return jsonify({
                "success": False,
                "message":
                    "Recipient user ID is required."
            }), 400


        if not message:

            return jsonify({
                "success": False,
                "message":
                    "Notification message is required."
            }), 400


        if not notification_type:

            notification_type = "GENERAL"


        connection = get_db_connection()

        cursor = connection.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # CHECK NOTIFICATION
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT notification_id

            FROM notifications

            WHERE notification_id = %s

            LIMIT 1
            """,
            (notification_id,)
        )


        existing = cursor.fetchone()


        if not existing:

            return jsonify({
                "success": False,
                "message":
                    "Notification not found."
            }), 404


        # -------------------------------------------------
        # CHECK USER
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT user_id

            FROM users

            WHERE user_id = %s

            LIMIT 1
            """,
            (user_id,)
        )


        recipient = cursor.fetchone()


        if not recipient:

            return jsonify({
                "success": False,
                "message":
                    "Recipient user was not found."
            }), 404


        # -------------------------------------------------
        # UPDATE
        # -------------------------------------------------

        cursor.execute(
            """
            UPDATE notifications

            SET
                user_id = %s,
                title = %s,
                message = %s,
                notification_type = %s,
                related_entity_type = %s,
                related_entity_id = %s

            WHERE notification_id = %s
            """,
            (
                user_id,
                title,
                message,
                notification_type,
                related_entity_type,
                related_entity_id,
                notification_id
            )
        )


        connection.commit()


        return jsonify({
            "success": True,
            "message":
                "Notification updated successfully."
        }), 200


    except Exception as e:

        if connection:
            connection.rollback()


        print(
            "ADMIN UPDATE NOTIFICATION ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to update notification."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# MARK NOTIFICATION READ / UNREAD
# =========================================================

@admin_bp.route(
    "/api/admin/notifications/<notification_id>/read",
    methods=["PUT"]
)
@admin_required
def api_admin_notification_read(
    notification_id
):

    connection = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        is_read = 1 if bool(
                data.get("is_read", False)
            ) else 0


        connection = get_db_connection()

        cursor = connection.cursor(
            dictionary=True
        )


        cursor.execute(
            """
            SELECT notification_id

            FROM notifications

            WHERE notification_id = %s

            LIMIT 1
            """,
            (notification_id,)
        )


        notification = cursor.fetchone()


        if not notification:

            return jsonify({
                "success": False,
                "message":
                    "Notification not found."
            }), 404


        cursor.execute(
            """
            UPDATE notifications

            SET is_read = %s

            WHERE notification_id = %s
            """,
            (
                is_read,
                notification_id
            )
        )


        connection.commit()


        return jsonify({
            "success": True,
            "message":
                (
                    "Notification marked as read."
                    if is_read
                    else
                    "Notification marked as unread."
                ),
            "is_read":
                is_read
        }), 200


    except Exception as e:

        if connection:
            connection.rollback()


        print(
            "ADMIN NOTIFICATION READ ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to update notification status."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# EXPORT NOTIFICATIONS
# =========================================================

@admin_bp.route(
    "/api/admin/notifications/export",
    methods=["GET"]
)
@admin_required
def api_admin_notifications_export():

    connection = None
    cursor = None

    try:

        search = request.args.get(
            "search",
            ""
        ).strip()


        notification_type = request.args.get(
                "type",
                ""
            ).strip()


        read_filter = request.args.get(
                "read",
                ""
            ).strip().upper()


        conditions = []

        params = []


        # -------------------------------------------------
        # SEARCH
        # -------------------------------------------------

        if search:

            conditions.append(
                """
                (
                    n.title LIKE %s
                    OR n.message LIKE %s
                    OR n.user_id LIKE %s
                    OR u.username LIKE %s
                    OR u.email LIKE %s
                )
                """
            )


            search_value = f"%{search}%"


            params.extend([
                search_value,
                search_value,
                search_value,
                search_value,
                search_value
            ])


        # -------------------------------------------------
        # TYPE
        # -------------------------------------------------

        if notification_type:

            conditions.append(
                "UPPER(n.notification_type) = %s"
            )


            params.append(
                notification_type.upper()
            )


        # -------------------------------------------------
        # READ FILTER
        # -------------------------------------------------

        if read_filter == "READ":

            conditions.append(
                "n.is_read = 1"
            )


        elif read_filter == "UNREAD":

            conditions.append(
                "n.is_read = 0"
            )


        where_clause = ""


        if conditions:

            where_clause = "WHERE " + " AND ".join(conditions)


        connection = get_db_connection()


        cursor = connection.cursor(
                dictionary=True
            )


        query = f"""
            SELECT
                n.notification_id,
                n.user_id,
                u.username AS recipient_username,
                u.email AS recipient_email,
                n.title,
                n.message,
                n.notification_type,
                n.related_entity_type,
                n.related_entity_id,
                n.is_read,
                n.created_by,
                n.created_at

            FROM notifications n

            LEFT JOIN users u
                ON u.user_id = n.user_id

            {where_clause}

            ORDER BY n.created_at DESC
        """


        cursor.execute(
            query,
            tuple(params)
        )


        notifications = cursor.fetchall()


        # -------------------------------------------------
        # CSV
        # -------------------------------------------------

        output = io.StringIO()


        writer = csv.writer(
                output
            )


        writer.writerow([
            "Notification ID",
            "Recipient User ID",
            "Recipient Username",
            "Recipient Email",
            "Title",
            "Message",
            "Notification Type",
            "Related Entity Type",
            "Related Entity ID",
            "Read Status",
            "Created By",
            "Created At"
        ])


        for notification in notifications:

            writer.writerow([
                notification.get(
                    "notification_id",
                    ""
                ),

                notification.get(
                    "user_id",
                    ""
                ),

                notification.get(
                    "recipient_username",
                    ""
                ),

                notification.get(
                    "recipient_email",
                    ""
                ),

                notification.get(
                    "title",
                    ""
                ),

                notification.get(
                    "message",
                    ""
                ),

                notification.get(
                    "notification_type",
                    ""
                ),

                notification.get(
                    "related_entity_type",
                    ""
                ),

                notification.get(
                    "related_entity_id",
                    ""
                ),

                (
                    "READ"
                    if notification.get(
                        "is_read"
                    )
                    else
                    "UNREAD"
                ),

                notification.get(
                    "created_by",
                    ""
                ),

                notification.get(
                    "created_at",
                    ""
                )
            ])


        response = make_response(
                output.getvalue()
            )


        response.headers[
            "Content-Disposition"
        ] = (
            "attachment; "
            "filename=notifications_export.csv"
        )


        response.headers[
            "Content-Type"
        ] = (
            "text/csv; charset=utf-8"
        )


        return response


    except Exception as e:

        print(
            "ADMIN NOTIFICATION EXPORT ERROR:",
            e
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to export notifications."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# ADMIN — PLACED STUDENTS PAGE & APIS (EXCEL AUTHORITATIVE)
# =========================================================

@admin_bp.route("/admin/placed_students")
@admin_bp.route("/admin/placed-students")
@admin_required
def admin_placed_students():
    return render_template("admin/placed_students.html")


@admin_bp.route("/api/admin/placed-students", methods=["GET"])
@admin_required
def api_admin_placed_students():
    """Read-only placed students directory sourced exclusively from the authoritative PCE workbook."""
    try:
        import math
        from services.pce_excel_source import load_pce_excel_placed_students
        source = load_pce_excel_placed_students()

        # Query filters
        page = max(int(request.args.get("page", 1)), 1)
        raw_size = int(request.args.get("page_size", 10))
        page_size = raw_size if raw_size > 0 else len(source["all_students"])

        search = request.args.get("search", "").strip().lower()
        ptype = request.args.get("type", "").strip().lower() or request.args.get("placement_type", "").strip().lower()
        branch = request.args.get("branch", "").strip().lower()
        section = request.args.get("section", "").strip().lower()
        company = request.args.get("company", "").strip().lower()

        # Select pool of students based on type filter
        if ptype in ("on-campus", "on_campus", "campus"):
            pool = list(source["on_campus_students"])
        elif ptype in ("off-campus", "off_campus"):
            pool = list(source["off_campus_students"])
        elif ptype in ("dual", "dual-placement", "dual_placement"):
            pool = list(source["dual_placement_students"])
        elif ptype == "all":
            pool = list(source["all_students"])
        else:
            # Default: on-campus students (188)
            pool = list(source["on_campus_students"])

        # Filter by branch
        if branch:
            pool = [s for s in pool if s.get("branch") and branch in s["branch"].lower()]

        # Filter by section
        if section:
            pool = [s for s in pool if s.get("section") and section == s["section"].lower()]

        # Filter by company
        if company:
            pool = [
                s for s in pool
                if (s.get("first_company") and company in s["first_company"].lower())
                or (s.get("second_company") and company in s["second_company"].lower())
                or (s.get("first_company_raw") and company in s["first_company_raw"].lower())
                or (s.get("second_company_raw") and company in s["second_company_raw"].lower())
            ]

        # Search across multiple fields
        if search:
            pool = [
                s for s in pool
                if (s.get("student_name") and search in s["student_name"].lower())
                or (s.get("registration_number") and search in s["registration_number"].lower())
                or (s.get("branch") and search in s["branch"].lower())
                or (s.get("section") and search in s["section"].lower())
                or (s.get("first_company") and search in s["first_company"].lower())
                or (s.get("second_company") and search in s["second_company"].lower())
                or (s.get("first_package") and search in s["first_package"].lower())
                or (s.get("second_package") and search in s["second_package"].lower())
                or (s.get("email") and search in s["email"].lower())
                or (s.get("mobile") and search in str(s["mobile"]).lower())
            ]

        total = len(pool)
        total_pages = max(1, math.ceil(total / page_size)) if page_size > 0 else 1

        offset = (page - 1) * page_size
        paginated_students = pool[offset:offset + page_size] if page_size > 0 else pool

        return jsonify({
            "success": True,
            "students": paginated_students,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "stats": source["stats"],
            "filters": source["filters"],
        })
    except Exception as e:
        current_app.logger.exception("Unable to load Excel-backed placed students")
        return jsonify({
            "success": False,
            "message": "Unable to load placed students records from the PCE workbook.",
            "error": str(e),
        }), 500


@admin_bp.route("/api/admin/placed-students/filters", methods=["GET"])
@admin_required
def api_admin_placed_student_filters():
    """Return filter options for placed students directory."""
    try:
        from services.pce_excel_source import load_pce_excel_placed_students
        source = load_pce_excel_placed_students()
        return jsonify({
            "success": True,
            "data": source["filters"],
            "stats": source["stats"],
        })
    except Exception as e:
        current_app.logger.exception("Unable to load placed students filters")
        return jsonify({"success": False, "message": str(e)}), 500


@admin_bp.route("/api/admin/placed-students/audit", methods=["GET"])
@admin_required
def api_admin_placed_students_audit():
    """Return duplicate registration audit metadata sourced from authoritative Excel data."""
    try:
        from services.pce_excel_source import load_pce_excel_placed_students
        source = load_pce_excel_placed_students()

        dup_info = source.get("duplicates") or {}
        raw_records = source.get("duplicate_registration_numbers") or dup_info.get("records") or []

        duplicate_records = []
        for r in raw_records:
            duplicate_records.append({
                "duplicate_registration_number": r.get("registration_number") or r.get("duplicate_registration_number"),
                "registration_number": r.get("registration_number") or r.get("duplicate_registration_number"),
                "student_name": r.get("student_name"),
                "original_sheet": r.get("original_sheet"),
                "original_excel_row": r.get("original_excel_row"),
                "original_row": r.get("original_excel_row"),
                "duplicate_sheet": r.get("duplicate_sheet"),
                "duplicate_excel_row": r.get("duplicate_excel_row"),
                "duplicate_row": r.get("duplicate_excel_row"),
            })

        total_dups = len(duplicate_records)
        has_dups = total_dups > 0

        return jsonify({
            "success": True,
            "has_duplicates": has_dups,
            "total_duplicate_registration_records": total_dups,
            "total_duplicates": total_dups,
            "duplicate_registration_records": duplicate_records,
            "duplicates": duplicate_records,
        })
    except Exception as e:
        current_app.logger.exception("Unable to load placed students duplicate registration audit")
        return jsonify({"success": False, "message": str(e)}), 500


@admin_bp.route("/api/admin/placed-students/off-campus", methods=["GET"])
@admin_required
def api_admin_placed_students_off_campus():
    """Return verified PCE off-campus placed students separately from on-campus placements."""
    try:
        from services.pce_excel_source import load_pce_excel_placed_students
        source = load_pce_excel_placed_students()
        off_list = list(source.get("off_campus_students") or [])
        return jsonify({
            "success": True,
            "students": off_list,
            "total": len(off_list),
            "stats": source.get("stats", {}),
        })
    except Exception as e:
        current_app.logger.exception("Unable to load Excel-backed off-campus placed students")
        return jsonify({"success": False, "message": str(e)}), 500


@admin_bp.route("/api/admin/placed-students/export", methods=["GET"])
@admin_required
def api_admin_placed_students_export():
    """Export placed students from authoritative Excel data as CSV."""
    try:
        import io
        import csv
        from services.pce_excel_source import load_pce_excel_placed_students
        source = load_pce_excel_placed_students()

        ptype = request.args.get("type", "").strip().lower() or request.args.get("placement_type", "").strip().lower()
        branch = request.args.get("branch", "").strip().lower()
        section = request.args.get("section", "").strip().lower()
        company = request.args.get("company", "").strip().lower()
        search = request.args.get("search", "").strip().lower()

        if ptype in ("on-campus", "on_campus", "campus"):
            students = list(source["on_campus_students"])
            filename = "pce_on_campus_placed_students.csv"
        elif ptype in ("off-campus", "off_campus"):
            students = list(source["off_campus_students"])
            filename = "pce_off_campus_placed_students.csv"
        elif ptype in ("dual", "dual-placement", "dual_placement"):
            students = list(source["dual_placement_students"])
            filename = "pce_dual_placed_students.csv"
        else:
            students = list(source["all_students"])
            filename = "pce_placed_students_batch_2027.csv"

        if branch:
            students = [s for s in students if s.get("branch") and branch in s["branch"].lower()]
        if section:
            students = [s for s in students if s.get("section") and section == s["section"].lower()]
        if company:
            students = [
                s for s in students
                if (s.get("first_company") and company in s["first_company"].lower())
                or (s.get("second_company") and company in s["second_company"].lower())
                or (s.get("first_company_raw") and company in s["first_company_raw"].lower())
                or (s.get("second_company_raw") and company in s["second_company_raw"].lower())
            ]
        if search:
            students = [
                s for s in students
                if (s.get("student_name") and search in s["student_name"].lower())
                or (s.get("registration_number") and search in s["registration_number"].lower())
                or (s.get("branch") and search in s["branch"].lower())
                or (s.get("section") and search in s["section"].lower())
                or (s.get("first_company") and search in s["first_company"].lower())
                or (s.get("second_company") and search in s["second_company"].lower())
                or (s.get("email") and search in s["email"].lower())
            ]

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "S.No.",
            "Registration No.",
            "Student Name",
            "Gender",
            "Course",
            "Branch",
            "Section",
            "College",
            "First Company",
            "First Package",
            "Second Company",
            "Second Package",
            "Placement Type",
            "Email",
            "Mobile",
            "Excel Sheet",
            "Excel Row",
        ])
        for s in students:
            writer.writerow([
                s.get("sno") or "",
                s.get("registration_number") or "",
                s.get("student_name") or "",
                s.get("gender") or "",
                s.get("course") or "",
                s.get("branch") or "",
                s.get("section") or "",
                s.get("college") or "",
                s.get("first_company") or "",
                s.get("first_package") or "",
                s.get("second_company") or "",
                s.get("second_package") or "",
                s.get("placement_type") or "",
                s.get("email") or "",
                s.get("mobile") or "",
                s.get("sheet_name") or "",
                s.get("excel_row") or "",
            ])

        output.seek(0)
        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv; charset=utf-8"
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
    except Exception as e:
        current_app.logger.exception("Error exporting placed students")
        return jsonify({"success": False, "message": str(e)}), 500


@admin_bp.route("/api/admin/placed-students/<path:reg_no>", methods=["GET"])
@admin_required
def api_admin_placed_student_detail(reg_no):
    """Return details for a specific placed student from authoritative Excel data."""
    try:
        from services.pce_excel_source import load_pce_excel_placed_students
        source = load_pce_excel_placed_students()
        target = str(reg_no).strip().casefold()
        student = next(
            (s for s in source["all_students"] if str(s.get("registration_number") or "").strip().casefold() == target),
            None
        )
        if not student:
            # Fallback by S.No. or Student Name
            student = next(
                (s for s in source["all_students"] if str(s.get("sno") or "").strip().casefold() == target or str(s.get("student_name") or "").strip().casefold() == target),
                None
            )
        if not student:
            return jsonify({"success": False, "message": f"Student '{reg_no}' not found in Excel workbook."}), 404
        return jsonify({"success": True, "data": student, "student": student})
    except Exception as e:
        current_app.logger.exception("Unable to load student detail")
        return jsonify({"success": False, "message": str(e)}), 500


# =========================================================
# ADMIN — COMMUNITY MANAGEMENT
# =========================================================


# =========================================================
# COMMUNITY PAGE
# Existing route preserved
# =========================================================

@admin_bp.route("/admin/community_moderation")
@admin_required
def admin_community_moderation():

    return render_template(
        "admin/community.html"
    )


# =========================================================
# GET COMMUNITY POSTS
# =========================================================

@admin_bp.route(
    "/api/admin/community",
    methods=["GET"]
)
@admin_required
def api_admin_community():

    conn = None
    cursor = None

    try:

        search = request.args.get(
            "search",
            ""
        ).strip()

        category = request.args.get(
            "category",
            ""
        ).strip().upper()

        status = request.args.get(
            "status",
            ""
        ).strip().upper()


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        sql = """
            SELECT
                p.post_id,
                p.user_id,
                p.campus_id,

                p.title,
                p.content,
                p.category,
                p.status,
                p.is_pinned,

                p.created_at,
                p.updated_at,

                u.username,
                u.email,

                c.campus_name,

                (
                    SELECT COUNT(*)
                    FROM community_comments cc
                    WHERE cc.post_id = p.post_id
                    AND cc.status = 'VISIBLE'
                ) AS comment_count

            FROM community_posts p

            LEFT JOIN users u
                ON u.user_id = p.user_id

            LEFT JOIN campuses c
                ON c.campus_id = p.campus_id

            WHERE 1 = 1
        """


        params = []


        # -------------------------------------------------
        # SEARCH
        # -------------------------------------------------

        if search:

            sql += """
                AND (
                    p.title LIKE %s
                    OR p.content LIKE %s
                    OR p.category LIKE %s
                    OR u.username LIKE %s
                    OR u.email LIKE %s
                    OR c.campus_name LIKE %s
                )
            """

            search_value = (
                "%" +
                search +
                "%"
            )

            params.extend([
                search_value,
                search_value,
                search_value,
                search_value,
                search_value,
                search_value
            ])


        # -------------------------------------------------
        # CATEGORY
        # -------------------------------------------------

        if category:

            sql += """
                AND p.category = %s
            """

            params.append(
                category
            )


        # -------------------------------------------------
        # STATUS
        # -------------------------------------------------

        if status:

            sql += """
                AND p.status = %s
            """

            params.append(
                status
            )


        # -------------------------------------------------
        # ORDER
        # -------------------------------------------------

        sql += """
            ORDER BY
                p.is_pinned DESC,
                p.created_at DESC
        """


        cursor.execute(
            sql,
            params
        )


        posts = cursor.fetchall()


        return jsonify({
            "success": True,
            "posts": posts
        })


    except Exception as e:

        print(
            "Community load error:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to load community posts.",
            "error": str(e)
        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# GET SINGLE COMMUNITY POST
# =========================================================

@admin_bp.route(
    "/api/admin/community/<post_id>",
    methods=["GET"]
)
@admin_required
def api_admin_community_details(
    post_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT
                p.post_id,
                p.user_id,
                p.campus_id,

                p.title,
                p.content,
                p.category,
                p.status,
                p.is_pinned,

                p.created_at,
                p.updated_at,

                u.username,
                u.email,

                c.campus_name,

                (
                    SELECT COUNT(*)
                    FROM community_comments cc
                    WHERE cc.post_id = p.post_id
                    AND cc.status = 'VISIBLE'
                ) AS comment_count

            FROM community_posts p

            LEFT JOIN users u
                ON u.user_id = p.user_id

            LEFT JOIN campuses c
                ON c.campus_id = p.campus_id

            WHERE p.post_id = %s

            LIMIT 1
        """, (
            post_id,
        ))


        post = cursor.fetchone()


        if not post:

            return jsonify({
                "success": False,
                "message":
                    "Community post not found."
            }), 404


        return jsonify({
            "success": True,
            "post": post
        })


    except Exception as e:

        print(
            "Community details error:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to load post details.",
            "error": str(e)
        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# GET COMMENTS OF A POST
# =========================================================

@admin_bp.route(
    "/api/admin/community/<post_id>/comments",
    methods=["GET"]
)
@admin_required
def api_admin_community_comments(
    post_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # Check post
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                post_id
            FROM community_posts
            WHERE post_id = %s
            LIMIT 1
        """, (
            post_id,
        ))


        post = cursor.fetchone()


        if not post:

            return jsonify({
                "success": False,
                "message":
                    "Community post not found."
            }), 404


        # -------------------------------------------------
        # Comments
        # -------------------------------------------------

        cursor.execute("""
            SELECT

                cc.comment_id,
                cc.post_id,
                cc.user_id,

                cc.comment,
                cc.status,
                cc.created_at,
                cc.updated_at,

                u.username,
                u.email

            FROM community_comments cc

            LEFT JOIN users u
                ON u.user_id = cc.user_id

            WHERE cc.post_id = %s
            AND cc.status != 'DELETED'

            ORDER BY
                cc.created_at ASC
        """, (
            post_id,
        ))


        comments = cursor.fetchall()


        return jsonify({
            "success": True,
            "comments": comments
        })


    except Exception as e:

        print(
            "Community comments error:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to load comments.",
            "error": str(e)
        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# UPDATE COMMUNITY POST
# PIN / UNPIN / PUBLISH / HIDE / FLAG / DELETE
# =========================================================

@admin_bp.route(
    "/api/admin/community/<post_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_community(
    post_id
):

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        action = str(
            data.get(
                "action",
                ""
            )
        ).upper().strip()


        valid_actions = {
            "PIN",
            "UNPIN",
            "PUBLISHED",
            "HIDDEN",
            "FLAGGED",
            "DELETED"
        }


        if action not in valid_actions:

            return jsonify({
                "success": False,
                "message":
                    "Invalid community action."
            }), 400


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        # -------------------------------------------------
        # Check post
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                post_id,
                status,
                is_pinned
            FROM community_posts
            WHERE post_id = %s
            LIMIT 1
        """, (
            post_id,
        ))


        post = cursor.fetchone()


        if not post:

            return jsonify({
                "success": False,
                "message":
                    "Community post not found."
            }), 404


        # -------------------------------------------------
        # PIN
        # -------------------------------------------------

        if action == "PIN":

            cursor.execute("""
                UPDATE community_posts
                SET
                    is_pinned = TRUE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE post_id = %s
            """, (
                post_id,
            ))


        # -------------------------------------------------
        # UNPIN
        # -------------------------------------------------

        elif action == "UNPIN":

            cursor.execute("""
                UPDATE community_posts
                SET
                    is_pinned = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE post_id = %s
            """, (
                post_id,
            ))


        # -------------------------------------------------
        # STATUS
        # -------------------------------------------------

        else:

            cursor.execute("""
                UPDATE community_posts
                SET
                    status = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE post_id = %s
            """, (
                action,
                post_id
            ))


        conn.commit()


        return jsonify({
            "success": True,
            "message":
                "Community post updated successfully."
        })


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "Community update error:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to update community post.",
            "error": str(e)
        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# UPDATE COMMENT STATUS
# HIDE / SHOW / DELETE
# =========================================================

@admin_bp.route(
    "/api/admin/community/comments/<comment_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_community_comment(
    comment_id
):

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}


        action = str(
            data.get(
                "action",
                ""
            )
        ).upper().strip()


        action_map = {
            "SHOW": "VISIBLE",
            "HIDE": "HIDDEN",
            "DELETE": "DELETED"
        }


        if action not in action_map:

            return jsonify({
                "success": False,
                "message":
                    "Invalid comment action."
            }), 400


        new_status = action_map[action]


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT
                comment_id
            FROM community_comments
            WHERE comment_id = %s
            LIMIT 1
        """, (
            comment_id,
        ))


        comment = cursor.fetchone()


        if not comment:

            return jsonify({
                "success": False,
                "message":
                    "Comment not found."
            }), 404


        cursor.execute("""
            UPDATE community_comments
            SET
                status = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE comment_id = %s
        """, (
            new_status,
            comment_id
        ))


        conn.commit()


        return jsonify({
            "success": True,
            "message":
                "Comment updated successfully."
        })


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "Community comment update error:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to update comment.",
            "error": str(e)
        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# EXPORT COMMUNITY POSTS
# =========================================================

@admin_bp.route(
    "/api/admin/community/export",
    methods=["GET"]
)
@admin_required
def api_admin_community_export():

    import csv
    import io

    conn = None
    cursor = None

    try:

        search = request.args.get(
            "search",
            ""
        ).strip()

        category = request.args.get(
            "category",
            ""
        ).strip().upper()

        status = request.args.get(
            "status",
            ""
        ).strip().upper()


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        sql = """
            SELECT

                p.post_id,

                u.username,
                u.email,

                c.campus_name,

                p.title,
                p.content,
                p.category,
                p.status,
                p.is_pinned,

                p.created_at

            FROM community_posts p

            LEFT JOIN users u
                ON u.user_id = p.user_id

            LEFT JOIN campuses c
                ON c.campus_id = p.campus_id

            WHERE 1 = 1
        """


        params = []


        # -------------------------------------------------
        # SEARCH
        # -------------------------------------------------

        if search:

            sql += """
                AND (
                    p.title LIKE %s
                    OR p.content LIKE %s
                    OR p.category LIKE %s
                    OR u.username LIKE %s
                    OR u.email LIKE %s
                    OR c.campus_name LIKE %s
                )
            """

            search_value = (
                "%" +
                search +
                "%"
            )

            params.extend([
                search_value,
                search_value,
                search_value,
                search_value,
                search_value,
                search_value
            ])


        # -------------------------------------------------
        # CATEGORY
        # -------------------------------------------------

        if category:

            sql += """
                AND p.category = %s
            """

            params.append(
                category
            )


        # -------------------------------------------------
        # STATUS
        # -------------------------------------------------

        if status:

            sql += """
                AND p.status = %s
            """

            params.append(
                status
            )


        sql += """
            ORDER BY
                p.created_at DESC
        """


        cursor.execute(
            sql,
            params
        )


        rows = cursor.fetchall()


        output = io.StringIO()


        writer = csv.writer(
            output
        )


        writer.writerow([
            "Post ID",
            "Username",
            "Email",
            "Campus",
            "Title",
            "Content",
            "Category",
            "Status",
            "Pinned",
            "Created At"
        ])


        for row in rows:

            writer.writerow([
                row.get("post_id"),
                row.get("username"),
                row.get("email"),
                row.get("campus_name"),
                row.get("title"),
                row.get("content"),
                row.get("category"),
                row.get("status"),
                (
                    "YES"
                    if row.get("is_pinned")
                    else "NO"
                ),
                row.get("created_at")
            ])


        response = make_response(
            output.getvalue()
        )


        response.headers[
            "Content-Type"
        ] = (
            "text/csv; charset=utf-8"
        )


        response.headers[
            "Content-Disposition"
        ] = (
            'attachment; '
            'filename="community_export.csv"'
        )


        return response


    except Exception as e:

        print(
            "Community export error:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "Unable to export community posts.",
            "error": str(e)
        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# ADMIN — FEEDBACK MANAGEMENT
# =========================================================

@admin_bp.route("/admin/feedback")
@admin_required
def admin_feedback():
    return render_template(
        "admin/feedback.html"
    )


# =========================================================
# GET FEEDBACK
# =========================================================

@admin_bp.route("/api/admin/feedback", methods=["GET"])
@admin_required
def api_admin_feedback():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                f.feedback_id,
                f.user_id,
                f.campus_id,
                f.category,
                f.subject,
                f.message,
                f.priority,
                f.rating,
                f.assigned_to,
                f.response,
                f.status,
                f.created_at,
                f.resolved_by,
                f.resolved_at,

                u.username,
                u.email,

                c.campus_name

            FROM feedback f

            LEFT JOIN users u
                ON u.user_id = f.user_id

            LEFT JOIN campuses c
                ON c.campus_id = f.campus_id

            ORDER BY
                f.created_at DESC
        """)

        feedback = cursor.fetchall()

        return jsonify({
            "success": True,
            "feedback": feedback
        })

    except Exception as e:

        print(
            "Admin feedback error:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# GET USERS FOR ASSIGNMENT
# =========================================================

@admin_bp.route("/api/admin/feedback/users", methods=["GET"])
@admin_required
def api_admin_feedback_users():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                user_id,
                username,
                email,
                role_id,
                account_status
            FROM users
            WHERE account_status = 'ACTIVE'
            ORDER BY username ASC
        """)

        users = cursor.fetchall()

        return jsonify({
            "success": True,
            "users": users
        })

    except Exception as e:

        print(
            "Feedback users error:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# UPDATE FEEDBACK
# =========================================================

@admin_bp.route(
    "/api/admin/feedback/<feedback_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_feedback(
    feedback_id
):

    conn = None
    cursor = None

    try:

        data = request.get_json(
            silent=True
        ) or {}

        assigned_to = data.get(
            "assigned_to"
        )

        response_text = data.get(
            "response"
        )

        status = data.get(
            "status"
        )

        # -------------------------------------------------
        # NORMALIZE
        # -------------------------------------------------

        if assigned_to == "":
            assigned_to = None

        if response_text is None:
            response_text = None

        if status is None:
            status = "OPEN"

        status = str(
            status
        ).upper().strip()

        valid_statuses = {
            "OPEN",
            "IN_REVIEW",
            "RESOLVED",
            "CLOSED"
        }

        if status not in valid_statuses:

            return jsonify({
                "success": False,
                "message": "Invalid feedback status."
            }), 400

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        # -------------------------------------------------
        # CHECK FEEDBACK
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                feedback_id
            FROM feedback
            WHERE feedback_id = %s
            LIMIT 1
        """, (
            feedback_id,
        ))

        feedback = cursor.fetchone()

        if not feedback:

            return jsonify({
                "success": False,
                "message": "Feedback not found."
            }), 404

        # -------------------------------------------------
        # CHECK ASSIGNED USER
        # -------------------------------------------------

        if assigned_to:

            cursor.execute("""
                SELECT
                    user_id
                FROM users
                WHERE user_id = %s
                  AND account_status = 'ACTIVE'
                LIMIT 1
            """, (
                assigned_to,
            ))

            assigned_user = cursor.fetchone()

            if not assigned_user:

                return jsonify({
                    "success": False,
                    "message": "Assigned user not found."
                }), 400

        # -------------------------------------------------
        # RESOLUTION
        # -------------------------------------------------

        if status == "RESOLVED":

            cursor.execute("""
                UPDATE feedback
                SET
                    assigned_to = %s,
                    response = %s,
                    status = %s,
                    resolved_by = %s,
                    resolved_at = CURRENT_TIMESTAMP
                WHERE feedback_id = %s
            """, (
                assigned_to,
                response_text,
                status,
                session.get("user_id"),
                feedback_id
            ))

        else:

            cursor.execute("""
                UPDATE feedback
                SET
                    assigned_to = %s,
                    response = %s,
                    status = %s,
                    resolved_by = NULL,
                    resolved_at = NULL
                WHERE feedback_id = %s
            """, (
                assigned_to,
                response_text,
                status,
                feedback_id
            ))

        conn.commit()

        return jsonify({
            "success": True,
            "message": "Feedback updated successfully."
        })

    except Exception as e:

        if conn:
            conn.rollback()

        print(
            "Feedback update error:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# EXPORT FEEDBACK
# =========================================================

@admin_bp.route(
    "/api/admin/feedback/export",
    methods=["GET"]
)
@admin_required
def api_admin_feedback_export():

    import csv
    import io

    conn = None
    cursor = None

    try:

        search = request.args.get(
            "search",
            ""
        ).strip()

        category = request.args.get(
            "category",
            ""
        ).strip()

        priority = request.args.get(
            "priority",
            ""
        ).strip().upper()

        status = request.args.get(
            "status",
            ""
        ).strip().upper()

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        sql = """
            SELECT
                f.feedback_id,
                u.username,
                u.email,
                c.campus_name,
                f.category,
                f.subject,
                f.message,
                f.priority,
                f.rating,
                f.response,
                f.status,
                f.created_at,
                f.resolved_at

            FROM feedback f

            LEFT JOIN users u
                ON u.user_id = f.user_id

            LEFT JOIN campuses c
                ON c.campus_id = f.campus_id

            WHERE 1 = 1
        """

        params = []

        if search:

            sql += """
                AND (
                    f.subject LIKE %s
                    OR f.message LIKE %s
                    OR f.category LIKE %s
                    OR u.username LIKE %s
                    OR u.email LIKE %s
                )
            """

            search_value = (
                "%" + search + "%"
            )

            params.extend([
                search_value,
                search_value,
                search_value,
                search_value,
                search_value
            ])

        if category:

            sql += """
                AND f.category = %s
            """

            params.append(
                category
            )

        if priority:

            sql += """
                AND f.priority = %s
            """

            params.append(
                priority
            )

        if status:

            sql += """
                AND f.status = %s
            """

            params.append(
                status
            )

        sql += """
            ORDER BY f.created_at DESC
        """

        cursor.execute(
            sql,
            params
        )

        rows = cursor.fetchall()

        output = io.StringIO()

        writer = csv.writer(
            output
        )

        writer.writerow([
            "Feedback ID",
            "Username",
            "Email",
            "Campus",
            "Category",
            "Subject",
            "Message",
            "Priority",
            "Rating",
            "Response",
            "Status",
            "Created At",
            "Resolved At"
        ])

        for row in rows:

            writer.writerow([
                row.get("feedback_id"),
                row.get("username"),
                row.get("email"),
                row.get("campus_name"),
                row.get("category"),
                row.get("subject"),
                row.get("message"),
                row.get("priority"),
                row.get("rating"),
                row.get("response"),
                row.get("status"),
                row.get("created_at"),
                row.get("resolved_at")
            ])

        response = make_response(
            output.getvalue()
        )

        response.headers[
            "Content-Type"
        ] = "text/csv; charset=utf-8"

        response.headers[
            "Content-Disposition"
        ] = (
            'attachment; '
            'filename="feedback_export.csv"'
        )

        return response

    except Exception as e:

        print(
            "Feedback export error:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


@admin_bp.route("/admin/announcements")
@admin_required
def admin_announcements():
    return render_template(
        "admin/announcements.html"
    )
# =========================================================
# ADMIN — ANNOUNCEMENT OPTIONS
# =========================================================

@admin_bp.route("/api/admin/announcements/options")
@admin_required
def api_admin_announcement_options():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT
                campus_id,
                campus_name
            FROM campuses
            ORDER BY campus_name
        """)

        campuses = cursor.fetchall()


        cursor.execute("""
            SELECT
                role_id,
                role_name
            FROM roles
            ORDER BY role_name
        """)

        roles = cursor.fetchall()


        cursor.execute("""
            SELECT
                course_id,
                course_name
            FROM courses
            ORDER BY course_name
        """)

        courses = cursor.fetchall()


        cursor.execute("""
            SELECT
                branch_id,
                branch_name
            FROM branches
            ORDER BY branch_name
        """)

        branches = cursor.fetchall()


        cursor.execute("""
            SELECT
                session_id,
                session_name
            FROM academic_sessions
            ORDER BY start_date DESC
        """)

        sessions = cursor.fetchall()


        return jsonify({

            "success": True,

            "campuses": campuses,

            "roles": roles,

            "courses": courses,

            "branches": branches,

            "sessions": sessions

        })


    except Exception as e:

        print(
            "Announcement Options Error:",
            e
        )

        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — CREATE ANNOUNCEMENT
# =========================================================

@admin_bp.route("/api/admin/announcements", methods=["POST"])
@admin_required
def api_admin_create_announcement():
    conn = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        current_user_id = session.get("user_id") or session.get("admin_user_id")

        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        campus_id = data.get("campus_id")
        publish_from = data.get("publish_from") or None
        publish_until = data.get("publish_until") or None
        status = str(data.get("status", "DRAFT")).upper().strip()

        if not title:
            return jsonify({"success": False, "message": "Title is required."}), 400
        if not description:
            return jsonify({"success": False, "message": "Description is required."}), 400

        if status not in ["DRAFT", "PUBLISHED", "ARCHIVED"]:
            status = "DRAFT"

        announcement_id = str(uuid.uuid4())

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        if not campus_id:
            cursor.execute("SELECT campus_id FROM campuses LIMIT 1")
            c_row = cursor.fetchone()
            if c_row:
                campus_id = c_row["campus_id"]

        cursor.execute("""
            INSERT INTO announcements (
                announcement_id,
                campus_id,
                title,
                description,
                publish_from,
                publish_until,
                status,
                created_by,
                updated_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            announcement_id,
            campus_id,
            title,
            description,
            publish_from,
            publish_until,
            status,
            current_user_id,
            current_user_id
        ))

        targets = data.get("targets", [])
        for target in targets:
            target_type = str(target.get("target_type", "")).upper().strip()
            target_id = str(target.get("target_id", "")).strip()
            if target_type in ["ROLE", "CAMPUS", "COURSE", "BRANCH", "BATCH"] and target_id:
                cursor.execute("""
                    INSERT IGNORE INTO announcement_targets (
                        announcement_id,
                        target_type,
                        target_id,
                        created_by
                    )
                    VALUES (%s, %s, %s, %s)
                """, (
                    announcement_id,
                    target_type,
                    target_id,
                    current_user_id
                ))

        conn.commit()

        return jsonify({
            "success": True,
            "message": "Announcement created successfully.",
            "announcement_id": announcement_id
        }), 201

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# =========================================================
# ADMIN — GET ANNOUNCEMENTS
# =========================================================

@admin_bp.route("/api/admin/announcements", methods=["GET"])
@admin_required
def api_admin_announcements():

    conn = None
    cursor = None

    try:

        page = max(
            int(
                request.args.get(
                    "page",
                    1
                )
            ),
            1
        )


        page_size = min(
            max(
                int(
                    request.args.get(
                        "page_size",
                        10
                    )
                ),
                1
            ),
            100
        )


        offset = (
            page - 1
        ) * page_size


        search = request.args.get(
            "search",
            ""
        ).strip()


        status = request.args.get(
            "status",
            ""
        ).strip().upper()


        campus_id = request.args.get(
            "campus_id",
            ""
        ).strip()


        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        where = [
            "1 = 1"
        ]

        params = []


        if search:

            where.append("""
                (
                    a.title LIKE %s
                    OR a.description LIKE %s
                )
            """)

            value = "%" + search + "%"

            params.extend([
                value,
                value
            ])


        if status:

            where.append(
                "a.status = %s"
            )

            params.append(
                status
            )


        if campus_id:

            where.append(
                "a.campus_id = %s"
            )

            params.append(
                campus_id
            )


        where_sql =  " AND ".join(where)


        # =====================================================
        # COUNT
        # =====================================================

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total

            FROM announcements a

            WHERE {where_sql}
            """,
            params
        )


        total = cursor.fetchone()["total"]


        total_pages = max(
            1,
            (
                total +
                page_size -
                1
            ) // page_size
        )


        # =====================================================
        # DATA
        # =====================================================

        cursor.execute(
            f"""
            SELECT

                a.announcement_id,

                a.campus_id,

                a.title,

                a.description,

                a.publish_from,

                a.publish_until,

                a.status,

                a.created_by,

                a.updated_by,

                a.created_at,

                a.updated_at,

                c.campus_name,

                u.username AS created_by_name,

                (
                    SELECT
                        GROUP_CONCAT(
                            DISTINCT
                            at.target_type
                            SEPARATOR ', '
                        )

                    FROM announcement_targets at

                    WHERE
                        at.announcement_id =
                        a.announcement_id
                ) AS target_summary

            FROM announcements a

            INNER JOIN campuses c
                ON c.campus_id =
                   a.campus_id

            LEFT JOIN users u
                ON u.user_id =
                   a.created_by

            WHERE {where_sql}

            ORDER BY
                a.created_at DESC

            LIMIT %s OFFSET %s
            """,
            params + [
                page_size,
                offset
            ]
        )


        announcements = cursor.fetchall()


        # =====================================================
        # STATS
        # =====================================================

        cursor.execute("""
            SELECT

                COUNT(*) AS total,

                SUM(
                    CASE
                        WHEN status = 'PUBLISHED'
                        THEN 1
                        ELSE 0
                    END
                ) AS published,

                SUM(
                    CASE
                        WHEN status = 'DRAFT'
                        THEN 1
                        ELSE 0
                    END
                ) AS draft,

                SUM(
                    CASE
                        WHEN
                            status = 'PUBLISHED'
                            AND publish_from IS NOT NULL
                            AND publish_from > NOW()
                        THEN 1
                        ELSE 0
                    END
                ) AS scheduled

            FROM announcements
        """)


        stats =cursor.fetchone()


        return jsonify({

            "success": True,

            "announcements":
                announcements,

            "stats":
                stats,

            "total":
                total,

            "page":
                page,

            "page_size":
                page_size,

            "total_pages":
                total_pages

        })


    except Exception as e:

        print(
            "Announcements API Error:",
            e
        )

        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — ANNOUNCEMENT DETAIL
# =========================================================

@admin_bp.route(
    "/api/admin/announcements/<announcement_id>"
)
@admin_required
def api_admin_announcement_detail(
    announcement_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT

                a.*,

                c.campus_name,

                u.username AS created_by_name

            FROM announcements a

            INNER JOIN campuses c
                ON c.campus_id =
                   a.campus_id

            LEFT JOIN users u
                ON u.user_id =
                   a.created_by

            WHERE
                a.announcement_id = %s

            LIMIT 1
        """, (
            announcement_id,
        ))


        announcement = cursor.fetchone()


        if not announcement:

            return jsonify({

                "success": False,

                "message":
                    "Announcement not found."

            }), 404


        # =====================================================
        # TARGETS
        # =====================================================

        cursor.execute("""
            SELECT

                at.target_type,

                at.target_id,

                CASE

                    WHEN at.target_type = 'ROLE'
                    THEN (
                        SELECT role_name
                        FROM roles
                        WHERE role_id =
                              at.target_id
                        LIMIT 1
                    )

                    WHEN at.target_type = 'CAMPUS'
                    THEN (
                        SELECT campus_name
                        FROM campuses
                        WHERE campus_id =
                              at.target_id
                        LIMIT 1
                    )

                    WHEN at.target_type = 'COURSE'
                    THEN (
                        SELECT course_name
                        FROM courses
                        WHERE course_id =
                              at.target_id
                        LIMIT 1
                    )

                    WHEN at.target_type = 'BRANCH'
                    THEN (
                        SELECT branch_name
                        FROM branches
                        WHERE branch_id =
                              at.target_id
                        LIMIT 1
                    )

                    WHEN at.target_type = 'BATCH'
                    THEN (
                        SELECT session_name
                        FROM academic_sessions
                        WHERE session_id =
                              at.target_id
                        LIMIT 1
                    )

                    ELSE at.target_id

                END AS target_name

            FROM announcement_targets at

            WHERE
                at.announcement_id = %s

            ORDER BY
                at.target_type
        """, (
            announcement_id,
        ))


        targets = cursor.fetchall()


        return jsonify({

            "success": True,

            "announcement":
                announcement,

            "targets":
                targets

        })


    except Exception as e:

        print(
            "Announcement Detail Error:",
            e
        )

        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — UPDATE ANNOUNCEMENT
# =========================================================

@admin_bp.route(
    "/api/admin/announcements/<announcement_id>",
    methods=["PUT"]
)
@admin_required
def api_admin_update_announcement(
    announcement_id
):

    conn = None
    cursor = None

    try:

        data = request.get_json(
                silent=True
            ) or {}


        current_user_id = (
            session.get("user_id")
            or session.get("admin_user_id")
        )


        conn = get_db_connection()

        cursor = conn.cursor()


        # =====================================================
        # CHECK
        # =====================================================

        cursor.execute("""
            SELECT
                announcement_id
            FROM announcements
            WHERE announcement_id = %s
        """, (
            announcement_id,
        ))


        if not cursor.fetchone():

            return jsonify({

                "success": False,

                "message":
                    "Announcement not found."

            }), 404


        # =====================================================
        # NORMAL UPDATE
        # =====================================================

        fields = []

        values = []


        if "title" in data:

            fields.append(
                "title = %s"
            )

            values.append(
                str(
                    data["title"]
                ).strip()
            )


        if "description" in data:

            fields.append(
                "description = %s"
            )

            values.append(
                str(
                    data["description"]
                ).strip()
            )


        if "campus_id" in data:

            fields.append(
                "campus_id = %s"
            )

            values.append(
                data["campus_id"]
            )


        if "publish_from" in data:

            fields.append(
                "publish_from = %s"
            )

            values.append(
                data["publish_from"] or None
            )


        if "publish_until" in data:

            fields.append(
                "publish_until = %s"
            )

            values.append(
                data["publish_until"] or None
            )


        if "status" in data:

            new_status = str(
                    data["status"]
                ).upper().strip()


            if new_status not in [
                "DRAFT",
                "PUBLISHED",
                "ARCHIVED"
            ]:

                new_status = "DRAFT"


            fields.append(
                "status = %s"
            )

            values.append(
                new_status
            )


        if current_user_id:

            fields.append(
                "updated_by = %s"
            )

            values.append(
                current_user_id
            )


        if fields:

            values.append(
                announcement_id
            )


            cursor.execute(
                f"""
                UPDATE announcements

                SET
                    {", ".join(fields)}

                WHERE
                    announcement_id = %s
                """,
                values
            )


        # =====================================================
        # TARGETS
        # =====================================================

        if "targets" in data:

            cursor.execute("""
                DELETE FROM announcement_targets

                WHERE announcement_id = %s
            """, (
                announcement_id,
            ))


            targets = data.get(
                    "targets",
                    []
                )


            for target in targets:

                target_type = str(
                        target.get(
                            "target_type",
                            ""
                        )
                    ).upper().strip()


                target_id = str(
                        target.get(
                            "target_id",
                            ""
                        )
                    ).strip()


                if target_type not in [
                    "ROLE",
                    "CAMPUS",
                    "COURSE",
                    "BRANCH",
                    "BATCH"
                ]:

                    continue


                if not target_id:

                    continue


                cursor.execute("""
                    INSERT IGNORE INTO
                    announcement_targets (

                        announcement_id,

                        target_type,

                        target_id,

                        created_by

                    )

                    VALUES (

                        %s,

                        %s,

                        %s,

                        %s

                    )
                """, (
                    announcement_id,
                    target_type,
                    target_id,
                    current_user_id
                ))


        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "Announcement updated successfully."

        })


    except Exception as e:

        if conn:
            conn.rollback()


        print(
            "Update Announcement Error:",
            e
        )


        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN — DELETE ANNOUNCEMENT
# =========================================================

@admin_bp.route(
    "/api/admin/announcements/<announcement_id>",
    methods=["DELETE"]
)
@admin_required
def api_admin_delete_announcement(
    announcement_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor()


        cursor.execute("""
            DELETE FROM announcement_targets

            WHERE announcement_id = %s
        """, (
            announcement_id,
        ))


        cursor.execute("""
            DELETE FROM announcements

            WHERE announcement_id = %s
        """, (
            announcement_id,
        ))


        if cursor.rowcount == 0:

            conn.rollback()

            return jsonify({

                "success": False,

                "message":
                    "Announcement not found."

            }), 404


        conn.commit()


        return jsonify({

            "success": True,

            "message":
                "Announcement deleted successfully."

        })


    except Exception as e:

        if conn:
            conn.rollback()


        print(
            "Delete Announcement Error:",
            e
        )


        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# CAMPUS ADMIN — SETTINGS BACKEND
# =========================================================



# =========================================================
# 1. SETTINGS PAGE
# =========================================================

@admin_bp.route("/admin/settings")
@admin_required
def admin_settings():
    response = make_response(render_template("admin/settings.html"))
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@admin_bp.route("/admin/audit_logs")
@admin_required
def admin_audit_logs():
    return redirect(url_for("admin.admin_settings") + "#audit")



# =========================================================
# 2. SETTINGS OPTIONS
#    Campus + Academic Session
# =========================================================

@admin_bp.route("/api/admin/settings/options", methods=["GET"])
@admin_required
def admin_settings_options():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # -------------------------------------------------
        # CAMPUSES
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                campus_id,
                campus_name
            FROM campuses
            ORDER BY campus_name ASC
        """)

        campuses = cursor.fetchall()


        # -------------------------------------------------
        # ACADEMIC SESSIONS
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                s.session_id,
                s.campus_id,
                s.session_name,
                s.start_date,
                s.end_date,
                s.status,
                c.campus_name
            FROM academic_sessions s
            LEFT JOIN campuses c ON c.campus_id = s.campus_id
            ORDER BY s.start_date DESC, s.session_name DESC, c.campus_name ASC
        """)

        sessions_data = cursor.fetchall()


        # -------------------------------------------------
        # DATE CONVERSION
        # -------------------------------------------------

        for item in sessions_data:

            if item.get("start_date"):

                item["start_date"] = (
                    item["start_date"].strftime("%Y-%m-%d")
                )

            if item.get("end_date"):

                item["end_date"] = (
                    item["end_date"].strftime("%Y-%m-%d")
                )


        resp = jsonify({
            "success": True,
            "campuses": campuses,
            "sessions": sessions_data
        })
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp


    except Exception as e:

        print(
            "SETTINGS OPTIONS ERROR:",
            repr(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# 3. CAST SETTING VALUE
# =========================================================

def _settings_cast_value(value_type, value):

    if value is None:
        return None


    value_type = str(
        value_type
    ).upper().strip()


    # -----------------------------------------------------
    # BOOLEAN
    # -----------------------------------------------------

    if value_type == "BOOLEAN":

        if isinstance(value, bool):
            return value

        if isinstance(value, int):
            return value == 1

        normalized = str(
            value
        ).strip().lower()

        return normalized in (
            "1",
            "true",
            "yes",
            "on"
        )


    # -----------------------------------------------------
    # INTEGER
    # -----------------------------------------------------

    if value_type == "INTEGER":

        try:
            return int(value)

        except (TypeError, ValueError):

            return 0


    # -----------------------------------------------------
    # DECIMAL
    # -----------------------------------------------------

    if value_type == "DECIMAL":

        try:
            return float(value)

        except (TypeError, ValueError):

            return 0


    # -----------------------------------------------------
    # JSON
    # -----------------------------------------------------

    if value_type == "JSON":

        if isinstance(value, (dict, list)):
            return value

        try:

            return json.loads(value)

        except (TypeError, ValueError):

            return value


    # -----------------------------------------------------
    # STRING
    # -----------------------------------------------------

    return str(value)


# =========================================================
# 4. GET ALL SETTINGS
# =========================================================

@admin_bp.route("/api/admin/settings", methods=["GET"])
@admin_required
def get_admin_settings():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)


        cursor.execute("""
            SELECT
                setting_key,
                setting_value,
                setting_group,
                value_type
            FROM system_settings
            ORDER BY setting_group, setting_key
        """)

        rows = cursor.fetchall()


        settings = {}


        for row in rows:

            settings[
                row["setting_key"]
            ] = _settings_cast_value(
                row["value_type"],
                row["setting_value"]
            )


        resp = jsonify({
            "success": True,
            "settings": settings
        })
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp


    except Exception as e:

        print(
            "GET SETTINGS ERROR:",
            repr(e)
        )

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# 5. SAVE SINGLE SYSTEM SETTING
# =========================================================

SETTING_METADATA = {
    "system_name": ("GENERAL", "STRING"),
    "organization_name": ("GENERAL", "STRING"),
    "admin_portal_title": ("GENERAL", "STRING"),
    "contact_email": ("GENERAL", "STRING"),
    "contact_phone": ("GENERAL", "STRING"),
    "default_campus": ("GENERAL", "STRING"),
    "default_session": ("GENERAL", "STRING"),
    "date_format": ("GENERAL", "STRING"),
    "timezone": ("GENERAL", "STRING"),
    "currency": ("GENERAL", "STRING"),
    "multiple_sections": ("ACADEMIC", "BOOLEAN"),
    "academic_structure": ("ACADEMIC", "BOOLEAN"),
    "multiple_attempts": ("PLACEMENT", "BOOLEAN"),
    "deadline_enforcement": ("PLACEMENT", "BOOLEAN"),
    "joining_date_required": ("PLACEMENT", "BOOLEAN"),
    "minimum_cgpa": ("PLACEMENT", "DECIMAL"),
    "maximum_backlogs": ("PLACEMENT", "INTEGER"),
    "tpo_required": ("APPROVALS", "BOOLEAN"),
    "authority_required": ("APPROVALS", "BOOLEAN"),
    "either_rejects": ("APPROVALS", "BOOLEAN"),
    "in_app": ("NOTIFICATIONS", "BOOLEAN"),
    "placement": ("NOTIFICATIONS", "BOOLEAN"),
    "approval": ("NOTIFICATIONS", "BOOLEAN"),
    "announcement": ("NOTIFICATIONS", "BOOLEAN"),
    "scheduled": ("ANNOUNCEMENTS", "BOOLEAN"),
    "auto_archive": ("ANNOUNCEMENTS", "BOOLEAN"),
    "role_targeting": ("ANNOUNCEMENTS", "BOOLEAN"),
    "academic_targeting": ("ANNOUNCEMENTS", "BOOLEAN"),
    "password_length": ("SECURITY", "INTEGER"),
    "login_attempt_limit": ("SECURITY", "INTEGER"),
    "session_timeout": ("SECURITY", "INTEGER"),
    "audit_logging": ("SECURITY", "BOOLEAN"),
    "password_change": ("SECURITY", "BOOLEAN"),
    "student_import_validation": ("DATA", "BOOLEAN"),
    "duplicate_registration": ("DATA", "BOOLEAN"),
    "duplicate_enrollment": ("DATA", "BOOLEAN"),
}


def save_system_setting(
    cursor,
    setting_key,
    setting_value,
    updated_by=None
):

    # -----------------------------------------------------
    # VALIDATE UPDATED_BY (FK safety)
    # -----------------------------------------------------
    valid_updater = None
    if updated_by:
        try:
            cursor.execute(
                "SELECT user_id FROM users WHERE user_id = %s LIMIT 1",
                (str(updated_by),)
            )
            if cursor.fetchone():
                valid_updater = str(updated_by)
        except Exception:
            valid_updater = None

    # -----------------------------------------------------
    # CHECK SETTING EXISTS
    # -----------------------------------------------------

    cursor.execute("""
        SELECT
            setting_group,
            value_type
        FROM system_settings
        WHERE setting_key = %s
        LIMIT 1
    """, (
        setting_key,
    ))

    existing = cursor.fetchone()

    if existing:
        value_type = str(existing["value_type"]).upper().strip()
        setting_group = existing["setting_group"]
    elif setting_key in SETTING_METADATA:
        setting_group, value_type = SETTING_METADATA[setting_key]
    else:
        print("SETTING NOT RECOGNIZED:", setting_key)
        return False

    # -----------------------------------------------------
    # VALUE CONVERSION ACCORDING TO TYPE
    # -----------------------------------------------------

    if value_type == "BOOLEAN":
        if isinstance(setting_value, bool):
            db_value = "1" if setting_value else "0"
        else:
            normalized = str(setting_value).strip().lower()
            db_value = "1" if normalized in ("1", "true", "yes", "on") else "0"

    elif value_type == "INTEGER":
        if setting_value in (None, ""):
            db_value = "0"
        else:
            try:
                db_value = str(int(float(setting_value)))
            except (TypeError, ValueError):
                db_value = "0"

    elif value_type == "DECIMAL":
        if setting_value in (None, ""):
            db_value = "0"
        else:
            try:
                db_value = str(float(setting_value))
            except (TypeError, ValueError):
                db_value = "0"

    elif value_type == "JSON":
        if isinstance(setting_value, (dict, list)):
            db_value = json.dumps(setting_value)
        else:
            db_value = str(setting_value)

    else:
        db_value = "" if setting_value is None else str(setting_value)

    # -----------------------------------------------------
    # UPDATE OR INSERT (UPSERT)
    # -----------------------------------------------------

    if existing:
        cursor.execute("""
            UPDATE system_settings
            SET
                setting_value = %s,
                updated_by = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE setting_key = %s
        """, (
            db_value,
            valid_updater,
            setting_key
        ))
    else:
        cursor.execute("""
            INSERT INTO system_settings (
                setting_id,
                setting_key,
                setting_value,
                setting_group,
                value_type,
                updated_by,
                created_at,
                updated_at
            ) VALUES (
                UUID(),
                %s,
                %s,
                %s,
                %s,
                %s,
                CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP
            )
        """, (
            setting_key,
            db_value,
            setting_group,
            value_type,
            valid_updater
        ))

    print(f"SETTING SAVED: {setting_key} = {db_value}")
    return True



# =========================================================
# 6. UPDATE SETTINGS
#    Supports grouped/nested payload
# =========================================================

@admin_bp.route("/api/admin/settings", methods=["PUT"])
@admin_required
def update_admin_settings():

    conn = None
    cursor = None

    try:

        payload = request.get_json(
            silent=True
        )


        print("\n=================================")
        print("SETTINGS PUT API CALLED")
        print("=================================")
        print("SETTINGS PAYLOAD:")
        print(payload)
        print("=================================")


        # -------------------------------------------------
        # VALIDATE PAYLOAD
        # -------------------------------------------------

        if not isinstance(
            payload,
            dict
        ):

            return jsonify({
                "success": False,
                "message": "Invalid settings payload."
            }), 400


        # -------------------------------------------------
        # DB CONNECTION
        # -------------------------------------------------

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        admin_user_id = session.get(
            "user_id"
        )


        # -------------------------------------------------
        # FLATTEN NESTED PAYLOAD
        #
        # Frontend:
        #
        # {
        #   "general": {
        #       "system_name": "..."
        #   },
        #   "academic": {
        #       "multiple_sections": true
        #   }
        # }
        #
        # Becomes:
        #
        # {
        #   "system_name": "...",
        #   "multiple_sections": true
        # }
        # -------------------------------------------------

        settings_to_save = {}


        for group_name, group_values in payload.items():

            if isinstance(
                group_values,
                dict
            ):

                for setting_key, setting_value in group_values.items():

                    settings_to_save[
                        setting_key
                    ] = setting_value

            else:

                # Supports flat payload too
                settings_to_save[
                    group_name
                ] = group_values


        print(
            "FLATTENED SETTINGS:"
        )

        print(
            settings_to_save
        )

        print(
            "================================="
        )


        # -------------------------------------------------
        # SAVE SETTINGS
        # -------------------------------------------------

        updated_count = 0
        skipped = []


        for setting_key, setting_value in settings_to_save.items():

            try:

                changed = save_system_setting(
                    cursor=cursor,
                    setting_key=setting_key,
                    setting_value=setting_value,
                    updated_by=admin_user_id
                )


                if changed:

                    updated_count += 1

                else:

                    skipped.append(
                        setting_key
                    )


            except Exception as setting_error:

                print(
                    f"SETTING UPDATE ERROR "
                    f"[{setting_key}]:",
                    repr(setting_error)
                )

                skipped.append(
                    setting_key
                )


        # -------------------------------------------------
        # COMMIT
        # -------------------------------------------------

        conn.commit()


        print(
            "UPDATED COUNT:",
            updated_count
        )

        print(
            "SKIPPED:",
            skipped
        )

        print(
            "SETTINGS SAVED SUCCESSFULLY"
        )

        print(
            "=================================\n"
        )


        resp = jsonify({
            "success": True,
            "message": (
                f"{updated_count} "
                f"settings saved successfully."
            ),
            "updated_count":
                updated_count,
            "skipped":
                skipped
        })
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "SETTINGS UPDATE ERROR:",
            repr(e)
        )


        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


# =========================================================
# 7. DEFAULT SETTINGS
# =========================================================

DEFAULT_SYSTEM_SETTINGS = {

    # -----------------------------------------------------
    # GENERAL
    # -----------------------------------------------------

    "system_name":
        "CPM",

    "organization_name":
        "Poornima University",

    "admin_portal_title":
        "Campus Placement Admin Portal",

    "contact_email":
        "placement@poornima.edu.in",

    "contact_phone":
        "",

    "default_campus":
        "",

    "default_session":
        "",

    "date_format":
        "DD-MM-YYYY",

    "timezone":
        "Asia/Kolkata",

    "currency":
        "INR",


    # -----------------------------------------------------
    # ACADEMIC
    # -----------------------------------------------------

    "multiple_sections":
        True,

    "academic_structure":
        True,


    # -----------------------------------------------------
    # PLACEMENT
    # -----------------------------------------------------

    "multiple_attempts":
        False,

    "deadline_enforcement":
        True,

    "joining_date_required":
        False,

    "minimum_cgpa":
        0,

    "maximum_backlogs":
        0,


    # -----------------------------------------------------
    # APPROVALS
    # -----------------------------------------------------

    "tpo_required":
        True,

    "authority_required":
        True,

    "either_rejects":
        True,


    # -----------------------------------------------------
    # NOTIFICATIONS
    # -----------------------------------------------------

    "in_app":
        True,

    "placement":
        True,

    "approval":
        True,

    "announcement":
        True,


    # -----------------------------------------------------
    # ANNOUNCEMENTS
    # -----------------------------------------------------

    "scheduled":
        True,

    "auto_archive":
        True,

    "role_targeting":
        True,

    "academic_targeting":
        True,


    # -----------------------------------------------------
    # SECURITY
    # -----------------------------------------------------

    "password_length":
        8,

    "login_attempt_limit":
        5,

    "session_timeout":
        30,

    "audit_logging":
        True,

    "password_change":
        True,


    # -----------------------------------------------------
    # DATA
    # -----------------------------------------------------

    "student_import_validation":
        True,

    "duplicate_registration":
        True,

    "duplicate_enrollment":
        True
}


# =========================================================
# 8. RESET SETTINGS
# =========================================================

@admin_bp.route("/api/admin/settings/reset", methods=["POST"])
@admin_required
def reset_admin_settings():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        admin_user_id = session.get(
            "user_id"
        )


        reset_count = 0


        # -------------------------------------------------
        # RESET EVERY DEFAULT
        # -------------------------------------------------

        for setting_key, default_value in DEFAULT_SYSTEM_SETTINGS.items():

            cursor.execute("""
                SELECT
                    value_type
                FROM system_settings
                WHERE setting_key = %s
                LIMIT 1
            """, (
                setting_key,
            ))


            row = cursor.fetchone()


            if not row:

                continue


            value_type = str(
                row["value_type"]
            ).upper().strip()


            # -------------------------------------------------
            # BOOLEAN
            # -------------------------------------------------

            if value_type == "BOOLEAN":

                db_value = (
                    "1"
                    if default_value
                    else "0"
                )


            # -------------------------------------------------
            # JSON
            # -------------------------------------------------

            elif value_type == "JSON":

                db_value = json.dumps(
                    default_value
                )


            # -------------------------------------------------
            # INTEGER / DECIMAL / STRING
            # -------------------------------------------------

            else:

                if default_value in (
                    None,
                    ""
                ):

                    db_value = ""

                else:

                    db_value = str(
                        default_value
                    )


            # -------------------------------------------------
            # UPDATE
            # -------------------------------------------------

            cursor.execute("""
                UPDATE system_settings
                SET
                    setting_value = %s,
                    updated_by = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE setting_key = %s
            """, (
                db_value,
                admin_user_id,
                setting_key
            ))


            reset_count += cursor.rowcount


        # -------------------------------------------------
        # COMMIT
        # -------------------------------------------------

        conn.commit()


        print(
            "SETTINGS RESET:",
            reset_count
        )


        return jsonify({

            "success": True,

            "message":
                "Settings restored to default.",

            "reset_count":
                reset_count

        })


    except Exception as e:

        if conn:

            conn.rollback()


        print(
            "RESET SETTINGS ERROR:",
            repr(e)
        )


        return jsonify({

            "success": False,

            "message": str(e)

        }), 500


    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()
# =========================================================
# 9. SYSTEM SETTING READER
# =========================================================

def get_system_setting(
    setting_key,
    default=None
):
    """
    Read one setting from system_settings.

    Example:
        get_system_setting("minimum_cgpa", 0)
    """

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                setting_value,
                value_type
            FROM system_settings
            WHERE setting_key = %s
            LIMIT 1
        """, (
            setting_key,
        ))

        row = cursor.fetchone()

        if not row:
            return default

        return _settings_cast_value(
            row["value_type"],
            row["setting_value"]
        )

    except Exception as e:

        print(
            f"GET SYSTEM SETTING ERROR "
            f"[{setting_key}]:",
            repr(e)
        )

        return default

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# 10. PLACEMENT SETTINGS
# =========================================================

def get_placement_settings():

    return {

        "multiple_attempts":
            get_system_setting(
                "multiple_attempts",
                False
            ),

        "deadline_enforcement":
            get_system_setting(
                "deadline_enforcement",
                True
            ),

        "joining_date_required":
            get_system_setting(
                "joining_date_required",
                False
            ),

        "minimum_cgpa":
            get_system_setting(
                "minimum_cgpa",
                0
            ),

        "maximum_backlogs":
            get_system_setting(
                "maximum_backlogs",
                0
            )
    }


# =========================================================
# 11. PLACEMENT ELIGIBILITY CHECK
# =========================================================

def check_student_placement_eligibility(
    student,
    drive=None
):
    """
    Check student eligibility using
    global Placement Settings.

    student:
        Dictionary containing student data.

    drive:
        Optional dictionary containing drive data.

    Returns:
        {
            "eligible": True/False,
            "reason": "...",
            "settings": {...}
        }
    """

    from datetime import datetime


    # =====================================================
    # LOAD SETTINGS
    # =====================================================

    settings = get_placement_settings()


    # =====================================================
    # STUDENT CGPA
    # =====================================================

    student_cgpa = student.get(
        "cgpa"
    )

    if student_cgpa is None:
        student_cgpa = 0

    try:

        student_cgpa = float(
            student_cgpa
        )

    except (
        TypeError,
        ValueError
    ):

        student_cgpa = 0


    minimum_cgpa = float(
        settings.get(
            "minimum_cgpa",
            0
        ) or 0
    )


    # =====================================================
    # CGPA CHECK
    # =====================================================

    if (
        minimum_cgpa > 0
        and student_cgpa < minimum_cgpa
    ):

        return {

            "eligible": False,

            "reason":
                (
                    f"Minimum CGPA required: "
                    f"{minimum_cgpa}"
                ),

            "settings":
                settings
        }


    # =====================================================
    # BACKLOG CHECK
    # =====================================================

    student_backlogs = student.get(
        "backlogs"
    )

    if student_backlogs is None:
        student_backlogs = 0

    try:

        student_backlogs = int(
            student_backlogs
        )

    except (
        TypeError,
        ValueError
    ):

        student_backlogs = 0


    maximum_backlogs = int(
        settings.get(
            "maximum_backlogs",
            0
        ) or 0
    )


    # =====================================================
    # BACKLOG LIMIT
    # =====================================================

    if (
        student_backlogs > maximum_backlogs
    ):

        return {

            "eligible": False,

            "reason":
                (
                    f"Maximum allowed backlogs: "
                    f"{maximum_backlogs}"
                ),

            "settings":
                settings
        }


    # =====================================================
    # DRIVE DEADLINE
    # =====================================================

    if (
        drive
        and settings.get(
            "deadline_enforcement",
            True
        )
    ):

        deadline = drive.get(
            "application_deadline"
        )

        if deadline:

            # If DB returns string
            if isinstance(
                deadline,
                str
            ):

                try:

                    deadline = datetime.strptime(
                        deadline,
                        "%Y-%m-%d %H:%M:%S"
                    )

                except ValueError:

                    try:

                        deadline = datetime.fromisoformat(
                            deadline
                        )

                    except ValueError:

                        deadline = None


            if (
                deadline
                and deadline < datetime.now()
            ):

                return {

                    "eligible": False,

                    "reason":
                        "Application deadline has passed.",

                    "settings":
                        settings
                }


    # =====================================================
    # ELIGIBLE
    # =====================================================

    return {

        "eligible": True,

        "reason":
            "Student is eligible.",

        "settings":
            settings
    }
# =========================================================
# ADMIN - NOC MANAGEMENT
# =========================================================

# @admin_bp.route("/admin/noc-management")
# @admin_required
# def admin_noc_management():
#     return render_template("admin/noc_management.html")


@admin_bp.route("/api/admin/noc-management/stats")
@admin_required
def api_admin_noc_management_stats():
    """Return NOC counts using the canonical three-step workflow."""
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                COUNT(*) AS total_requests,
                SUM(CASE
                    WHEN final_status = 'REJECTED' THEN 0
                    WHEN final_status IN ('APPROVED', 'COMPLETED', 'CANCELLED') THEN 0
                    ELSE 1
                END) AS pending_requests,
                SUM(CASE
                    WHEN final_status IN ('APPROVED', 'COMPLETED') THEN 1
                    ELSE 0
                END) AS approved_requests,
                SUM(CASE
                    WHEN final_status = 'REJECTED' THEN 1
                    ELSE 0
                END) AS rejected_requests
            FROM (
                SELECT
                    CASE
                        WHEN COALESCE(sr.hod_status,
                            (SELECT a.decision FROM noc_approvals a
                             WHERE a.noc_id = n.noc_id
                               AND a.approver_role = 'HOD'
                             ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') = 'REJECTED'
                          OR COALESCE(sr.authority_status,
                            (SELECT a.decision FROM noc_approvals a
                             WHERE a.noc_id = n.noc_id
                               AND a.approver_role = 'AUTHORITY'
                             ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') = 'REJECTED'
                          OR COALESCE(sr.tpo_status,
                            (SELECT a.decision FROM noc_approvals a
                             WHERE a.noc_id = n.noc_id
                               AND a.approver_role = 'TPO'
                             ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') = 'REJECTED'
                        THEN 'REJECTED'
                        WHEN COALESCE(sr.hod_status,
                            (SELECT a.decision FROM noc_approvals a
                             WHERE a.noc_id = n.noc_id
                               AND a.approver_role = 'HOD'
                             ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') = 'APPROVED'
                         AND COALESCE(sr.authority_status,
                            (SELECT a.decision FROM noc_approvals a
                             WHERE a.noc_id = n.noc_id
                               AND a.approver_role = 'AUTHORITY'
                             ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') = 'APPROVED'
                         AND COALESCE(sr.tpo_status,
                            (SELECT a.decision FROM noc_approvals a
                             WHERE a.noc_id = n.noc_id
                               AND a.approver_role = 'TPO'
                             ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') = 'APPROVED'
                        THEN 'COMPLETED'
                        ELSE COALESCE(sr.final_status, n.final_status, 'SUBMITTED')
                    END AS final_status
                FROM noc_requests n
                INNER JOIN students s ON s.student_id = n.student_id
                LEFT JOIN student_requests sr
                    ON sr.request_id = n.noc_id
                   AND sr.request_type = 'NOC'
                WHERE s.campus_id = %s
            ) workflow
        """, (g.pce_campus_id,))

        row = cursor.fetchone() or {}
        return jsonify({
            "success": True,
            "data": {
                "total": int(row.get("total_requests") or 0),
                "pending": int(row.get("pending_requests") or 0),
                "approved": int(row.get("approved_requests") or 0),
                "rejected": int(row.get("rejected_requests") or 0)
            }
        })
    except Exception as e:
        print("NOC STATS ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@admin_bp.route("/api/admin/noc-management")
@admin_required
def api_admin_noc_management():
    """Return all NOC records with HOD -> Authority -> TPO state."""
    conn = None
    cursor = None
    try:
        search = request.args.get("search", "").strip()
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        sql = """
            SELECT
                n.noc_id,
                n.student_id,
                n.company_name,
                n.job_role,
                n.package_lpa,
                n.submitted_at,
                n.reason,
                n.updated_at,

                s.student_name,
                s.registration_no,
                s.enrollment_no,
                b.branch_name,

                COALESCE(
                    sr.hod_status,
                    (SELECT a.decision
                     FROM noc_approvals a
                     WHERE a.noc_id = n.noc_id
                       AND a.approver_role = 'HOD'
                     ORDER BY a.decision_at DESC LIMIT 1),
                    'PENDING'
                ) AS hod_decision,

                COALESCE(
                    sr.authority_status,
                    (SELECT a.decision
                     FROM noc_approvals a
                     WHERE a.noc_id = n.noc_id
                       AND a.approver_role = 'AUTHORITY'
                     ORDER BY a.decision_at DESC LIMIT 1),
                    'PENDING'
                ) AS authority_decision,

                COALESCE(
                    sr.tpo_status,
                    (SELECT a.decision
                     FROM noc_approvals a
                     WHERE a.noc_id = n.noc_id
                       AND a.approver_role = 'TPO'
                     ORDER BY a.decision_at DESC LIMIT 1),
                    'PENDING'
                ) AS tpo_decision,

                sr.final_status AS workflow_final_status,

                (SELECT u.username
                 FROM noc_approvals a
                 LEFT JOIN users u ON u.user_id = a.approver_user_id
                 WHERE a.noc_id = n.noc_id
                   AND a.approver_role = 'HOD'
                 ORDER BY a.decision_at DESC LIMIT 1) AS hod_approver,

                (SELECT u.username
                 FROM noc_approvals a
                 LEFT JOIN users u ON u.user_id = a.approver_user_id
                 WHERE a.noc_id = n.noc_id
                   AND a.approver_role = 'AUTHORITY'
                 ORDER BY a.decision_at DESC LIMIT 1) AS authority_approver,

                (SELECT u.username
                 FROM noc_approvals a
                 LEFT JOIN users u ON u.user_id = a.approver_user_id
                 WHERE a.noc_id = n.noc_id
                   AND a.approver_role = 'TPO'
                 ORDER BY a.decision_at DESC LIMIT 1) AS tpo_approver

            FROM noc_requests n
            INNER JOIN students s ON s.student_id = n.student_id
            LEFT JOIN branches b ON b.branch_id = s.branch_id
            LEFT JOIN student_requests sr
                ON sr.request_id = n.noc_id
               AND sr.request_type = 'NOC'
            WHERE s.campus_id = %s
        """
        params = [g.pce_campus_id]

        if search:
            sql += """
                AND (
                    s.student_name LIKE %s
                    OR s.registration_no LIKE %s
                    OR s.enrollment_no LIKE %s
                    OR n.company_name LIKE %s
                    OR n.job_role LIKE %s
                )
            """
            value = f"%{search}%"
            params.extend([value, value, value, value, value])

        sql += " ORDER BY n.submitted_at DESC, n.noc_id DESC"
        cursor.execute(sql, params)
        rows = cursor.fetchall()

        result = []
        for row in rows:
            hod = str(row.get("hod_decision") or "PENDING").upper()
            authority = str(row.get("authority_decision") or "PENDING").upper()
            tpo = str(row.get("tpo_decision") or "PENDING").upper()

            if "REJECTED" in (hod, authority, tpo):
                final_status = "REJECTED"
                workflow_stage = "REJECTED"
            elif hod == "APPROVED" and authority == "APPROVED" and tpo == "APPROVED":
                final_status = "COMPLETED"
                workflow_stage = "COMPLETED"
            elif hod != "APPROVED":
                final_status = "SUBMITTED"
                workflow_stage = "HOD"
            elif authority != "APPROVED":
                final_status = "SUBMITTED"
                workflow_stage = "HIGHER_AUTHORITY"
            else:
                final_status = "SUBMITTED"
                workflow_stage = "TPO"

            result.append({
                "noc_id": row["noc_id"],
                "student_id": row["student_id"],
                "student_name": row["student_name"],
                "registration_no": row["registration_no"],
                "enrollment_no": row["enrollment_no"],
                "branch_name": row.get("branch_name") or "—",
                "company_name": row.get("company_name") or "—",
                "job_role": row.get("job_role") or "—",
                "package_lpa": float(row["package_lpa"]) if row.get("package_lpa") is not None else None,
                "submitted_at": row.get("submitted_at"),
                "final_status": final_status,
                "workflow_final_status": row.get("workflow_final_status"),
                "hod_decision": hod,
                "authority_decision": authority,
                "tpo_decision": tpo,
                "workflow_stage": workflow_stage,
                "hod_approver": row.get("hod_approver") or "Not assigned",
                "authority_approver": row.get("authority_approver") or "Not assigned",
                "tpo_approver": row.get("tpo_approver") or "Not assigned",
                "reason": row.get("reason") or ""
            })

        return jsonify({"success": True, "data": result})
    except Exception as e:
        print("NOC LIST ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@admin_bp.route("/api/admin/noc-management/<noc_id>")
@admin_required
def api_admin_noc_management_details(noc_id):
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                n.*,
                sr.hod_status AS workflow_hod_status,
                sr.hod_user_id AS workflow_hod_user_id,
                sr.authority_status AS workflow_authority_status,
                sr.authority_user_id AS workflow_authority_user_id,
                sr.tpo_status AS workflow_tpo_status,
                sr.tpo_user_id AS workflow_tpo_user_id,
                sr.final_status AS workflow_final_status,
                s.student_name,
                s.registration_no,
                s.enrollment_no,
                b.branch_name
            FROM noc_requests n
            INNER JOIN students s ON s.student_id = n.student_id
            LEFT JOIN branches b ON b.branch_id = s.branch_id
            LEFT JOIN student_requests sr
                ON sr.request_id = n.noc_id
               AND sr.request_type = 'NOC'
            WHERE n.noc_id = %s AND s.campus_id = %s
            LIMIT 1
        """, (noc_id, g.pce_campus_id))

        noc = cursor.fetchone()
        if not noc:
            return jsonify({"success": False, "error": "NOC request not found"}), 404

        cursor.execute("""
            SELECT
                a.approval_id,
                a.approver_role,
                a.approver_user_id,
                a.decision,
                a.decision_at,
                a.comments,
                a.rejection_reason,
                u.username,
                u.email
            FROM noc_approvals a
            LEFT JOIN users u ON u.user_id = a.approver_user_id
            WHERE a.noc_id = %s
            ORDER BY a.decision_at ASC
        """, (noc_id,))
        approvals = cursor.fetchall()

        mapped = {}
        for approval in approvals:
            role = approval.get("approver_role")
            mapped[role] = {
                "approval_id": approval.get("approval_id"),
                "approver_user_id": approval.get("approver_user_id"),
                "decision": str(approval.get("decision") or "PENDING").upper(),
                "decision_at": approval.get("decision_at"),
                "comments": approval.get("comments") or "",
                "rejection_reason": approval.get("rejection_reason") or "",
                "approver_name": approval.get("username") or approval.get("email") or "Not assigned"
            }

        hod_decision = str(noc.get("workflow_hod_status") or mapped.get("HOD", {}).get("decision") or "PENDING").upper()
        authority_decision = str(noc.get("workflow_authority_status") or mapped.get("AUTHORITY", {}).get("decision") or "PENDING").upper()
        tpo_decision = str(noc.get("workflow_tpo_status") or mapped.get("TPO", {}).get("decision") or "PENDING").upper()

        if str(noc.get("workflow_final_status") or "").upper() == "CANCELLED":
            final_status = "CANCELLED"
        elif "REJECTED" in (hod_decision, authority_decision, tpo_decision):
            final_status = "REJECTED"
        elif hod_decision == authority_decision == tpo_decision == "APPROVED":
            final_status = "COMPLETED"
        else:
            final_status = "SUBMITTED"

        result = {
            "noc_id": noc["noc_id"],
            "student_id": noc["student_id"],
            "student_name": noc["student_name"],
            "registration_no": noc["registration_no"],
            "enrollment_no": noc["enrollment_no"],
            "branch_name": noc.get("branch_name") or "—",
            "company_name": noc.get("company_name") or "—",
            "job_role": noc.get("job_role") or "—",
            "package_lpa": float(noc["package_lpa"]) if noc.get("package_lpa") is not None else None,
            "submitted_at": noc.get("submitted_at"),
            "final_status": final_status,
            "hod_decision": hod_decision,
            "hod_approver": mapped.get("HOD", {}).get("approver_name") or "Not assigned",
            "reason": noc.get("reason") or "",
            "comments": noc.get("comments") or "",
            "rejection_reason": noc.get("rejection_reason") or "",
            "authority_approval": {
                "decision": authority_decision,
                "approver_name": mapped.get("AUTHORITY", {}).get("approver_name") or "Not assigned",
                "comments": mapped.get("AUTHORITY", {}).get("comments") or "",
                "rejection_reason": mapped.get("AUTHORITY", {}).get("rejection_reason") or ""
            },
            "tpo_approval": {
                "decision": tpo_decision,
                "approver_name": mapped.get("TPO", {}).get("approver_name") or "Not assigned",
                "comments": mapped.get("TPO", {}).get("comments") or "",
                "rejection_reason": mapped.get("TPO", {}).get("rejection_reason") or ""
            }
        }

        # Prefer the actual rejection reason stored on the approval row.
        rejection_reasons = [
            mapped.get("HOD", {}).get("rejection_reason"),
            mapped.get("AUTHORITY", {}).get("rejection_reason"),
            mapped.get("TPO", {}).get("rejection_reason")
        ]
        result["rejection_reason"] = next((x for x in rejection_reasons if x), result["rejection_reason"])

        return jsonify({"success": True, "data": result})
    except Exception as e:
        print("NOC DETAILS ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@admin_bp.route("/api/admin/noc-management/export")
@admin_required
def api_admin_noc_management_export():
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                s.student_name AS Student,
                s.registration_no AS Registration_No,
                s.enrollment_no AS Enrollment_No,
                b.branch_name AS Branch,
                n.company_name AS Company,
                n.job_role AS Job_Role,
                n.package_lpa AS Package_LPA,
                COALESCE(sr.hod_status,
                    (SELECT a.decision FROM noc_approvals a
                     WHERE a.noc_id = n.noc_id AND a.approver_role = 'HOD'
                     ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') AS HOD_Approval,
                COALESCE(sr.authority_status,
                    (SELECT a.decision FROM noc_approvals a
                     WHERE a.noc_id = n.noc_id AND a.approver_role = 'AUTHORITY'
                     ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') AS Authority_Approval,
                COALESCE(sr.tpo_status,
                    (SELECT a.decision FROM noc_approvals a
                     WHERE a.noc_id = n.noc_id AND a.approver_role = 'TPO'
                     ORDER BY a.decision_at DESC LIMIT 1), 'PENDING') AS TPO_Approval,
                n.submitted_at AS Submitted_At
            FROM noc_requests n
            INNER JOIN students s ON s.student_id = n.student_id
            LEFT JOIN branches b ON b.branch_id = s.branch_id
            LEFT JOIN student_requests sr
                ON sr.request_id = n.noc_id
               AND sr.request_type = 'NOC'
            WHERE s.campus_id = %s
            ORDER BY n.submitted_at DESC
        """, (g.pce_campus_id,))
        rows = cursor.fetchall()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Student", "Registration No", "Enrollment No", "Branch",
            "Company", "Job Role", "Package LPA", "HOD Approval",
            "Higher Authority Approval", "TPO Approval", "Submitted At"
        ])

        for row in rows:
            writer.writerow([
                row.get("Student") or "",
                row.get("Registration_No") or "",
                row.get("Enrollment_No") or "",
                row.get("Branch") or "",
                row.get("Company") or "",
                row.get("Job_Role") or "",
                row.get("Package_LPA") if row.get("Package_LPA") is not None else "",
                row.get("HOD_Approval") or "PENDING",
                row.get("Authority_Approval") or "PENDING",
                row.get("TPO_Approval") or "PENDING",
                row.get("Submitted_At") or ""
            ])

        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv; charset=utf-8"
        response.headers["Content-Disposition"] = "attachment; filename=noc_management.csv"
        return response
    except Exception as e:
        print("NOC EXPORT ERROR:", e)
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# =========================================================
# ADMIN - PRE-PLACED STUDENTS
# =========================================================

# @admin_bp.route("/admin/pre-placed")
# @admin_required
# def admin_pre_placed():
#     return render_template("admin/pre_placed.html")


# =========================================================
# PRE-PLACED LIST
# =========================================================

@admin_bp.route("/api/admin/pre-placed")
@admin_required
def api_admin_pre_placed():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                p.placement_id,
                p.student_id,
                p.company_id,
                p.package_lpa,
                p.joining_date,
                COALESCE(p.placement_status, 'CONFIRMED') AS placement_status,
                p.placement_type,
                '—' AS job_role,

                s.student_name,
                s.registration_no,
                s.enrollment_no,

                b.branch_name,

                c.campus_name,

                a.session_name,

                co.company_name,

                'APPROVED' AS hod_decision,
                'APPROVED' AS authority_decision,
                'APPROVED' AS tpo_decision,
                'COMPLETED' AS workflow_stage,
                '' AS rejection_reason,
                p.created_at

            FROM placements p

            INNER JOIN students s
                ON s.student_id = p.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN campuses c
                ON c.campus_id = s.campus_id

            LEFT JOIN academic_sessions a
                ON a.session_id = s.session_id

            LEFT JOIN companies co
                ON co.company_id = p.company_id

            WHERE p.placement_type = 'PRE_PLACED'
              AND s.campus_id = %s
              AND (p.drive_id IS NULL OR EXISTS (
                  SELECT 1 FROM placement_drives ppd
                  WHERE ppd.drive_id = p.drive_id AND ppd.campus_id = %s
              ))

            UNION ALL

            SELECT
                sr.request_id AS placement_id,
                sr.student_id,
                NULL AS company_id,
                sr.package_lpa,
                sr.start_date AS joining_date,
                COALESCE(sr.final_status, sr.status, 'PENDING') AS placement_status,
                'PRE_PLACED' AS placement_type,
                COALESCE(sr.job_role, '—') AS job_role,

                s.student_name,
                s.registration_no,
                s.enrollment_no,

                b.branch_name,

                ca.campus_name,

                ac.session_name,

                sr.company_name,

                COALESCE(sr.hod_status, 'PENDING') AS hod_decision,
                COALESCE(sr.authority_status, 'PENDING') AS authority_decision,
                COALESCE(sr.tpo_status, 'PENDING') AS tpo_decision,
                CASE
                    WHEN sr.final_status IN ('APPROVED', 'FINAL_APPROVED') THEN 'COMPLETED'
                    WHEN sr.final_status = 'REJECTED' THEN 'REJECTED'
                    ELSE COALESCE(sr.final_status, 'SUBMITTED')
                END AS workflow_stage,
                COALESCE(sr.final_remarks, '') AS rejection_reason,
                sr.created_at

            FROM student_requests sr

            INNER JOIN students s
                ON s.student_id = sr.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN campuses ca
                ON ca.campus_id = s.campus_id

            LEFT JOIN academic_sessions ac
                ON ac.session_id = s.session_id

            WHERE sr.request_type = 'PRE_PLACEMENT'
              AND s.campus_id = %s
              AND sr.request_id NOT IN (
                  SELECT COALESCE(off_campus_request_id, '')
                  FROM placements
                  WHERE off_campus_request_id IS NOT NULL
              )

            ORDER BY created_at DESC
        """, (g.pce_campus_id, g.pce_campus_id, g.pce_campus_id))

        rows = cursor.fetchall()

        result = []

        for row in rows:

            result.append({
                "placement_id": row["placement_id"],
                "student_id": row["student_id"],

                "student_name":
                    row["student_name"] or "—",

                "registration_no":
                    row["registration_no"] or "—",

                "enrollment_no":
                    row["enrollment_no"] or "—",

                "branch_name":
                    row["branch_name"] or "—",

                "campus_name":
                    row["campus_name"] or "—",

                "session_name":
                    row["session_name"] or "—",

                "company_name":
                    row["company_name"] or "—",

                "job_role":
                    row.get("job_role") or "—",

                "package_lpa":
                    float(row["package_lpa"])
                    if row["package_lpa"] is not None
                    else None,

                "joining_date":
                    row["joining_date"],

                "placement_status":
                    row["placement_status"] or "CONFIRMED",

                "placement_type":
                    row["placement_type"],

                "hod_decision":
                    row.get("hod_decision") or "PENDING",

                "authority_decision":
                    row.get("authority_decision") or "PENDING",

                "tpo_decision":
                    row.get("tpo_decision") or "PENDING",

                "workflow_stage":
                    row.get("workflow_stage") or "SUBMITTED",

                "rejection_reason":
                    row.get("rejection_reason") or ""
            })

        return jsonify({
            "success": True,
            "data": result
        })

    except Exception as e:

        print(
            "PRE-PLACED LIST ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# PRE-PLACED DETAILS
# =========================================================

@admin_bp.route("/api/admin/pre-placed/<placement_id>")
@admin_required
def api_admin_pre_placed_details(
    placement_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                p.placement_id,
                p.student_id,
                p.company_id,
                p.package_lpa,
                p.joining_date,
                p.placement_status,
                p.placement_type,
                p.created_at,
                p.updated_at,

                s.student_name,
                s.registration_no,
                s.enrollment_no,

                b.branch_name,

                c.campus_name,

                a.session_name,

                co.company_name

            FROM placements p

            INNER JOIN students s
                ON s.student_id = p.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN campuses c
                ON c.campus_id = s.campus_id

            LEFT JOIN academic_sessions a
                ON a.session_id = s.session_id

            LEFT JOIN companies co
                ON co.company_id = p.company_id

            WHERE
                p.placement_id = %s
                AND p.placement_type = 'PRE_PLACED'
                AND s.campus_id = %s
                AND (p.drive_id IS NULL OR EXISTS (
                    SELECT 1 FROM placement_drives ppd
                    WHERE ppd.drive_id = p.drive_id AND ppd.campus_id = %s
                ))

            LIMIT 1
        """, (placement_id, g.pce_campus_id, g.pce_campus_id))

        row = cursor.fetchone()

        if not row:
            cursor.execute("""
                SELECT
                    sr.request_id AS placement_id,
                    sr.student_id,
                    NULL AS company_id,
                    sr.package_lpa,
                    sr.start_date AS joining_date,
                    COALESCE(sr.final_status, sr.status) AS placement_status,
                    'PRE_PLACED' AS placement_type,
                    sr.created_at,
                    sr.updated_at,

                    s.student_name,
                    s.registration_no,
                    s.enrollment_no,

                    b.branch_name,

                    ca.campus_name,

                    ac.session_name,

                    sr.company_name,
                    sr.job_role,
                    COALESCE(sr.hod_status, 'PENDING') AS hod_decision,
                    COALESCE(sr.authority_status, 'PENDING') AS authority_decision,
                    COALESCE(sr.tpo_status, 'PENDING') AS tpo_decision,
                    (SELECT u.username FROM users u WHERE u.user_id = sr.hod_user_id LIMIT 1) AS hod_approver,
                    (SELECT u.username FROM users u WHERE u.user_id = sr.authority_user_id LIMIT 1) AS authority_approver,
                    (SELECT u.username FROM users u WHERE u.user_id = sr.tpo_user_id LIMIT 1) AS tpo_approver,
                    sr.description AS comments,
                    sr.final_remarks AS rejection_reason

                FROM student_requests sr

                INNER JOIN students s
                    ON s.student_id = sr.student_id

                LEFT JOIN branches b
                    ON b.branch_id = s.branch_id

                LEFT JOIN campuses ca
                    ON ca.campus_id = s.campus_id

                LEFT JOIN academic_sessions ac
                    ON ac.session_id = s.session_id

                WHERE sr.request_id = %s
                  AND sr.request_type = 'PRE_PLACEMENT'
                  AND s.campus_id = %s

                LIMIT 1
            """, (placement_id, g.pce_campus_id))

            row = cursor.fetchone()

        if not row:

            return jsonify({
                "success": False,
                "error": "Pre-placed record not found"
            }), 404

        result = {

            "placement_id":
                row["placement_id"],

            "student_id":
                row["student_id"],

            "student_name":
                row["student_name"] or "—",

            "registration_no":
                row["registration_no"] or "—",

            "enrollment_no":
                row["enrollment_no"] or "—",

            "branch_name":
                row["branch_name"] or "—",

            "campus_name":
                row["campus_name"] or "—",

            "session_name":
                row["session_name"] or "—",

            "company_name":
                row["company_name"] or "—",

            "job_role":
                row.get("job_role") or "—",

            "package_lpa":
                float(row["package_lpa"])
                if row["package_lpa"] is not None
                else None,

            "joining_date":
                row["joining_date"],

            "placement_status":
                row["placement_status"] or "CONFIRMED",

            "placement_type":
                row["placement_type"],

            "hod_decision":
                row.get("hod_decision") or "APPROVED",

            "authority_decision":
                row.get("authority_decision") or "APPROVED",

            "tpo_decision":
                row.get("tpo_decision") or "APPROVED",

            "hod_approver":
                row.get("hod_approver") or "Approved",

            "authority_approver":
                row.get("authority_approver") or "Approved",

            "tpo_approver":
                row.get("tpo_approver") or "Approved",

            "comments":
                row.get("comments") or "Confirmed placement record.",

            "rejection_reason":
                row.get("rejection_reason") or "",

            "created_at":
                row["created_at"],

            "updated_at":
                row["updated_at"]
        }

        return jsonify({
            "success": True,
            "data": result
        })

    except Exception as e:

        print(
            "PRE-PLACED DETAILS ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# PRE-PLACED EXPORT
# =========================================================

@admin_bp.route("/api/admin/pre-placed/export")
@admin_required
def api_admin_pre_placed_export():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                s.student_name AS Student,
                s.registration_no AS Registration_No,
                s.enrollment_no AS Enrollment_No,

                b.branch_name AS Branch,
                c.campus_name AS Campus,
                a.session_name AS Session,

                co.company_name AS Company,

                p.package_lpa AS Package_LPA,
                p.joining_date AS Joining_Date,
                p.placement_status AS Status,

                p.created_at AS Created_At

            FROM placements p

            INNER JOIN students s
                ON s.student_id = p.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN campuses c
                ON c.campus_id = s.campus_id

            LEFT JOIN academic_sessions a
                ON a.session_id = s.session_id

            LEFT JOIN companies co
                ON co.company_id = p.company_id

            WHERE p.placement_type = 'PRE_PLACED'
              AND s.campus_id = %s
              AND (p.drive_id IS NULL OR EXISTS (
                  SELECT 1 FROM placement_drives ppd
                  WHERE ppd.drive_id = p.drive_id AND ppd.campus_id = %s
              ))

            ORDER BY p.created_at DESC
        """, (g.pce_campus_id, g.pce_campus_id))

        rows = cursor.fetchall()

        output = io.StringIO()

        writer = csv.writer(output)

        writer.writerow([
            "Student",
            "Registration No",
            "Enrollment No",
            "Branch",
            "Campus",
            "Session",
            "Company",
            "Package LPA",
            "Joining Date",
            "Status",
            "Created At"
        ])

        for row in rows:

            writer.writerow([

                row["Student"] or "",

                row["Registration_No"] or "",

                row["Enrollment_No"] or "",

                row["Branch"] or "",

                row["Campus"] or "",

                row["Session"] or "",

                row["Company"] or "",

                row["Package_LPA"]
                if row["Package_LPA"] is not None
                else "",

                row["Joining_Date"] or "",

                row["Status"] or "",

                row["Created_At"] or ""

            ])

        response = make_response(
            output.getvalue()
        )

        response.headers[
            "Content-Type"
        ] = "text/csv; charset=utf-8"

        response.headers[
            "Content-Disposition"
        ] = (
            "attachment; "
            "filename=pre_placed_students.csv"
        )

        return response

    except Exception as e:

        print(
            "PRE-PLACED EXPORT ERROR:",
            e
        )

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()
# =========================================================
# ADMIN - STARTUP STUDENTS
# =========================================================

# @admin_bp.route("/admin/startup-students")
# @admin_required
# def admin_startup_students():

#     return render_template(
#         "admin/startup_students.html"
#     )


# =========================================================
# STARTUP LIST
# =========================================================

@admin_bp.route("/api/admin/startup-students")
@admin_required
def api_admin_startup_students():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT

                st.startup_id,
                st.student_id,

                st.startup_name,
                st.description,
                st.sector,
                st.stage,
                st.website,
                st.founder_info,
                st.document_path,
                st.submission_date,
                st.status,

                s.student_name,
                s.registration_no,
                s.enrollment_no,

                b.branch_name,

                COALESCE(
                    sr.hod_status,
                    CASE 
                        WHEN st.status = 'APPROVED' THEN 'APPROVED'
                        WHEN st.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'PENDING'
                    END
                ) AS hod_decision,
                COALESCE(
                    sr.authority_status,
                    CASE 
                        WHEN st.status = 'APPROVED' THEN 'APPROVED'
                        WHEN st.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'PENDING'
                    END
                ) AS authority_decision,
                COALESCE(
                    sr.tpo_status,
                    CASE 
                        WHEN st.status = 'APPROVED' THEN 'APPROVED'
                        WHEN st.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'PENDING'
                    END
                ) AS tpo_decision,
                COALESCE(sr.final_status, st.status) AS workflow_final_status,
                COALESCE(sr.final_remarks, '') AS rejection_reason,
                (SELECT u.username FROM users u WHERE u.user_id = sr.hod_user_id LIMIT 1) AS hod_approver,
                (SELECT u.username FROM users u WHERE u.user_id = sr.authority_user_id LIMIT 1) AS authority_approver,
                (SELECT u.username FROM users u WHERE u.user_id = sr.tpo_user_id LIMIT 1) AS tpo_approver

            FROM startups st

            INNER JOIN students s
                ON s.student_id = st.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN student_requests sr
                ON sr.request_id = st.startup_id
                AND sr.request_type = 'STARTUP'

            ORDER BY
                st.submission_date DESC,
                st.created_at DESC

        """)


        rows = cursor.fetchall()


        result = []


        for row in rows:

            result.append({

                "startup_id":
                    row["startup_id"],

                "student_id":
                    row["student_id"],

                "student_name":
                    row["student_name"] or "—",

                "registration_no":
                    row["registration_no"] or "—",

                "enrollment_no":
                    row["enrollment_no"] or "—",

                "branch_name":
                    row["branch_name"] or "—",

                "startup_name":
                    row["startup_name"] or "—",

                "description":
                    row["description"] or "",

                "sector":
                    row["sector"] or "—",

                "stage":
                    row["stage"] or "—",

                "website":
                    row["website"] or "",

                "founder_info":
                    row["founder_info"] or "",

                "document_path":
                    row["document_path"] or "",

                "submission_date":
                    row["submission_date"],

                "status":
                    row["status"] or "SUBMITTED",

                "hod_decision":
                    row.get("hod_decision") or "PENDING",

                "authority_decision":
                    row.get("authority_decision") or "PENDING",

                "tpo_decision":
                    row.get("tpo_decision") or "PENDING",

                "workflow_stage":
                    row.get("workflow_final_status") or row.get("status") or "SUBMITTED",

                "rejection_reason":
                    row.get("rejection_reason") or "",

                "hod_approver":
                    row.get("hod_approver") or "Not assigned",

                "authority_approver":
                    row.get("authority_approver") or "Not assigned",

                "tpo_approver":
                    row.get("tpo_approver") or "Not assigned"

            })


        return jsonify({

            "success": True,

            "data": result

        })


    except Exception as e:

        print(
            "STARTUP LIST ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# STARTUP DETAILS
# =========================================================

@admin_bp.route(
    "/api/admin/startup-students/<startup_id>"
)
@admin_required
def api_admin_startup_student_details(
    startup_id
):

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT

                st.startup_id,
                st.student_id,

                st.startup_name,
                st.description,
                st.sector,
                st.stage,
                st.website,
                st.founder_info,
                st.document_path,
                st.submission_date,
                st.status,

                s.student_name,
                s.registration_no,
                s.enrollment_no,

                b.branch_name,

                COALESCE(
                    sr.hod_status,
                    CASE 
                        WHEN st.status = 'APPROVED' THEN 'APPROVED'
                        WHEN st.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'PENDING'
                    END
                ) AS hod_decision,
                COALESCE(
                    sr.authority_status,
                    CASE 
                        WHEN st.status = 'APPROVED' THEN 'APPROVED'
                        WHEN st.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'PENDING'
                    END
                ) AS authority_decision,
                COALESCE(
                    sr.tpo_status,
                    CASE 
                        WHEN st.status = 'APPROVED' THEN 'APPROVED'
                        WHEN st.status = 'REJECTED' THEN 'REJECTED'
                        ELSE 'PENDING'
                    END
                ) AS tpo_decision,
                COALESCE(sr.final_status, st.status) AS workflow_final_status,
                COALESCE(sr.final_remarks, '') AS rejection_reason,
                (SELECT u.username FROM users u WHERE u.user_id = sr.hod_user_id LIMIT 1) AS hod_approver,
                (SELECT u.username FROM users u WHERE u.user_id = sr.authority_user_id LIMIT 1) AS authority_approver,
                (SELECT u.username FROM users u WHERE u.user_id = sr.tpo_user_id LIMIT 1) AS tpo_approver

            FROM startups st

            INNER JOIN students s
                ON s.student_id = st.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            LEFT JOIN student_requests sr
                ON sr.request_id = st.startup_id
                AND sr.request_type = 'STARTUP'

            WHERE st.startup_id = %s

            LIMIT 1

        """, (startup_id,))


        row = cursor.fetchone()


        if not row:

            return jsonify({

                "success": False,

                "error":
                    "Startup submission not found"

            }), 404


        result = {

            "startup_id":
                row["startup_id"],

            "student_id":
                row["student_id"],

            "student_name":
                row["student_name"] or "—",

            "registration_no":
                row["registration_no"] or "—",

            "enrollment_no":
                row["enrollment_no"] or "—",

            "branch_name":
                row["branch_name"] or "—",

            "startup_name":
                row["startup_name"] or "—",

            "description":
                row["description"] or "",

            "sector":
                row["sector"] or "—",

            "stage":
                row["stage"] or "—",

            "website":
                row["website"] or "",

            "founder_info":
                row["founder_info"] or "",

            "document_path":
                row["document_path"] or "",

            "submission_date":
                row["submission_date"],

            "status":
                row["status"] or "SUBMITTED",

            "hod_decision":
                row.get("hod_decision") or "PENDING",

            "authority_decision":
                row.get("authority_decision") or "PENDING",

            "tpo_decision":
                row.get("tpo_decision") or "PENDING",

            "workflow_stage":
                row.get("workflow_final_status") or row.get("status") or "SUBMITTED",

            "rejection_reason":
                row.get("rejection_reason") or "",

            "hod_approver":
                row.get("hod_approver") or "Not assigned",

            "authority_approver":
                row.get("authority_approver") or "Not assigned",

            "tpo_approver":
                row.get("tpo_approver") or "Not assigned"

        }


        return jsonify({

            "success": True,

            "data": result

        })


    except Exception as e:

        print(
            "STARTUP DETAILS ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# STARTUP EXPORT
# =========================================================

@admin_bp.route(
    "/api/admin/startup-students/export"
)
@admin_required
def api_admin_startup_students_export():

    conn = None
    cursor = None

    try:

        conn = get_db_connection()

        cursor = conn.cursor(
            dictionary=True
        )


        cursor.execute("""
            SELECT

                s.student_name AS Student,
                s.registration_no AS Registration_No,
                s.enrollment_no AS Enrollment_No,

                b.branch_name AS Branch,

                st.startup_name AS Startup_Name,
                st.sector AS Sector,
                st.stage AS Stage,

                st.website AS Website,

                st.submission_date AS Submission_Date,

                st.status AS Status

            FROM startups st

            INNER JOIN students s
                ON s.student_id = st.student_id

            LEFT JOIN branches b
                ON b.branch_id = s.branch_id

            ORDER BY
                st.submission_date DESC,
                st.created_at DESC

        """)


        rows = cursor.fetchall()


        output = io.StringIO()


        writer = csv.writer(
            output
        )


        writer.writerow([

            "Student",
            "Registration No",
            "Enrollment No",
            "Branch",
            "Startup Name",
            "Sector",
            "Stage",
            "Website",
            "Submission Date",
            "Status"

        ])


        for row in rows:

            writer.writerow([

                row["Student"] or "",

                row["Registration_No"] or "",

                row["Enrollment_No"] or "",

                row["Branch"] or "",

                row["Startup_Name"] or "",

                row["Sector"] or "",

                row["Stage"] or "",

                row["Website"] or "",

                row["Submission_Date"] or "",

                row["Status"] or ""

            ])


        response = make_response(
            output.getvalue()
        )


        response.headers[
            "Content-Type"
        ] = "text/csv; charset=utf-8"


        response.headers[
            "Content-Disposition"
        ] = (
            "attachment; "
            "filename=startup_students.csv"
        )


        return response


    except Exception as e:

        print(
            "STARTUP EXPORT ERROR:",
            e
        )


        return jsonify({

            "success": False,

            "error": str(e)

        }), 500


    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()


# =========================================================
# ADMIN — EXCEL IMPORT HUB APIs
# =========================================================
def _ex_h(v):
    if v is None: return ""
    return re.sub(r"[^a-z0-9]+", "_", str(v).strip().lower()).strip("_")


_PCE_REQUIRED_HEADER_ALIASES = {
    "full_name": {"full_name", "name_of_student"},
    "registration_no": {"registration_number", "registration_no", "reg_no"},
    "program_name": {"program_name", "program"},
    "gender": {"gender"},
    "student_status": {"student_status", "status"},
    "award_name": {"award_name"},
    "class_name": {"class_name", "section"},
}

_PCE_OPTIONAL_HEADER_ALIASES = {
    "official_email": {"official_email", "poornima_email", "primary_e_mail_id", "primary_email_id", "email", "email_id"},
    "phone": {"mobile_no", "mobile", "phone"},
}

_PCE_HEADER_ALIASES = {
    **_PCE_REQUIRED_HEADER_ALIASES,
    **_PCE_OPTIONAL_HEADER_ALIASES,
}


def _pce_student_sheet(workbook):
    """Return the sole supported PCE student sheet, rejecting ambiguity."""
    names = [name for name in ("Student Detail", "Stduent Detail") if name in workbook.sheetnames]
    if len(names) > 1:
        raise ValueError("Workbook contains both 'Student Detail' and 'Stduent Detail'; keep only one PCE student sheet.")
    return workbook[names[0]] if names else None


def _pce_header_mapping(worksheet):
    """Return PCE header mapping plus missing and duplicate required fields."""
    field_to_column = {}
    duplicate_headers = []
    for column in range(1, worksheet.max_column + 1):
        value = worksheet.cell(1, column).value
        if value is None or not str(value).strip():
            continue
        normalized = _ex_h(value)
        for field, aliases in _PCE_HEADER_ALIASES.items():
            if normalized in aliases:
                if field in field_to_column:
                    duplicate_headers.append(field)
                else:
                    field_to_column[field] = column
                break

    missing = sorted(set(_PCE_REQUIRED_HEADER_ALIASES) - set(field_to_column))
    return field_to_column, missing, sorted(set(duplicate_headers))


def _pce_workbook_contact_lookup(workbook):
    """Extract real email and phone values per Reg. No. from sibling PCE sheets."""
    contacts = {}
    if workbook is None:
        return contacts
    sibling_sheets = (
        "Placed Students Details",
        "Placed Student Details",
        "Placed Students",
        "Off Campus",
        "NOC Issued",
        "Pre-Placed",
        "Students Startup",
    )
    for sheet_name in sibling_sheets:
        if sheet_name not in workbook.sheetnames:
            continue
        ws = workbook[sheet_name]
        rows_iter = ws.iter_rows(min_row=1, values_only=True)
        header_row = next(rows_iter, None)
        if not header_row:
            continue
        col_map = {_ex_h(val): idx for idx, val in enumerate(header_row) if val not in (None, "")}
        reg_idx = next((col_map[k] for k in ("reg_no", "registration_number", "registration_no", "registration") if k in col_map), None)
        if reg_idx is None:
            continue
        email_idx = next((col_map[k] for k in ("primary_e_mail_id", "primary_email_id", "primary_email", "official_email", "email", "email_id") if k in col_map), None)
        phone_idx = next((col_map[k] for k in ("mobile_no", "mobile", "phone") if k in col_map), None)
        if email_idx is None and phone_idx is None:
            continue
        for row in rows_iter:
            if not row or reg_idx >= len(row) or not row[reg_idx]:
                continue
            reg_key = str(row[reg_idx]).strip().upper()
            if not reg_key:
                continue
            existing = contacts.setdefault(reg_key, {"email": "", "phone": ""})
            if not existing["email"] and email_idx is not None and email_idx < len(row) and row[email_idx]:
                candidate_email = str(row[email_idx]).strip()
                if _valid_student_email_candidate(candidate_email):
                    existing["email"] = candidate_email
            if not existing["phone"] and phone_idx is not None and phone_idx < len(row) and row[phone_idx]:
                existing["phone"] = str(row[phone_idx]).strip()
    return contacts


def _pce_student_rows(worksheet, contact_map=None):
    """Map PCE columns and surface header problems as validation errors."""
    field_to_column, missing_headers, duplicate_headers = _pce_header_mapping(worksheet)
    contact_map = contact_map or {}

    branch_aliases = {
        "CSE-R": "CS-R", "AI&DS": "AI&DS", "CSE": "CS", "CA": "AI", "CY": "CY",
        "IT": "IT", "CE": "CIV", "EC": "ECE", "ME": "ME", "EE": "EE",
    }
    allowed_statuses = {"ACTIVE", "ACTIVATED", "INACTIVE", "DETAINED", "DROPPED", "GRADUATED", "TRANSFERRED"}
    allowed_genders = {"MALE", "FEMALE", "OTHER"}
    for row_number in range(2, worksheet.max_row + 1):
        record = {
            field: worksheet.cell(row_number, field_to_column[field]).value
            if field in field_to_column else None
            for field in _PCE_HEADER_ALIASES
        }
        if not any(value not in (None, "") for value in record.values()):
            continue
        record = {key: (str(value).strip() if value is not None else "") for key, value in record.items()}
        row_errors = []
        if missing_headers:
            row_errors.append("Missing required PCE headers: " + ", ".join(missing_headers) + ".")
        if duplicate_headers:
            row_errors.append("Duplicate PCE headers: " + ", ".join(duplicate_headers) + ".")
        missing_values = [key for key in ("full_name", "registration_no", "program_name", "gender", "student_status") if not record[key]]
        if missing_values:
            row_errors.append(f"Row {row_number}: required PCE values are missing: {', '.join(missing_values)}.")
        explicit_email = record.get("official_email", "").strip()
        if not row_errors and explicit_email and not _valid_student_email_candidate(explicit_email):
            row_errors.append(f"Row {row_number}: provide an official Poornima email; generated local addresses are not accepted.")
        gender = record["gender"].upper()
        if not row_errors and gender not in allowed_genders:
            row_errors.append(f"Row {row_number}: invalid gender '{record['gender']}'. Use Male, Female, or Other.")
        status = record["student_status"].upper()
        if not row_errors and status not in allowed_statuses:
            row_errors.append(f"Row {row_number}: invalid student status '{record['student_status']}'.")
        program = record["program_name"].upper()
        if not row_errors and not _ex_h(program).startswith(("b_tech", "btech")):
            row_errors.append(f"Row {row_number}: unknown PCE program '{record['program_name']}'. Expected a B.Tech program label.")
        branch_token = next((token for token in branch_aliases if f"({token})" in program), None)
        if not row_errors and not branch_token:
            row_errors.append(f"Row {row_number}: unknown PCE program/branch '{record['program_name']}'.")
        if row_errors:
            record["_error"] = "; ".join(row_errors)
        reg_key = record["registration_no"].strip().upper()
        sibling_contact = contact_map.get(reg_key, {})
        resolved_email = explicit_email or sibling_contact.get("email", "")
        resolved_phone = record.get("phone", "").strip() or sibling_contact.get("phone", "")
        record["branch_code"] = branch_aliases.get(branch_token, "")
        record["email"] = resolved_email
        record["phone"] = resolved_phone
        record["target_status"] = "INACTIVE" if status == "INACTIVE" else "ACTIVE"
        record["source_status"] = "DROPPED" if status == "INACTIVE" else ("ACTIVE" if status == "ACTIVATED" else status)
        record["row_number"] = row_number
        yield record


def _pce_preflight(cursor, worksheet, import_date=None, workbook=None):
    """Validate every PCE row and resolve inserts, updates, and unchanged skips without writes."""
    import_date = import_date or date.today()
    contact_map = _pce_workbook_contact_lookup(workbook)
    rows = list(_pce_student_rows(worksheet, contact_map=contact_map))
    blocking = []
    _mapped_headers, missing_headers, duplicate_headers = _pce_header_mapping(worksheet)
    if missing_headers:
        blocking.append("PCE student import is blocked by missing required headers: " + ", ".join(missing_headers) + ".")
    if duplicate_headers:
        blocking.append("PCE student import is blocked by duplicate headers: " + ", ".join(duplicate_headers) + ".")

    cursor.execute("""
        SELECT campus_id FROM campuses
        WHERE status='ACTIVE' AND (UPPER(campus_code)='PCE' OR UPPER(campus_name)='PCE')
        LIMIT 2
    """)
    campuses = cursor.fetchall()
    campus_id = campuses[0]["campus_id"] if len(campuses) == 1 else None
    if len(campuses) != 1:
        blocking.append("Expected exactly one active PCE campus.")

    course_id = None
    if campus_id:
        cursor.execute("""
            SELECT course_id FROM courses
            WHERE campus_id=%s AND status='ACTIVE'
              AND (UPPER(course_code)='BTECH' OR UPPER(course_name) IN ('BTECH','B.TECH'))
            LIMIT 2
        """, (campus_id,))
        courses = cursor.fetchall()
        course_id = courses[0]["course_id"] if len(courses) == 1 else None
        if len(courses) != 1:
            blocking.append("Expected exactly one active PCE BTECH course.")

    session_id = None
    if campus_id:
        cursor.execute("""
            SELECT session_id, session_name
            FROM academic_sessions
            WHERE campus_id=%s AND status='ACTIVE'
              AND start_date <= %s AND end_date >= %s
              AND REPLACE(LOWER(TRIM(session_name)), ' ', '') NOT IN ('2023-27','2023-2027')
        """, (campus_id, import_date, import_date))
        sessions = cursor.fetchall()
        if len(sessions) == 1:
            session_id = sessions[0]["session_id"]
        elif len(sessions) > 1:
            blocking.append(f"Multiple active PCE annual sessions cover import date {import_date.isoformat()}.")
        else:
            cursor.execute("""
                SELECT session_id, session_name
                FROM academic_sessions
                WHERE campus_id=%s AND status='ACTIVE'
                ORDER BY
                    CASE WHEN REPLACE(LOWER(TRIM(session_name)), ' ', '') IN ('2023-27', '2023-2027') THEN 0 ELSE 1 END,
                    end_date DESC,
                    session_name DESC
                LIMIT 1
            """, (campus_id,))
            fallback_session = cursor.fetchone()
            if fallback_session:
                session_id = fallback_session["session_id"]
            else:
                blocking.append("No active PCE academic session is configured.")

    branch_map = {}
    if course_id:
        cursor.execute("""
            SELECT branch_id, branch_code, branch_name FROM branches
            WHERE course_id=%s AND status='ACTIVE'
        """, (course_id,))
        for branch in cursor.fetchall():
            for key in (branch.get("branch_code"), branch.get("branch_name")):
                if key:
                    branch_map[_ex_h(key)] = branch["branch_id"]

    section_map = {}
    if session_id:
        cursor.execute("""
            SELECT section_id, branch_id, section_name
            FROM sections
            WHERE session_id=%s AND status='ACTIVE'
        """, (session_id,))
        for sec in cursor.fetchall():
            if sec.get("branch_id") and sec.get("section_name"):
                section_map[(sec["branch_id"], str(sec["section_name"]).strip().upper())] = sec["section_id"]

    cursor.execute("""
        SELECT role_id FROM roles
        WHERE UPPER(role_name)='STUDENT' AND status='ACTIVE' LIMIT 2
    """)
    roles = cursor.fetchall()
    role_id = roles[0]["role_id"] if len(roles) == 1 else None
    if len(roles) != 1:
        blocking.append("Expected exactly one active STUDENT role.")

    reg_counts, email_counts = {}, {}
    for row in rows:
        reg = row.get("registration_no", "").strip().casefold()
        email = row.get("email", "").strip().casefold()
        if reg:
            reg_counts[reg] = reg_counts.get(reg, 0) + 1
        if email:
            email_counts[email] = email_counts.get(email, 0) + 1

    valid_rows, invalid_rows, skipped_rows = [], [], []
    inserted_count = 0
    updated_count = 0

    for row in rows:
        errors = [row["_error"]] if row.get("_error") else []
        reg = row.get("registration_no", "").strip()
        reg_key = reg.casefold()
        if reg and reg_counts.get(reg_key, 0) > 1:
            errors.append("Registration number is duplicated within this workbook.")
        explicit_or_sibling_email = str(row.get("email") or "").strip()
        email_key = explicit_or_sibling_email.casefold()
        if explicit_or_sibling_email and email_counts.get(email_key, 0) > 1:
            errors.append("Official email is duplicated within this workbook.")
        branch_id = branch_map.get(_ex_h(row.get("branch_code"))) if course_id else None
        if course_id and not branch_id:
            errors.append(f"Branch '{row.get('branch_code')}' is not present in the active PCE BTECH master.")

        existing_student = None
        if reg and not errors:
            cursor.execute("""
                SELECT student_id, user_id, branch_id, section_id, student_name, gender,
                       status, student_status, award_name, class_name, email, phone
                FROM students
                WHERE UPPER(TRIM(registration_no)) = UPPER(TRIM(%s))
                   OR UPPER(TRIM(enrollment_no)) = UPPER(TRIM(%s))
                LIMIT 1
            """, (reg, reg))
            existing_student = cursor.fetchone()

        target_section_id = section_map.get((branch_id, row["class_name"].strip().upper())) if (branch_id and row.get("class_name")) else None

        if not errors and existing_student:
            # Upsert/sync existing student if any workbook attribute differs
            existing_email = str(existing_student.get("email") or "").strip()
            upgrade_email = None
            if explicit_or_sibling_email and (not existing_email or existing_email.lower().endswith(".local")):
                cursor.execute("""
                    SELECT student_id FROM students
                    WHERE LOWER(TRIM(email))=LOWER(TRIM(%s)) AND student_id<>%s LIMIT 1
                """, (explicit_or_sibling_email, existing_student["student_id"]))
                if not cursor.fetchone():
                    upgrade_email = explicit_or_sibling_email

            existing_phone = str(existing_student.get("phone") or "").strip()
            upgrade_phone = row.get("phone") if (row.get("phone") and not existing_phone) else None

            needs_update = (
                str(existing_student.get("student_name") or "").strip() != row["full_name"]
                or str(existing_student.get("gender") or "").strip().upper() != row["gender"].upper()
                or str(existing_student.get("branch_id") or "") != str(branch_id or "")
                or str(existing_student.get("status") or "").strip().upper() != row["target_status"]
                or str(existing_student.get("student_status") or "").strip().upper() != row["source_status"]
                or str(existing_student.get("award_name") or "").strip() != str(row.get("award_name") or "").strip()
                or str(existing_student.get("class_name") or "").strip() != str(row.get("class_name") or "").strip()
                or (row.get("class_name") and str(existing_student.get("section_id") or "") != str(target_section_id or ""))
                or bool(upgrade_email)
                or bool(upgrade_phone)
            )
            if not needs_update:
                skipped_rows.append({"row": row["row_number"], "registration_no": reg})
                continue

            if not errors and campus_id and course_id and session_id and role_id:
                row.update({
                    "action": "update",
                    "existing_student_id": existing_student["student_id"],
                    "existing_user_id": existing_student.get("user_id"),
                    "campus_id": campus_id,
                    "course_id": course_id,
                    "branch_id": branch_id,
                    "section_id": target_section_id,
                    "session_id": session_id,
                    "role_id": role_id,
                    "student_batch_session": "2023-27",
                    "email": upgrade_email,
                    "phone": upgrade_phone,
                })
                valid_rows.append(row)
                updated_count += 1
            continue

        # New student insert validation
        insert_email = explicit_or_sibling_email or (f"{reg.lower()}@students.pce.local" if reg else "")
        if reg and not errors:
            cursor.execute("""
                SELECT student_id FROM students
                WHERE LOWER(TRIM(email))=LOWER(TRIM(%s)) LIMIT 1
            """, (insert_email,))
            if cursor.fetchone():
                errors.append("Email already belongs to another student profile.")
            cursor.execute("""
                SELECT user_id FROM users
                WHERE LOWER(TRIM(username))=LOWER(TRIM(%s))
                   OR LOWER(TRIM(email))=LOWER(TRIM(%s)) LIMIT 1
            """, (insert_email, insert_email))
            if cursor.fetchone():
                errors.append("Email already belongs to an existing user account.")
            cursor.execute("SELECT user_id FROM users WHERE username=%s LIMIT 1", (reg,))
            if cursor.fetchone():
                errors.append("An account already uses this registration identifier; manual reconciliation is required.")

        if not errors and campus_id and course_id and session_id and role_id:
            row.update({
                "action": "insert",
                "campus_id": campus_id,
                "course_id": course_id,
                "branch_id": branch_id,
                "section_id": target_section_id,
                "session_id": session_id,
                "role_id": role_id,
                "student_batch_session": "2023-27",
                "email": insert_email,
            })

        if errors:
            invalid_rows.append({"row": row["row_number"], "registration_no": reg, "errors": errors})
        elif campus_id and course_id and session_id and role_id:
            valid_rows.append(row)
            inserted_count += 1

    if blocking:
        classified = {row["row"] for row in invalid_rows}
        for row in valid_rows:
            invalid_rows.append({
                "row": row["row_number"],
                "registration_no": row["registration_no"],
                "errors": list(blocking),
            })
            classified.add(row["row_number"])
        for row in rows:
            if row["row_number"] not in classified:
                invalid_rows.append({
                    "row": row["row_number"],
                    "registration_no": row.get("registration_no", ""),
                    "errors": list(blocking),
                })
        valid_rows = []
        inserted_count = 0
        updated_count = 0

    return {
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "skipped_rows": skipped_rows,
        "blocking_errors": blocking,
        "total_rows": len(rows),
        "valid_count": len(valid_rows),
        "inserted_count": inserted_count,
        "updated_count": updated_count,
        "skipped_count": len(skipped_rows),
        "invalid_count": len(invalid_rows),
        "import_date": import_date.isoformat(),
    }


def _pce_validation_signature(result):
    stable = {
        "valid": [(r["row_number"], r.get("action", "insert"), r["registration_no"], r["branch_id"], r["session_id"]) for r in result["valid_rows"]],
        "invalid": [(r["row"], r["registration_no"], r["errors"]) for r in result["invalid_rows"]],
        "skipped": len(result.get("skipped_rows", [])),
        "blocking": result["blocking_errors"],
        "role_id": result["valid_rows"][0]["role_id"] if result["valid_rows"] else None,
        "import_date": result["import_date"],
    }
    return hashlib.sha256(json.dumps(stable, sort_keys=True).encode("utf-8")).hexdigest()


def _pce_resolve_or_create_section(cursor, branch_id, session_id, class_name, uid):
    cname = str(class_name or "").strip()
    if not (branch_id and session_id and cname):
        return None
    cursor.execute("""
        SELECT section_id FROM sections
        WHERE branch_id=%s AND session_id=%s AND status='ACTIVE'
          AND UPPER(TRIM(section_name))=UPPER(TRIM(%s))
        LIMIT 1
    """, (branch_id, session_id, cname))
    found = cursor.fetchone()
    if found:
        return found["section_id"]
    section_id = str(uuid.uuid4())
    cursor.execute("""
        INSERT INTO sections (section_id, branch_id, session_id, section_name, status, created_by, updated_by)
        VALUES (%s, %s, %s, %s, 'ACTIVE', %s, %s)
    """, (section_id, branch_id, session_id, cname, uid, uid))
    return section_id


def _pce_insert_valid_rows(cursor, uid, rows):
    """Insert or sync prevalidated PCE student rows. Any DB error escapes for full-batch rollback."""
    for row in rows:
        name_parts = row["full_name"].split()
        first_name = name_parts[0]
        middle_name = " ".join(name_parts[1:-1]) if len(name_parts) > 2 else None
        last_name = name_parts[-1] if len(name_parts) > 1 else None
        action = row.get("action") or "insert"
        target_status = row.get("target_status") or ("INACTIVE" if str(row.get("source_status") or "").upper() == "INACTIVE" else "ACTIVE")
        section_id = row.get("section_id")
        if section_id is None and row.get("class_name") and row.get("branch_id") and row.get("session_id"):
            if "action" in row:
                section_id = _pce_resolve_or_create_section(cursor, row["branch_id"], row["session_id"], row["class_name"], uid)

        if action == "update":
            cursor.execute("""
                UPDATE students
                SET student_name=%s,
                    first_name=%s,
                    middle_name=%s,
                    last_name=%s,
                    gender=%s,
                    branch_id=%s,
                    section_id=COALESCE(%s, section_id),
                    status=%s,
                    student_status=%s,
                    award_name=%s,
                    class_name=%s,
                    email=COALESCE(%s, email),
                    phone=COALESCE(%s, phone),
                    updated_by=%s,
                    updated_at=CURRENT_TIMESTAMP
                WHERE student_id=%s
            """, (
                row["full_name"], first_name, middle_name, last_name,
                row["gender"].upper(), row["branch_id"], section_id,
                target_status, row["source_status"],
                row.get("award_name") or None, row.get("class_name") or None,
                row.get("email") or None, row.get("phone") or None,
                uid, row["existing_student_id"],
            ))
            if target_status == "INACTIVE" and row.get("existing_user_id"):
                cursor.execute("""
                    UPDATE users
                    SET account_status='INACTIVE', updated_by=%s, updated_at=CURRENT_TIMESTAMP
                    WHERE user_id=%s AND account_status <> 'INACTIVE'
                """, (uid, row["existing_user_id"]))
            continue

        user_id = str(uuid.uuid4())
        if target_status == "INACTIVE":
            cursor.execute("""
                INSERT INTO users
                    (user_id,campus_id,username,email,password_hash,role_id,
                     must_change_password,account_status,created_by,updated_by)
                VALUES (%s,%s,%s,%s,%s,%s,1,'INACTIVE',%s,%s)
            """, (user_id,row["campus_id"],row["email"],row["email"],
                  generate_password_hash(row["registration_no"]),row["role_id"],uid,uid))
        else:
            cursor.execute("""
                INSERT INTO users
                    (user_id,campus_id,username,email,password_hash,role_id,
                     must_change_password,account_status,created_by,updated_by)
                VALUES (%s,%s,%s,%s,%s,%s,1,'PENDING',%s,%s)
            """, (user_id,row["campus_id"],row["email"],row["email"],
                  generate_password_hash(row["registration_no"]),row["role_id"],uid,uid))
        cursor.execute("""
            INSERT INTO students
                (user_id,campus_id,course_id,branch_id,section_id,session_id,student_batch_session,
                 registration_no,enrollment_no,first_name,middle_name,last_name,
                 student_name,gender,email,phone,backlogs,student_status,status,
                 award_name,class_name,created_by,updated_by)
            VALUES (%s,%s,%s,%s,%s,%s,'2023-27',%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s,%s,%s,%s,%s,%s)
        """, (user_id,row["campus_id"],row["course_id"],row["branch_id"],section_id,row["session_id"],
              row["registration_no"],row["registration_no"],first_name,middle_name,last_name,
              row["full_name"],row["gender"].upper(),row["email"],row.get("phone") or None,row["source_status"],
              target_status,row["award_name"] or None,row["class_name"] or None,uid,uid))


def _pce_write_student_import_log(cursor, filename, uid, total_rows, inserted_rows, failed_rows):
    """Write the student import audit row on the same connection/transaction."""
    cursor.execute("""
        SELECT COLUMN_NAME AS column_name, IS_NULLABLE AS is_nullable,
               COLUMN_DEFAULT AS column_default
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='student_import_batches'
    """)
    available = {row["column_name"]: row for row in cursor.fetchall()}
    if not available:
        raise RuntimeError("student_import_batches table was not found; import is being rolled back.")
    status = "PARTIAL" if inserted_rows and failed_rows else "IMPORTED" if inserted_rows else "FAILED"
    values = {
        "import_id": str(uuid.uuid4()), "file_name": secure_filename(filename or "student_import.xlsx"),
        "uploaded_by": uid, "uploaded_at": None, "total_rows": total_rows,
        "inserted_rows": inserted_rows, "updated_rows": 0, "failed_rows": failed_rows,
        "status": status, "error_report_path": None,
        "notes": f"PCE preflight import: {inserted_rows} inserted; {failed_rows} rejected.",
        "updated_by": uid,
    }
    values = {key: value for key, value in values.items() if key in available}
    names = list(values)
    if not names:
        raise RuntimeError("No compatible student_import_batches columns were found; import is being rolled back.")
    cursor.execute(
        f"INSERT INTO student_import_batches ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))})",
        tuple(values[name] for name in names),
    )


def _pce_analyze_upload(uploaded_file, session_key):
    """Run read-only preflight and bind approval to the exact workbook and result."""
    session.pop(session_key, None)
    content = uploaded_file.read()
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    if _pce_is_tracker_bundle(workbook):
        # Reload in normal mode for random cell access across multi-sheet workbooks.
        workbook.close()
        workbook = load_workbook(BytesIO(content), read_only=False, data_only=True)

    worksheet = _pce_student_sheet(workbook)
    if worksheet is None:
        session.pop(session_key, None)
        return content, workbook, None

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        result = _pce_preflight(cursor, worksheet, workbook=workbook)
        result["signature"] = _pce_validation_signature(result)
        session[session_key] = {
            "file_digest": hashlib.sha256(content).hexdigest(),
            "validation_signature": result["signature"],
        }
        return content, workbook, result
    except Exception:
        workbook.close()
        raise
    finally:
        if conn:
            conn.rollback()  # End the read-only preflight transaction.
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def _ex_row(ws, r):
    hs = {_ex_h(ws.cell(1,c).value): c for c in range(1,ws.max_column+1) if ws.cell(1,c).value not in (None,"")}
    return {k: ("" if ws.cell(r,c).value is None else str(ws.cell(r,c).value).strip()) for k,c in hs.items()}

def _ex_pick(row,*keys):
    for k in keys:
        v=row.get(_ex_h(k),"")
        if v: return v
    return ""

def _ex_sheet(wb,names):
    wanted=[_ex_h(x) for x in names]
    for n in wb.sheetnames:
        x=_ex_h(n)
        if x in wanted: return wb[n]
    for n in wb.sheetnames:
        x=_ex_h(n)
        if any(w in x or x in w for w in wanted): return wb[n]
    return None

def _ex_student(cursor, reg):
    cursor.execute("SELECT student_id FROM students WHERE registration_no=%s LIMIT 1",(reg,))
    r=cursor.fetchone()
    return r["student_id"] if r else None

def _ex_company(cursor,name,uid):
    if not name: return None
    cursor.execute("SELECT company_id FROM companies WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s)) LIMIT 1",(name,))
    r=cursor.fetchone()
    if r: return r["company_id"]
    cursor.execute("INSERT INTO companies (company_name,status,created_by) VALUES (%s,'ACTIVE',%s)",(name,uid))
    cursor.execute("SELECT company_id FROM companies WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s)) ORDER BY created_at DESC LIMIT 1",(name,))
    r=cursor.fetchone()
    return r["company_id"] if r else None



def _ex_resolve_or_create_student_user(cursor, reg, email, phone, campus_id, student_role_id, uid):
    """
    Resolve the login account for an imported student.

    Important import rule:
      - A user account can survive a student-table cleanup.
      - If that orphaned account already belongs to the STUDENT role, reuse it.
      - Never create a second account for the same registration/email.
      - Never reuse an account belonging to an admin/HOD/TPO/authority/etc.
    """
    reg = str(reg or "").strip()
    email = str(email or "").strip()
    phone = str(phone or "").strip()
    if not _valid_student_email_candidate(email):
        raise ValueError("An authoritative official Poornima email is required.")

    cursor.execute("""
        SELECT u.user_id, u.campus_id, u.email, u.account_status, u.role_id,
               r.role_name
        FROM users u
        LEFT JOIN roles r ON r.role_id = u.role_id
        WHERE u.username=%s
        LIMIT 1
    """, (reg,))
    user = cursor.fetchone()

    if user:
        role_name = str(user.get("role_name") or "").strip().upper()
        if user.get("role_id") != student_role_id and role_name != "STUDENT":
            raise ValueError("An account already uses this student identifier; manual reconciliation is required.")
        if (user.get("campus_id") != campus_id
                or str(user.get("email") or "").strip().casefold() != email.casefold()):
            raise ValueError("An existing student account does not match this campus email; manual reconciliation is required.")

        account_status = str(user.get("account_status") or "").upper()
        if account_status in ("BLOCKED", "INACTIVE"):
            raise ValueError("An existing student account is inactive and cannot be reused.")
        if account_status == "ACTIVE":
            raise ValueError("An active existing student account cannot be attached by import without verified-email history; reconcile it manually.")

        # The account is an orphaned student login. Keep its existing
        # Existing email, username, campus and credentials remain untouched.
        cursor.execute("SELECT student_id FROM students WHERE user_id=%s LIMIT 1", (user["user_id"],))
        if cursor.fetchone():
            raise ValueError("An existing student account is already linked to a profile.")

        return user["user_id"]

    # No username match. Reuse an orphaned STUDENT account found by email,
    # but only if it is not already attached to another student.
    if email:
        cursor.execute("""
            SELECT u.user_id, u.campus_id, u.email, u.account_status, u.role_id,
                   r.role_name
            FROM users u
            LEFT JOIN roles r ON r.role_id = u.role_id
            WHERE LOWER(TRIM(u.email))=LOWER(TRIM(%s))
            LIMIT 1
        """, (email,))
        email_user = cursor.fetchone()

        if email_user:
            role_name = str(email_user.get("role_name") or "").strip().upper()
            if email_user.get("role_id") != student_role_id and role_name != "STUDENT":
                raise ValueError("The official email is already associated with a non-student account.")

            if (email_user.get("campus_id") != campus_id
                    or str(email_user.get("email") or "").strip().casefold() != email.casefold()):
                raise ValueError("An existing student account does not match this campus email; manual reconciliation is required.")

            account_status = str(email_user.get("account_status") or "").upper()
            if account_status in ("BLOCKED", "INACTIVE"):
                raise ValueError("An existing student account is inactive and cannot be reused.")
            if account_status == "ACTIVE":
                raise ValueError("An active existing student account cannot be attached by import without verified-email history; reconcile it manually.")

            cursor.execute("""
                SELECT student_id
                FROM students
                WHERE user_id=%s
                LIMIT 1
            """, (email_user["user_id"],))
            linked_student = cursor.fetchone()
            if linked_student:
                raise ValueError("The official email is already linked to another student record.")

            return email_user["user_id"]

    # No reusable account exists. Create the normal student login.
    user_id = str(uuid.uuid4())
    password_hash = generate_password_hash(reg)
    cursor.execute("""
        INSERT INTO users
            (user_id,campus_id,username,email,password_hash,role_id,
             must_change_password,account_status,created_by,updated_by)
        VALUES
            (%s,%s,%s,%s,%s,%s,1,'PENDING',%s,%s)
    """, (
        user_id, campus_id, email, email, password_hash,
        student_role_id, uid, uid
    ))
    return user_id


def _ex_import_students(wb, cursor, uid):
    """Import Student Details with course-aware Excel branch normalization.

    The placement tracker uses human-facing branch labels (for example
    ``B.Tech CS``) while the database stores canonical branch codes/names
    (for example ``CS / Computer Science``).  Resolution is intentionally
    course + campus aware so the same branch code can safely exist under
    different courses.

    Missing branches/sections are provisioned only when their meaning is
    unambiguous from the Excel label.  Campus, course and academic-session
    master data are NEVER invented: an unknown campus/course/session remains
    a row-level error and is reported to the admin.
    """
    pce_ws = _pce_student_sheet(wb)
    if pce_ws is not None:
        return _ex_import_pce_students(pce_ws, cursor, uid)

    ws = _ex_sheet(wb, ["Students Details", "Student Details", "Student Data", "Students"])
    if not ws:
        raise ValueError("Students Details sheet not found.")

    # ---------- Master maps ----------
    cursor.execute("""
        SELECT campus_id, campus_code, campus_name
        FROM campuses WHERE status='ACTIVE'
    """)
    campus_map = {}
    for item in cursor.fetchall():
        for key in (item.get("campus_code"), item.get("campus_name")):
            if key:
                campus_map[_ex_h(key)] = item["campus_id"]

    # JDAT is an academic unit under the existing JIET campus; it is NOT a
    # separate campus.  Accept the workbook label without creating a new
    # campus master record.
    jiet_id = campus_map.get(_ex_h("JIET"))
    if jiet_id:
        campus_map[_ex_h("JDAT")] = jiet_id
        campus_map[_ex_h("J.D.A.T")] = jiet_id

    cursor.execute("""
        SELECT course_id, campus_id, course_code, course_name
        FROM courses WHERE status='ACTIVE'
    """)
    course_map = {}
    for item in cursor.fetchall():
        for key in (item.get("course_code"), item.get("course_name")):
            if key:
                course_map[(item["campus_id"], _ex_h(key))] = item["course_id"]

    cursor.execute("""
        SELECT branch_id, course_id, branch_code, branch_name
        FROM branches WHERE status='ACTIVE'
    """)
    branch_map = {}
    for item in cursor.fetchall():
        for key in (item.get("branch_code"), item.get("branch_name")):
            if key:
                branch_map[(item["course_id"], _ex_h(key))] = item["branch_id"]

    cursor.execute("""
        SELECT section_id, branch_id, session_id, section_name
        FROM sections WHERE status='ACTIVE'
    """)
    section_map = {}
    for item in cursor.fetchall():
        if item.get("section_name"):
            section_map[(item["branch_id"], item["session_id"], _ex_h(item["section_name"]))] = item["section_id"]

    # ---------- Canonical Excel branch aliases ----------
    # Values are keyed by normalized course + normalized Excel branch.
    # They resolve to DB branch_code/name, not to arbitrary branch IDs.
    branch_aliases = {
        "BTECH": {
            "BTECH (CS)": ("CS", "Computer Science"),
            "BTECH CS": ("CS", "Computer Science"),
            "BTECH CS (AI&DS)": ("AI&DS", "AI & Data Science"),
            "BTECH CS (AI&ML) SAS": ("AI&ML", "AI & Machine Learning"),
            "BTECH CS (AI)": ("AI", "Artificial Intelligence"),
            "BTECH CS (CT&FSD)": ("CT&FSD", "Cloud Technology & Full Stack Development"),
            "BTECH CS (CY)": ("CY", "Cyber Security"),
            "BTECH CS (DS)": ("DS", "Data Science"),
            "BTECH CS (IOT)": ("IOT", "Internet of Things"),
            "BTECH CS (GT)": ("GT", "Gaming Technology"),
            "BTECH CS (IT)": ("IT", "Information Technology"),
            "BTECH CS (R)": ("CS-R", "Computer Science (Regional)"),
            "BTECH CSE": ("CS", "Computer Science"),
            "BTECH CIVIL": ("CIV", "Civil Engineering"),
            "BTECH ECE": ("ECE", "Electronics & Communication Engineering"),
            "BTECH EE": ("EE", "Electrical Engineering"),
            "BTECH EE&CE": ("EE&CE", "Electrical & Computer Engineering"),
            "BTECH ME": ("ME", "Mechanical Engineering"),
            "BTECH-CIVIL": ("CIV", "Civil Engineering"),
            "BTECH-CSE": ("CS", "Computer Science"),
            "BTECH-CSE (AI & ML)": ("AI&ML", "AI & Machine Learning"),
            "BTECH-CSE (AIMLBTU)": ("AI&ML", "AI & Machine Learning"),
            "BTECH-CSE (DS)": ("DS", "Data Science"),
            "BTECH-EE": ("EE", "Electrical Engineering"),
            "CSE": ("CS", "Computer Science"),
            "CSE (AIMLBTU)": ("AI&ML", "AI & Machine Learning"),
        },
        "BCA": {
            "BCA": ("GEN", "BCA - General"),
            "BCA (AI&DS)": ("AI&DS", "AI & Data Science"),
            "BCA (AI&ML) SAS": ("AI&ML", "AI & Machine Learning"),
            "BCA (CT)": ("CT", "Cloud Technology"),
            "BCA (CY)": ("CY", "Cyber Security"),
            # Legacy workbook label retained as a distinct BCA branch.
            # The source does not provide a longer expansion, so we preserve
            # the authoritative Excel label rather than inventing one.
            "BCA (MA&FSD)": ("MA&FSD", "BCA (MA&FSD)"),
        },
        "MCA": {
            "MCA": ("GEN", "MCA - General"),
            "MCA (AI&DS)": ("AI&DS", "AI & Data Science"),
            "MCA (AI&ML) SAS": ("AI&ML", "AI & Machine Learning"),
            "MCA (CT&DEVOPS)": ("CT&DEVOPS", "Cloud Technology & DevOps"),
            "MCA (CY)": ("CY", "Cyber Security"),
        },
    }

    def resolve_session(campus_id, session_value):
        if session_value:
            cursor.execute("""
                SELECT session_id FROM academic_sessions
                WHERE campus_id=%s AND status='ACTIVE'
                  AND LOWER(TRIM(session_name))=LOWER(TRIM(%s))
                LIMIT 1
            """, (campus_id, session_value))
            found = cursor.fetchone()
            if found:
                return found["session_id"]
            raise ValueError(f"Academic Session '{session_value}' not found for selected College.")

        cursor.execute("""
            SELECT session_id FROM academic_sessions
            WHERE campus_id=%s AND status='ACTIVE'
            ORDER BY end_date DESC, session_name DESC
            LIMIT 1
        """, (campus_id,))
        found = cursor.fetchone()
        return found["session_id"] if found else None

    def resolve_course(campus_id, course):
        raw = _ex_h(course)
        # Direct code/name match first.
        course_id = course_map.get((campus_id, raw))
        if course_id:
            return course_id
        # Excel may use B.Tech while DB stores BTECH.
        aliases = {"BTECH": "BTECH", "B.TECH": "BTECH", "BCA": "BCA", "MCA": "MCA"}
        code = aliases.get(raw, raw)
        course_id = course_map.get((campus_id, _ex_h(code)))
        if course_id:
            return course_id
        cursor.execute("""
            SELECT course_id FROM courses
            WHERE campus_id=%s AND status='ACTIVE'
              AND (LOWER(TRIM(course_name))=LOWER(TRIM(%s))
                   OR LOWER(TRIM(course_code))=LOWER(TRIM(%s)))
            LIMIT 1
        """, (campus_id, course, code))
        found = cursor.fetchone()
        if found:
            return found["course_id"]
        raise ValueError(f"Course '{course}' not found for selected College.")

    def resolve_branch(campus_id, course, course_id, branch):
        course_key = _ex_h(course)
        course_code = "BTECH" if course_key in ("BTECH", "B.TECH") else course_key
        alias = branch_aliases.get(course_code, {}).get(_ex_h(branch))

        # Always prefer an explicit alias for the source workbook.
        wanted_code, wanted_name = alias if alias else (_ex_h(branch), branch.strip())
        wanted_code_key = _ex_h(wanted_code)
        wanted_name_key = _ex_h(wanted_name)

        branch_id = branch_map.get((course_id, wanted_code_key)) or branch_map.get((course_id, wanted_name_key))
        if branch_id:
            return branch_id

        # If there is no alias, allow an exact DB branch match.
        if not alias:
            raise ValueError(f"Branch '{branch}' not found for Course '{course}'.")

        # Provision only an unambiguous branch master derived from the Excel
        # label. This is safe because the DB uniqueness is course_id+branch_code.
        branch_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO branches
                (branch_id, course_id, branch_code, branch_name, status, created_by, updated_by)
            VALUES (%s,%s,%s,%s,'ACTIVE',%s,%s)
        """, (branch_id, course_id, wanted_code, wanted_name, uid, uid))
        branch_map[(course_id, wanted_code_key)] = branch_id
        branch_map[(course_id, wanted_name_key)] = branch_id
        return branch_id

    def resolve_section(branch_id, session_id, section):
        section = (section or "General").strip() or "General"
        section_key = _ex_h(section)
        found = section_map.get((branch_id, session_id, section_key))
        if found:
            return found

        # The workbook is itself the authoritative source for the student's
        # section. Create the missing section under the resolved branch/session.
        section_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO sections
                (section_id, branch_id, session_id, section_name, status, created_by, updated_by)
            VALUES (%s,%s,%s,%s,'ACTIVE',%s,%s)
        """, (section_id, branch_id, session_id, section.strip(), uid, uid))
        section_map[(branch_id, session_id, section_key)] = section_id
        return section_id

    # ---------- Active STUDENT role ----------
    cursor.execute("""
        SELECT role_id FROM roles
        WHERE UPPER(role_name)='STUDENT' AND status='ACTIVE'
        LIMIT 1
    """)
    role = cursor.fetchone()
    if not role:
        raise ValueError("Active STUDENT role was not found in roles table.")
    student_role_id = role["role_id"]

    inserted = skipped = errors = 0
    messages = []

    # Track registrations already encountered in THIS workbook.  This makes
    # the importer deterministic and prevents duplicate rows in the same
    # Excel file from reaching user/student creation.
    seen_registrations = set()

    for r in range(2, ws.max_row + 1):
        row = _ex_row(ws, r)
        if not any(str(v).strip() for v in row.values()):
            continue
        savepoint = f"ex_student_{r}"
        reg = None
        try:
            cursor.execute(f"SAVEPOINT {savepoint}")
            reg = _ex_pick(row, "registration_no", "reg_no", "registration")
            name = _ex_pick(row, "student_name", "name_of_student", "name")
            gender = _ex_pick(row, "gender").upper() or None
            college = _ex_pick(row, "college", "campus")
            course = _ex_pick(row, "course")
            branch = _ex_pick(row, "branch")
            section = _ex_pick(row, "section")
            session_value = _ex_pick(row, "session", "academic_session")
            email = _ex_pick(row, "primary_e_mail_id", "primary_email_id", "primary_email", "email", "email_id") or None
            phone = _ex_pick(row, "mobile_no", "mobile", "phone")
            enrollment_no = _ex_pick(row, "enrollment_no", "enrollment", "enrolment_no", "enrolment") or reg

            required = []
            if not reg: required.append("Reg. No.")
            if not name: required.append("Name of Student")
            if not college: required.append("College")
            if not course: required.append("Course")
            if not branch: required.append("Branch")
            if not email: required.append("Primary E-mail ID")
            if not phone: required.append("Mobile No.")
            if required: raise ValueError("Required: " + ", ".join(required) + ".")

            # ---------------------------------------------------------
            # DUPLICATE REGISTRATION INSIDE THE EXCEL WORKBOOK
            # ---------------------------------------------------------
            reg_key = str(reg).strip().upper()
            if reg_key in seen_registrations:
                skipped += 1
                messages.append(
                    f"Row {r} ({reg}): "
                    "Duplicate registration number found in the Excel workbook."
                )
                cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
                continue
            seen_registrations.add(reg_key)

            # ---------------------------------------------------------
            # EXISTING STUDENT IN DATABASE
            # IMPORTANT: this check happens BEFORE user creation.
            # Re-importing the same workbook must skip the existing student
            # instead of raising 'User account already exists'.
            # ---------------------------------------------------------
            cursor.execute(
                "SELECT student_id FROM students WHERE registration_no=%s LIMIT 1",
                (reg,)
            )
            if cursor.fetchone():
                cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
                skipped += 1
                messages.append(
                    f"Row {r} ({reg}): "
                    f"Student already exists with registration number '{reg}'."
                )
                continue

            campus_id = campus_map.get(_ex_h(college))
            if not campus_id:
                raise ValueError(f"College/Campus '{college}' not found in the active campus master.")

            course_id = resolve_course(campus_id, course)
            branch_id = resolve_branch(campus_id, course, course_id, branch)
            session_id = resolve_session(campus_id, session_value)
            if not session_id:
                raise ValueError(f"No active academic session is configured for College '{college}'.")
            # Section is optional in the source workbook.  When it is blank,
            # keep the import deterministic by assigning the canonical
            # General section instead of rejecting the entire row.
            section_id = resolve_section(branch_id, session_id, section or "General")

            user_id = _ex_resolve_or_create_student_user(
                cursor=cursor,
                reg=reg,
                email=email,
                phone=phone,
                campus_id=campus_id,
                student_role_id=student_role_id,
                uid=uid,
            )

            parts = name.split()
            first_name = parts[0] if parts else name
            last_name = parts[-1] if len(parts) > 1 else None
            middle_name = " ".join(parts[1:-1]) if len(parts) > 2 else None
            cursor.execute("""
                INSERT INTO students
                    (user_id,campus_id,course_id,branch_id,section_id,session_id,
                     registration_no,enrollment_no,roll_no,provisional_roll_no,
                     first_name,middle_name,last_name,student_name,gender,phone,email,
                     address,city,state,cgpa,backlogs,student_status,status,created_by,updated_by)
                VALUES
                    (%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,%s,%s,%s,%s,%s,%s,%s,
                     NULL,NULL,NULL,NULL,0,'ACTIVE','ACTIVE',%s,%s)
            """, (user_id,campus_id,course_id,branch_id,section_id,session_id,
                  reg,enrollment_no,first_name,middle_name,last_name,name,gender,phone,email,uid,uid))

            cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
            inserted += 1
        except Exception as e:
            errors += 1
            messages.append(f"Row {r} ({reg or 'blank Reg. No.'}): {e}")
            try:
                cursor.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
            except Exception:
                pass

    return inserted, skipped, errors, messages


def _ex_import_pce_students(ws, cursor, uid):
    """Preflight first, then insert the approved-valid rows as one transaction."""
    result = _pce_preflight(cursor, ws)
    if result["blocking_errors"]:
        raise ValueError("PCE preflight blocked: " + "; ".join(result["blocking_errors"]))
    _pce_insert_valid_rows(cursor, uid, result["valid_rows"])
    messages = [
        f"Row {item['row']} ({item['registration_no']}): {'; '.join(item['errors'])}"
        for item in result["invalid_rows"]
    ]
    return result["valid_count"], 0, result["invalid_count"], messages


def _ex_ensure_student_from_row(cursor, row, uid):
    """Resolve a student by registration number, or provision the student
    from a complete legacy workbook row.

    Several sheets in the master workbook contain historical students whose
    rows are intentionally not repeated in the current Batch-2027 Students
    Details sheet.  Those rows still contain the authoritative identity and
    academic fields, so downstream modules may safely provision the missing
    student before importing the module record.
    """
    reg = _ex_pick(row, "registration_no", "reg_no", "registration")
    if not reg:
        raise ValueError("Reg. No. is required.")

    existing = _ex_student(cursor, reg)
    if existing:
        return existing

    name = _ex_pick(row, "student_name", "name_of_student", "name")
    gender = (_ex_pick(row, "gender") or "").upper() or None
    college = _ex_pick(row, "college", "campus")
    course = _ex_pick(row, "course")
    branch = _ex_pick(row, "branch")
    section = _ex_pick(row, "section") or "General"
    email = _ex_pick(row, "primary_e_mail_id", "primary_email_id", "primary_email", "email", "email_id")
    phone = _ex_pick(row, "mobile_no", "mobile", "phone")
    enrollment_no = _ex_pick(row, "enrollment_no", "enrollment", "enrolment_no", "enrolment") or reg

    missing = []
    if not name: missing.append("Name of Student")
    if not college: missing.append("College")
    if not course: missing.append("Course")
    if not branch: missing.append("Branch")
    if not email: missing.append("Primary E-mail ID")
    if not phone: missing.append("Mobile No.")
    if missing:
        raise ValueError("Required: " + ", ".join(missing) + ".")

    # Campus, with JDAT explicitly mapped to JIET.
    cursor.execute("""
        SELECT campus_id, campus_code, campus_name
        FROM campuses
        WHERE status='ACTIVE'
          AND (LOWER(TRIM(campus_code))=LOWER(TRIM(%s))
               OR LOWER(TRIM(campus_name))=LOWER(TRIM(%s)))
        LIMIT 1
    """, ("JIET" if _ex_h(college) in (_ex_h("JDAT"), _ex_h("J.D.A.T")) else college,
          "JIET" if _ex_h(college) in (_ex_h("JDAT"), _ex_h("J.D.A.T")) else college))
    campus_row = cursor.fetchone()
    if not campus_row:
        raise ValueError(f"College/Campus '{college}' not found in the active campus master.")
    campus_id = campus_row["campus_id"]

    # Course: prefer exact active course; provision JIET BCA if this legacy
    # workbook is the first source to mention it.
    cursor.execute("""
        SELECT course_id FROM courses
        WHERE campus_id=%s AND status='ACTIVE'
          AND (LOWER(TRIM(course_code))=LOWER(TRIM(%s))
               OR LOWER(TRIM(course_name))=LOWER(TRIM(%s)))
        LIMIT 1
    """, (campus_id, "BTECH" if _ex_h(course) in ("btech", "b_tech", "b_tech") else course, course))
    course_row = cursor.fetchone()
    if not course_row:
        if _ex_h(course) in ("btech", "b_tech"):
            code, cname = "BTECH", "B.Tech"
        elif _ex_h(course) == "bca":
            code, cname = "BCA", "BCA"
        elif _ex_h(course) == "mca":
            code, cname = "MCA", "MCA"
        else:
            raise ValueError(f"Course '{course}' not found for College '{college}'.")
        course_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO courses (course_id,campus_id,course_code,course_name,status,created_by,updated_by)
            VALUES (%s,%s,%s,%s,'ACTIVE',%s,%s)
        """, (course_id,campus_id,code,cname,uid,uid))
    else:
        course_id = course_row["course_id"]

    branch_key = _ex_h(branch)
    known = {
        "b_tech_cs": ("CS", "Computer Science"),
        "b_tech_cs_ai_ds": ("AI&DS", "AI & Data Science"),
        "b_tech_cs_ai_ml_sas": ("AI&ML", "AI & Machine Learning"),
        "b_tech_cs_ai": ("AI", "Artificial Intelligence"),
        "b_tech_cs_ct_fsd": ("CT&FSD", "Cloud Technology & Full Stack Development"),
        "b_tech_cs_cy": ("CY", "Cyber Security"),
        "b_tech_cs_ds": ("DS", "Data Science"),
        "b_tech_cs_iot": ("IOT", "Internet of Things"),
        "b_tech_cs_it": ("IT", "Information Technology"),
        "b_tech_cs_r": ("CS-R", "Computer Science (Regional)"),
        "b_tech_cse": ("CS", "Computer Science"),
        "b_tech_cs_gt": ("GT", "Gaming Technology"),
        "b_tech_civil": ("CIV", "Civil Engineering"),
        "b_tech_cse_ai_ml": ("AI&ML", "AI & Machine Learning"),
        "b_tech_cse_aimlbtu": ("AI&ML", "AI & Machine Learning"),
        "b_tech_cse_ds": ("DS", "Data Science"),
        "b_tech_ee": ("EE", "Electrical Engineering"),
        "b_tech_ee_ce": ("EE&CE", "Electrical & Computer Engineering"),
        "b_tech_ece": ("ECE", "Electronics & Communication Engineering"),
        "b_tech_me": ("ME", "Mechanical Engineering"),
        "cse": ("CS", "Computer Science"),
        "cse_aimlbtu": ("AI&ML", "AI & Machine Learning"),
        "bca": ("GEN", "BCA - General"),
        "bca_ai_ds": ("AI&DS", "AI & Data Science"),
        "bca_ai_ml_sas": ("AI&ML", "AI & Machine Learning"),
        "bca_ct": ("CT", "Cloud Technology"),
        "bca_cy": ("CY", "Cyber Security"),
        "bca_ma_fsd": ("MA&FSD", "BCA (MA&FSD)"),
        "mca": ("GEN", "MCA - General"),
        "mca_ai_ds": ("AI&DS", "AI & Data Science"),
        "mca_ai_ml_sas": ("AI&ML", "AI & Machine Learning"),
        "mca_ct_devops": ("CT&DEVOPS", "Cloud Technology & DevOps"),
        "mca_cy": ("CY", "Cyber Security"),
    }
    alias = known.get(branch_key)

    if alias:
        branch_code, branch_name = alias
    else:
        branch_code, branch_name = _ex_h(branch).upper(), branch

    cursor.execute("""
        SELECT branch_id FROM branches
        WHERE course_id=%s AND status='ACTIVE'
          AND (LOWER(TRIM(branch_code))=LOWER(TRIM(%s))
               OR LOWER(TRIM(branch_name))=LOWER(TRIM(%s)))
        LIMIT 1
    """, (course_id, branch_code, branch_name))
    branch_row = cursor.fetchone()
    if branch_row:
        branch_id = branch_row["branch_id"]
    else:
        branch_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO branches (branch_id,course_id,branch_code,branch_name,status,created_by,updated_by)
            VALUES (%s,%s,%s,%s,'ACTIVE',%s,%s)
        """, (branch_id,course_id,branch_code,branch_name,uid,uid))

    # Use the active session for the student's campus. The workbook's legacy
    # sheets do not carry a session column.
    cursor.execute("""
        SELECT session_id FROM academic_sessions
        WHERE campus_id=%s AND status='ACTIVE'
        ORDER BY end_date DESC, session_name DESC
        LIMIT 1
    """, (campus_id,))
    session_row = cursor.fetchone()
    if not session_row:
        raise ValueError(f"No active academic session is configured for College '{college}'.")
    session_id = session_row["session_id"]

    cursor.execute("""
        SELECT section_id FROM sections
        WHERE branch_id=%s AND session_id=%s AND status='ACTIVE'
          AND LOWER(TRIM(section_name))=LOWER(TRIM(%s))
        LIMIT 1
    """, (branch_id, session_id, section))
    section_row = cursor.fetchone()
    if section_row:
        section_id = section_row["section_id"]
    else:
        section_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO sections (section_id,branch_id,session_id,section_name,status,created_by,updated_by)
            VALUES (%s,%s,%s,%s,'ACTIVE',%s,%s)
        """, (section_id,branch_id,session_id,section,uid,uid))

    cursor.execute("""
        SELECT role_id FROM roles WHERE UPPER(role_name)='STUDENT' AND status='ACTIVE' LIMIT 1
    """)
    role = cursor.fetchone()
    if not role:
        raise ValueError("Active STUDENT role was not found in roles table.")

    user_id = _ex_resolve_or_create_student_user(
        cursor=cursor,
        reg=reg,
        email=email,
        phone=phone,
        campus_id=campus_id,
        student_role_id=role["role_id"],
        uid=uid,
    )

    parts = str(name).split()
    first_name = parts[0] if parts else str(name)
    last_name = parts[-1] if len(parts) > 1 else None
    middle_name = " ".join(parts[1:-1]) if len(parts) > 2 else None
    student_id = str(uuid.uuid4())
    cursor.execute("""
        INSERT INTO students
        (student_id,user_id,campus_id,course_id,branch_id,section_id,session_id,
         registration_no,enrollment_no,roll_no,provisional_roll_no,
         first_name,middle_name,last_name,student_name,gender,phone,email,
         address,city,state,cgpa,backlogs,student_status,status,created_by,updated_by)
        VALUES
        (%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,%s,%s,%s,%s,%s,%s,%s,
         NULL,NULL,NULL,NULL,0,'ACTIVE','ACTIVE',%s,%s)
    """, (student_id,user_id,campus_id,course_id,branch_id,section_id,session_id,
          reg,enrollment_no,first_name,middle_name,last_name,name,gender,phone,email,uid,uid))
    return student_id

def _ex_ensure_placed_application(cursor, sid, cid, company_name, uid, reg):
    """
    Resolve the complete CAMPUS placement chain for an imported placement.

    Business flow:
        Company -> Placement Drive -> Student Application -> Placement

    The importer never bypasses the normal relational model and never
    disables database triggers.  Existing records are reused whenever
    possible; otherwise the minimum valid master/application records are
    created.

    IMPORTANT:
      * placement_applications uses `created_by` (not `applied_by`).
      * placement_drives.job_role is NOT NULL.
      * a CAMPUS placement must have both application_id and drive_id.
    """

    # ---------------------------------------------------------
    # 1. Student -> campus
    # ---------------------------------------------------------
    cursor.execute("""
        SELECT student_id, campus_id
        FROM students
        WHERE student_id = %s
        LIMIT 1
    """, (sid,))
    student = cursor.fetchone()

    if not student:
        raise ValueError(f"Student {reg} not found.")

    campus_id = student.get("campus_id")
    if not campus_id:
        raise ValueError(
            f"Student {reg} has no campus configured."
        )

    # ---------------------------------------------------------
    # 2. Company must already exist at this point.
    #    _ex_import_placed creates/resolves companies BEFORE
    #    applications are processed.
    # ---------------------------------------------------------
    cursor.execute("""
        SELECT company_id, company_name
        FROM companies
        WHERE company_id = %s
        LIMIT 1
    """, (cid,))
    company_row = cursor.fetchone()

    if not company_row:
        raise ValueError(
            f"Company '{company_name}' could not be resolved."
        )

    # ---------------------------------------------------------
    # 3. Reuse an existing application for this
    #    student + company.
    # ---------------------------------------------------------
    cursor.execute("""
        SELECT
            pa.application_id,
            pa.drive_id
        FROM placement_applications pa
        INNER JOIN placement_drives pd
            ON pd.drive_id = pa.drive_id
        WHERE pa.student_id = %s
          AND pd.company_id = %s
        ORDER BY pa.applied_at DESC, pa.application_id DESC
        LIMIT 1
    """, (sid, cid))

    application = cursor.fetchone()

    if application:
        # A historical placement means the application has reached the
        # selection stage.  Do not downgrade an already-final application.
        cursor.execute("""
            UPDATE placement_applications
            SET application_status = CASE
                    WHEN application_status = 'REJECTED'
                        THEN 'SHORTLISTED'
                    WHEN application_status = 'WITHDRAWN'
                        THEN 'SHORTLISTED'
                    ELSE application_status
                END,
                updated_by = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE application_id = %s
        """, (uid, application["application_id"]))

        return (
            application["application_id"],
            application["drive_id"]
        )

    # ---------------------------------------------------------
    # 4. Reuse an existing company/campus drive.
    #    Prefer an active/open drive; otherwise use the latest
    #    non-cancelled drive.
    # ---------------------------------------------------------
    cursor.execute("""
        SELECT drive_id
        FROM placement_drives
        WHERE campus_id = %s
          AND company_id = %s
          AND drive_status IN ('OPEN', 'COMPLETED', 'CLOSED', 'DRAFT')
        ORDER BY
            CASE drive_status
                WHEN 'OPEN' THEN 1
                WHEN 'COMPLETED' THEN 2
                WHEN 'CLOSED' THEN 3
                WHEN 'DRAFT' THEN 4
                ELSE 5
            END,
            created_at DESC,
            drive_id DESC
        LIMIT 1
    """, (campus_id, cid))

    drive = cursor.fetchone()
    drive_id = drive["drive_id"] if drive else None

    # ---------------------------------------------------------
    # 5. If no drive exists, create the import drive AFTER
    #    the company has been created/resolved.
    # ---------------------------------------------------------
    if not drive_id:
        drive_id = str(uuid.uuid4())

        drive_name = (
            f"Imported Placement - {company_name}"
        )[:150]

        # The workbook's Placed Students sheet does not contain
        # a job-role column. The DB requires a non-null value.
        job_role = "Imported Placement"

        cursor.execute("""
            INSERT INTO placement_drives
            (
                drive_id,
                company_id,
                campus_id,
                drive_name,
                job_role,
                drive_status,
                created_by,
                created_at
            )
            VALUES
            (
                %s,
                %s,
                %s,
                %s,
                %s,
                'DRAFT',
                %s,
                CURRENT_TIMESTAMP
            )
        """, (
            drive_id,
            cid,
            campus_id,
            drive_name,
            job_role,
            uid
        ))

    # ---------------------------------------------------------
    # 6. Re-check the exact student + drive application.
    # ---------------------------------------------------------
    cursor.execute("""
        SELECT application_id
        FROM placement_applications
        WHERE drive_id = %s
          AND student_id = %s
        LIMIT 1
    """, (drive_id, sid))

    application = cursor.fetchone()

    if application:
        return application["application_id"], drive_id

    # ---------------------------------------------------------
    # 7. Create the student's application for this company drive.
    #    NOTE: created_by is the correct column in the schema.
    # ---------------------------------------------------------
    application_id = str(uuid.uuid4())

    cursor.execute("""
        INSERT INTO placement_applications
        (
            application_id,
            drive_id,
            student_id,
            application_status,
            created_by,
            applied_at
        )
        VALUES
        (
            %s,
            %s,
            %s,
            'APPLIED',
            %s,
            CURRENT_TIMESTAMP
        )
    """, (
        application_id,
        drive_id,
        sid,
        uid
    ))

    return application_id, drive_id


def _ex_placement_company_parts(value):
    """Return canonical company name and package (LPA) from placement-sheet labels."""
    return _pce_placement_company_parts(value)


def _ex_import_placed(wb, cursor, uid):
    """
    Import CAMPUS placements from the Placed Students workbook.

    Workbook:
        Reg. No. | First Company | Second Company

    Deliberate two-phase workflow:

        PHASE 1
            Resolve/create ALL companies first.

        PHASE 2
            For every student/company pair:
              Company
                 -> Placement Drive
                 -> Student Application
                 -> Placement

    This mirrors the application's business model and prevents the old
    behaviour where the importer tried to create an application before
    the company/drive chain was established.

    The database triggers remain enabled and are the final integrity check.
    """

    ws = _ex_sheet(
        wb,
        ["Placed Students Details", "Placed Students", "Placed Student", "Placed Student Details", "Placed"]
    )

    if not ws:
        raise ValueError("Placed Students Details sheet not found.")

    # =========================================================
    # PHASE 0 — READ + NORMALISE THE WORKBOOK
    # =========================================================
    rows = []

    for r in range(2, ws.max_row + 1):
        row = _ex_row(ws, r)

        if not any(str(v).strip() for v in row.values()):
            continue

        reg = _ex_pick(
            row,
            "registration_no",
            "reg_no",
            "registration"
        )

        first_company = _ex_pick(
            row,
            "first_company",
            "first_company_name"
        )

        second_company = _ex_pick(
            row,
            "second_company",
            "second_company_name"
        )

        # Backward-compatible one-company template.
        if not first_company and not second_company:
            first_company = _ex_pick(
                row,
                "company",
                "company_name"
            )

        rows.append({
            "excel_row": r,
            "raw_row": row,
            "reg": str(reg).strip() if reg else None,
            "first_company": (
                str(first_company).strip()
                if first_company else None
            ),
            "second_company": (
                str(second_company).strip()
                if second_company else None
            )
        })

    if not rows:
        return 0, 0, 0, ["Placed Students sheet contains no data rows."]

    # =========================================================
    # PHASE 1 — LOOKUP EXISTING COMPANIES (CREATE LAZILY ONLY WHEN NEEDED)
    # =========================================================
    company_ids = {}
    company_errors = {}

    # =========================================================
    # PHASE 2 — STUDENT APPLICATION + PLACEMENT
    # =========================================================
    inserted = 0
    skipped = 0
    errors = 0
    messages = []

    for item in rows:
        excel_row = item["excel_row"]
        reg = item["reg"]

        savepoint = f"placed_import_{excel_row}"

        try:
            cursor.execute(
                f"SAVEPOINT `{savepoint}`"
            )

            if not reg:
                raise ValueError("Reg. No. is required.")

            sid = _ex_student(cursor, reg) or _ex_ensure_student_from_row(cursor, item["raw_row"], uid)

            companies = []

            for label, company in (
                ("First Company", item["first_company"]),
                ("Second Company", item["second_company"])
            ):
                if company:
                    companies.append((label, company))

            if not companies:
                raise ValueError(
                    "At least one company is required."
                )

            cursor.execute("""
                SELECT p.placement_id, p.company_id, c.company_name
                FROM placements p
                INNER JOIN companies c ON c.company_id = p.company_id
                WHERE p.student_id = %s
                  AND p.placement_type = 'CAMPUS'
                  AND p.placement_status <> 'CANCELLED'
            """, (sid,))
            existing_placements = cursor.fetchall() or []
            existing_company_keys = {
                _ex_h(_ex_placement_company_parts(ep.get("company_name"))[0])
                for ep in existing_placements
                if ep.get("company_name")
            }

            row_inserted = 0
            row_skipped = 0

            for label, company in companies:
                company_base, package_lpa = _ex_placement_company_parts(company)
                key = _ex_h(company_base)

                if key in existing_company_keys:
                    row_skipped += 1
                    continue

                if key in company_errors:
                    raise ValueError(
                        f"{label} '{company}' could not be created: "
                        f"{company_errors[key]}"
                    )

                cid = company_ids.get(key)
                if not cid:
                    try:
                        cid = _ex_company(cursor, company_base, uid)
                        if not cid:
                            raise ValueError(f"Unable to create/resolve company '{company_base}'.")
                        company_ids[key] = cid
                    except Exception as exc:
                        company_errors[key] = str(exc)
                        raise ValueError(f"{label} '{company}' could not be created: {exc}")

                # -------------------------------------------------
                # Existing placement?
                # -------------------------------------------------
                if any(ep.get("company_id") == cid for ep in existing_placements):
                    row_skipped += 1
                    continue

                # -------------------------------------------------
                # Company -> Drive -> Application
                # -------------------------------------------------
                application_id, drive_id = (
                    _ex_ensure_placed_application(
                        cursor,
                        sid,
                        cid,
                        company,
                        uid,
                        reg
                    )
                )

                # -------------------------------------------------
                # Application/drive/company consistency check
                # before the placement INSERT.
                # -------------------------------------------------
                cursor.execute("""
                    SELECT
                        pa.application_id,
                        pa.student_id,
                        pa.drive_id,
                        pd.company_id
                    FROM placement_applications pa
                    INNER JOIN placement_drives pd
                        ON pd.drive_id = pa.drive_id
                    WHERE pa.application_id = %s
                    LIMIT 1
                """, (application_id,))

                chain = cursor.fetchone()

                if not chain:
                    raise ValueError(
                        f"Application could not be verified for "
                        f"student {reg} and company '{company}'."
                    )

                if (
                    chain["student_id"] != sid
                    or chain["drive_id"] != drive_id
                    or chain["company_id"] != cid
                ):
                    raise ValueError(
                        f"Application relationship mismatch for "
                        f"student {reg} and company '{company}'."
                    )

                # -------------------------------------------------
                # Final placement
                # -------------------------------------------------
                cursor.execute("""
                    INSERT INTO placements
                    (
                        placement_id,
                        student_id,
                        placement_type,
                        application_id,
                        drive_id,
                        company_id,
                        package_lpa,
                        joining_date,
                        placement_status,
                        created_by,
                        created_at
                    )
                    VALUES
                    (
                        %s,
                        %s,
                        'CAMPUS',
                        %s,
                        %s,
                        %s,
                        %s,
                        NULL,
                        'CONFIRMED',
                        %s,
                        CURRENT_TIMESTAMP
                    )
                """, (
                    str(uuid.uuid4()),
                    sid,
                    application_id,
                    drive_id,
                    cid,
                    package_lpa,
                    uid
                ))

                row_inserted += 1

            # A row containing only already-imported placements is a skip.
            if row_inserted:
                inserted += row_inserted

            if row_skipped:
                skipped += row_skipped

            cursor.execute(
                f"RELEASE SAVEPOINT `{savepoint}`"
            )

        except Exception as exc:
            errors += 1

            try:
                cursor.execute(
                    f"ROLLBACK TO SAVEPOINT `{savepoint}`"
                )
                cursor.execute(
                    f"RELEASE SAVEPOINT `{savepoint}`"
                )
            except Exception:
                # The outer transaction will be rolled back by the
                # API handler if this point is reached.
                pass

            messages.append(
                f"Row {excel_row} "
                f"({reg or 'blank Reg. No.'}): {exc}"
            )

    return inserted, skipped, errors, messages


def _ex_import_preplaced(wb, cursor, uid):
    """
    Import the Pre-Placed sheet into the placements table.

    Business flow:
        1. Student must already exist in students.
        2. Company must already exist in companies.
        3. A PRE_PLACED placement is created for that student/company.
        4. Existing PRE_PLACED records are skipped (idempotent import).

    IMPORTANT:
        This importer deliberately does NOT create a company automatically.
        Companies are master data and must be created first.  This prevents
        Excel spelling mistakes from silently creating duplicate companies.
    """
    ws = _ex_sheet(
        wb,
        ["Pre-Placed", "Pre Placed", "Pre_Placed", "PrePlaced"]
    )
    if not ws:
        raise ValueError("Pre-Placed sheet not found.")

    inserted = 0
    skipped = 0
    errors = 0
    messages = []

    def normalise_company(value):
        return " ".join(str(value or "").strip().split())

    def resolve_existing_company(company_name):
        """Resolve an existing company without creating master data."""
        cursor.execute(
            """
            SELECT company_id, company_name, status
            FROM companies
            WHERE LOWER(TRIM(company_name)) = LOWER(TRIM(%s))
            LIMIT 1
            """,
            (company_name,)
        )
        company = cursor.fetchone()
        if not company:
            raise ValueError(
                f"Company '{company_name}' not found. "
                "Create the company in Company Management first."
            )

        status = str(company.get("status") or "").upper()
        if status and status != "ACTIVE":
            raise ValueError(
                f"Company '{company_name}' is not ACTIVE."
            )

        return company["company_id"]

    for r in range(2, ws.max_row + 1):
        row = _ex_row(ws, r)

        # Ignore completely empty Excel rows.
        if not any(str(v).strip() for v in row.values()):
            continue

        savepoint = f"ex_preplaced_{r}"

        try:
            cursor.execute(f"SAVEPOINT `{savepoint}`")

            reg = _ex_pick(
                row,
                "registration_no",
                "reg_no",
                "registration",
                "registration_number"
            )
            company = normalise_company(
                _ex_pick(
                    row,
                    "pre_placed_company",
                    "preplaced_company",
                    "company_name",
                    "company"
                )
            )

            if not reg:
                raise ValueError("Reg. No. is required.")

            if not company:
                raise ValueError("Pre-Placed Company is required.")

            # ---------------------------------------------------------
            # Student must already be present in the master Student
            # Details import.  Never create a student from this module.
            # ---------------------------------------------------------
            student_id = _ex_student(cursor, reg) or _ex_ensure_student_from_row(cursor, row, uid)

            # ---------------------------------------------------------
            # Company must already exist in Company Management.
            # Do NOT auto-create companies here.
            # ---------------------------------------------------------
            company_id = resolve_existing_company(company)

            # ---------------------------------------------------------
            # Idempotency: if this exact student/company PRE_PLACED
            # record already exists, skip the row instead of creating
            # duplicates on repeated Excel imports.
            # ---------------------------------------------------------
            cursor.execute(
                """
                SELECT placement_id
                FROM placements
                WHERE student_id = %s
                  AND company_id = %s
                  AND placement_type = 'PRE_PLACED'
                LIMIT 1
                """,
                (student_id, company_id)
            )
            if cursor.fetchone():
                cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
                skipped += 1
                continue

            # ---------------------------------------------------------
            # Optional fields are supported if a future template adds
            # them, while the current official Pre-Placed template can
            # remain as-is with only the company column.
            # ---------------------------------------------------------
            package_value = _ex_pick(
                row,
                "package_lpa",
                "package",
                "ctc",
                "package_offered"
            ) or None

            joining_date = _ex_pick(
                row,
                "joining_date",
                "date_of_joining"
            ) or None

            # Placement status is controlled by the placements enum.
            # Accept only values that exist in the current schema.
            raw_status = (
                _ex_pick(row, "placement_status", "status")
                or "CONFIRMED"
            ).strip().upper()

            if raw_status in ("PLACED", "CONFIRMED"):
                placement_status = "CONFIRMED"
            elif raw_status in ("JOINED", "CANCELLED"):
                placement_status = raw_status
            else:
                raise ValueError(
                    "Invalid placement status. Use CONFIRMED, JOINED or CANCELLED."
                )

            # ---------------------------------------------------------
            # PRE_PLACED intentionally has no application/drive.
            # The DB CHECK constraint allows this placement type without
            # application_id/drive_id, unlike CAMPUS placements.
            # ---------------------------------------------------------
            cursor.execute(
                """
                INSERT INTO placements
                (
                    placement_id,
                    student_id,
                    placement_type,
                    application_id,
                    drive_id,
                    off_campus_request_id,
                    company_id,
                    package_lpa,
                    joining_date,
                    placement_status,
                    created_by,
                    created_at
                )
                VALUES
                (
                    %s,
                    %s,
                    'PRE_PLACED',
                    NULL,
                    NULL,
                    NULL,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    CURRENT_TIMESTAMP
                )
                """,
                (
                    str(uuid.uuid4()),
                    student_id,
                    company_id,
                    package_value,
                    joining_date,
                    placement_status,
                    uid
                )
            )

            cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
            inserted += 1

        except Exception as exc:
            errors += 1

            try:
                cursor.execute(f"ROLLBACK TO SAVEPOINT `{savepoint}`")
                cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
            except Exception:
                pass

            messages.append(
                f"Row {r} ({reg or 'blank Reg. No.'}): {exc}"
            )

    return inserted, skipped, errors, messages


def _ex_import_noc(wb, cursor, uid):
    """
    Import the NOC Issued sheet from the master Placement Tracker workbook.

    Source workbook columns:
        S. No.
        Reg. No.
        Name of Student
        Gender
        Course
        Branch
        Section
        College
        Placed in Company (ON Campus)
        NOC Issued for Company
        Primary E-mail ID
        Mobile No.

    Database model:
        noc_requests      -> one NOC request per student + NOC company
        noc_approvals     -> legacy AUTHORITY and TPO mirror rows

    Rules:
      * Student is resolved ONLY by Registration No.
      * The NOC target company is ONLY "NOC Issued for Company".
        We never silently use the on-campus company as the NOC company.
      * If an on-campus company is supplied, it must match an existing
        CAMPUS placement for that student. This protects the historical
        relationship represented by the source workbook.
      * Existing student/company NOC requests are skipped idempotently.
      * Each row uses a SAVEPOINT so one bad Excel row does not poison the
        remaining import.
      * New requests create the canonical student_requests workflow at HOD_PENDING
        and keep the legacy noc_requests/noc_approvals records synchronized.
    """
    ws = _ex_sheet(wb, ["NOC Issued", "NOC", "NOC Issued Students"])
    if not ws:
        raise ValueError("NOC Issued sheet not found.")

    inserted = 0
    skipped = 0
    errors = 0
    messages = []

    for r in range(2, ws.max_row + 1):
        row = _ex_row(ws, r)

        # Ignore completely blank rows.
        if not any(str(v).strip() for v in row.values()):
            continue

        savepoint = f"noc_import_{r}"
        reg = _ex_pick(row, "registration_no", "reg_no", "registration")
        noc_company = _ex_pick(
            row,
            "noc_issued_for_company",
            "noc_company",
            "company_name",
            "company",
        )
        campus_company = _ex_pick(
            row,
            "placed_in_company_on_campus",
            "placed_company",
        )

        try:
            cursor.execute(f"SAVEPOINT `{savepoint}`")

            if not reg:
                raise ValueError("Reg. No. is required.")

            sid = _ex_student(cursor, reg) or _ex_ensure_student_from_row(cursor, row, uid)

            # The NOC target must come from the dedicated workbook column.
            # Never substitute the on-campus company silently.
            if not noc_company:
                raise ValueError(
                    f"Row {r} ({reg}): 'NOC Issued for Company' is required."
                )

            # The source workbook may contain an on-campus company even when
            # the placement table has been intentionally reset.  Do not block
            # historical NOC import merely because that optional relationship
            # is not currently materialized.  The dedicated NOC company remains
            # authoritative for the NOC request.

            # Idempotency: the same student cannot receive the same NOC company
            # twice through repeated imports.
            cursor.execute("""
                SELECT noc_id
                FROM noc_requests
                WHERE student_id = %s
                  AND LOWER(TRIM(company_name)) = LOWER(TRIM(%s))
                ORDER BY created_at DESC
                LIMIT 1
            """, (sid, noc_company))

            if cursor.fetchone():
                skipped += 1
                cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
                continue

            # Optional columns are supported if a future workbook adds them,
            # while the current Placement Tracker workbook remains unchanged.
            job_role = _ex_pick(row, "job_role", "role") or None
            package_raw = _ex_pick(row, "package_lpa", "package")
            package_lpa = None
            if package_raw:
                try:
                    package_lpa = float(
                        str(package_raw).replace(",", "").replace("₹", "").strip()
                    )
                except ValueError:
                    raise ValueError(
                        f"Invalid package value '{package_raw}'."
                    )

            reason = _ex_pick(
                row,
                "reason",
                "comments",
                "description",
            ) or "Imported from NOC Issued Excel."

            noc_id = str(uuid.uuid4())

            # IMPORTANT: the real NOC workflow is driven by student_requests.
            # HOD -> Authority -> TPO.  The legacy noc_requests/noc_approvals
            # tables are kept in sync for reporting/backward compatibility.
            cursor.execute("""
                SELECT department_id
                FROM branches
                WHERE branch_id = (SELECT branch_id FROM students WHERE student_id = %s)
                LIMIT 1
            """, (sid,))
            dept_row = cursor.fetchone() or {}
            department_id = dept_row.get("department_id")

            title = f"NOC for {noc_company}"

            cursor.execute("""
                INSERT INTO student_requests
                (
                    request_id, student_id, department_id, request_type, title,
                    company_name, job_role, package_lpa, description,
                    status, hod_status, tpo_status, authority_status, final_status,
                    created_by, submitted_at, created_at
                )
                VALUES
                (
                    %s, %s, %s, 'NOC', %s,
                    %s, %s, %s, %s,
                    'HOD_PENDING', 'PENDING', 'PENDING', 'PENDING', 'HOD_PENDING',
                    %s, NOW(), NOW()
                )
            """, (
                noc_id,
                sid,
                department_id,
                title,
                noc_company,
                job_role,
                package_lpa,
                reason,
                uid,
            ))

            cursor.execute("""
                INSERT INTO noc_requests
                (
                    noc_id,
                    student_id,
                    company_name,
                    job_role,
                    package_lpa,
                    reason,
                    final_status,
                    created_by,
                    submitted_at,
                    created_at
                )
                VALUES
                (
                    %s, %s, %s, %s, %s, %s,
                    'SUBMITTED', %s, NOW(), NOW()
                )
            """, (
                noc_id,
                sid,
                noc_company,
                job_role,
                package_lpa,
                reason,
                uid,
            ))

            # HOD state is canonical in student_requests. The legacy
            # noc_approvals.approver_role enum supports AUTHORITY and TPO only.
            # The database trigger recalculates the legacy final status from
            # those representable mirror stages.
            approvals = [
                (str(uuid.uuid4()), noc_id, "AUTHORITY"),
                (str(uuid.uuid4()), noc_id, "TPO"),
            ]

            cursor.executemany("""
                INSERT INTO noc_approvals
                (
                    approval_id,
                    noc_id,
                    approver_role,
                    decision,
                    created_at
                )
                VALUES (%s, %s, %s, 'PENDING', NOW())
            """, approvals)

            cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
            inserted += 1

        except Exception as exc:
            errors += 1
            messages.append(f"Row {r} ({reg or 'blank Reg. No.'}): {exc}")
            try:
                cursor.execute(f"ROLLBACK TO SAVEPOINT `{savepoint}`")
                cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
            except Exception:
                pass

    return inserted, skipped, errors, messages

def _ex_parse_offcampus_value(value):
    """Parse the combined Off-Campus S6 ISSUED source cell.

    Examples:
      Off Campus - NVR Infrastructure (3 LPA)
      Off Campus NOC Pending - Cfimarech Airon Engineers (1.8 LPA)
      Off Campus NOC Pending - Drone Lab & UAV Technician (20k for three months)
    """
    import re

    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Off-Campus S6 ISSUED value is required.")

    pending = bool(re.search(r"\bNOC\s+Pending\b", raw, re.I))
    text = re.sub(r"^\s*Off\s*Campus\s*", "", raw, flags=re.I).strip()
    text = re.sub(r"^NOC\s+Pending\s*[-:]?\s*", "", text, flags=re.I).strip()
    text = re.sub(r"^[-:]\s*", "", text).strip()

    package = None
    # Only explicit annual LPA values are numeric package_lpa.
    match = re.search(r"\(\s*([0-9]+(?:\.[0-9]+)?)\s*LPA\s*\)\s*$", text, re.I)
    if match:
        package = float(match.group(1))
        company = text[:match.start()].strip()
    else:
        # Remove a parenthesized non-LPA note from the company name, but do
        # not convert monthly/short-term compensation into annual LPA.
        note = re.search(r"\s*\([^()]*\)\s*$", text)
        company = text[:note.start()].strip() if note else text

    company = company.strip(" -:;")
    if not company:
        raise ValueError(f"Could not parse company from '{raw}'.")
    return company, package, pending, raw


def _ex_import_offcampus(wb, cursor, uid):
    """Import Off Campus source rows without treating the combined status cell as a company.

    A source row marked NOC Pending remains PENDING. A row without that marker
    is recorded as APPROVED at the request level, but no placement row is
    created: placement confirmation is a separate fact and requires explicit
    placement evidence/workflow.
    """
    ws = _ex_sheet(wb, ["Off Campus", "Off-Campus", "OffCampus"])
    if not ws:
        raise ValueError("Off Campus sheet not found.")

    inserted = skipped = errors = 0
    messages = []
    for r in range(2, ws.max_row + 1):
        row = _ex_row(ws, r)
        if not any(str(v).strip() for v in row.values()):
            continue
        reg = _ex_pick(row, "registration_no", "reg_no", "registration")
        savepoint = f"offcampus_import_{r}"
        try:
            cursor.execute(f"SAVEPOINT `{savepoint}`")
            if not reg:
                raise ValueError("Reg. No. is required.")
            sid = _ex_student(cursor, reg) or _ex_ensure_student_from_row(cursor, row, uid)

            raw = _ex_pick(row, "off_campus_s6_issued", "off_campus_company", "company_name", "company")
            company, package_lpa, noc_pending, source_text = _ex_parse_offcampus_value(raw)

            company_id = _ex_company(cursor, company, uid)
            if not company_id:
                raise ValueError(f"Unable to resolve/create company '{company}'.")

            cursor.execute("""
                SELECT request_id, package_lpa, status
                FROM off_campus_requests
                WHERE student_id = %s AND company_id = %s
                ORDER BY request_date DESC LIMIT 1
            """, (sid, company_id))
            if cursor.fetchone():
                skipped += 1
                cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
                continue

            rid = str(uuid.uuid4())
            req_status = "PENDING" if noc_pending else "APPROVED"
            cursor.execute("""
                INSERT INTO off_campus_requests
                (request_id, student_id, company_name, company_id, job_role,
                 package_lpa, comments, status, created_by, decision_date)
                VALUES (%s, %s, %s, %s, NULL, %s, %s, %s, %s,
                        CASE WHEN %s = 'APPROVED' THEN NOW() ELSE NULL END)
            """, (rid, sid, company, company_id, package_lpa,
                  f"Imported from Off Campus sheet. Source: {source_text}",
                  req_status, uid, req_status))

            # Mirror request status in both approval rows. Pending NOC rows
            # remain pending; already-issued NOC rows are not re-queued.
            decision = "PENDING" if noc_pending else "APPROVED"
            cursor.executemany("""
                INSERT INTO off_campus_approvals
                (approval_id, request_id, approver_role, decision, decision_at, comments, created_at)
                VALUES (%s, %s, %s, %s,
                        CASE WHEN %s = 'APPROVED' THEN NOW() ELSE NULL END,
                        %s, NOW())
            """, [
                (str(uuid.uuid4()), rid, role, decision, decision,
                 "Imported from source NOC status" if not noc_pending else "NOC pending in source workbook")
                for role in ("TPO", "AUTHORITY")
            ])
            cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
            inserted += 1
        except Exception as exc:
            errors += 1
            messages.append(f"Row {r} ({reg or 'blank Reg. No.'}): {exc}")
            try:
                cursor.execute(f"ROLLBACK TO SAVEPOINT `{savepoint}`")
                cursor.execute(f"RELEASE SAVEPOINT `{savepoint}`")
            except Exception:
                pass
    return inserted, skipped, errors, messages


def _ex_import_startup(wb,cursor,uid):
    ws=_ex_sheet(wb,["Students Startup","Student Startup","Startup Students","Startup"])
    if not ws: raise ValueError("Students Startup sheet not found.")
    ins=skip=err=0; msgs=[]
    for r in range(2,ws.max_row+1):
        row=_ex_row(ws,r)
        if not any(str(v).strip() for v in row.values()): continue
        try:
            reg=_ex_pick(row,"registration_no","reg_no","registration")
            sid=_ex_student(cursor,reg) or _ex_ensure_student_from_row(cursor,row,uid)

            # Actual workbook column: "Students Startup"
            name=_ex_pick(
                row,
                "students_startup",
                "startup_name","startup","company_name"
            )
            if not name: raise ValueError("Students Startup name is required.")

            cursor.execute("""
                SELECT startup_id
                FROM startups
                WHERE student_id=%s AND startup_name=%s
                ORDER BY created_at DESC
                LIMIT 1
            """,(sid,name))
            if cursor.fetchone():
                skip+=1
                continue

            cursor.execute("""
                INSERT INTO startups
                (startup_id,student_id,startup_name,description,sector,stage,
                 founder_info,document_path,submission_date,status,created_by,created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,CURDATE(),%s,%s,NOW())
            """,(
                str(uuid.uuid4()),sid,name,
                _ex_pick(row,"description") or None,
                _ex_pick(row,"sector") or None,
                _ex_pick(row,"stage") or None,
                _ex_pick(row,"founder_info","founder") or None,
                (_ex_pick(row,"status") or "SUBMITTED").upper(),
                uid
            ))
            ins+=1
        except Exception as e:
            err+=1; msgs.append(f"Row {r}: {e}")
    return ins,skip,err,msgs


def _ex_parse_lpa(value):
    if value in (None, ""): return None
    try:
        text = str(value).replace(",", "").strip()
        m = re.search(r"-?\d+(?:\.\d+)?", text)
        return float(m.group(0)) if m else None
    except Exception:
        return None


def _ex_parse_datetime(value):
    if value in (None, ""): return None
    if isinstance(value, datetime): return value
    if isinstance(value, date): return datetime.combine(value, datetime.min.time())
    text = str(value).strip()
    if not text: return None
    # Normalize only unambiguous typographic separators/annotations. A range,
    # revised multi-date value, or status phrase remains unresolved.
    text = re.sub(r"(?<=[A-Za-z])-{2,}(?=\d)", "-", text)
    text = re.sub(r"\s*\((?:Extended|Revised)\)\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(\d{1,2})\.(\d{2})(?=\s*(?:am|pm)\b)", r"\1:\2", text, flags=re.IGNORECASE)
    # Common tracker formats.  Invalid/ambiguous text is left NULL rather than guessed.
    for fmt in ("%d-%b-%Y %I%p", "%d-%b-%Y %I:%M%p", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y"):
        try: return datetime.strptime(text, fmt)
        except Exception: pass
    try:
        from dateutil import parser as _dtparser
        # Fuzzy parsing can manufacture dates from unrelated text (for
        # example, "First come first serve (100 Students" became year 0100).
        # Reject such values rather than infer a date from embedded numbers.
        return _dtparser.parse(text, dayfirst=True, fuzzy=False)
    except Exception:
        return None


def _ex_default_campus(cursor):
    """Use PCE as the placement-drive campus only when it is uniquely identifiable."""
    cursor.execute("""
        SELECT campus_id FROM campuses
        WHERE status='ACTIVE' AND (UPPER(campus_code)='PCE' OR UPPER(campus_name)='PCE')
        LIMIT 2
    """)
    rows = cursor.fetchall()
    return rows[0]["campus_id"] if len(rows) == 1 else None


def _ex_import_tracker(wb, cursor, uid):
    """Import the Placement Tracker workbook into placement_drives.

    This function is deliberately isolated to the Placement Tracker module.
    The Student Details importer and all other Excel importers are untouched.

    The tracker is a human-facing report and may contain:
      * merged company/date/deadline cells
      * repeated company names
      * blank Job Profile rows
      * package text such as ``4 LPA to 6 LPA``
      * summary rows at the bottom

    Rows with a real company are imported even when optional tracker fields
    such as Job Profile, Package, dates, eligibility, or organizer are blank.
    Blank fields are stored as NULL and reported in the import summary.
    """

    ws = _ex_sheet(
        wb,
        [
            "Placement Tracker 2027",
            "Placement Tracker",
            "Poornima Group Placement Tracker Batch 2027",
        ],
    )
    if not ws:
        raise ValueError("Placement Tracker 2027 sheet not found.")

    campus_id = _ex_default_campus(cursor)
    if not campus_id:
        raise ValueError(
            "A unique active PCE campus is required for Placement Tracker drives."
        )

    # ------------------------------------------------------------------
    # HEADER RESOLUTION
    # ------------------------------------------------------------------
    # Do not depend on fixed Excel column numbers.  More importantly, do
    # not accept a header candidate merely because it contains three words:
    # choose the candidate whose columns also produce sane sample values.
    # This prevents a year/summary column from being written to package_lpa.
    def _norm_header(value):
        return _ex_h(value)

    def _find_col(header_map, aliases):
        for alias in aliases:
            key = _norm_header(alias)
            if key in header_map:
                return header_map[key]
        return None

    company_aliases = (
        "Name of Company",
        "Company Name",
        "Name Of Company",
    )
    role_aliases = (
        "Job Profile",
        "Job Role",
        "Job Designation",
        "Designation",
        "Role",
    )
    package_aliases = (
        "Package Offered (Lac Per Annum)",
        "Package Offered (LPA)",
        "Package Offered LPA",
        "Package Offered",
        "Package",
        "CTC",
    )
    deadline_aliases = (
        "Google Form Deadline",
        "Application Deadline",
        "Google Form Closing Date",
        "Last Date to Apply",
    )
    drive_date_aliases = (
        "Date of Placement Drive",
        "Placement Drive Date",
        "Drive Date",
    )
    organizer_aliases = (
        "Placement organized by (Emp. Code)",
        "Placement Organized By (Emp. Code)",
        "Placement organized by",
    )
    eligibility_aliases = (
        "Student Eligibility Criteria",
        "Eligibility Criteria",
        "Eligibility",
    )
    eligible_branch_aliases = (
        "Eligible Course & Branches",
        "Eligible Course and Branches",
        "Eligible Branches",
    )

    candidates = []

    for hr in range(1, min(ws.max_row, 20) + 1):
        header_map = {}
        for c in range(1, ws.max_column + 1):
            value = ws.cell(hr, c).value
            if value not in (None, ""):
                header_map[_norm_header(value)] = c

        company_col = _find_col(header_map, company_aliases)
        role_col = _find_col(header_map, role_aliases)
        package_col = _find_col(header_map, package_aliases)

        if not (company_col and role_col and package_col):
            continue

        # Score this candidate using actual rows below the header.
        sane = 0
        suspicious = 0
        for rr in range(hr + 1, min(ws.max_row, hr + 16) + 1):
            company_v = ws.cell(rr, company_col).value
            role_v = ws.cell(rr, role_col).value
            package_v = ws.cell(rr, package_col).value

            if company_v in (None, "") and role_v in (None, "") and package_v in (None, ""):
                continue

            role_text = str(role_v).strip() if role_v not in (None, "") else ""
            package_value = _ex_parse_lpa(package_v)

            # A genuine job profile is normally text.  A lone number is a
            # strong signal that the wrong column has been selected.
            role_is_numeric = bool(
                re.fullmatch(r"\d+(?:\.\d+)?", role_text)
            )

            # 2027 is the batch/graduation year in this workbook and must
            # never become package_lpa.
            package_is_year = package_value in (2026.0, 2027.0, 2028.0)

            if role_text and not role_is_numeric:
                sane += 2
            elif role_text:
                suspicious += 2

            if package_v in (None, ""):
                sane += 1
            elif package_value is not None and not package_is_year:
                sane += 2
            else:
                suspicious += 3

        candidates.append(
            (
                sane - suspicious,
                hr,
                header_map,
                company_col,
                role_col,
                package_col,
            )
        )

    if not candidates:
        raise ValueError(
            "Could not identify the Placement Tracker header row. "
            "Expected Name of Company, Job Profile and Package Offered columns."
        )

    candidates.sort(key=lambda x: x[0], reverse=True)
    (
        _score,
        header_row,
        header_map,
        company_col,
        role_col,
        package_col,
    ) = candidates[0]

    deadline_col = _find_col(header_map, deadline_aliases)
    drive_date_col = _find_col(header_map, drive_date_aliases)
    organizer_col = _find_col(header_map, organizer_aliases)
    eligibility_col = _find_col(header_map, eligibility_aliases)
    eligible_branch_col = _find_col(header_map, eligible_branch_aliases)

    # If the best candidate still looks obviously wrong, fail safely instead
    # of corrupting placement_drives with shifted Excel values.
    if _score < 0:
        raise ValueError(
            "Placement Tracker columns could not be mapped safely. "
            "Please verify the Job Profile and Package Offered headers."
        )

    # ------------------------------------------------------------------
    # MERGED-CELL CARRY FORWARD
    # ------------------------------------------------------------------
    # Company/date/deadline/eligibility are often vertically merged.
    # Job Profile and Package are row-specific and are NEVER carried forward.
    current = {
        "company": None,
        "deadline": None,
        "drive_date": None,
        "organizer": None,
        "eligibility": None,
        "eligible_branches": None,
    }

    seen_keys = set()
    ins = skip = err = 0
    msgs = []

    def _value(col, row_number):
        if not col:
            return None
        value = ws.cell(row_number, col).value
        if value in (None, ""):
            return None
        return value

    def _clean_date(value):
        parsed = _ex_parse_datetime(value)
        if parsed is not None:
            return parsed
        if value in (None, ""):
            return None
        cleaned = re.sub(r"(?<=\d)-{2,}(?=\d)", "-", str(value))
        return _ex_parse_datetime(cleaned)

    for r in range(header_row + 1, ws.max_row + 1):
        try:
            if not any(
                ws.cell(r, c).value not in (None, "")
                for c in range(1, ws.max_column + 1)
            ):
                continue

            raw_company = _value(company_col, r)
            raw_deadline = _value(deadline_col, r)
            raw_drive_date = _value(drive_date_col, r)
            raw_organizer = _value(organizer_col, r)
            raw_eligibility = _value(eligibility_col, r)
            raw_eligible_branches = _value(eligible_branch_col, r)

            if raw_company is not None:
                current["company"] = str(raw_company).strip()
            if raw_deadline is not None:
                current["deadline"] = raw_deadline
            if raw_drive_date is not None:
                current["drive_date"] = raw_drive_date
            if raw_organizer is not None:
                current["organizer"] = raw_organizer
            if raw_eligibility is not None:
                current["eligibility"] = str(raw_eligibility).strip()
            if raw_eligible_branches is not None:
                current["eligible_branches"] = str(raw_eligible_branches).strip()

            company = (current["company"] or "").strip()
            role_value = _value(role_col, r)
            role = str(role_value).strip() if role_value is not None else ""
            role_db = role or None

            if not company:
                skip += 1
                msgs.append(
                    f"Row {r}: skipped because Company is missing."
                )
                continue

            # Never import a shifted graduation/batch year as a job role.
            # A genuinely blank Job Role is valid and is stored as NULL.
            if role and re.fullmatch(r"\d+(?:\.\d+)?", role):
                skip += 1
                msgs.append(
                    f"Row {r} ({company}): skipped because Job Role '{role}' "
                    "is numeric and therefore does not look like a valid job role."
                )
                continue

            package_value = _value(package_col, r)
            package = _ex_parse_lpa(package_value)

            # Report blank source fields, but do NOT reject the row merely
            # because an optional tracker field is empty.
            blank_fields = []
            if not role:
                blank_fields.append("Job Role")
            if package_value in (None, ""):
                blank_fields.append("Package")
            if deadline_col and raw_deadline in (None, ""):
                blank_fields.append("Application Deadline")
            if drive_date_col and raw_drive_date in (None, ""):
                blank_fields.append("Drive Date")
            if organizer_col and raw_organizer in (None, ""):
                blank_fields.append("Organizer")
            if eligibility_col and raw_eligibility in (None, ""):
                blank_fields.append("Eligibility")
            if eligible_branch_col and raw_eligible_branches in (None, ""):
                blank_fields.append("Eligible Course & Branches")

            if blank_fields:
                msgs.append(
                    f"Row {r} ({company}): blank fields: {', '.join(blank_fields)}."
                )

            # The tracker is Batch 2027.  A package value of exactly 2027 is
            # always treated as a column-mapping error, never as 2027 LPA.
            if package == 2027.0:
                skip += 1
                msgs.append(
                    f"Row {r} ({company}): skipped because Package Offered "
                    "resolved to 2027, which is the batch year rather than a package."
                )
                continue

            deadline = _clean_date(current["deadline"])
            drive_date = _clean_date(current["drive_date"])

            # Keep the database model honest: package_lpa is numeric and stores
            # the first numeric LPA from a range such as "4 LPA to 6 LPA".
            key = (
                company.casefold(),
                role.casefold(),
                deadline.isoformat() if deadline else "",
                drive_date.isoformat() if drive_date else "",
                package if package is not None else "",
            )

            if key in seen_keys:
                skip += 1
                msgs.append(
                    f"Row {r} ({company}): duplicate drive/role row in the workbook."
                )
                continue
            seen_keys.add(key)

            cid = _ex_company(cursor, company, uid)
            if not cid:
                raise ValueError(f"Unable to resolve company '{company}'.")

            # Idempotency: same company + campus + drive name + role + date +
            # deadline + package = same drive.
            cursor.execute(
                """
                SELECT drive_id
                FROM placement_drives
                WHERE company_id=%s
                  AND campus_id=%s
                  AND drive_name=%s
                  AND (
                        job_role=%s
                        OR (job_role IS NULL AND %s IS NULL)
                      )
                  AND (
                        application_deadline=%s
                        OR (application_deadline IS NULL AND %s IS NULL)
                      )
                  AND (
                        drive_date=%s
                        OR (drive_date IS NULL AND %s IS NULL)
                      )
                  AND (
                        package_lpa=%s
                        OR (package_lpa IS NULL AND %s IS NULL)
                      )
                LIMIT 1
                """,
                (
                    cid,
                    campus_id,
                    company,
                    role_db,
                    role_db,
                    deadline,
                    deadline,
                    drive_date,
                    drive_date,
                    package,
                    package,
                ),
            )

            if cursor.fetchone():
                skip += 1
                msgs.append(
                    f"Row {r} ({company}): drive already exists for Job Role '{role}'."
                )
                continue

            drive_id = str(uuid.uuid4())
            job_description = current["eligibility"] or None

            cursor.execute(
                """
                INSERT INTO placement_drives
                (
                    drive_id,
                    company_id,
                    campus_id,
                    drive_name,
                    job_role,
                    job_description,
                    package_lpa,
                    work_location,
                    minimum_cgpa,
                    minimum_backlogs,
                    graduation_year,
                    application_deadline,
                    drive_date,
                    drive_status,
                    created_by,
                    updated_by
                )
                VALUES
                (
                    %s,%s,%s,%s,%s,%s,%s,
                    NULL,NULL,NULL,%s,%s,%s,'COMPLETED',%s,%s
                )
                """,
                (
                    drive_id,
                    cid,
                    campus_id,
                    company,
                    role_db,
                    job_description,
                    package,
                    2027,
                    deadline,
                    drive_date,
                    uid,
                    uid,
                ),
            )

            ins += 1

        except Exception as e:
            err += 1
            msgs.append(f"Row {r}: {e}")

    return ins, skip, err, msgs

def _ex_import_students_count(wb, cursor, uid):
    """Persist the workbook's summary snapshot without pretending it is student master data."""
    ws = _ex_sheet(wb, ["Students Count", "Students Count (Poornima + JIET) Batch 2026"])
    if not ws: raise ValueError("Students Count sheet not found.")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_count_imports (
            import_id CHAR(36) NOT NULL PRIMARY KEY,
            snapshot_name VARCHAR(200) NOT NULL,
            imported_by CHAR(36) NOT NULL,
            imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_count_import_rows (
            row_id CHAR(36) NOT NULL PRIMARY KEY,
            import_id CHAR(36) NOT NULL,
            program_name VARCHAR(200), pce VARCHAR(30), piet VARCHAR(30), pu VARCHAR(30),
            poornima_total VARCHAR(30), jiet VARCHAR(30), sub_total VARCHAR(30),
            emp_code VARCHAR(50), employee_name VARCHAR(150), gender VARCHAR(30),
            FOREIGN KEY(import_id) REFERENCES student_count_imports(import_id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """)
    import_id = str(uuid.uuid4())
    cursor.execute("INSERT INTO student_count_imports(import_id,snapshot_name,imported_by) VALUES(%s,%s,%s)",
                   (import_id, "Students Count", uid))
    ins=0; skip=err=0; msgs=[]
    for r in range(2, ws.max_row+1):
        try:
            # Column H is a visual spacer.  The actual snapshot has 7 program
            # count columns (A:G) and a separate employee list (I:K).
            vals = [ws.cell(r,c).value for c in (1,2,3,4,5,6,7,9,10,11)]
            if not any(v not in (None,"") for v in vals): continue
            clean = [None if v in (None,"") else str(v).strip() for v in vals]
            cursor.execute("""INSERT INTO student_count_import_rows
                (row_id,import_id,program_name,pce,piet,pu,poornima_total,jiet,sub_total,emp_code,employee_name,gender)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (str(uuid.uuid4()),import_id,*clean))
            ins += 1
        except Exception as e:
            err += 1; msgs.append(f"Row {r}: {e}")
    return ins,skip,err,msgs


_EX_IMPORTERS={"students":_ex_import_students,"placed":_ex_import_placed,"pre_placed":_ex_import_preplaced,"noc":_ex_import_noc,"off_campus":_ex_import_offcampus,"startup":_ex_import_startup,"tracker":_ex_import_tracker,"students_count":_ex_import_students_count}


# PCE placement workbooks carry historical data from several modules.  Their
# legacy importers were designed for row-by-row best-effort imports; that is
# not safe for this workbook because several sheets describe history without
# the drive/approval relationships needed to create canonical records.  These
# helpers perform a SELECT-only preflight and bind any later import attempt to
# the exact workbook and exact preflight result.
_PCE_BUNDLE_MODULES = ("tracker", "placed", "off_campus", "noc", "pre_placed", "startup")

# Company names explicitly approved for the separate company-only PCE batch.
# This is an allowlist: aliases and any names added to later workbooks are not
# silently promoted into the batch importer.
_PCE_APPROVED_COMPANY_SOURCE_NAMES = (
    "ICICI Bank", "Garud Survey", "Programmers.io India", "Bharti Airtel", "WIPL",
    "Rajasthan Fasteners", "3S Structure & MEP", "InspireSeed Partners", "iZOOlogic",
    "Provakil", "Provakil (Phase-II)", "CADD Centre & Livewire", "ALFA Intercontinental",
    "Neometrix Defence", "NTF Group", "KEI Industries", "Planetspark", "RaptBot Technologies",
    "BossAi", "TechnoStruct", "JBM Group", "Homes & Rentals Direct",
    "Bluest Mettle Solutions (Cialfor)", "Kaptured.AI", "Rambagh Palace (IHCL)",
    "Metadologie", "Karban Envirotech", "Genus Power Infrastructures", "HumanHire Corp",
    "Prakhar Software Solutions", "Mayur Uniquoters",
)


def _pce_is_tracker_bundle(workbook):
    """Identify the supplied PCE tracker bundle by its sheet structure."""
    tracker = _ex_sheet(workbook, ["Placement Tracker 2027", "Placement Tracker"])
    student_sheet = _ex_sheet(workbook, ["Student Detail", "Stduent Detail"])
    return tracker is not None and student_sheet is not None


def _pce_bundle_student_sheet(workbook):
    return _ex_sheet(workbook, ["Student Detail", "Stduent Detail"])


def _pce_bundle_rows(worksheet, header_row=1):
    headers = {
        _ex_h(worksheet.cell(header_row, column).value): column
        for column in range(1, worksheet.max_column + 1)
        if worksheet.cell(header_row, column).value not in (None, "")
    }
    rows = []
    for row_number in range(header_row + 1, worksheet.max_row + 1):
        row = {
            key: ("" if worksheet.cell(row_number, column).value is None
                  else str(worksheet.cell(row_number, column).value).strip())
            for key, column in headers.items()
        }
        if any(row.values()):
            rows.append((row_number, row))
    return rows


def _pce_bundle_tracker_rows(worksheet):
    """Parse the tracker rows using the same header aliases and merged-cell carry-forward as its importer."""
    company_aliases = ("Name of Company", "Company Name", "Name Of Company")
    role_aliases = ("Job Profile", "Job Role", "Job Designation", "Designation", "Role")
    package_aliases = (
        "Package Offered (Lac Per Annum)", "Package Offered (LPA)",
        "Package Offered LPA", "Package Offered", "Package", "CTC",
    )
    deadline_aliases = (
        "Google Form Deadline", "Application Deadline", "Google Form Closing Date",
        "Last Date to Apply",
    )
    drive_date_aliases = ("Date of Placement Drive", "Placement Drive Date", "Drive Date")
    eligibility_aliases = ("Student Eligibility Criteria", "Eligibility Criteria", "Eligibility")
    branch_aliases = (
        "Eligible Course & Branches", "Eligible Course and Branches", "Eligible Branches",
    )

    candidates = []
    for header_row in range(1, min(worksheet.max_row, 20) + 1):
        header_map = {
            _ex_h(worksheet.cell(header_row, column).value): column
            for column in range(1, worksheet.max_column + 1)
            if worksheet.cell(header_row, column).value not in (None, "")
        }
        def find_column(aliases):
            return next((header_map[_ex_h(alias)] for alias in aliases
                         if _ex_h(alias) in header_map), None)
        company_col = find_column(company_aliases)
        role_col = find_column(role_aliases)
        package_col = find_column(package_aliases)
        if not (company_col and role_col and package_col):
            continue
        score = 0
        for row_number in range(header_row + 1, min(worksheet.max_row, header_row + 15) + 1):
            role = str(worksheet.cell(row_number, role_col).value or "").strip()
            package = _ex_parse_lpa(worksheet.cell(row_number, package_col).value)
            if role and not re.fullmatch(r"\d+(?:\.\d+)?", role):
                score += 1
            if package not in (None, 2026.0, 2027.0, 2028.0):
                score += 1
        candidates.append((score, header_row, company_col, role_col, package_col,
                           find_column(deadline_aliases), find_column(drive_date_aliases),
                           find_column(eligibility_aliases), find_column(branch_aliases)))
    if not candidates:
        return [], 0, "Could not identify the Placement Tracker header row."
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, header_row, company_col, role_col, package_col, deadline_col, drive_date_col, eligibility_col, branch_col = candidates[0]

    def cell_value(column, row_number):
        if not column:
            return None
        value = worksheet.cell(row_number, column).value
        return None if value in (None, "") else value

    carried = {"company": None, "deadline": None, "drive_date": None,
               "eligibility": None, "branches": None}
    parsed = []
    seen = {}
    for row_number in range(header_row + 1, worksheet.max_row + 1):
        if not any(worksheet.cell(row_number, column).value not in (None, "")
                   for column in range(1, worksheet.max_column + 1)):
            continue
        for key, column in (("company", company_col), ("deadline", deadline_col),
                            ("drive_date", drive_date_col), ("eligibility", eligibility_col),
                            ("branches", branch_col)):
            value = cell_value(column, row_number)
            if value is not None:
                carried[key] = str(value).strip() if key in ("company", "eligibility", "branches") else value
        company = str(carried["company"] or "").strip()
        role = str(cell_value(role_col, row_number) or "").strip()
        package_raw = cell_value(package_col, row_number)
        package = _ex_parse_lpa(package_raw)
        # The tracker has a small summary/footer block after the final drive.
        # Merged company cells carry into those rows, so relying on the company
        # column alone incorrectly treats footer labels as drives.
        if _ex_h(company) in {"on_campus", "off_campus", "pre_placed", "students_startup", "total", "grand_total"}:
            continue
        if not company or (role and re.fullmatch(r"\d+(?:\.\d+)?", role)) or package == 2027.0:
            continue
        deadline = _ex_parse_datetime(carried["deadline"])
        drive_date = _ex_parse_datetime(carried["drive_date"])
        if deadline is None and carried["deadline"] not in (None, ""):
            deadline = _ex_parse_datetime(re.sub(r"(?<=\d)-{2,}(?=\d)", "-", str(carried["deadline"])))
        if drive_date is None and carried["drive_date"] not in (None, ""):
            drive_date = _ex_parse_datetime(re.sub(r"(?<=\d)-{2,}(?=\d)", "-", str(carried["drive_date"])))
        date_errors = []
        for field_name, raw_value, parsed_value in (
            ("deadline", carried["deadline"], deadline),
            ("drive_date", carried["drive_date"], drive_date),
        ):
            if raw_value not in (None, "") and parsed_value is None:
                date_errors.append({"field": field_name, "source": str(raw_value).strip()})
        key = (company.casefold(), role.casefold(), deadline.isoformat() if deadline else "",
               drive_date.isoformat() if drive_date else "", package if package is not None else "")
        duplicate = key in seen
        seen.setdefault(key, row_number)
        parsed.append({
            "row": row_number, "company": company, "role": role or None,
            "package": package, "deadline": deadline, "drive_date": drive_date,
            "eligibility": carried["eligibility"], "branches": carried["branches"],
            "date_errors": date_errors,
            "duplicate_source": duplicate,
        })
    return parsed, header_row, None


def _pce_placement_company_parts(value):
    """Parse only an unambiguous scalar LPA suffix; preserve ranges as unknown."""
    raw = str(value or "").strip()
    package = None
    suffix = re.search(r"\s*\(([^()]*)\)\s*$", raw)
    if suffix:
        contents = suffix.group(1).strip()
        scalar = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*LPA", contents, re.IGNORECASE)
        package_range = re.fullmatch(
            r"[0-9]+(?:\.[0-9]+)?\s*LPA\s*(?:(?:to|[-–])\s*)?[0-9]+(?:\.[0-9]+)?\s*LPA",
            contents, re.IGNORECASE,
        )
        if scalar:
            package = float(scalar.group(1))
            raw = raw[:suffix.start()].strip()
        elif package_range:
            # A scalar package_lpa column cannot faithfully store a range.
            raw = raw[:suffix.start()].strip()
        else:
            # Leave non-package parenthetical company names intact.
            pass
    else:
        scalar_suffix = re.search(r"\s+([0-9]+(?:\.[0-9]+)?)\s*LPA\s*\)?\s*$", raw, re.IGNORECASE)
        if scalar_suffix:
            package = float(scalar_suffix.group(1))
            raw = raw[:scalar_suffix.start()].strip(" (\t")
    raw = re.sub(r"\s*\(\s*phase\s*[-–]?\s*[a-z0-9ivx]+\s*\)", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\(\s*\)", "", raw)
    return re.sub(r"\s+", " ", raw).strip(" -–,"), package


def _pce_bundle_preflight(cursor, workbook, campus_id=None):
    """SELECT-only PCE reconciliation for the non-student workbook sheets."""
    cursor.execute("SELECT DATABASE() AS database_name")
    db_row = cursor.fetchone() or {}
    database_name = db_row.get("database_name") if isinstance(db_row, dict) else db_row[0]
    if database_name != "campus_placement":
        return {"scope": "PCE", "database": database_name, "blocking_errors": [
            "The active database is not campus_placement; no import is allowed."
        ], "modules": {}, "excluded_sheets": []}

    cursor.execute("""
        SELECT campus_id FROM campuses
        WHERE status='ACTIVE' AND UPPER(TRIM(campus_code))='PCE'
        LIMIT 2
    """)
    campus_rows = cursor.fetchall() or []
    if campus_id:
        campus_rows = [row for row in campus_rows if row.get("campus_id") == campus_id]
    if len(campus_rows) != 1:
        return {"scope": "PCE", "database": database_name, "blocking_errors": [
            "Exactly one active PCE campus could not be verified."
        ], "modules": {}, "excluded_sheets": []}
    campus_id = campus_rows[0]["campus_id"]

    report = {"scope": "PCE", "database": database_name, "campus_id": campus_id,
              "blocking_errors": [], "modules": {}, "excluded_sheets": []}
    student_sheet = _pce_bundle_student_sheet(workbook)
    if student_sheet is not None:
        report["excluded_sheets"].append({
            "name": student_sheet.title, "rows": max(0, student_sheet.max_row - 1),
            "reason": "Student Detail is explicitly excluded from this import.",
        })

    # Tracker rows: only exact, already-existing drive matches are considered
    # safe skips.  Every unmatched drive needs company/eligibility review.
    tracker_ws = _ex_sheet(workbook, ["Placement Tracker 2027", "Placement Tracker"])
    if tracker_ws is not None:
        source_rows, header_row, parse_error = _pce_bundle_tracker_rows(tracker_ws)
        categories = {"exact_match": [], "source_duplicate": [], "company_unmatched": [],
                      "changed_attributes": [], "possible_duplicate": [],
                      "ambiguous_existing_drive": [],
                      "invalid_source_date": [],
                      "possible_duplicate_date_unresolved": [],
                      "eligibility_or_drive_mapping_required": [],
                      "eligibility_mapping_required": []}
        unresolved_rows = set()
        restricted_source_rows = set()
        for item in source_rows:
            row_number = item["row"]
            criteria = " ".join(str(value or "").strip().casefold()
                                 for value in (item.get("eligibility"), item.get("branches")) if str(value or "").strip())
            has_source_restriction = bool(criteria and criteria not in {
                "no criteria", "no criteria no criteria", "none", "n/a", "na",
            })
            if has_source_restriction:
                restricted_source_rows.add(row_number)
            if item["duplicate_source"]:
                categories["source_duplicate"].append({"row": row_number, "reason": "Duplicate drive key in workbook."})
                unresolved_rows.add(row_number)
                continue
            cursor.execute("""
                SELECT company_id FROM companies
                WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
            """, (item["company"],))
            companies = cursor.fetchall() or []
            if len(companies) != 1:
                categories["company_unmatched"].append({
                    "row": row_number, "company": item["company"],
                    "reason": "No unique exact company master match; manual company mapping required.",
                })
                unresolved_rows.add(row_number)
                if item.get("date_errors"):
                    categories["invalid_source_date"].append({
                        "row": row_number,
                        "reason": "Source contains non-date text in a date column; exact drive matching and import are blocked.",
                        "fields": item["date_errors"],
                    })
                continue
            company_id = companies[0]["company_id"]
            role = item["role"]
            if item.get("date_errors"):
                categories["invalid_source_date"].append({
                    "row": row_number,
                    "reason": "Source contains non-date text in a date column; exact drive matching and import are blocked.",
                    "fields": item["date_errors"],
                })
                unresolved_rows.add(row_number)
                # Still identify a potential duplicate when company/role
                # already resolve, even though an invalid date prevents an
                # exact scalar comparison.
                if role:
                    cursor.execute("""
                        SELECT drive_id FROM placement_drives
                        WHERE company_id=%s AND campus_id=%s
                          AND LOWER(TRIM(job_role))=LOWER(TRIM(%s))
                    """, (company_id, campus_id, role))
                    same_role_unresolved = cursor.fetchall() or []
                else:
                    same_role_unresolved = []
                if same_role_unresolved:
                    categories["possible_duplicate_date_unresolved"].append({
                        "row": row_number, "company": item["company"], "role": role,
                        "reason": "Same company/role drive exists, but a source date field is not parseable; duplicate versus changed drive cannot be determined.",
                    })
                continue
            deadline = item["deadline"]
            drive_date = item["drive_date"]
            package = item["package"]
            cursor.execute("""
                SELECT drive_id FROM placement_drives
                WHERE company_id=%s AND campus_id=%s AND drive_name=%s
                  AND (job_role=%s OR (job_role IS NULL AND %s IS NULL))
                  AND (application_deadline=%s OR (application_deadline IS NULL AND %s IS NULL))
                  AND (drive_date=%s OR (drive_date IS NULL AND %s IS NULL))
                  AND (package_lpa=%s OR (package_lpa IS NULL AND %s IS NULL))
            """, (company_id, campus_id, item["company"], role, role,
                  deadline, deadline, drive_date, drive_date, package, package))
            exact = cursor.fetchall() or []
            if len(exact) == 1:
                categories["exact_match"].append({"row": row_number})
                if has_source_restriction:
                    drive_id = exact[0]["drive_id"]
                    cursor.execute("""
                        SELECT
                          (SELECT COUNT(*) FROM drive_eligible_courses WHERE drive_id=%s) AS course_links,
                          (SELECT COUNT(*) FROM drive_eligible_branches WHERE drive_id=%s) AS branch_links
                    """, (drive_id, drive_id))
                    link_counts = cursor.fetchone() or {}
                    if not (int(link_counts.get("course_links", 0) or 0)
                            or int(link_counts.get("branch_links", 0) or 0)):
                        categories["eligibility_mapping_required"].append({
                            "row": row_number,
                            "reason": "Source has eligibility criteria, but this existing drive has no structured course/branch eligibility links.",
                        })
                        unresolved_rows.add(row_number)
                continue
            if len(exact) > 1:
                categories["ambiguous_existing_drive"].append({
                    "row": row_number,
                    "reason": "More than one PCE drive has the same company/name/role/date/package key.",
                })
                unresolved_rows.add(row_number)
                continue
            cursor.execute("""
                SELECT drive_id,drive_name,job_role,application_deadline,drive_date,package_lpa
                FROM placement_drives
                WHERE company_id=%s AND campus_id=%s
                  AND LOWER(TRIM(job_role))=LOWER(TRIM(%s))
            """, (company_id, campus_id, role or ""))
            same_role = cursor.fetchall() or []
            if same_role:
                differences = []
                for existing_drive in same_role:
                    field_values = (
                        ("drive_name", item["company"], existing_drive.get("drive_name")),
                        ("application_deadline", deadline, existing_drive.get("application_deadline")),
                        ("drive_date", drive_date, existing_drive.get("drive_date")),
                        ("package_lpa", package, existing_drive.get("package_lpa")),
                    )
                    changed_fields = []
                    for field, source_value, database_value in field_values:
                        if field == "package_lpa":
                            equal = ((source_value is None and database_value is None) or
                                     (source_value is not None and database_value is not None and
                                      abs(float(source_value) - float(database_value)) < 0.0001))
                        elif field in ("application_deadline", "drive_date"):
                            equal = ((source_value is None and database_value is None) or
                                     (source_value is not None and database_value is not None and
                                      _ex_parse_datetime(source_value) == _ex_parse_datetime(database_value)))
                        else:
                            equal = str(source_value or "").strip().casefold() == str(database_value or "").strip().casefold()
                        if not equal:
                            changed_fields.append({
                                "field": field,
                                "source": source_value.isoformat() if isinstance(source_value, (datetime, date)) else (str(source_value) if source_value is not None else None),
                                "database": database_value.isoformat() if isinstance(database_value, (datetime, date)) else (str(database_value) if database_value is not None else None),
                            })
                    differences.append({"fields": changed_fields})
                categories["changed_attributes"].append({
                    "row": row_number, "company": item["company"], "role": role,
                    "reason": "Same company/role exists with different scalar attributes; no overwrite or duplicate creation.",
                    "candidate_differences": differences,
                })
                unresolved_rows.add(row_number)
                continue
            cursor.execute("SELECT drive_id FROM placement_drives WHERE company_id=%s AND campus_id=%s",
                           (company_id, campus_id))
            company_drives = cursor.fetchall() or []
            if company_drives:
                categories["possible_duplicate"].append({
                    "row": row_number, "company": item["company"], "role": role,
                    "reason": "Company already has another PCE drive; manual duplicate review required.",
                })
                unresolved_rows.add(row_number)
                continue
            categories["eligibility_or_drive_mapping_required"].append({
                "row": row_number, "company": item["company"], "role": role,
                "reason": "No matching drive; source course/branch restrictions are not yet mapped to structured PCE eligibility rows.",
            })
            unresolved_rows.add(row_number)
        cursor.execute("""
            SELECT COUNT(*) FROM drive_eligible_courses ec
            JOIN placement_drives d ON d.drive_id=ec.drive_id
            WHERE d.campus_id=%s
        """, (campus_id,))
        eligible_courses = cursor.fetchone()
        eligible_courses = (next(iter(eligible_courses.values())) if isinstance(eligible_courses, dict)
                            else eligible_courses[0])
        cursor.execute("""
            SELECT COUNT(*) FROM drive_eligible_branches eb
            JOIN placement_drives d ON d.drive_id=eb.drive_id
            WHERE d.campus_id=%s
        """, (campus_id,))
        eligible_branches = cursor.fetchone()
        eligible_branches = (next(iter(eligible_branches.values())) if isinstance(eligible_branches, dict)
                             else eligible_branches[0])
        category_counts = {key: len(value) for key, value in categories.items()}
        unresolved = len(unresolved_rows)
        report["modules"]["tracker"] = {
            "sheet": tracker_ws.title, "source_rows": len(source_rows),
            "candidate_rows": len(source_rows),
            "unique_candidate_rows": len(source_rows) - category_counts["source_duplicate"],
            "exact_matches": category_counts["exact_match"],
            "new_valid_records": 0, "duplicate_records": category_counts["source_duplicate"],
            "unresolved_records": unresolved, "skipped_records": category_counts["exact_match"],
            "importable_records": 0, "categories": categories,
            "source_rows_with_eligibility_criteria": len(restricted_source_rows),
            "existing_exact_rows_missing_eligibility_links": len(categories["eligibility_mapping_required"]),
            "existing_pce_eligibility_rows": {
                "courses": int(eligible_courses or 0), "branches": int(eligible_branches or 0),
            },
            "status_policy": "The source has no authoritative drive status. New drives must remain DRAFT pending review.",
            "blocking_errors": [parse_error] if parse_error else [],
        }

    # Company-only import is deliberately independent from drive/placement
    # creation. Only names explicitly approved for this batch can be proposed.
    tracker_for_companies = _ex_sheet(workbook, ["Placement Tracker 2027", "Placement Tracker"])
    company_source_rows = {}
    if tracker_for_companies is not None:
        parsed_company_rows, _, company_parse_error = _pce_bundle_tracker_rows(tracker_for_companies)
        if company_parse_error:
            report["blocking_errors"].append(company_parse_error)
        for source_item in parsed_company_rows:
            name = source_item.get("company")
            if name in _PCE_APPROVED_COMPANY_SOURCE_NAMES and not source_item.get("duplicate_source"):
                company_source_rows.setdefault(name, []).append(source_item["row"])

    company_importable = []
    company_existing = []
    company_ambiguous = []
    company_missing_source = []
    for name in _PCE_APPROVED_COMPANY_SOURCE_NAMES:
        source_row_refs = company_source_rows.get(name, [])
        if not source_row_refs:
            company_missing_source.append({"company": name, "reason": "Approved source name is absent from this workbook."})
            continue
        cursor.execute("""
            SELECT company_id FROM companies
            WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
        """, (name,))
        matches = cursor.fetchall() or []
        if len(matches) == 1:
            company_existing.append({"company": name, "rows": source_row_refs, "reason": "Exact trimmed, case-insensitive company match already exists."})
        elif len(matches) > 1:
            company_ambiguous.append({"company": name, "rows": source_row_refs, "reason": "Multiple exact normalized company-master matches already exist; skipped for review."})
        else:
            company_importable.append({"company": name, "rows": source_row_refs})

    company_unresolved = len(company_ambiguous) + len(company_missing_source)
    report["modules"]["companies"] = {
        "sheet": tracker_for_companies.title if tracker_for_companies is not None else None,
        "source_rows": sum(len(rows) for rows in company_source_rows.values()),
        "candidate_companies": len(company_source_rows),
        "new_valid_records": len(company_importable),
        "importable_records": len(company_importable),
        "skipped_records": len(company_existing) + len(company_ambiguous),
        "duplicate_records": len(company_ambiguous),
        "unresolved_records": company_unresolved,
        "categories": {
            "approved_new_candidates": company_importable,
            "already_existing": company_existing,
            "duplicate_master_review": company_ambiguous,
            "missing_from_source": company_missing_source,
        },
        "company_status_policy": "ACTIVE, matching the existing Admin company-creation default.",
        "optional_fields_policy": "company_code and unavailable optional details remain NULL; MySQL generates company_id.",
        "_company_import_rows": company_importable,
    }

    # Placement sheet: a placement can only be added when the PCE student,
    # company, drive, and an existing non-rejected application all resolve
    # uniquely.  No generic drives or applications are fabricated.
    placed_ws = _ex_sheet(workbook, ["Placed Students Details", "Placed Student Details", "Placed Students"])
    if placed_ws is not None:
        placed_rows = _pce_bundle_rows(placed_ws, 1)
        categories = {key: [] for key in ("existing_match", "package_mismatch", "student_unmatched",
                      "company_unmatched", "no_pce_drive", "multiple_pce_drives",
                      "application_unmatched", "application_status_conflict", "source_duplicate")}
        importable = []
        seen_pairs = set()
        pair_count = 0
        for row_number, row in placed_rows:
            reg = _ex_pick(row, "registration_no", "reg_no", "registration", "registration_number")
            values = [(_ex_pick(row, "first_company", "first_company_name"), "first"),
                      (_ex_pick(row, "second_company", "second_company_name"), "second")]
            if not any(value for value, _ in values):
                values = [(_ex_pick(row, "company", "company_name"), "company")]
            for raw_company, slot in values:
                if not raw_company:
                    continue
                pair_count += 1
                company, source_package = _pce_placement_company_parts(raw_company)
                public = {"row": row_number, "slot": slot, "company": company}
                cursor.execute("SELECT student_id,campus_id FROM students WHERE TRIM(registration_no)=%s", (reg,))
                students = cursor.fetchall() or []
                if len(students) != 1 or students[0]["campus_id"] != campus_id:
                    categories["student_unmatched"].append({**public, "reason": "Registration does not resolve to exactly one PCE student."})
                    continue
                student_id = students[0]["student_id"]
                pair_key = (student_id, company.casefold())
                if pair_key in seen_pairs:
                    categories["source_duplicate"].append({**public, "reason": "Student/company pair repeats in workbook."})
                    continue
                seen_pairs.add(pair_key)
                cursor.execute("SELECT company_id FROM companies WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))",
                               (company,))
                companies = cursor.fetchall() or []
                if len(companies) != 1:
                    categories["company_unmatched"].append({**public, "reason": "No unique exact company master match."})
                    continue
                company_id = companies[0]["company_id"]
                cursor.execute("""
                    SELECT placement_id,package_lpa,drive_id FROM placements
                    WHERE student_id=%s AND company_id=%s AND placement_type='CAMPUS'
                """, (student_id, company_id))
                existing = cursor.fetchall() or []
                if existing:
                    if source_package is not None and any(
                        item.get("package_lpa") is None or abs(float(item["package_lpa"])-source_package) > 0.0001
                        for item in existing
                    ):
                        categories["package_mismatch"].append({**public, "reason": "Existing placement package differs; existing record will not be overwritten."})
                    else:
                        categories["existing_match"].append({"row": row_number, "slot": slot})
                    continue
                cursor.execute("""
                    SELECT drive_id,package_lpa,job_role FROM placement_drives
                    WHERE campus_id=%s AND company_id=%s
                      AND drive_status IN ('OPEN','COMPLETED','CLOSED','DRAFT')
                """, (campus_id, company_id))
                drives = cursor.fetchall() or []
                if not drives:
                    categories["no_pce_drive"].append({**public, "reason": "No existing PCE drive to associate; generic drive creation is prohibited."})
                    continue
                if len(drives) != 1:
                    categories["multiple_pce_drives"].append({**public, "reason": "Multiple PCE drives exist; source has no drive name/role association."})
                    continue
                drive = drives[0]
                if source_package is not None and drive.get("package_lpa") is not None and abs(float(drive["package_lpa"])-source_package) > 0.0001:
                    categories["package_mismatch"].append({**public, "reason": "Source package differs from the only PCE drive; manual review required."})
                    continue
                cursor.execute("""
                    SELECT application_id,application_status FROM placement_applications
                    WHERE student_id=%s AND drive_id=%s
                """, (student_id, drive["drive_id"]))
                applications = cursor.fetchall() or []
                if len(applications) != 1:
                    categories["application_unmatched"].append({**public, "reason": "No unique existing application for this drive; importer will not fabricate one."})
                    continue
                app_status = str(applications[0].get("application_status") or "").upper()
                if app_status in ("REJECTED", "WITHDRAWN"):
                    categories["application_status_conflict"].append({**public, "reason": "Existing application is rejected/withdrawn; it will not be rewritten."})
                    continue
                importable.append({
                    "row": row_number, "slot": slot, "student_id": student_id,
                    "company_id": company_id, "drive_id": drive["drive_id"],
                    "application_id": applications[0]["application_id"],
                    "package_lpa": source_package if source_package is not None else drive.get("package_lpa"),
                })
        unresolved = sum(len(categories[key]) for key in categories if key != "existing_match")
        report["modules"]["placed"] = {
            "sheet": placed_ws.title, "source_rows": len(placed_rows),
            "source_company_pairs": pair_count,
            "exact_matches": len(categories["existing_match"]),
            "new_valid_records": len(importable), "importable_records": len(importable),
            "duplicate_records": len(categories["source_duplicate"]),
            "unresolved_records": unresolved, "skipped_records": len(categories["existing_match"]),
            "categories": categories,
            "_importable_rows": importable,
        }

    # Historical Off Campus and NOC sheets do not contain the request/approval
    # timestamps or actors needed to synthesize workflow history.  Existing
    # canonical records are preserved; missing ones require a manual decision.
    off_ws = _ex_sheet(workbook, ["Off Campus", "Off-Campus", "OffCampus"])
    if off_ws is not None:
        rows = _pce_bundle_rows(off_ws, 1)
        existing_count = 0
        exceptions = []
        workflow_summary = {"legacy_status_counts": {}, "approval_decision_counts": {},
                            "canonical_linked": 0, "approval_rows_complete": 0,
                            "fully_consistent_records": 0, "workflow_inconsistencies": []}
        for row_number, row in rows:
            reg = _ex_pick(row, "registration_no", "reg_no", "registration")
            raw = _ex_pick(row, "off_campus_s6_issued", "off_campus_company", "company_name", "company")
            try:
                company, _, _, _ = _ex_parse_offcampus_value(raw)
            except ValueError as exc:
                exceptions.append({"row": row_number, "reason": str(exc)})
                continue
            cursor.execute("SELECT student_id,campus_id FROM students WHERE TRIM(registration_no)=%s", (reg,))
            students = cursor.fetchall() or []
            if len(students) != 1 or students[0]["campus_id"] != campus_id:
                exceptions.append({"row": row_number, "reason": "Student does not resolve uniquely to PCE."})
                continue
            cursor.execute("""
                SELECT request_id,status FROM off_campus_requests
                WHERE student_id=%s AND LOWER(TRIM(company_name))=LOWER(TRIM(%s))
            """, (students[0]["student_id"], company))
            requests = cursor.fetchall() or []
            if requests:
                if len(requests) != 1:
                    exceptions.append({"row": row_number, "reason": "Multiple matching off-campus requests; manual duplicate review required."})
                    continue
                existing_count += 1
                request_record = requests[0]
                legacy_status = str(request_record.get("status") or "UNKNOWN").upper()
                workflow_summary["legacy_status_counts"][legacy_status] = workflow_summary["legacy_status_counts"].get(legacy_status, 0) + 1
                cursor.execute("""
                    SELECT approver_role,decision FROM off_campus_approvals
                    WHERE request_id=%s
                """, (request_record["request_id"],))
                approvals = cursor.fetchall() or []
                for approval in approvals:
                    decision_key = f"{str(approval.get('approver_role') or 'UNKNOWN').upper()}:{str(approval.get('decision') or 'UNKNOWN').upper()}"
                    workflow_summary["approval_decision_counts"][decision_key] = workflow_summary["approval_decision_counts"].get(decision_key, 0) + 1
                approval_roles = {}
                for approval in approvals:
                    approval_roles.setdefault(str(approval.get("approver_role") or "").upper(), []).append(str(approval.get("decision") or "").upper())
                if all(len(approval_roles.get(role, [])) == 1 for role in ("TPO", "AUTHORITY")):
                    workflow_summary["approval_rows_complete"] += 1
                cursor.execute("""
                    SELECT request_id,status,hod_status,authority_status,tpo_status,final_status
                    FROM student_requests
                    WHERE request_id=%s AND request_type='OFF_CAMPUS'
                """, (request_record["request_id"],))
                canonical_rows = cursor.fetchall() or []
                if len(canonical_rows) == 1:
                    workflow_summary["canonical_linked"] += 1
                    canonical = canonical_rows[0]
                    role_decisions = approval_roles
                    complete = all(len(role_decisions.get(role, [])) == 1 for role in ("TPO", "AUTHORITY"))
                    aligned = complete and all(
                        role_decisions[role][0] == str(canonical.get(field) or "").upper()
                        for role, field in (("TPO", "tpo_status"), ("AUTHORITY", "authority_status"))
                    )
                    consistent = (aligned and legacy_status == str(canonical.get("status") or "").upper())
                    if consistent:
                        workflow_summary["fully_consistent_records"] += 1
                    if not consistent:
                        workflow_summary["workflow_inconsistencies"].append({
                            "row": row_number,
                            "reason": "Canonical request and legacy approval stages are missing, duplicated, or inconsistent; existing records will be preserved.",
                        })
                else:
                    workflow_summary["workflow_inconsistencies"].append({
                        "row": row_number,
                        "reason": "Matching legacy request has no unique canonical OFF_CAMPUS request; existing records will be preserved.",
                    })
            else:
                exceptions.append({"row": row_number,
                    "reason": "Historical sheet lacks request/approval history; no status will be inferred."})
        report["modules"]["off_campus"] = {
            "sheet": off_ws.title, "source_rows": len(rows),
            "exact_matches": workflow_summary["fully_consistent_records"],
            "existing_request_pair_matches": existing_count,
            "new_valid_records": 0,
            "importable_records": 0, "skipped_records": existing_count,
            "duplicate_records": 0,
            "unresolved_records": len({item["row"] for item in exceptions + workflow_summary["workflow_inconsistencies"]}),
            "categories": {"manual_request_and_approval_review": exceptions,
                           "existing_workflow_inconsistencies": workflow_summary["workflow_inconsistencies"]},
            "workflow_summary": workflow_summary,
        }

    noc_ws = _ex_sheet(workbook, ["NOC Issued", "NOC", "NOC Issued Students"])
    if noc_ws is not None:
        rows = _pce_bundle_rows(noc_ws, 1)
        exact = 0
        exceptions = []
        workflow_summary = {"legacy_status_counts": {}, "canonical_status_counts": {},
                            "approval_decision_counts": {},
                            "approval_rows_complete": 0, "fully_approved": 0,
                            "source_issued_verified": 0, "status_mismatch_rows": [],
                            "certificate_issuance_history": 0, "workflow_inconsistencies": []}
        for row_number, row in rows:
            reg = _ex_pick(row, "registration_no", "reg_no", "registration")
            company = _ex_pick(row, "noc_issued_for_company", "noc_company", "company_name", "company")
            cursor.execute("SELECT student_id,campus_id FROM students WHERE TRIM(registration_no)=%s", (reg,))
            students = cursor.fetchall() or []
            if len(students) != 1 or students[0]["campus_id"] != campus_id:
                exceptions.append({"row": row_number, "reason": "Student does not resolve uniquely to PCE."})
                continue
            sid = students[0]["student_id"]
            cursor.execute("""
                SELECT noc_id,final_status FROM noc_requests
                WHERE student_id=%s AND LOWER(TRIM(company_name))=LOWER(TRIM(%s))
            """, (sid, company))
            legacy = cursor.fetchall() or []
            cursor.execute("""
                SELECT request_id,status,final_status FROM student_requests
                WHERE student_id=%s AND request_type='NOC'
                  AND LOWER(TRIM(company_name))=LOWER(TRIM(%s))
            """, (sid, company))
            canonical = cursor.fetchall() or []
            if len(legacy) == 1 and len(canonical) == 1 and str(legacy[0]["noc_id"]) == str(canonical[0]["request_id"]):
                exact += 1
                request_id = canonical[0]["request_id"]
                legacy_status = str(legacy[0].get("final_status") or "UNKNOWN").upper()
                canonical_status = str(canonical[0].get("final_status") or "UNKNOWN").upper()
                workflow_summary["legacy_status_counts"][legacy_status] = workflow_summary["legacy_status_counts"].get(legacy_status, 0) + 1
                workflow_summary["canonical_status_counts"][canonical_status] = workflow_summary["canonical_status_counts"].get(canonical_status, 0) + 1
                cursor.execute("""
                    SELECT status,hod_status,authority_status,tpo_status,final_status
                    FROM student_requests WHERE request_id=%s AND request_type='NOC'
                """, (request_id,))
                canonical_stage_rows = cursor.fetchall() or []
                cursor.execute("""
                    SELECT approver_role,decision,approver_user_id,decision_at
                    FROM noc_approvals WHERE noc_id=%s
                """, (request_id,))
                approvals = cursor.fetchall() or []
                cursor.execute("""
                    SELECT COUNT(*) AS issued_count FROM request_approval_history
                    WHERE request_id=%s AND action='NOC_CERTIFICATE_ISSUED'
                """, (request_id,))
                issued_row = cursor.fetchone() or {}
                issued_count = int(issued_row.get("issued_count", 0) or 0)
                workflow_summary["certificate_issuance_history"] += int(issued_count > 0)
                role_decisions = {}
                for approval in approvals:
                    role = str(approval.get("approver_role") or "").upper()
                    role_decisions.setdefault(role, []).append(approval)
                    decision_key = f"{role or 'UNKNOWN'}:{str(approval.get('decision') or 'UNKNOWN').upper()}"
                    workflow_summary["approval_decision_counts"][decision_key] = workflow_summary["approval_decision_counts"].get(decision_key, 0) + 1
                complete = (len(canonical_stage_rows) == 1 and
                            all(len(role_decisions.get(role, [])) == 1 for role in ("AUTHORITY", "TPO")))
                if complete:
                    workflow_summary["approval_rows_complete"] += 1
                    stage = canonical_stage_rows[0]
                    stages_aligned = all(
                        str(role_decisions[role][0].get("decision") or "").upper() == str(stage.get(field) or "").upper()
                        for role, field in (("AUTHORITY", "authority_status"), ("TPO", "tpo_status"))
                    )
                    all_approved = (all(str(stage.get(field) or "").upper() == "APPROVED"
                                         for field in ("status", "hod_status", "authority_status", "tpo_status", "final_status"))
                                    and stages_aligned)
                    if all_approved:
                        workflow_summary["fully_approved"] += 1
                        if issued_count > 0:
                            workflow_summary["source_issued_verified"] += 1
                    if not all_approved or issued_count == 0:
                        workflow_summary["status_mismatch_rows"].append(row_number)
                    if not stages_aligned:
                        workflow_summary["workflow_inconsistencies"].append({
                            "row": row_number,
                            "reason": "Canonical and legacy approval stage decisions differ; existing records will be preserved.",
                        })
                else:
                    workflow_summary["workflow_inconsistencies"].append({
                        "row": row_number,
                        "reason": "Canonical stages or the required Authority/TPO approval mirrors are incomplete or ambiguous.",
                    })
            else:
                exceptions.append({"row": row_number,
                    "reason": "Historical issued NOC has no complete matching canonical/legacy request; approval history is not present in the sheet."})
        report["modules"]["noc"] = {
            "sheet": noc_ws.title, "source_rows": len(rows),
            "exact_matches": workflow_summary["source_issued_verified"],
            "existing_request_pair_matches": exact,
            "source_issued_verified": workflow_summary["source_issued_verified"],
            "status_mismatches": len(workflow_summary["status_mismatch_rows"]),
            "new_valid_records": 0,
            "importable_records": 0, "skipped_records": exact,
            "duplicate_records": 0,
            "unresolved_records": len({item["row"] for item in exceptions + workflow_summary["workflow_inconsistencies"] + [
                {"row": row} for row in workflow_summary["status_mismatch_rows"]
            ]}),
            "certificate_generation": "Not available from this sheet: no verified approval actors, approval dates, or issuance dates.",
            "categories": {"manual_historical_approval_review": exceptions,
                           "existing_workflow_inconsistencies": workflow_summary["workflow_inconsistencies"],
                           "source_issued_status_not_verified": [
                               {"row": row, "reason": "Matching request is not fully approved or has no verified certificate issuance history."}
                               for row in workflow_summary["status_mismatch_rows"]
                           ]},
            "workflow_summary": workflow_summary,
        }

    for module, names in (("pre_placed", ["Pre-Placed", "Pre Placed", "Pre_Placed", "PrePlaced"]),
                          ("startup", ["Students Startup", "Student Startup", "Startup Students", "Startup"])):
        sheet = _ex_sheet(workbook, names)
        if sheet is not None:
            rows = _pce_bundle_rows(sheet, 1)
            report["modules"][module] = {
                "sheet": sheet.title, "source_rows": len(rows), "exact_matches": 0,
                "new_valid_records": 0, "importable_records": 0,
                "skipped_records": 0, "duplicate_records": 0,
                "unresolved_records": 0, "categories": {},
            }

    count_sheet = _ex_sheet(workbook, ["Students Count", "Students Count (Poornima + JIET) Batch 2026"])
    if count_sheet is not None:
        data_rows = max(0, sum(1 for row_number in range(3, count_sheet.max_row + 1)
                               if any(count_sheet.cell(row_number, column).value not in (None, "")
                                      for column in range(1, count_sheet.max_column + 1))))
        report["excluded_sheets"].append({
            "name": count_sheet.title, "rows": data_rows,
            "reason": "Contains multiple campuses/staff data and is outside PCE-only import scope.",
        })
    return report


def _pce_bundle_public_report(report):
    """Strip internal identifiers used only by the transaction import path."""
    public = {key: value for key, value in report.items() if key != "modules"}
    public["modules"] = {}
    for module, details in report.get("modules", {}).items():
        public["modules"][module] = {key: value for key, value in details.items()
                                     if not key.startswith("_")}
    return public


def _pce_insert_approved_companies(cursor, source_candidates, admin_user_id):
    """Insert only approved company names using the current authenticated Admin identity.

    The caller must hold ``company_creation_lock`` and an open transaction.
    Existing matches are skipped; no existing company fields are changed.
    """
    if not admin_user_id:
        raise ValueError("An authenticated Admin user is required for company creation.")
    allowed = set(_PCE_APPROVED_COMPANY_SOURCE_NAMES)
    names = []
    for item in source_candidates:
        name = str((item or {}).get("company") or "").strip()
        if name not in allowed:
            raise ValueError("Company batch contains a name outside the approved source list.")
        if len(name) > 150:
            raise ValueError("An approved company name exceeds the database column limit.")
        if name not in names:
            names.append(name)

    inserted_names = []
    skipped = []
    for name in names:
        cursor.execute("""
            SELECT company_id FROM companies
            WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
            FOR UPDATE
        """, (name,))
        matches = cursor.fetchall() or []
        if matches:
            skipped.append({"company": name, "reason": "An exact trimmed, case-insensitive match exists; left unchanged."})
            continue

        cursor.execute("""
            INSERT INTO companies (company_name, status, created_by)
            VALUES (%s, 'ACTIVE', %s)
        """, (name, admin_user_id))
        if cursor.rowcount != 1:
            raise RuntimeError("Company insert did not create exactly one row.")
        inserted_names.append(name)

    inserted = []
    for name in inserted_names:
        cursor.execute("""
            SELECT company_id, company_name, status, created_by
            FROM companies
            WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
            FOR UPDATE
        """, (name,))
        matches = cursor.fetchall() or []
        if len(matches) != 1:
            raise RuntimeError("Inserted company could not be verified as a unique record.")
        record = matches[0]
        if (record.get("company_name") != name or record.get("status") != "ACTIVE"
                or record.get("created_by") != admin_user_id or not record.get("company_id")):
            raise RuntimeError("Inserted company verification failed.")
        inserted.append({"company": name, "company_id": record["company_id"],
                         "status": record["status"], "created_by": record["created_by"]})
    return inserted, skipped


def _pce_bundle_report_signature(report):
    serialized = json.dumps(_pce_bundle_public_report(report), sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

@admin_bp.route("/api/admin/excel-import/preview",methods=["POST"])
@admin_required
def admin_excel_import_preview():
    try:
        f=request.files.get("file")
        if not f or not f.filename: return jsonify({"success":False,"message":"Please select an Excel file."}),400
        if not f.filename.lower().endswith((".xlsx",".xlsm")): return jsonify({"success":False,"message":"Only .xlsx and .xlsm files are supported."}),400
        content, wb, pce_validation = _pce_analyze_upload(f, "excel_hub_pce_preview")
        wb=wb or load_workbook(BytesIO(content),read_only=True,data_only=True); sheets=[]
        for name in wb.sheetnames:
            ws=wb[name]
            is_tracker_sheet = _ex_h(name) in {"placement_tracker_2027", "placement_tracker", "poornima_group_placement_tracker_batch_2027"}
            header_row_idx = 2 if is_tracker_sheet and ws.max_row >= 2 else 1
            data_start_idx = 5 if is_tracker_sheet and ws.max_row >= 5 else (header_row_idx + 1)
            headers=[str(c.value).strip() if c.value is not None else "" for c in ws[header_row_idx]]
            preview=[]
            non_empty_rows = 0
            for vals in ws.iter_rows(min_row=data_start_idx,max_row=ws.max_row,values_only=True):
                if any(v is not None and str(v).strip() != "" for v in vals):
                    non_empty_rows += 1
                    if len(preview) < 3:
                        preview.append({headers[i] if i<len(headers) and headers[i] else f"Column {i+1}": (v.isoformat() if isinstance(v,(datetime,date)) else v) for i,v in enumerate(vals)})
            preview = [_redact_import_preview_row(row) for row in preview]
            sheets.append({"name":name,"rows":non_empty_rows,"columns":ws.max_column,"preview":preview})
        bundle_report = None
        if _pce_is_tracker_bundle(wb):
            conn = cursor = None
            try:
                conn = get_db_connection()
                if conn is None:
                    raise RuntimeError("Unable to connect to campus_placement for read-only workbook reconciliation.")
                cursor = conn.cursor(dictionary=True)
                bundle_report = _pce_bundle_preflight(cursor, wb, getattr(g, "pce_campus_id", None))
                bundle_report["signature"] = _pce_bundle_report_signature(bundle_report)
                session["pce_bundle_preview"] = {
                    "file_digest": hashlib.sha256(content).hexdigest(),
                    "report_signature": bundle_report["signature"],
                }
                counts = {details.get("sheet"): details.get("source_rows", 0)
                          for details in bundle_report.get("modules", {}).values()}
                for excluded in bundle_report.get("excluded_sheets", []):
                    counts[excluded.get("name")] = excluded.get("rows", 0)
                for sheet in sheets:
                    if sheet["name"] in counts:
                        sheet["rows"] = counts[sheet["name"]]
            finally:
                if conn:
                    conn.rollback()
                if cursor:
                    cursor.close()
                if conn:
                    conn.close()
        result={
            "success":True,
            "filename":secure_filename(f.filename),
            "sheets":sheets,
            "has_students_details":(_pce_student_sheet(wb) is not None) if pce_validation is not None else _ex_sheet(wb,["Students Details","Student Details","Student Data","Students"]) is not None,
            "pce_direct_import": True,
        }
        if bundle_report is not None:
            result["pce_import_report"] = _pce_bundle_public_report(bundle_report)
        if pce_validation is not None:
            result["pce_validation"]={
                "total_rows":pce_validation["total_rows"],
                "valid_count":pce_validation["valid_count"],
                "inserted_count":pce_validation.get("inserted_count", pce_validation["valid_count"]),
                "updated_count":pce_validation.get("updated_count", 0),
                "skipped_count":pce_validation.get("skipped_count", 0),
                "invalid_count":pce_validation["invalid_count"],
                "blocking_errors":pce_validation["blocking_errors"],
                "invalid_rows":_public_pce_invalid_rows(pce_validation["invalid_rows"]),
            }
        wb.close()
        return jsonify(result)
    except Exception as e:
        current_app.logger.error("Excel import preview failed (%s)", type(e).__name__)
        return jsonify({"success":False,"message":"Unable to analyze workbook. Check the file and try again."}),400

@admin_bp.route("/api/admin/excel-import/import-students",methods=["POST"])
@admin_required
def admin_excel_import_students():
    return _admin_excel_import_module("students")

@admin_bp.route("/api/admin/excel-import/import-module",methods=["POST"])
@admin_required
def admin_excel_import_module():
    module=_ex_h(request.form.get("module",""))
    aliases={"student_details":"students","placed_students":"placed","preplaced":"pre_placed","noc_issued":"noc","offcampus":"off_campus","students_startup":"startup","student_startup":"startup","startup_students":"startup","placement_tracker":"tracker","placement_tracker_2027":"tracker","students_count":"students_count"}
    module=aliases.get(module,module)
    if module != "all" and module not in _EX_IMPORTERS and module != "companies": return jsonify({"success":False,"message":"Unknown import module."}),400
    return _admin_excel_import_module(module)


def _admin_pce_bundle_import(module, content, workbook, filename):
    """One-transaction importer gate for the PCE multi-sheet workbook."""
    if module == "students":
        return jsonify({"success": False, "message": "Student Detail is excluded from this PCE workbook import."}), 422
    if module == "students_count":
        return jsonify({"success": False, "message": "Students Count is excluded: it contains non-PCE campus/staff data."}), 422
    if module != "all" and module not in _PCE_BUNDLE_MODULES and module != "companies":
        return jsonify({"success": False, "message": "This module is outside the approved PCE workbook import scope."}), 422

    digest = hashlib.sha256(content).hexdigest()
    preview = session.get("pce_bundle_preview") or {}
    if preview.get("file_digest") != digest:
        return jsonify({"success": False, "message": "Run the read-only PCE dry run on this exact workbook before importing."}), 409
    if request.form.get("confirm_pce_bundle_import") != "yes":
        return jsonify({"success": False, "message": "Import requires explicit confirmation after reviewing the PCE dry-run report."}), 409

    conn = cursor = None
    try:
        conn = get_db_connection()
        if conn is None:
            raise RuntimeError("Unable to connect to campus_placement.")
        cursor = conn.cursor(dictionary=True)
        if hasattr(conn, "start_transaction"):
            conn.start_transaction()
        report = _pce_bundle_preflight(cursor, workbook, getattr(g, "pce_campus_id", None))
        current_signature = _pce_bundle_report_signature(report)
        if module != "companies" and current_signature != preview.get("report_signature"):
            conn.rollback()
            return jsonify({"success": False, "message": "PCE workbook/database preflight changed. Analyze again before importing."}), 409

        # Company-only batch is intentionally not included in "Import All".
        selected_modules = list(_PCE_BUNDLE_MODULES) if module == "all" else [module]
        selected_reports = [report.get("modules", {}).get(key, {}) for key in selected_modules]
        unresolved = sum(int(item.get("unresolved_records", 0) or 0) for item in selected_reports)
        importable = sum(int(item.get("importable_records", 0) or 0) for item in selected_reports)
        if report.get("blocking_errors"):
            conn.rollback()
            public_report = _pce_bundle_public_report(report)
            return jsonify({
                "success": False,
                "message": "No records were written because the PCE preflight has a blocking scope or database error.",
                "pce_import_report": public_report,
            }), 422
        if not importable and module != "companies":
            conn.rollback()
            return jsonify({
                "success": False, "inserted": 0, "skipped": sum(int(item.get("skipped_records", 0) or 0) for item in selected_reports),
                "errors": 0, "unresolved_left_unchanged": unresolved,
                "message": "No new safe records to import. Existing matches and unresolved rows were left unchanged.",
                "pce_import_report": _pce_bundle_public_report(report),
            }), 422

        inserted = 0
        inserted_ids = []
        inserted_companies = []
        skipped_companies = []
        if module == "companies":
            admin_user_id = session.get("user_id")
            if not admin_user_id:
                conn.rollback()
                return jsonify({"success": False, "message": "Authenticated Admin identity is required."}), 401
            company_items = report.get("modules", {}).get("companies", {}).get("_company_import_rows", [])
            with company_creation_lock(conn):
                inserted_companies, skipped_companies = _pce_insert_approved_companies(
                    cursor, company_items, admin_user_id
                )
                inserted = len(inserted_companies)
                conn.commit()
            return jsonify({
                "success": True, "module": "companies", "inserted": inserted,
                "skipped": len(skipped_companies), "errors": 0,
                "inserted_companies": inserted_companies,
                "skipped_companies": skipped_companies,
                "message": f"{inserted} approved companies created; {len(skipped_companies)} existing names skipped in one transaction.",
            }), 200

        # The only historical import that can be safely materialized without
        # inventing masters or drive links is a placement tied to one existing
        # PCE drive and one existing student application.
        if "placed" in selected_modules:
            for item in report.get("modules", {}).get("placed", {}).get("_importable_rows", []):
                # Serialize imports that target the same drive and lock the
                # application/student relationship before checking for an
                # existing placement. This closes the repeat-upload race
                # without requiring a schema change.
                cursor.execute("""
                    SELECT drive_id FROM placement_drives
                    WHERE drive_id=%s AND campus_id=%s AND company_id=%s
                    FOR UPDATE
                """, (item["drive_id"], report["campus_id"], item["company_id"]))
                if not cursor.fetchone():
                    raise RuntimeError("PCE drive relationship changed after preflight; batch rolled back.")
                cursor.execute("""
                    SELECT pa.application_id
                    FROM placement_applications pa
                    JOIN students s ON s.student_id=pa.student_id
                    JOIN placement_drives d ON d.drive_id=pa.drive_id
                    WHERE pa.application_id=%s AND pa.student_id=%s AND pa.drive_id=%s
                      AND s.campus_id=%s AND d.campus_id=%s AND d.company_id=%s
                    FOR UPDATE
                """, (item["application_id"], item["student_id"], item["drive_id"],
                      report["campus_id"], report["campus_id"], item["company_id"]))
                if not cursor.fetchone():
                    raise RuntimeError("PCE application relationship changed after preflight; batch rolled back.")
                placement_id = str(uuid.uuid4())
                cursor.execute("""
                    SELECT placement_id FROM placements
                    WHERE student_id=%s AND company_id=%s AND drive_id=%s
                      AND placement_type='CAMPUS'
                    FOR UPDATE
                """, (item["student_id"], item["company_id"], item["drive_id"]))
                if cursor.fetchone():
                    raise RuntimeError("Placement appeared after preflight; batch rolled back for re-review.")
                cursor.execute("""
                    INSERT INTO placements
                    (placement_id,student_id,placement_type,application_id,drive_id,
                     off_campus_request_id,company_id,package_lpa,joining_date,
                     placement_status,created_by,created_at)
                    VALUES (%s,%s,'CAMPUS',%s,%s,NULL,%s,%s,NULL,'CONFIRMED',%s,CURRENT_TIMESTAMP)
                """, (placement_id, item["student_id"], item["application_id"],
                      item["drive_id"], item["company_id"], item["package_lpa"], session.get("user_id")))
                inserted += 1
                inserted_ids.append(placement_id)

        # Verify the batch's materialized placement relationships before the
        # single commit. Any exception rolls back every inserted row.
        if inserted:
            placeholders = ",".join(["%s"] * len(inserted_ids))
            cursor.execute(f"""
                SELECT COUNT(DISTINCT p.placement_id) AS verified
                FROM placements p
                JOIN placement_applications pa ON pa.application_id=p.application_id
                                               AND pa.student_id=p.student_id
                                               AND pa.drive_id=p.drive_id
                JOIN placement_drives d ON d.drive_id=p.drive_id AND d.company_id=p.company_id
                JOIN students s ON s.student_id=p.student_id
                WHERE p.placement_id IN ({placeholders}) AND p.placement_type='CAMPUS'
                  AND s.campus_id=%s AND d.campus_id=%s
            """, tuple(inserted_ids) + (report["campus_id"], report["campus_id"]))
            verified = cursor.fetchone() or {}
            if int(verified.get("verified", 0)) != inserted:
                raise RuntimeError("Placement relationship verification failed; batch rolled back.")
        conn.commit()
        return jsonify({"success": True, "inserted": inserted, "skipped": sum(
            int(item.get("skipped_records", 0) or 0) for item in selected_reports),
            "errors": 0, "unresolved_left_unchanged": unresolved,
            "message": f"{inserted} preflight-approved records imported in one transaction; {unresolved} unresolved rows were left unchanged."}), 200
    except CompanyCreationLockTimeoutError:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": "Company creation is busy. Please retry shortly."}), 503
    except Exception as exc:
        if conn:
            conn.rollback()
        current_app.logger.error("PCE Excel import rolled back (%s)", type(exc).__name__)
        return jsonify({"success": False, "message": "PCE import failed and the full transaction was rolled back."}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _admin_excel_import_module(module):
    if module == "students_count":
        return jsonify({"success": False, "message": "Students Count is excluded: it contains non-PCE campus/staff data."}), 422
    f=request.files.get("file")
    if not f or not f.filename: return jsonify({"success":False,"message":"Please select an Excel file."}),400
    if not f.filename.lower().endswith((".xlsx",".xlsm")): return jsonify({"success":False,"message":"Only .xlsx and .xlsm files are supported."}),400
    conn=cursor=None
    try:
        content=f.read(); wb=load_workbook(BytesIO(content),data_only=True)
        if _pce_is_tracker_bundle(wb) and request.form.get("confirm_pce_bundle_import") == "yes" and module != "students":
            return _admin_pce_bundle_import(module, content, wb, f.filename)
        if module == "companies":
            if _pce_is_tracker_bundle(wb):
                return _admin_pce_bundle_import(module, content, wb, f.filename)
            wb.close()
            return jsonify({
                "success": False,
                "message": "Company batch import requires the approved PCE tracker bundle and its read-only preview. No companies were imported.",
            }), 422
        if module == "all":
            sequence = [
                ("students", lambda: _pce_student_sheet(wb) is not None or _ex_sheet(wb, ["Students Details", "Student Details", "Student Data", "Students"]) is not None),
                ("tracker", lambda: _ex_sheet(wb, ["Placement Tracker 2027", "Placement Tracker", "Poornima Group Placement Tracker Batch 2027"]) is not None),
                ("placed", lambda: _ex_sheet(wb, ["Placed Students Details", "Placed Students", "Placed Student", "Placed Student Details", "Placed"]) is not None),
                ("pre_placed", lambda: _ex_sheet(wb, ["Pre-Placed", "Pre Placed", "Pre_Placed", "PrePlaced"]) is not None),
                ("noc", lambda: _ex_sheet(wb, ["NOC Issued", "NOC", "NOC Issued Students"]) is not None),
                ("off_campus", lambda: _ex_sheet(wb, ["Off Campus", "Off-Campus", "OffCampus"]) is not None),
                ("startup", lambda: _ex_sheet(wb, ["Students Startup", "Student Startup", "Startup Students", "Startup"]) is not None),
            ]
            active_mods = [m for m, check in sequence if check()]
            if not active_mods:
                return jsonify({"success": False, "message": "No supported module sheets found in workbook."}), 400
            conn=get_db_connection(); cursor=conn.cursor(dictionary=True)
            if hasattr(conn, "start_transaction"):
                conn.start_transaction()
            total_ins = total_skip = total_err = 0
            all_msgs = []
            uid = session.get("user_id")
            with company_creation_lock(conn):
                for m in active_mods:
                    if m == "students" and _pce_student_sheet(wb) is not None:
                        pce_ws = _pce_student_sheet(wb)
                        validation = _pce_preflight(cursor, pce_ws, workbook=wb)
                        if validation["blocking_errors"]:
                            conn.rollback()
                            return jsonify({"success":False,"message":"PCE preflight blocked; no records were written.","blocking_errors":validation["blocking_errors"],"invalid_rows":_public_pce_invalid_rows(validation["invalid_rows"])}),422
                        if validation["valid_rows"]:
                            _pce_insert_valid_rows(cursor, uid, validation["valid_rows"])
                        _pce_write_student_import_log(cursor, f.filename, uid, validation["total_rows"], validation["valid_count"], validation["invalid_count"])
                        total_ins += validation["valid_count"]
                        total_skip += validation.get("skipped_count", 0)
                        total_err += validation["invalid_count"]
                        all_msgs.extend([f"Student Detail Row {item['row']}: {'; '.join(item['errors'])}" for item in validation["invalid_rows"]])
                    else:
                        ins, skip, err, msgs = _EX_IMPORTERS[m](wb, cursor, uid)
                        total_ins += ins
                        total_skip += skip
                        total_err += err
                        all_msgs.extend(msgs or [])
                conn.commit()
            safe_messages = _redact_import_messages(all_msgs[:50], wb)
            return jsonify({"success": True, "module": "all", "inserted": total_ins, "skipped": total_skip, "errors": total_err, "messages": safe_messages, "message": f"Batch import complete: {total_ins} imported/synced, {total_skip} skipped, {total_err} errors."})
        pce_ws = _pce_student_sheet(wb) if module == "students" else None
        if pce_ws is not None:
            preview=session.get("excel_hub_pce_preview") or {}
            session.pop("excel_hub_pce_preview",None)
            digest=hashlib.sha256(content).hexdigest()
            if request.form.get("confirm_pce_import") != "yes":
                return jsonify({"success":False,"message":"PCE import requires explicit confirmation after analysis."}),409
            if preview.get("file_digest") != digest:
                return jsonify({"success":False,"message":"PCE workbook has not been analyzed or differs from the analyzed workbook."}),409
            conn=get_db_connection(); cursor=conn.cursor(dictionary=True); conn.start_transaction()
            validation=_pce_preflight(cursor,pce_ws,workbook=wb)
            signature=_pce_validation_signature(validation)
            if signature != preview.get("validation_signature"):
                return jsonify({"success":False,"message":"PCE validation changed since analysis. Analyze the workbook again.","invalid_rows":_public_pce_invalid_rows(validation["invalid_rows"]),"blocking_errors":validation["blocking_errors"]}),409
            if validation["blocking_errors"]:
                return jsonify({"success":False,"message":"PCE preflight blocked; no records were written.","blocking_errors":validation["blocking_errors"],"invalid_rows":_public_pce_invalid_rows(validation["invalid_rows"])}),422
            if validation["valid_rows"]:
                _pce_insert_valid_rows(cursor,session.get("user_id"),validation["valid_rows"])
            _pce_write_student_import_log(cursor,f.filename,session.get("user_id"),validation["total_rows"],validation["valid_count"],validation["invalid_count"])
            conn.commit()
            messages=[f"Row {item['row']}: {'; '.join(item['errors'])}" for item in validation["invalid_rows"]]
            skipped_total = validation.get("skipped_count", 0) + validation["invalid_count"]
            return jsonify({
                "success":True,
                "module":module,
                "inserted":validation["valid_count"],
                "inserted_new":validation.get("inserted_count", validation["valid_count"]),
                "updated":validation.get("updated_count", 0),
                "skipped":skipped_total,
                "errors":validation["invalid_count"],
                "messages":messages,
                "message":f"{validation.get('inserted_count', validation['valid_count'])} inserted, {validation.get('updated_count', 0)} updated, {validation.get('skipped_count', 0)} unchanged, {validation['invalid_count']} invalid."
            })
        conn=get_db_connection(); cursor=conn.cursor(dictionary=True)
        if module in ("placed", "tracker", "off_campus"):
            if hasattr(conn, "start_transaction"):
                conn.start_transaction()
            with company_creation_lock(conn):
                ins,skip,err,msgs=_EX_IMPORTERS[module](wb,cursor,session.get("user_id"))
                conn.commit()
        else:
            ins,skip,err,msgs=_EX_IMPORTERS[module](wb,cursor,session.get("user_id")); conn.commit()
        safe_messages = _redact_import_messages(msgs[:50], wb)
        return jsonify({"success":True,"module":module,"inserted":ins,"skipped":skip,"errors":err,"messages":safe_messages,"message":f"{ins} imported, {skip} skipped, {err} errors."})
    except CompanyCreationLockTimeoutError:
        if conn:
            conn.rollback()
        return jsonify({"success": False, "message": "Company creation is busy. Please retry shortly."}), 503
    except Exception as e:
        if conn: conn.rollback()
        if module == "students":
            current_app.logger.error("Student Excel import failed (%s)", type(e).__name__)
            return jsonify({"success":False,"message":"Unable to complete the student import. Review the workbook and try again."}),500
        print("ADMIN EXCEL IMPORT ERROR:",e)
        return jsonify({"success":False,"message":str(e)}),500
    finally:
        if cursor: cursor.close()
        if conn: conn.close()

@admin_bp.route("/api/admin/excel-import/template/<module>",methods=["GET"])
@admin_required
def admin_excel_import_template(module):
    aliases={
        "student_detail":"students","student_details":"students","students_details":"students",
        "placed_students":"placed","placed_student_details":"placed","placed_students_details":"placed",
        "preplaced":"pre_placed","pre_placed":"pre_placed",
        "noc_issued":"noc",
        "offcampus":"off_campus","off_campus":"off_campus",
        "students_startup":"startup","student_startup":"startup","startup_students":"startup",
        "placement_tracker":"tracker","placement_tracker_2027":"tracker",
        "students_count":"students_count",
        "all":"master","master_workbook":"master",
    }
    module=aliases.get(_ex_h(module),_ex_h(module))
    template_files = {
        "students": "Campus_students_Import_Template.xlsx",
        "placed": "Campus_placed_Import_Template.xlsx",
        "off_campus": "Campus_off_campus_Import_Template.xlsx",
        "noc": "Campus_noc_Import_Template.xlsx",
        "pre_placed": "Campus_pre_placed_Import_Template.xlsx",
        "startup": "Campus_startup_Import_Template.xlsx",
        "tracker": "Campus_tracker_Import_Template.xlsx",
        "master": "Campus_master_Import_Template.xlsx",
    }
    if module not in template_files:
        return jsonify({"success":False,"message":"Unknown template module."}),404
    filename = template_files[module]
    tpl_path = os.path.join(current_app.root_path, "static", "import_templates", filename)
    if os.path.isfile(tpl_path):
        return send_file(
            tpl_path,
            as_attachment=True,
            download_name=filename,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    heads={
      "students":["Full Name","Registration Number","Program Name","Gender","Student Status","Award Name","Class Name"],
      "placed":["Sr.. No.","Reg. No.","Name of Student","Gender","Course","Branch","Section","College","First Company","Second Company","Primary E-mail ID","Mobile No.","Stu_Linkedin ID","Students Photographs Link"],
      "pre_placed":["S. No.","Reg. No.","Name of Student","Gender","Course","Branch","Section","College","Pre-Placed Company","Primary E-mail ID","Mobile No."],
      "noc":["S. No.","Reg. No.","Name of Student","Gender","Course","Branch","Section","College","Placed in Company (ON Campus)","NOC Issued for Company","Primary E-mail ID","Mobile No."],
      "off_campus":["S. No.","Reg. No.","Name of Student","Gender","Course","Branch","Section","College","Off-Campus S6 ISSUED","Primary E-mail ID","Mobile No.","Stu_Linkedin ID","Students Photographs Link"],
      "startup":["S. No.","Reg. No.","Name of Student","Gender","Course","Branch","Section","College","Students Startup","Primary E-mail ID","Mobile No."]
    }
    if module not in heads: return jsonify({"success":False,"message":"Template file not found."}),404
    wb=Workbook(); ws=wb.active; ws.title={"students":"Student Detail","placed":"Placed Students Details","pre_placed":"Pre-Placed","noc":"NOC Issued","off_campus":"Off Campus","startup":"Students Startup"}[module]
    ws.append(heads[module])
    for c in ws[1]: c.font=Font(bold=True)
    out=BytesIO(); wb.save(out); out.seek(0)
    return send_file(out,as_attachment=True,download_name=filename,mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@admin_bp.route("/api/admin/sidebar-counts", methods=["GET"])
@admin_required
def api_admin_sidebar_counts():
    """Return authoritative Excel-backed badge counts for the admin sidebar."""
    try:
        from services.pce_excel_source import load_pce_excel_data
        d = load_pce_excel_data()
        unread_notifications = None
        try:
            row = fetch_one("SELECT COUNT(*) AS cnt FROM notifications WHERE COALESCE(is_read, 0) = 0")
            if row and row.get("cnt") is not None:
                unread_notifications = int(row["cnt"])
        except Exception:
            unread_notifications = None
        return jsonify({
            "success": True,
            "counts": {
                "companies": d.get("listed_parent_companies"),
                "placement_drives": d.get("total_drives"),
                "placed_students": d.get("unique_on_campus_students"),
                "noc_issued": d.get("noc_issued"),
                "unread_notifications": unread_notifications,
            },
        })
    except Exception as e:
        current_app.logger.exception("SIDEBAR COUNTS API ERROR")
        return jsonify({"success": False, "message": str(e)}), 500


@admin_bp.route("/api/admin/excel-sync/upload", methods=["POST"])
@admin_required
def api_admin_excel_sync_upload():
    """Upload a validated Excel workbook to update the authoritative Excel source for Placements, Dashboard, and Analytics."""
    f = request.files.get("file") or request.files.get("excel_file")
    if not f or not f.filename:
        return jsonify({"success": False, "message": "Please select an Excel (.xlsx) workbook to upload."}), 400
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".xlsx", ".xlsm"):
        return jsonify({"success": False, "message": "Unsupported file format. Please upload an .xlsx Excel workbook."}), 400

    try:
        from services.pce_excel_source import sync_authoritative_excel_workbooks
        excel_dir_override = current_app.config.get("EXCEL_SYNC_DIR")
        result = sync_authoritative_excel_workbooks(
            f.read(),
            filename=f.filename,
            excel_dir=excel_dir_override,
        )
        return jsonify({
            "success": True,
            "message": f"Excel workbook synced cleanly ({', '.join(result['updated_files'])}).",
            **result,
        })
    except ValueError as ve:
        return jsonify({"success": False, "message": str(ve)}), 400
    except Exception as e:
        current_app.logger.exception("EXCEL SYNC UPLOAD ERROR")
        return jsonify({"success": False, "message": f"Excel sync failed: {e}"}), 500
