import os
import re
import uuid
import html
from datetime import datetime, date
from functools import wraps
from flask import (
    Blueprint, g, request, jsonify, session, send_from_directory,
    current_app, abort
)
from werkzeug.utils import secure_filename
from database.db_helper import (
    execute_query, fetch_one, fetch_all, transaction, transaction_active,
    company_creation_lock,
)
from routes.pce_scope import resolve_pce_campus_id, pce_user_access

requests_bp = Blueprint("requests_workflow", __name__)


def atomic_request_workflow(view):
    """Make a workflow POST atomic across canonical and legacy writes."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        try:
            with transaction():
                response = view(*args, **kwargs)
            return response
        except Exception:
            current_app.logger.exception("Request workflow transaction failed")
            uploaded_path = getattr(g, "request_upload_path", None)
            if uploaded_path:
                try:
                    os.remove(uploaded_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    current_app.logger.warning("Unable to remove request attachment after transaction rollback")
            return jsonify({"success": False, "message": "Unable to process request. No workflow changes were committed."}), 500
    return wrapped


def _request_scope_filter(role, user_id):
    """Build a PCE-only SQL predicate intersected with each staff role scope."""
    role = str(role or "").upper().replace(" ", "_")
    access_role = "HIGHER_AUTHORITY" if role == "AUTHORITY" else role
    access = pce_user_access(access_role, user_id)
    if not access:
        return None
    predicates = ["s.campus_id = %s"]
    params = [access["campus_id"]]
    if role == "TUTOR":
        mentees = access.get("mentee_ids") or []
        if not mentees:
            return None
        predicates.append("s.student_id IN (" + ",".join(["%s"] * len(mentees)) + ")")
        params.extend(mentees)
    elif role == "HOD":
        assignments = access.get("assignments") or []
        branches = [item.get("branch_id") for item in assignments if item.get("branch_id")]
        if not branches:
            return None
        predicates.append("s.branch_id IN (" + ",".join(["%s"] * len(branches)) + ")")
        params.extend(branches)
    elif role in ("HIGHER_AUTHORITY", "AUTHORITY") and not access.get("global"):
        clauses = []
        for item in access.get("assignments", []):
            clause = ["s.campus_id = %s"]
            clause_params = [item["campus_id"]]
            if item.get("course_id"):
                clause.append("s.course_id = %s")
                clause_params.append(item["course_id"])
            if item.get("branch_id"):
                clause.append("s.branch_id = %s")
                clause_params.append(item["branch_id"])
            clauses.append("(" + " AND ".join(clause) + ")")
            params.extend(clause_params)
        if not clauses:
            return None
        predicates.append("(" + " OR ".join(clauses) + ")")
    return " AND ".join(predicates), params


def _request_row_in_scope(role, user_id, req):
    """Defense in depth for direct request-ID actions and document downloads."""
    scope = _request_scope_filter(role, user_id)
    if not scope or req.get("student_campus_id") != resolve_pce_campus_id():
        return False
    role = str(role or "").upper().replace(" ", "_")
    access_role = "HIGHER_AUTHORITY" if role == "AUTHORITY" else role
    access = pce_user_access(access_role, user_id) or {}
    if role == "TUTOR":
        return req.get("student_id") in access.get("mentee_ids", [])
    if role == "HOD":
        return any(a.get("branch_id") == req.get("student_branch_id") for a in access.get("assignments", []))
    if role in ("HIGHER_AUTHORITY", "AUTHORITY") and not access.get("global"):
        return any(
            a.get("campus_id") == req.get("student_campus_id")
            and (not a.get("course_id") or a.get("course_id") == req.get("student_course_id"))
            and (not a.get("branch_id") or a.get("branch_id") == req.get("student_branch_id"))
            for a in access.get("assignments", [])
        )
    return True

ALLOWED_DOC_EXTENSIONS = {"pdf", "doc", "docx", "png", "jpg", "jpeg"}
MAX_DOC_SIZE_BYTES = 10 * 1024 * 1024  # 10MB


def _noc_certificate_document_id(request_id):
    """Return a stable document key so a request can have only one issued NOC."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"campus-placement:noc-certificate:{request_id}"))


def _noc_certificate_html(record, reference_number, issue_date):
    """Build a printable certificate from verified request/student fields only."""
    esc = lambda value: html.escape(str(value), quote=True)
    full_name = " ".join(part for part in (record.get("first_name"), record.get("last_name")) if part).strip()
    registration_no = record.get("registration_no")
    company_name = record.get("company_name")
    purpose = record.get("category") or record.get("description")
    if not full_name or not registration_no or not company_name:
        raise ValueError("Verified student name, registration number, and company are required.")

    optional_rows = []
    for label, value in (
        ("Job role", record.get("job_role")),
        ("Location", record.get("location")),
        ("Course", record.get("course_name")),
        ("Branch", record.get("branch_name")),
    ):
        if value:
            optional_rows.append(f"<tr><th>{esc(label)}</th><td>{esc(value)}</td></tr>")

    signatory_name = current_app.config.get("NOC_AUTHORIZED_SIGNATORY_NAME") or os.getenv("NOC_AUTHORIZED_SIGNATORY_NAME")
    signatory_title = current_app.config.get("NOC_AUTHORIZED_SIGNATORY_TITLE") or os.getenv("NOC_AUTHORIZED_SIGNATORY_TITLE")
    signatory = ""
    if signatory_name and signatory_title:
        signatory = (
            f"<div class=\"signature\"><strong>{esc(signatory_name)}</strong>"
            f"<br>{esc(signatory_title)}<br>Authorized Signatory</div>"
        )

    purpose_row = f"<tr><th>Purpose</th><td>{esc(purpose)}</td></tr>" if purpose else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>NOC Certificate {esc(reference_number)}</title>
<style>
@page {{ size: A4; margin: 24mm; }} body {{ font-family: Arial, sans-serif; color:#172033; margin:0; }}
.certificate {{ border:5px double #254b78; padding:36px; min-height:720px; }}
h1 {{ text-align:center; color:#173f69; letter-spacing:2px; }} .institution {{ text-align:center; font-size:20px; font-weight:bold; }}
.ref {{ text-align:right; }} .body {{ font-size:17px; line-height:1.8; margin-top:48px; }}
table {{ width:100%; border-collapse:collapse; margin:22px 0; }} th,td {{ text-align:left; padding:7px; border-bottom:1px solid #ccd5df; }}
th {{ width:34%; }} .footer {{ display:flex; justify-content:space-between; margin-top:100px; }} .signature {{ text-align:center; min-width:220px; }}
</style></head><body><main class="certificate">
<div class="institution">Poornima College of Engineering</div><p class="ref">Reference: {esc(reference_number)}</p>
<h1>NO OBJECTION CERTIFICATE</h1>
<div class="body"><p>This is to certify that <strong>{esc(full_name)}</strong>, Registration Number
<strong>{esc(registration_no)}</strong>{f", {esc(record.get('course_name'))}" if record.get('course_name') else ""}, has received approval
to pursue the opportunity described below.</p>
<table><tbody><tr><th>Company / Organization</th><td>{esc(company_name)}</td></tr>{purpose_row}{''.join(optional_rows)}</tbody></table>
<p>This certificate is issued following completion of the required HOD, Higher Authority, and TPO approvals.</p>
<p>Issue date: <strong>{esc(issue_date)}</strong></p></div>
<div class="footer"><div>Reference: {esc(reference_number)}</div>{signatory}</div>
</main></body></html>"""


def get_current_student():
    """Retrieve the student record for the currently logged-in user."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    return fetch_one("""
        SELECT s.*, u.email, u.username,
               c.campus_name, b.branch_name, cr.course_name
        FROM students s
        JOIN users u ON s.user_id = u.user_id
        LEFT JOIN campuses c ON s.campus_id = c.campus_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN courses cr ON s.course_id = cr.course_id
        WHERE s.user_id = %s
        LIMIT 1
    """, (user_id,))


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "message": "Authentication required"}), 401
        return f(*args, **kwargs)
    return decorated_function


def student_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "message": "Authentication required"}), 401
        role = str(session.get("role_name", "")).upper()
        if role != "STUDENT":
            return jsonify({"success": False, "message": "Access restricted to students"}), 403
        student = get_current_student()
        if not student:
            return jsonify({"success": False, "message": "Student profile not found"}), 403
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        if student.get("campus_id") != campus_id:
            return jsonify({"success": False, "message": "Requests are available only to PCE students."}), 403
        return f(*args, **kwargs)
    return decorated_function


def tpo_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "message": "Authentication required"}), 401
        role = str(session.get("role_name", "")).upper()
        if role != "TPO":
            return jsonify({"success": False, "message": "Only TPO has authority to take this action"}), 403
        return f(*args, **kwargs)
    return decorated_function


def authority_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "message": "Authentication required"}), 401
        role = str(session.get("role_name", "")).upper()
        if role not in ("HIGHER_AUTHORITY", "AUTHORITY"):
            return jsonify({"success": False, "message": "Only Higher Authority has authority to take this action"}), 403
        return f(*args, **kwargs)
    return decorated_function


def log_approval_history(request_id, action, actor_role, actor_user_id, status_before, status_after, remarks=""):
    """Appends an immutable record to request_approval_history."""
    hist_id = str(uuid.uuid4())
    execute_query("""
        INSERT INTO request_approval_history (
            history_id, request_id, action, actor_role, actor_user_id,
            status_before, status_after, remarks, created_at
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, NOW()
        )
    """, (
        hist_id, request_id, action, actor_role, actor_user_id,
        status_before, status_after, remarks or ""
    ))
    return hist_id


def create_notification(user_id, title, message, notif_type="REQUEST", rel_type="REQUEST", rel_id=None, created_by=None):
    """Dispatches a notification using the existing notifications table."""
    try:
        notif_id = str(uuid.uuid4())
        execute_query("""
            INSERT INTO notifications (
                notification_id, user_id, title, message, notification_type,
                related_entity_type, related_entity_id, is_read, created_by, created_at
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, 0, %s, NOW()
            )
        """, (notif_id, user_id, title, message, notif_type, rel_type, rel_id, created_by or user_id))
    except Exception as e:
        if transaction_active():
            raise
        current_app.logger.warning(f"Notification creation skipped: {e}")


def notify_role(role_name, title, message, rel_id=None, created_by=None):
    """Notifies all active users holding a specific role."""
    try:
        users = fetch_all("""
            SELECT u.user_id 
            FROM users u 
            JOIN roles r ON u.role_id = r.role_id 
            WHERE r.role_name = %s AND u.account_status = 'ACTIVE'
        """, (role_name,))
        for u in users:
            create_notification(u["user_id"], title, message, "REQUEST", "REQUEST", rel_id, created_by)
    except Exception as e:
        if transaction_active():
            raise
        current_app.logger.warning(f"Notify role {role_name} error: {e}")

def get_user_campus_id(user_id):
    """Return the campus_id for an authenticated staff user."""
    row = fetch_one(
        "SELECT campus_id FROM users WHERE user_id = %s LIMIT 1",
        (user_id,)
    )
    return row.get("campus_id") if row else None


def notify_campus_role(campus_id, role_name, title, message, rel_id=None, created_by=None):
    """Notify active users of a role only within the supplied campus."""
    if not campus_id:
        return
    try:
        users = fetch_all("""
            SELECT u.user_id
            FROM users u
            JOIN roles r ON r.role_id = u.role_id
            WHERE r.role_name = %s
              AND u.campus_id = %s
              AND u.account_status = 'ACTIVE'
        """, (role_name, campus_id))
        for u in users:
            create_notification(
                u["user_id"], title, message,
                "REQUEST", "REQUEST", rel_id, created_by
            )
    except Exception as e:
        if transaction_active():
            raise
        current_app.logger.warning(
            f"Campus-scoped notification for {role_name} failed: {e}"
        )


def get_hod_for_student(student_campus_id, student_branch_id):
    """Find the active HOD whose campus and branch scope match the student."""
    if not student_campus_id or not student_branch_id:
        return None

    return fetch_one("""
        SELECT
            u.user_id,
            u.username,
            u.email,
            u.campus_id,
            f.faculty_id,
            f.department_id
        FROM users u
        JOIN roles r
          ON r.role_id = u.role_id
        JOIN faculty f
          ON f.user_id = u.user_id
         AND f.faculty_type = 'HOD'
         AND f.status = 'ACTIVE'
        JOIN faculty_branch_scope fbs
          ON fbs.faculty_id = f.faculty_id
         AND fbs.branch_id = %s
        WHERE r.role_name = 'HOD'
          AND u.campus_id = %s
          AND u.account_status = 'ACTIVE'
        LIMIT 1
    """, (student_branch_id, student_campus_id))


def sync_legacy_request_create(req_data):
    """Syncs new request creation to legacy tables (off_campus_requests, noc_requests, startups)."""
    r_type = req_data["request_type"]
    req_id = req_data["request_id"]
    stu_id = req_data["student_id"]
    user_id = req_data["created_by"]

    try:
        if r_type == "OFF_CAMPUS":
            execute_query("""
                INSERT INTO off_campus_requests (
                    request_id, student_id, company_name, job_role, package_lpa,
                    comments, status, created_by, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, 'PENDING', %s, NOW()
                )
            """, (
                req_id, stu_id, req_data.get("company_name", ""),
                req_data.get("job_role", ""), req_data.get("package_lpa"),
                req_data.get("description", ""), user_id
            ))
            # The legacy table represents TPO/Authority only. Canonical
            # student_requests remains the source for HOD state.
            execute_query("""
                INSERT INTO off_campus_approvals (approval_id, request_id, approver_role, decision, created_at)
                VALUES (%s, %s, 'AUTHORITY', 'PENDING', NOW()),
                       (%s, %s, 'TPO', 'PENDING', NOW())
            """, (str(uuid.uuid4()), req_id, str(uuid.uuid4()), req_id))

        elif r_type == "NOC":
            execute_query("""
                INSERT INTO noc_requests (
                    noc_id, student_id, company_name, job_role, package_lpa,
                    reason, final_status, created_by, submitted_at, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, 'SUBMITTED', %s, NOW(), NOW()
                )
            """, (
                req_id, stu_id, req_data.get("company_name", ""),
                req_data.get("job_role", ""), req_data.get("package_lpa"),
                req_data.get("description", ""), user_id
            ))
            # The legacy enum supports TPO/Authority. HOD is stored in the
            # canonical request and its immutable approval history.
            execute_query("""
                INSERT INTO noc_approvals (approval_id, noc_id, approver_role, decision, created_at)
                VALUES (%s, %s, 'AUTHORITY', 'PENDING', NOW()), (%s, %s, 'TPO', 'PENDING', NOW())
            """, (str(uuid.uuid4()), req_id, str(uuid.uuid4()), req_id))

        elif r_type == "STARTUP":
            execute_query("""
                INSERT INTO startups (
                    startup_id, student_id, startup_name, description, sector,
                    stage, founder_info, document_path, submission_date, status, created_by, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, CURDATE(), 'SUBMITTED', %s, NOW()
                )
            """, (
                req_id, stu_id, req_data.get("title", ""), req_data.get("description", ""),
                req_data.get("category", ""), req_data.get("stage", ""),
                req_data.get("team_members", ""), req_data.get("document_path", ""), user_id
            ))
    except Exception:
        # Canonical and compatibility records must never diverge silently.
        raise


def sync_legacy_request_action(req_id, r_type, role, action, remarks, user_id):
    """Syncs approval/rejection decisions to legacy approval tables."""
    # HOD decisions live in student_requests and request_approval_history;
    # the checked-in legacy approval enums do not include HOD.
    if r_type in ("NOC", "OFF_CAMPUS") and role == "HOD":
        return
    try:
        decision = "APPROVED" if action == "APPROVE" else "REJECTED"
        if role == "HOD":
            approver_role = "HOD"
        elif role == "TPO":
            approver_role = "TPO"
        else:
            approver_role = "AUTHORITY"

        if r_type == "OFF_CAMPUS":
            result = execute_query("""
                UPDATE off_campus_approvals
                SET decision = %s, approver_user_id = %s, decision_at = NOW(),
                    comments = %s, rejection_reason = %s, updated_at = NOW()
                WHERE request_id = %s AND approver_role = %s
            """, (
                decision, user_id,
                remarks if action == "APPROVE" else None,
                remarks if action == "REJECT" else None,
                req_id, approver_role
            ))
            if result.get("rowcount") != 1:
                raise RuntimeError("Expected exactly one legacy off-campus approval row for this stage.")
            # If rejected, also update off_campus_requests status
            if action == "REJECT":
                execute_query("""
                    UPDATE off_campus_requests 
                    SET status = 'REJECTED', rejection_reason = %s, decision_date = NOW(), updated_at = NOW()
                    WHERE request_id = %s
                """, (remarks, req_id))
            elif approver_role == "TPO" and action == "APPROVE":
                execute_query("""
                    UPDATE off_campus_requests
                    SET status = 'APPROVED', decision_date = NOW(), updated_at = NOW()
                    WHERE request_id = %s
                """, (req_id,))

        elif r_type == "NOC":
            result = execute_query("""
                UPDATE noc_approvals
                SET decision = %s, approver_user_id = %s, decision_at = NOW(),
                    comments = %s, rejection_reason = %s, updated_at = NOW()
                WHERE noc_id = %s AND approver_role = %s
            """, (
                decision, user_id,
                remarks if action == "APPROVE" else None,
                remarks if action == "REJECT" else None,
                req_id, approver_role
            ))
            if result.get("rowcount") != 1:
                raise RuntimeError("Expected exactly one legacy NOC approval row for this stage.")
            if action == "REJECT":
                execute_query("UPDATE noc_requests SET final_status = 'REJECTED', updated_at = NOW() WHERE noc_id = %s", (req_id,))

        elif r_type == "STARTUP":
            if action == "REJECT":
                execute_query("UPDATE startups SET status = 'REJECTED', updated_at = NOW() WHERE startup_id = %s", (req_id,))
            elif action == "APPROVE" and approver_role == "AUTHORITY":
                execute_query("UPDATE startups SET status = 'APPROVED', updated_at = NOW() WHERE startup_id = %s", (req_id,))
    except Exception:
        raise


def create_placement_from_approved_request(req, actor_user_id):
    """Creates a confirmed placement record when an Off-Campus or Pre-Placement request receives final dual approval."""
    try:
        r_type = req.get("request_type")
        if r_type not in ("OFF_CAMPUS", "PRE_PLACEMENT"):
            return

        req_id = req["request_id"]
        student_id = req["student_id"]
        package_lpa = float(req["package_lpa"]) if req.get("package_lpa") is not None else None
        company_name = (req.get("company_name") or "").strip()
        if not company_name:
            raise ValueError("An approved off-campus request must have a company name before placement recording.")

        # Check if placement already exists for this request
        if r_type == "OFF_CAMPUS":
            existing = fetch_one("SELECT placement_id FROM placements WHERE off_campus_request_id = %s LIMIT 1 FOR UPDATE", (req_id,))
        else:
            existing = fetch_one("""
                SELECT placement_id FROM placements
                WHERE placement_type='PRE_PLACED' AND student_id=%s
                  AND company_id=(SELECT company_id FROM companies WHERE LOWER(company_name)=LOWER(%s) LIMIT 1)
                  AND package_lpa <=> %s
                LIMIT 1 FOR UPDATE
            """, (student_id, company_name, package_lpa))
        if existing:
            return

        # Serialize the existing implicit company creation path with Admin,
        # TPO and workbook company creation. The outer request transaction
        # retains this MySQL advisory lock until commit/rollback.
        with company_creation_lock():
            comp = fetch_one("""
                SELECT company_id FROM companies
                WHERE LOWER(TRIM(company_name))=LOWER(TRIM(%s))
                LIMIT 1 FOR UPDATE
            """, (company_name,))
            if comp:
                comp_id = comp["company_id"]
            else:
                comp_id = str(uuid.uuid4())
                execute_query("""
                    INSERT INTO companies (company_id, company_name, status, created_by, created_at)
                    VALUES (%s, %s, 'ACTIVE', %s, NOW())
                """, (comp_id, company_name, actor_user_id))

        p_id = str(uuid.uuid4())
        placement_type = 'OFF_CAMPUS' if r_type == 'OFF_CAMPUS' else 'PRE_PLACED'

        execute_query("""
            INSERT INTO placements (
                placement_id, student_id, placement_type, off_campus_request_id,
                company_id, package_lpa, joining_date, placement_status, created_by, created_at
            ) VALUES (
                %s, %s, %s, %s,
                %s, %s, %s, 'CONFIRMED', %s, NOW()
            )
        """, (
            p_id, student_id, placement_type,
            req_id if placement_type == 'OFF_CAMPUS' else None,
            comp_id, package_lpa,
            req.get("start_date"),
            actor_user_id
        ))
    except Exception:
        raise


# ======================================================================
# 1. STUDENT REQUEST SUBMISSION & RETRIEVAL
# ======================================================================

@requests_bp.route("/api/student/requests/submit", methods=["POST"])
@student_required
@atomic_request_workflow
def api_submit_request():
    student = get_current_student()
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
    if student.get("campus_id") != campus_id:
        return jsonify({"success": False, "message": "Requests are available only to PCE students."}), 403
    
    # Read either JSON or multipart Form
    if request.is_json:
        data = request.get_json() or {}
        file = None
    else:
        data = request.form.to_dict()
        file = request.files.get("document") or request.files.get("document_file") or request.files.get("file")

    request_type = data.get("request_type", "").upper()
    if request_type not in ("OFF_CAMPUS", "NOC", "PRE_PLACEMENT", "STARTUP"):
        return jsonify({"success": False, "message": "Invalid request type. Must be OFF_CAMPUS, NOC, PRE_PLACEMENT, or STARTUP."}), 400

    # Common field extractions
    title = (data.get("title") or data.get("startup_name") or data.get("company_name") or "").strip()
    company_name = (data.get("company_name") or "").strip()
    job_role = (data.get("job_role") or "").strip()
    location = (data.get("location") or "").strip()
    category = (data.get("category") or data.get("sector") or data.get("purpose") or "").strip()
    stage = (data.get("stage") or "").strip()
    team_members = (data.get("team_members") or "").strip()
    description = (data.get("description") or data.get("reason") or data.get("pitch") or "").strip()

    # Package validation
    package_lpa = None
    if data.get("package_lpa"):
        try:
            package_lpa = float(data.get("package_lpa"))
            if package_lpa < 0:
                return jsonify({"success": False, "message": "Package LPA cannot be negative."}), 400
        except ValueError:
            return jsonify({"success": False, "message": "Invalid package LPA format."}), 400

    # Dates
    start_date = data.get("start_date") or data.get("drive_date") or data.get("joining_date") or None
    end_date = data.get("end_date") or None

    # Type-specific validation
    if request_type == "OFF_CAMPUS":
        if not company_name:
            return jsonify({"success": False, "message": "Company name is required for Off-Campus requests."}), 400
        if not job_role:
            return jsonify({"success": False, "message": "Job role is required for Off-Campus requests."}), 400
        if not title:
            title = f"{company_name} - {job_role}"

    elif request_type == "NOC":
        if not company_name:
            return jsonify({"success": False, "message": "Organization / Company name is required for NOC."}), 400
        if not category:
            return jsonify({"success": False, "message": "Purpose of NOC is required."}), 400
        if not title:
            title = f"NOC for {category} at {company_name}"

    elif request_type == "PRE_PLACEMENT":
        if not company_name:
            return jsonify({"success": False, "message": "Company name is required for Pre-Placement requests."}), 400
        if not job_role:
            return jsonify({"success": False, "message": "Job role is required for Pre-Placement requests."}), 400
        if not title:
            title = f"PPO Offer: {company_name} ({job_role})"

    elif request_type == "STARTUP":
        if not title:
            return jsonify({"success": False, "message": "Startup Name is required."}), 400
        if not description:
            return jsonify({"success": False, "message": "Startup Idea description is required."}), 400

    # Ensure the request has a valid PCE HOD route before saving files or rows.
    hod_user = get_hod_for_student(student.get("campus_id"), student.get("branch_id"))
    if not hod_user:
        return jsonify({
            "success": False,
            "message": "No active HOD is assigned to this student's campus and branch. Contact the administrator."
        }), 409

    # Resolve department before saving an attachment so a missing branch mapping
    # cannot leave an orphaned file behind.
    dept_row = (
        fetch_one(
            "SELECT department_id FROM branches WHERE branch_id = %s LIMIT 1",
            (student.get("branch_id"),)
        )
        if student.get("branch_id") else None
    )
    department_id = (
        dept_row.get("department_id")
        if dept_row and dept_row.get("department_id")
        else None
    )

    if not department_id:
        return jsonify({
            "success": False,
            "message": "Unable to determine the student's department from the assigned branch."
        }), 400

    # Handle document upload
    doc_rel_path = None
    if file and file.filename:
        ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
        if ext not in ALLOWED_DOC_EXTENSIONS:
            return jsonify({"success": False, "message": f"Disallowed file extension. Allowed: {', '.join(ALLOWED_DOC_EXTENSIONS)}"}), 400
        
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        upload_folder = os.path.join(base_dir, "uploads", "requests")
        os.makedirs(upload_folder, exist_ok=True)

        clean_fn = secure_filename(file.filename)
        student_filename_prefix = secure_filename(str(student.get("enrollment_no") or "student")) or "student"
        unique_fn = f"{student_filename_prefix}_{request_type.lower()}_{uuid.uuid4().hex[:8]}.{ext}"
        full_dest = os.path.join(upload_folder, unique_fn)
        g.request_upload_path = full_dest
        file.save(full_dest)
        doc_rel_path = f"uploads/requests/{unique_fn}"

    req_id = str(uuid.uuid4())
    user_id = session["user_id"]

    # =========================================================
    # COMMON 3-LEVEL WORKFLOW
    # HOD -> HIGHER AUTHORITY -> TPO
    # Applies to NOC, OFF_CAMPUS, PRE_PLACEMENT and STARTUP.
    # =========================================================
    initial_status = "HOD_PENDING"
    initial_final_status = "HOD_PENDING"

    # Insert into student_requests
    execute_query("""
        INSERT INTO student_requests (
            request_id, student_id, department_id, request_type, title, company_name, job_role,
            package_lpa, location, start_date, end_date, category, stage,
            team_members, description, document_path, status, hod_status, tpo_status,
            authority_status, final_status, created_by, submitted_at, created_at
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, 'PENDING', 'PENDING',
            'PENDING', %s, %s, NOW(), NOW()
        )
    """, (
        req_id, student["student_id"], department_id, request_type, title, company_name, job_role,
        package_lpa, location, start_date, end_date, category, stage,
        team_members, description, doc_rel_path, initial_status, initial_final_status, user_id
    ))

    # Log initial submission into approval history
    log_approval_history(
        request_id=req_id,
        action="SUBMITTED",
        actor_role="STUDENT",
        actor_user_id=user_id,
        status_before="DRAFT",
        status_after=initial_status,
        remarks=f"Submitted {request_type} request: {title} (Awaiting Department HOD review)"
    )

    # Sync with legacy tables
    sync_legacy_request_create({
        "request_id": req_id,
        "student_id": student["student_id"],
        "request_type": request_type,
        "title": title,
        "company_name": company_name,
        "job_role": job_role,
        "package_lpa": package_lpa,
        "description": description,
        "category": category,
        "stage": stage,
        "team_members": team_members,
        "document_path": doc_rel_path,
        "created_by": user_id
    })

    student_name_parts = [
        str(p).strip()
        for p in (student.get("first_name"), student.get("last_name"))
        if p is not None and str(p).strip() and str(p).strip().lower() != "none"
    ]
    student_full_name = " ".join(student_name_parts) or student["enrollment_no"]

    # Notify ONLY the HOD assigned to the student's campus + branch.
    # All four request types enter the same sequential workflow.
    create_notification(
        hod_user["user_id"],
        f"New {request_type.replace('_', ' ')} Request for Department Review",
        f"{student_full_name} ({student['enrollment_no']}) submitted a new {request_type.replace('_', ' ')} request for '{title}' awaiting your approval.",
        "REQUEST", "REQUEST", req_id, user_id
    )

    return jsonify({
        "success": True,
        "message": f"{request_type.replace('_', ' ')} request submitted successfully and is awaiting review from your Department HOD.",
        "request_id": req_id
    }), 201


@requests_bp.route("/api/student/requests", methods=["GET"])
@student_required
def api_student_get_requests():
    """List approval requests submitted by the currently signed-in student."""
    student = get_current_student()
    if not student:
        return jsonify({"success": False, "message": "Student profile not found."}), 403

    r_type = (request.args.get("type") or request.args.get("request_type") or "").strip().upper()
    status = (request.args.get("status") or "").strip().upper()
    search = (request.args.get("search") or "").strip()

    sql = """
        SELECT r.*
        FROM student_requests r
        WHERE r.student_id = %s
    """
    params = [student["student_id"]]

    if r_type and r_type != "ALL":
        sql += " AND r.request_type = %s"
        params.append(r_type)

    if status and status != "ALL":
        if status == "PENDING":
            sql += " AND r.final_status IN ('PENDING', 'HOD_PENDING', 'AUTHORITY_PENDING', 'TPO_PENDING')"
        elif status == "APPROVED":
            sql += " AND r.final_status IN ('FINAL_APPROVED', 'APPROVED')"
        elif status == "REJECTED":
            sql += " AND (r.final_status IN ('REJECTED', 'HOD_REJECTED', 'AUTHORITY_REJECTED', 'TPO_REJECTED') OR r.status LIKE '%%REJECTED%%')"
        else:
            sql += " AND (r.final_status = %s OR r.status = %s)"
            params.extend([status, status])

    if search:
        sql += " AND (r.title LIKE %s OR r.company_name LIKE %s OR r.job_role LIKE %s OR r.category LIKE %s)"
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard, wildcard, wildcard])

    sql += " ORDER BY r.submitted_at DESC, r.created_at DESC"
    rows = fetch_all(sql, tuple(params)) or []

    for row in rows:
        row["package_lpa"] = float(row["package_lpa"]) if row.get("package_lpa") is not None else None
        row["submitted_at_formatted"] = (
            row["submitted_at"].strftime("%d %b %Y, %I:%M %p") if row.get("submitted_at") else ""
        )
        row["has_document"] = bool(row.get("document_path"))

    return jsonify({"success": True, "data": rows})


@requests_bp.route("/api/student/requests/<request_id>", methods=["GET"])
@student_required
def api_student_get_request_detail(request_id):
    student = get_current_student()
    req = fetch_one("""
        SELECT r.*,
               u_hod.username AS hod_username,
               u_tpo.username AS tpo_username,
               u_auth.username AS authority_username
        FROM student_requests r
        LEFT JOIN users u_hod ON r.hod_user_id = u_hod.user_id
        LEFT JOIN users u_tpo ON r.tpo_user_id = u_tpo.user_id
        LEFT JOIN users u_auth ON r.authority_user_id = u_auth.user_id
        WHERE r.request_id = %s AND r.student_id = %s
    """, (request_id, student["student_id"]))

    if not req:
        return jsonify({"success": False, "message": "Request not found or access unauthorized"}), 404

    # History timeline
    history = fetch_all("""
        SELECT h.*, u.username AS actor_username
        FROM request_approval_history h
        JOIN users u ON h.actor_user_id = u.user_id
        WHERE h.request_id = %s
        ORDER BY h.created_at ASC
    """, (request_id,))

    for h in history:
        h["created_at_formatted"] = h["created_at"].strftime("%d %b %Y, %I:%M %p") if h.get("created_at") else ""

    # Approval Stepper Breakdown
    if req.get("request_type") in ("NOC", "OFF_CAMPUS", "PRE_PLACEMENT", "STARTUP"):
        stepper = [
            {
                "step": 1,
                "name": "Submission",
                "status": "COMPLETED",
                "label": "Submitted",
                "timestamp": req["submitted_at"].strftime("%d %b %Y, %I:%M %p") if req.get("submitted_at") else "",
                "remarks": "Request registered in system",
                "actor": "Student"
            },
            {
                "step": 2,
                "name": "Department HOD",
                "status": req.get("hod_status", "PENDING"),
                "label": f"HOD: {req.get('hod_status', 'PENDING').title()}",
                "timestamp": req["hod_action_at"].strftime("%d %b %Y, %I:%M %p") if req.get("hod_action_at") else "",
                "remarks": req.get("hod_remarks") or "",
                "actor": req.get("hod_username") or "Department HOD"
            },
            {
                "step": 3,
                "name": "Higher Authority",
                "status": req["authority_status"],
                "label": f"Higher Authority: {req['authority_status'].title()}",
                "timestamp": req["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if req.get("authority_action_at") else "",
                "remarks": req.get("authority_remarks") or "",
                "actor": req.get("authority_username") or "Higher Authority"
            },
            {
                "step": 4,
                "name": "TPO Final Approval",
                "status": req["tpo_status"],
                "label": f"TPO: {req['tpo_status'].title()}",
                "timestamp": req["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if req.get("tpo_action_at") else "",
                "remarks": req.get("tpo_remarks") or "",
                "actor": req.get("tpo_username") or "TPO"
            },
            {
                "step": 5,
                "name": "Final Outcome",
                "status": req["final_status"],
                "label": f"Final: {req['final_status'].title()}",
                "timestamp": req["finalized_at"].strftime("%d %b %Y, %I:%M %p") if req.get("finalized_at") else ""
            }
        ]
    else:
        stepper = [
            {
                "step": 1,
                "name": "Submission",
                "status": "COMPLETED",
                "label": "Submitted",
                "timestamp": req["submitted_at"].strftime("%d %b %Y, %I:%M %p") if req.get("submitted_at") else "",
                "remarks": "Request registered in system"
            },
            {
                "step": 2,
                "name": "TPO Approval",
                "status": req["tpo_status"],
                "label": f"TPO: {req['tpo_status'].title()}",
                "timestamp": req["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if req.get("tpo_action_at") else "",
                "remarks": req.get("tpo_remarks") or "",
                "actor": req.get("tpo_username") or "TPO"
            },
            {
                "step": 3,
                "name": "Higher Authority",
                "status": req["authority_status"],
                "label": f"Higher Authority: {req['authority_status'].title()}",
                "timestamp": req["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if req.get("authority_action_at") else "",
                "remarks": req.get("authority_remarks") or "",
                "actor": req.get("authority_username") or "Higher Authority"
            },
            {
                "step": 4,
                "name": "Final Outcome",
                "status": req["final_status"],
                "label": f"Final: {req['final_status'].title()}",
                "timestamp": req["finalized_at"].strftime("%d %b %Y, %I:%M %p") if req.get("finalized_at") else ""
            }
        ]

    req["package_lpa"] = float(req["package_lpa"]) if req.get("package_lpa") else None
    req["submitted_at_formatted"] = req["submitted_at"].strftime("%d %b %Y, %I:%M %p") if req.get("submitted_at") else ""
    req["has_document"] = bool(req.get("document_path"))

    return jsonify({
        "success": True,
        "data": req,
        "history": history,
        "stepper": stepper
    })


@requests_bp.route("/api/student/requests/<request_id>/cancel", methods=["POST"])
@student_required
@atomic_request_workflow
def api_student_cancel_request(request_id):
    student = get_current_student()
    req = fetch_one("SELECT * FROM student_requests WHERE request_id = %s AND student_id = %s FOR UPDATE", (request_id, student["student_id"]))
    if not req:
        return jsonify({"success": False, "message": "Request not found"}), 404

    if (req.get("request_type") in ("NOC", "OFF_CAMPUS", "PRE_PLACEMENT", "STARTUP")
            and (req.get("final_status") not in ("PENDING", "HOD_PENDING")
                 or req.get("hod_status") != "PENDING"
                 or req.get("authority_status") != "PENDING"
                 or req.get("tpo_status") != "PENDING")):
        return jsonify({"success": False, "message": f"Cannot cancel request in '{req['status']}' state. Only pending requests before any approval/action can be cancelled."}), 400

    execute_query("""
        UPDATE student_requests
        SET status = 'CANCELLED', final_status = 'CANCELLED', finalized_at = NOW(), updated_at = NOW()
        WHERE request_id = %s
    """, (request_id,))

    log_approval_history(
        request_id=request_id,
        action="CANCELLED",
        actor_role="STUDENT",
        actor_user_id=session["user_id"],
        status_before=req["status"],
        status_after="CANCELLED",
        remarks="Student cancelled this request."
    )

    hod_user = get_hod_for_student(student.get("campus_id"), student.get("branch_id"))
    if hod_user:
        create_notification(
            hod_user["user_id"],
            f"{req.get('request_type', 'Student')} Request Cancelled",
            f"The student cancelled request '{req.get('title') or request_id}' before review.",
            "REQUEST", "REQUEST", request_id, session["user_id"]
        )

    return jsonify({"success": True, "message": "Request cancelled successfully."})


# ======================================================================
# 2. TPO PORTAL ENDPOINTS (ONLY TPO CAN APPROVE/REJECT)
# ======================================================================

@requests_bp.route("/api/tpo/requests", methods=["GET"])
@tpo_required
def api_tpo_get_requests():
    scope = _request_scope_filter("TPO", session.get("user_id"))
    if not scope:
        return jsonify({"success": False, "message": "PCE request scope is unavailable"}), 403
    r_type = request.args.get("type") or request.args.get("request_type")
    status = request.args.get("status")
    search = request.args.get("search", "").strip()

    sql = f"""
        SELECT r.*,
               s.enrollment_no, s.first_name, s.last_name, s.cgpa,
               b.branch_name, b.branch_code, c.campus_name
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN campuses c ON s.campus_id = c.campus_id
        WHERE {scope[0]}
    """
    params = list(scope[1])

    if r_type and r_type.upper() != "ALL":
        sql += " AND r.request_type = %s"
        params.append(r_type.upper())

    if status and status.upper() != "ALL":
        if status.upper() == "PENDING":
            sql += """ AND (
                (r.hod_status = 'APPROVED' AND r.authority_status = 'APPROVED' AND r.tpo_status = 'PENDING' AND r.final_status = 'TPO_PENDING')
            )"""
        elif status.upper() == "APPROVED":
            sql += " AND r.tpo_status = 'APPROVED'"
        elif status.upper() == "REJECTED":
            sql += " AND r.tpo_status = 'REJECTED'"
        else:
            sql += " AND (r.status = %s OR r.final_status = %s)"
            params.extend([status.upper(), status.upper()])

    if search:
        sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR r.title LIKE %s OR r.company_name LIKE %s)"
        p = f"%{search}%"
        params.extend([p, p, p, p, p])

    sql += " ORDER BY CASE WHEN r.tpo_status = 'PENDING' AND r.final_status = 'TPO_PENDING' THEN 0 ELSE 1 END, r.submitted_at DESC"
    rows = fetch_all(sql, tuple(params))

    for item in rows:
        item["package_lpa"] = float(item["package_lpa"]) if item.get("package_lpa") else None
        item["student_name"] = f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
        item["submitted_at_formatted"] = item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if item.get("submitted_at") else ""

    return jsonify({"success": True, "data": rows})


@requests_bp.route("/api/tpo/requests/<request_id>/action", methods=["POST"])
@tpo_required
@atomic_request_workflow
def api_tpo_request_action(request_id):
    data = request.get_json() or {}
    action = str(data.get("action", "")).upper()
    remarks = str(data.get("remarks", "")).strip()

    if action not in ("APPROVE", "REJECT"):
        return jsonify({"success": False, "message": "Invalid action. Must be APPROVE or REJECT."}), 400

    if action == "REJECT" and not remarks:
        return jsonify({"success": False, "message": "Remarks are required when rejecting a request."}), 400

    req = fetch_one("""
        SELECT
            r.*,
            s.first_name,
            s.last_name,
            s.enrollment_no,
            s.user_id AS student_user_id,
            s.campus_id AS student_campus_id,
            s.branch_id AS student_branch_id,
            s.course_id AS student_course_id
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        WHERE r.request_id = %s
        FOR UPDATE
    """, (request_id,))
    if not req:
        return jsonify({"success": False, "message": "Request not found."}), 404

    user_id = session["user_id"]
    if not _request_row_in_scope("TPO", user_id, req):
        return jsonify({"success": False, "message": "Request not found or access denied."}), 404
    status_before = req["status"]
    student_full_name = f"{req.get('first_name', '')} {req.get('last_name', '')}".strip() or req.get("enrollment_no", "Student")

    # =========================================================
    # COMMON 3-LEVEL WORKFLOW
    # HOD -> HIGHER AUTHORITY -> TPO
    # Applies to NOC, OFF_CAMPUS, PRE_PLACEMENT and STARTUP.
    # =========================================================
    if req.get("request_type") in ("NOC", "OFF_CAMPUS", "PRE_PLACEMENT", "STARTUP"):
        request_label = req.get("request_type", "REQUEST").replace("_", " ")
        if req.get("hod_status") != "APPROVED" or req.get("authority_status") != "APPROVED":
            return jsonify({
                "success": False,
                "message": "TPO approval is available only after HOD and Higher Authority approval."
            }), 400
        if req.get("tpo_status") != "PENDING" or req.get("final_status") != "TPO_PENDING":
            return jsonify({
                "success": False,
                "message": f"{request_label} request is not awaiting TPO action (Current status: {req.get('status')})."
            }), 400

        if action == "APPROVE":
            execute_query("""
                UPDATE student_requests
                SET tpo_status = 'APPROVED',
                    tpo_user_id = %s,
                    tpo_action_at = NOW(),
                    tpo_remarks = %s,
                    status = 'APPROVED',
                    final_status = 'APPROVED',
                    finalized_at = NOW(),
                    updated_at = NOW()
                WHERE request_id = %s
                  AND hod_status = 'APPROVED'
                  AND authority_status = 'APPROVED'
                  AND tpo_status = 'PENDING'
                  AND final_status = 'TPO_PENDING'
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="TPO_APPROVED",
                actor_role="TPO",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="APPROVED",
                remarks=remarks or f"All three approval levels completed for {request_label}."
            )
            sync_legacy_request_action(request_id, req["request_type"], "TPO", "APPROVE", remarks, user_id)

            if req["request_type"] in ("OFF_CAMPUS", "PRE_PLACEMENT"):
                create_placement_from_approved_request(req, user_id)

            stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
            if stu:
                create_notification(
                    stu["user_id"],
                    f"FINAL APPROVED: {request_label}",
                    f"Your request '{req['title']}' has received final approval from HOD, Higher Authority and TPO.",
                    "REQUEST", "REQUEST", request_id, user_id
                )

            return jsonify({
                "success": True,
                "message": f"All three approval levels complete. {request_label} request is FINAL APPROVED.",
                "status": "APPROVED"
            })

        execute_query("""
            UPDATE student_requests
            SET tpo_status = 'REJECTED',
                tpo_user_id = %s,
                tpo_action_at = NOW(),
                tpo_remarks = %s,
                status = 'TPO_REJECTED',
                final_status = 'REJECTED',
                finalized_at = NOW(),
                updated_at = NOW()
            WHERE request_id = %s
              AND hod_status = 'APPROVED'
              AND authority_status = 'APPROVED'
              AND tpo_status = 'PENDING'
              AND final_status = 'TPO_PENDING'
        """, (user_id, remarks, request_id))

        log_approval_history(
            request_id=request_id,
            action="TPO_REJECTED",
            actor_role="TPO",
            actor_user_id=user_id,
            status_before=status_before,
            status_after="REJECTED",
            remarks=remarks
        )
        sync_legacy_request_action(request_id, req["request_type"], "TPO", "REJECT", remarks, user_id)
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            create_notification(
                stu["user_id"],
                f"TPO Rejected: {request_label}",
                f"Your request '{req['title']}' was rejected by TPO. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )
        return jsonify({
            "success": True,
            "message": f"{request_label} request rejected by TPO.",
            "status": "TPO_REJECTED"
        })

    # --- SPECIAL 3-LEVEL WORKFLOW FOR NOC ---
    if req["request_type"] == "NOC":
        # Server-side validation: Must have passed HOD approval
        if req.get("hod_status") != "APPROVED":
            return jsonify({
                "success": False,
                "message": "Cannot act on NOC request: Department HOD approval is required first."
            }), 400

        # Server-side validation: Must have passed Higher Authority approval
        if req.get("authority_status") != "APPROVED":
            return jsonify({
                "success": False,
                "message": "Cannot act on NOC request: Higher Authority approval is required first."
            }), 400

        # Server-side validation: Must be currently awaiting TPO action
        if req.get("tpo_status") != "PENDING" or req.get("final_status") not in ("TPO_PENDING", "PENDING"):
            return jsonify({
                "success": False,
                "message": f"NOC request is not awaiting TPO action (Current status: {req.get('status')})."
            }), 400

        if action == "APPROVE":
            execute_query("""
                UPDATE student_requests
                SET tpo_status = 'APPROVED', tpo_user_id = %s, tpo_action_at = NOW(),
                    tpo_remarks = %s, status = 'APPROVED', final_status = 'APPROVED',
                    finalized_at = NOW(), updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="TPO_APPROVED",
                actor_role="TPO",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="APPROVED",
                remarks=remarks or "3-Level Approval Complete: Final approval granted by TPO."
            )

            sync_legacy_request_action(request_id, "NOC", "TPO", "APPROVE", remarks, user_id)

            # Notifications
            create_notification(
                req["student_user_id"],
                "FINAL APPROVED: NOC Certificate",
                f"Congratulations! Your NOC request '{req['title']}' has received FINAL APPROVAL (Approved by Department HOD, Higher Authority, and TPO).",
                "REQUEST", "REQUEST", request_id, user_id
            )

            if req.get("department_id"):
                dept_hod = fetch_one("SELECT hod_user_id FROM departments WHERE department_id = %s", (req["department_id"],))
                if dept_hod and dept_hod.get("hod_user_id"):
                    create_notification(
                        dept_hod["hod_user_id"],
                        "NOC Request Final Approved",
                        f"NOC request '{req['title']}' for {student_full_name} has received FINAL APPROVAL from TPO.",
                        "REQUEST", "REQUEST", request_id, user_id
                    )

            notify_campus_role(
                req.get("student_campus_id"),
                "HIGHER_AUTHORITY",
                "NOC Request Final Approved",
                f"NOC request '{req['title']}' for {student_full_name} has completed 3-level approval and was approved by TPO.",
                rel_id=request_id,
                created_by=user_id
            )

            return jsonify({
                "success": True,
                "message": "All 3 approval levels complete. NOC request is FINAL APPROVED.",
                "status": "APPROVED"
            })
        else:  # REJECT
            execute_query("""
                UPDATE student_requests
                SET tpo_status = 'REJECTED', tpo_user_id = %s, tpo_action_at = NOW(),
                    tpo_remarks = %s, status = 'TPO_REJECTED', final_status = 'REJECTED',
                    finalized_at = NOW(), updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="TPO_REJECTED",
                actor_role="TPO",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="REJECTED",
                remarks=remarks
            )

            sync_legacy_request_action(request_id, "NOC", "TPO", "REJECT", remarks, user_id)

            create_notification(
                req["student_user_id"],
                "NOC Rejected by TPO",
                f"Your NOC request '{req['title']}' was rejected by TPO. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )

            return jsonify({
                "success": True,
                "message": "NOC request rejected by TPO.",
                "status": "TPO_REJECTED"
            })

    # --- STANDARD DUAL APPROVAL WORKFLOW FOR NON-NOC REQUESTS ---
    if req["final_status"] != "PENDING" or req["tpo_status"] != "PENDING":
        return jsonify({"success": False, "message": f"Request is not awaiting TPO action (Current status: {req['status']})."}), 400

    if action == "APPROVE":
        if req["authority_status"] == "APPROVED":
            status_after = "APPROVED"
            final_status = "APPROVED"
            execute_query("""
                UPDATE student_requests
                SET tpo_status = 'APPROVED', tpo_user_id = %s, tpo_action_at = NOW(),
                    tpo_remarks = %s, status = 'APPROVED', final_status = 'APPROVED',
                    finalized_at = NOW(), updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))
        else:
            status_after = "AUTHORITY_PENDING"
            final_status = "PENDING"
            execute_query("""
                UPDATE student_requests
                SET tpo_status = 'APPROVED', tpo_user_id = %s, tpo_action_at = NOW(),
                    tpo_remarks = %s, status = 'AUTHORITY_PENDING', updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

        log_approval_history(
            request_id=request_id,
            action="TPO_APPROVED",
            actor_role="TPO",
            actor_user_id=user_id,
            status_before=status_before,
            status_after=status_after,
            remarks=remarks or ("Dual Approval Complete (TPO Approved)." if final_status == "APPROVED" else "Approved by TPO. Awaiting Higher Authority.")
        )

        sync_legacy_request_action(request_id, req["request_type"], "TPO", "APPROVE", remarks, user_id)

        if final_status == "APPROVED":
            create_placement_from_approved_request(req, user_id)

        # Notify student
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            if final_status == "APPROVED":
                create_notification(
                    stu["user_id"],
                    f"FINAL APPROVED: {req['request_type'].replace('_', ' ')}",
                    f"Congratulations! Your request '{req['title']}' has received FINAL APPROVAL (Both TPO & Higher Authority approved).",
                    "REQUEST", "REQUEST", request_id, user_id
                )
            else:
                create_notification(
                    stu["user_id"],
                    f"TPO Approved: {req['request_type'].replace('_', ' ')}",
                    f"Your request '{req['title']}' has been APPROVED by TPO and is awaiting Higher Authority decision.",
                    "REQUEST", "REQUEST", request_id, user_id
                )

        if final_status != "APPROVED":
            notify_campus_role(
                req.get("student_campus_id"),
                "HIGHER_AUTHORITY",
                f"Request Awaiting Authorization: {req['request_type'].replace('_', ' ')}",
                f"Request '{req['title']}' has been approved by TPO and is awaiting your review.",
                rel_id=request_id,
                created_by=user_id
            )

        return jsonify({
            "success": True,
            "message": "Request successfully approved by TPO." if final_status != "APPROVED" else "Both approvals complete. Request is FINAL APPROVED.",
            "status": status_after
        })

    else:  # REJECT
        status_after = "TPO_REJECTED"
        tpo_status = "REJECTED"
        final_status = "REJECTED"

        execute_query("""
            UPDATE student_requests
            SET tpo_status = 'REJECTED', tpo_user_id = %s, tpo_action_at = NOW(),
                tpo_remarks = %s, status = 'TPO_REJECTED', final_status = 'REJECTED',
                finalized_at = NOW(), updated_at = NOW()
            WHERE request_id = %s
        """, (user_id, remarks, request_id))

        log_approval_history(
            request_id=request_id,
            action="TPO_REJECTED",
            actor_role="TPO",
            actor_user_id=user_id,
            status_before=status_before,
            status_after=status_after,
            remarks=remarks
        )

        sync_legacy_request_action(request_id, req["request_type"], "TPO", "REJECT", remarks, user_id)

        # Notify student
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            create_notification(
                stu["user_id"],
                f"TPO Rejected: {req['request_type'].replace('_', ' ')}",
                f"Your request '{req['title']}' was rejected by TPO. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )

        return jsonify({
            "success": True,
            "message": "Request rejected by TPO.",
            "status": status_after
        })


# ======================================================================
# 3. HIGHER AUTHORITY PORTAL ENDPOINTS (CAN ONLY APPROVE IF TPO APPROVED)
# ======================================================================

@requests_bp.route("/api/authority/requests", methods=["GET"])
@authority_required
def api_authority_get_requests():
    scope = _request_scope_filter("HIGHER_AUTHORITY", session.get("user_id"))
    if not scope:
        return jsonify({"success": False, "message": "PCE request scope is unavailable"}), 403
    r_type = request.args.get("type") or request.args.get("request_type")
    status = request.args.get("status")
    search = request.args.get("search", "").strip()

    sql = f"""
        SELECT r.*,
               s.enrollment_no, s.first_name, s.last_name, s.cgpa,
               b.branch_name, b.branch_code, c.campus_name,
               u_hod.username AS hod_username,
               u_tpo.username AS tpo_username
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN campuses c ON s.campus_id = c.campus_id
        LEFT JOIN users u_hod ON r.hod_user_id = u_hod.user_id
        LEFT JOIN users u_tpo ON r.tpo_user_id = u_tpo.user_id
        WHERE {scope[0]}
    """
    params = list(scope[1])

    summary_sql = f"""
        SELECT
            COUNT(*) AS total,
            COUNT(CASE WHEN r.hod_status = 'PENDING' AND r.final_status = 'HOD_PENDING' THEN 1 END) AS awaiting_hod,
            COUNT(CASE WHEN r.hod_status = 'APPROVED' AND r.authority_status = 'PENDING' AND r.final_status = 'AUTHORITY_PENDING' THEN 1 END) AS pending_authority,
            COUNT(CASE WHEN r.authority_status = 'APPROVED' AND r.final_status = 'TPO_PENDING' THEN 1 END) AS awaiting_tpo,
            COUNT(CASE WHEN r.final_status IN ('FINAL_APPROVED', 'APPROVED') THEN 1 END) AS final_approved,
            COUNT(CASE WHEN r.authority_status = 'REJECTED' OR r.final_status IN ('REJECTED', 'AUTHORITY_REJECTED', 'HOD_REJECTED', 'TPO_REJECTED') THEN 1 END) AS rejected
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        WHERE {scope[0]}
    """
    summary_params = list(scope[1])

    if r_type and r_type.upper() != "ALL":
        sql += " AND r.request_type = %s"
        params.append(r_type.upper())
        summary_sql += " AND r.request_type = %s"
        summary_params.append(r_type.upper())

    if status and status.upper() != "ALL":
        st_up = status.upper()
        if st_up == "PENDING":
            sql += """ AND (
                (r.hod_status = 'APPROVED' AND r.authority_status = 'PENDING' AND r.final_status = 'AUTHORITY_PENDING')
            )"""
        elif st_up == "HOD_PENDING":
            sql += " AND r.hod_status = 'PENDING' AND r.final_status = 'HOD_PENDING'"
        elif st_up == "TPO_PENDING":
            sql += " AND r.authority_status = 'APPROVED' AND r.final_status = 'TPO_PENDING'"
        elif st_up == "FINAL_APPROVED":
            sql += " AND r.final_status IN ('FINAL_APPROVED', 'APPROVED')"
        elif st_up == "APPROVED":
            sql += " AND r.authority_status = 'APPROVED'"
        elif st_up == "REJECTED":
            sql += " AND (r.authority_status = 'REJECTED' OR r.final_status IN ('REJECTED', 'AUTHORITY_REJECTED', 'HOD_REJECTED', 'TPO_REJECTED'))"
        else:
            sql += " AND (r.status = %s OR r.final_status = %s)"
            params.extend([st_up, st_up])

    if search:
        sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR r.title LIKE %s OR r.company_name LIKE %s)"
        p = f"%{search}%"
        params.extend([p, p, p, p, p])

    sql += " ORDER BY CASE WHEN r.hod_status = 'APPROVED' AND r.authority_status = 'PENDING' AND r.final_status = 'AUTHORITY_PENDING' THEN 0 ELSE 1 END, r.submitted_at DESC"
    rows = fetch_all(sql, tuple(params))
    summary_row = fetch_one(summary_sql, tuple(summary_params)) or {}

    for item in rows:
        item["package_lpa"] = float(item["package_lpa"]) if item.get("package_lpa") else None
        name_parts = [
            str(part).strip()
            for part in (item.get("first_name"), item.get("last_name"))
            if part is not None and str(part).strip() and str(part).strip().lower() != "none"
        ]
        item["student_name"] = " ".join(name_parts)
        item["submitted_at_formatted"] = item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if item.get("submitted_at") else ""
        item["hod_action_at_formatted"] = item["hod_action_at"].strftime("%d %b %Y, %I:%M %p") if item.get("hod_action_at") else ""
        item["authority_action_at_formatted"] = item["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if item.get("authority_action_at") else ""
        item["tpo_action_at_formatted"] = item["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if item.get("tpo_action_at") else ""

    summary_counts = {
        "total": int(summary_row.get("total", 0) or 0),
        "awaiting_hod": int(summary_row.get("awaiting_hod", 0) or 0),
        "pending_authority": int(summary_row.get("pending_authority", 0) or 0),
        "awaiting_tpo": int(summary_row.get("awaiting_tpo", 0) or 0),
        "final_approved": int(summary_row.get("final_approved", 0) or 0),
        "rejected": int(summary_row.get("rejected", 0) or 0),
    }
    return jsonify({"success": True, "data": rows, "summary_counts": summary_counts})


@requests_bp.route("/api/authority/requests/<request_id>/action", methods=["POST"])
@authority_required
@atomic_request_workflow
def api_authority_request_action(request_id):
    data = request.get_json() or {}
    action = str(data.get("action", "")).upper()
    remarks = str(data.get("remarks", "")).strip()

    if action not in ("APPROVE", "REJECT"):
        return jsonify({"success": False, "message": "Invalid action. Must be APPROVE or REJECT."}), 400

    if action == "REJECT" and not remarks:
        return jsonify({"success": False, "message": "Remarks are required when rejecting a request."}), 400

    req = fetch_one("""
        SELECT
            r.*,
            s.first_name,
            s.last_name,
            s.enrollment_no,
            s.user_id AS student_user_id,
            s.campus_id AS student_campus_id,
            s.branch_id AS student_branch_id,
            s.course_id AS student_course_id
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        WHERE r.request_id = %s
        FOR UPDATE
    """, (request_id,))
    if not req:
        return jsonify({"success": False, "message": "Request not found."}), 404

    user_id = session["user_id"]
    if not _request_row_in_scope("HIGHER_AUTHORITY", user_id, req):
        return jsonify({"success": False, "message": "Request not found or access denied."}), 404
    status_before = req["status"]
    student_full_name = f"{req.get('first_name', '')} {req.get('last_name', '')}".strip() or req.get("enrollment_no", "Student")

    # =========================================================
    # COMMON 3-LEVEL WORKFLOW
    # HOD -> HIGHER AUTHORITY -> TPO
    # Higher Authority acts only after HOD approval.
    # Applies to NOC, OFF_CAMPUS, PRE_PLACEMENT and STARTUP.
    # =========================================================
    if req.get("request_type") in ("NOC", "OFF_CAMPUS", "PRE_PLACEMENT", "STARTUP"):
        request_label = req.get("request_type", "REQUEST").replace("_", " ")

        if req.get("hod_status") != "APPROVED":
            return jsonify({
                "success": False,
                "message": "Higher Authority approval is available only after Department HOD approval."
            }), 400
        if req.get("authority_status") != "PENDING" or req.get("final_status") != "AUTHORITY_PENDING":
            return jsonify({
                "success": False,
                "message": f"{request_label} request is not awaiting Higher Authority action (Current status: {req.get('status')})."
            }), 400

        if action == "APPROVE":
            execute_query("""
                UPDATE student_requests
                SET authority_status = 'APPROVED',
                    authority_user_id = %s,
                    authority_action_at = NOW(),
                    authority_remarks = %s,
                    status = 'TPO_PENDING',
                    final_status = 'TPO_PENDING',
                    updated_at = NOW()
                WHERE request_id = %s
                  AND hod_status = 'APPROVED'
                  AND authority_status = 'PENDING'
                  AND final_status = 'AUTHORITY_PENDING'
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="AUTHORITY_APPROVED",
                actor_role="HIGHER_AUTHORITY",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="TPO_PENDING",
                remarks=remarks or f"Approved by Higher Authority. Forwarded to TPO for {request_label}."
            )
            sync_legacy_request_action(request_id, req["request_type"], "AUTHORITY", "APPROVE", remarks, user_id)

            stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
            if stu:
                create_notification(
                    stu["user_id"],
                    f"{request_label} Approved by Higher Authority",
                    f"Your request '{req['title']}' has been approved by Higher Authority and forwarded to TPO.",
                    "REQUEST", "REQUEST", request_id, user_id
                )

            notify_campus_role(
                req.get("student_campus_id"),
                "TPO",
                f"New {request_label} Request Awaiting TPO Approval",
                f"{request_label} request '{req['title']}' for {req.get('first_name','')} {req.get('last_name','')} ({req.get('enrollment_no','')}) is awaiting your approval.",
                rel_id=request_id,
                created_by=user_id
            )
            return jsonify({
                "success": True,
                "message": f"{request_label} request approved by Higher Authority and forwarded to TPO.",
                "status": "TPO_PENDING"
            })

        execute_query("""
            UPDATE student_requests
            SET authority_status = 'REJECTED',
                authority_user_id = %s,
                authority_action_at = NOW(),
                authority_remarks = %s,
                status = 'AUTHORITY_REJECTED',
                final_status = 'REJECTED',
                finalized_at = NOW(),
                updated_at = NOW()
            WHERE request_id = %s
              AND hod_status = 'APPROVED'
              AND authority_status = 'PENDING'
              AND final_status = 'AUTHORITY_PENDING'
        """, (user_id, remarks, request_id))

        log_approval_history(
            request_id=request_id,
            action="AUTHORITY_REJECTED",
            actor_role="HIGHER_AUTHORITY",
            actor_user_id=user_id,
            status_before=status_before,
            status_after="REJECTED",
            remarks=remarks
        )
        sync_legacy_request_action(request_id, req["request_type"], "AUTHORITY", "REJECT", remarks, user_id)
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            create_notification(
                stu["user_id"],
                f"Rejected by Higher Authority: {request_label}",
                f"Your request '{req['title']}' was rejected by Higher Authority. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )
        return jsonify({
            "success": True,
            "message": f"{request_label} request rejected by Higher Authority.",
            "status": "AUTHORITY_REJECTED"
        })

    # --- SPECIAL 3-LEVEL WORKFLOW FOR NOC ---
    if req["request_type"] == "NOC":
        # Server-side validation: Must have passed HOD approval first
        if req.get("hod_status") != "APPROVED":
            return jsonify({
                "success": False,
                "message": "Cannot act on NOC request: Department HOD approval is required first."
            }), 400

        # Server-side validation: Must be currently awaiting Authority action
        if req.get("authority_status") != "PENDING" or req.get("final_status") not in ("AUTHORITY_PENDING", "PENDING"):
            return jsonify({
                "success": False,
                "message": f"NOC request is not awaiting Authority decision (Current status: {req.get('status')})."
            }), 400

        if action == "APPROVE":
            execute_query("""
                UPDATE student_requests
                SET authority_status = 'APPROVED', authority_user_id = %s, authority_action_at = NOW(),
                    authority_remarks = %s, status = 'TPO_PENDING', final_status = 'TPO_PENDING',
                    updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="AUTHORITY_APPROVED",
                actor_role="HIGHER_AUTHORITY",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="TPO_PENDING",
                remarks=remarks or "Sanctioned by Higher Authority. Forwarded to TPO for final approval."
            )

            sync_legacy_request_action(request_id, "NOC", "AUTHORITY", "APPROVE", remarks, user_id)

            # Notify student
            create_notification(
                req["student_user_id"],
                "NOC Sanctioned by Higher Authority",
                f"Your NOC request '{req['title']}' has been SANCTIONED by Higher Authority and is forwarded to TPO for final approval.",
                "REQUEST", "REQUEST", request_id, user_id
            )

            # Notify TPO that request is now ready for final approval
            notify_campus_role(
                req.get("student_campus_id"),
                "TPO",
                "NOC Request Awaiting Final Approval",
                f"NOC request '{req['title']}' for {student_full_name} has been sanctioned by Higher Authority and is awaiting your final approval.",
                rel_id=request_id,
                created_by=user_id
            )

            return jsonify({
                "success": True,
                "message": "NOC request successfully sanctioned by Higher Authority. Awaiting TPO final approval.",
                "status": "TPO_PENDING"
            })
        else:  # REJECT
            execute_query("""
                UPDATE student_requests
                SET authority_status = 'REJECTED', authority_user_id = %s, authority_action_at = NOW(),
                    authority_remarks = %s, status = 'AUTHORITY_REJECTED', final_status = 'REJECTED',
                    finalized_at = NOW(), updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

            log_approval_history(
                request_id=request_id,
                action="AUTHORITY_REJECTED",
                actor_role="HIGHER_AUTHORITY",
                actor_user_id=user_id,
                status_before=status_before,
                status_after="REJECTED",
                remarks=remarks
            )

            sync_legacy_request_action(request_id, "NOC", "AUTHORITY", "REJECT", remarks, user_id)

            create_notification(
                req["student_user_id"],
                "NOC Rejected by Higher Authority",
                f"Your NOC request '{req['title']}' was rejected by Higher Authority. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )

            return jsonify({
                "success": True,
                "message": "Request rejected by Higher Authority.",
                "status": "AUTHORITY_REJECTED"
            })

    # --- STANDARD DUAL APPROVAL WORKFLOW FOR NON-NOC REQUESTS ---
    if req["final_status"] != "PENDING" or req["authority_status"] != "PENDING":
        return jsonify({
            "success": False,
            "message": f"Request is not awaiting Authority decision (Current status: {req.get('status', 'CLOSED')})."
        }), 400

    if action == "APPROVE":
        if req["tpo_status"] == "APPROVED":
            # Both TPO and Authority approved -> FINAL APPROVED
            status_after = "APPROVED"
            final_status = "APPROVED"

            execute_query("""
                UPDATE student_requests
                SET authority_status = 'APPROVED', authority_user_id = %s, authority_action_at = NOW(),
                    authority_remarks = %s, status = 'APPROVED', final_status = 'APPROVED',
                    finalized_at = NOW(), updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))
        else:
            # Authority approved first, awaiting TPO
            status_after = "TPO_PENDING"
            final_status = "PENDING"

            execute_query("""
                UPDATE student_requests
                SET authority_status = 'APPROVED', authority_user_id = %s, authority_action_at = NOW(),
                    authority_remarks = %s, status = 'TPO_PENDING', updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

        log_approval_history(
            request_id=request_id,
            action="AUTHORITY_APPROVED",
            actor_role="HIGHER_AUTHORITY",
            actor_user_id=user_id,
            status_before=status_before,
            status_after=status_after,
            remarks=remarks or ("Dual Approval Complete (Authority Sanctioned)." if final_status == "APPROVED" else "Sanctioned by Higher Authority. Awaiting TPO review.")
        )

        sync_legacy_request_action(request_id, req["request_type"], "AUTHORITY", "APPROVE", remarks, user_id)

        if final_status == "APPROVED":
            create_placement_from_approved_request(req, user_id)

        # Notify student
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            if final_status == "APPROVED":
                create_notification(
                    stu["user_id"],
                    f"FINAL APPROVED: {req['request_type'].replace('_', ' ')}",
                    f"Congratulations! Your request '{req['title']}' has received FINAL APPROVAL (Both TPO & Higher Authority approved).",
                    "REQUEST", "REQUEST", request_id, user_id
                )
            else:
                create_notification(
                    stu["user_id"],
                    f"Authority Sanctioned: {req['request_type'].replace('_', ' ')}",
                    f"Your request '{req['title']}' has been SANCTIONED by Higher Authority and is awaiting TPO review.",
                    "REQUEST", "REQUEST", request_id, user_id
                )

        if final_status != "APPROVED":
            notify_campus_role(
                req.get("student_campus_id"),
                "TPO",
                f"Request Awaiting Review: {req['request_type'].replace('_', ' ')}",
                f"Request '{req['title']}' has been sanctioned by Higher Authority and is awaiting your review.",
                rel_id=request_id,
                created_by=user_id
            )

        return jsonify({
            "success": True,
            "message": "Request successfully sanctioned by Higher Authority." if final_status != "APPROVED" else "Both approvals complete. Request is FINAL APPROVED.",
            "status": status_after
        })

    else:  # REJECT
        status_after = "AUTHORITY_REJECTED"
        final_status = "REJECTED"

        execute_query("""
            UPDATE student_requests
            SET authority_status = 'REJECTED', authority_user_id = %s, authority_action_at = NOW(),
                authority_remarks = %s, status = 'AUTHORITY_REJECTED', final_status = 'REJECTED',
                finalized_at = NOW(), updated_at = NOW()
            WHERE request_id = %s
        """, (user_id, remarks, request_id))

        log_approval_history(
            request_id=request_id,
            action="AUTHORITY_REJECTED",
            actor_role="HIGHER_AUTHORITY",
            actor_user_id=user_id,
            status_before=status_before,
            status_after=status_after,
            remarks=remarks
        )

        sync_legacy_request_action(request_id, req["request_type"], "AUTHORITY", "REJECT", remarks, user_id)

        # Notify student
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            create_notification(
                stu["user_id"],
                f"Rejected by Authority: {req['request_type'].replace('_', ' ')}",
                f"Your request '{req['title']}' was rejected by Higher Authority. Reason: {remarks}",
                "REQUEST", "REQUEST", request_id, user_id
            )

        return jsonify({
            "success": True,
            "message": "Request rejected by Higher Authority.",
            "status": status_after
        })


# ======================================================================
# 4. MONITORING ENDPOINT (READ-ONLY FOR ADMIN, HOD, TUTOR)
# ======================================================================

@requests_bp.route("/api/requests/monitor", methods=["GET"])
@login_required
def api_requests_monitor():
    role = str(session.get("role_name", "")).upper()
    if role not in ("ADMIN", "HOD", "TUTOR", "TPO", "HIGHER_AUTHORITY", "AUTHORITY"):
        return jsonify({"success": False, "message": "Access restricted to monitoring authorities"}), 403

    r_type = request.args.get("type") or request.args.get("request_type")
    status = request.args.get("status")
    search = request.args.get("search", "").strip()

    scope = _request_scope_filter(role, session.get("user_id"))
    if not scope:
        return jsonify({"success": False, "message": "PCE request scope is unavailable"}), 403

    sql = f"""
        SELECT r.*,
               s.enrollment_no, s.first_name, s.last_name, s.cgpa,
               b.branch_name, b.branch_code, c.campus_name,
               u_tpo.username AS tpo_username,
               u_auth.username AS authority_username
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        LEFT JOIN branches b ON s.branch_id = b.branch_id
        LEFT JOIN campuses c ON s.campus_id = c.campus_id
        LEFT JOIN users u_tpo ON r.tpo_user_id = u_tpo.user_id
        LEFT JOIN users u_auth ON r.authority_user_id = u_auth.user_id
        WHERE {scope[0]}
    """
    params = list(scope[1])

    if r_type and r_type.upper() != "ALL":
        sql += " AND r.request_type = %s"
        params.append(r_type.upper())

    if status and status.upper() != "ALL":
        s_upper = status.upper()
        if s_upper == "PENDING":
            sql += " AND r.final_status IN ('HOD_PENDING','AUTHORITY_PENDING','TPO_PENDING')"
        elif s_upper in ("HOD_PENDING", "TPO_PENDING", "AUTHORITY_PENDING", "APPROVED", "REJECTED", "CANCELLED"):
            sql += " AND r.final_status = %s"
            params.append(s_upper)
        elif s_upper == "TPO_REJECTED":
            sql += " AND r.tpo_status = 'REJECTED'"
        elif s_upper == "AUTHORITY_REJECTED":
            sql += " AND r.authority_status = 'REJECTED'"
        else:
            sql += " AND (r.status = %s OR r.final_status = %s)"
            params.extend([s_upper, s_upper])

    if search:
        sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR r.title LIKE %s OR r.company_name LIKE %s)"
        p = f"%{search}%"
        params.extend([p, p, p, p, p])

    sql += " ORDER BY r.submitted_at DESC"
    rows = fetch_all(sql, tuple(params))

    for item in rows:
        item["package_lpa"] = float(item["package_lpa"]) if item.get("package_lpa") else None
        item["student_name"] = f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
        item["submitted_at_formatted"] = item["submitted_at"].strftime("%d %b %Y, %I:%M %p") if item.get("submitted_at") else ""

    return jsonify({"success": True, "data": rows})


# ======================================================================
# 5. SECURE DOCUMENT ACCESS (IDOR PROTECTED)
# ======================================================================

@requests_bp.route("/api/requests/document/<request_id>", methods=["GET"])
@login_required
def api_request_download_document(request_id):
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
    req = fetch_one("""
        SELECT r.*, s.campus_id AS student_campus_id,
               s.branch_id AS student_branch_id, s.course_id AS student_course_id
        FROM student_requests r
        JOIN students s ON s.student_id = r.student_id
        WHERE r.request_id = %s AND s.campus_id = %s
    """, (request_id, campus_id))
    if not req or not req.get("document_path"):
        return "Document not found", 404

    # IDOR check: Student can only access their OWN request document
    role = str(session.get("role_name", "")).upper()
    if role == "STUDENT":
        student = get_current_student()
        if not student or req["student_id"] != student["student_id"]:
            return "Unauthorized access to private document", 403

    # Reviewer/Staff check
    elif role not in ("ADMIN", "TPO", "HIGHER_AUTHORITY", "AUTHORITY", "HOD", "TUTOR"):
        return "Access forbidden", 403
    elif not _request_row_in_scope(role, session.get("user_id"), req):
        return "Document not found or access denied", 404

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    request_upload_root = os.path.realpath(os.path.join(base_dir, "uploads", "requests"))
    full_path = os.path.realpath(os.path.join(base_dir, req["document_path"]))
    try:
        inside_request_root = os.path.commonpath([request_upload_root, full_path]) == request_upload_root
    except ValueError:
        inside_request_root = False

    if not inside_request_root or not os.path.isfile(full_path):
        return "File not found on disk", 404

    directory = os.path.dirname(full_path)
    filename = os.path.basename(full_path)
    return send_from_directory(directory, filename, as_attachment=False)


@requests_bp.route("/api/tpo/requests/<request_id>/noc-certificate/issue", methods=["POST"])
@tpo_required
@atomic_request_workflow
def api_issue_noc_certificate(request_id):
    """Issue one printable NOC certificate for a fully approved PCE request."""
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503

    record = fetch_one("""
        SELECT r.*, s.student_id, s.user_id AS student_user_id,
               s.registration_no, s.first_name, s.last_name,
               s.campus_id AS student_campus_id, s.course_id AS student_course_id,
               s.branch_id AS student_branch_id,
               b.branch_name, c.course_name
        FROM student_requests r
        JOIN students s ON s.student_id = r.student_id
        LEFT JOIN branches b ON b.branch_id = s.branch_id
        LEFT JOIN courses c ON c.course_id = s.course_id
        WHERE r.request_id = %s AND s.campus_id = %s
        FOR UPDATE
    """, (request_id, campus_id))
    if not record or not _request_row_in_scope("TPO", session.get("user_id"), record):
        return jsonify({"success": False, "message": "NOC request not found or access denied."}), 404
    if str(record.get("request_type", "")).upper() != "NOC":
        return jsonify({"success": False, "message": "Only NOC requests can receive an NOC certificate."}), 409
    if not (
        str(record.get("status", "")).upper() == "APPROVED"
        and str(record.get("final_status", "")).upper() == "APPROVED"
        and str(record.get("hod_status", "")).upper() == "APPROVED"
        and str(record.get("authority_status", "")).upper() == "APPROVED"
        and str(record.get("tpo_status", "")).upper() == "APPROVED"
    ):
        return jsonify({"success": False, "message": "All approval stages must be approved before certificate issuance."}), 409

    document_id = _noc_certificate_document_id(request_id)
    if fetch_one("SELECT document_id FROM student_documents WHERE document_id = %s LIMIT 1", (document_id,)):
        return jsonify({"success": False, "message": "A certificate has already been issued for this request."}), 409
    if fetch_one("""
        SELECT history_id FROM request_approval_history
        WHERE request_id = %s AND action = 'NOC_CERTIFICATE_ISSUED' LIMIT 1
    """, (request_id,)):
        return jsonify({"success": False, "message": "A certificate has already been issued for this request."}), 409

    issue_date = date.today().isoformat()
    reference_number = f"NOC-PCE-{date.today():%Y%m%d}-{uuid.UUID(request_id).hex[:12].upper()}"
    try:
        document_html = _noc_certificate_html(record, reference_number, issue_date)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 409

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    certificate_dir = current_app.config.get("NOC_CERTIFICATE_DIR") or os.path.join(base_dir, "uploads", "noc_certificates")
    os.makedirs(certificate_dir, exist_ok=True)
    filename = f"{document_id}.html"
    full_path = os.path.join(certificate_dir, filename)
    relative_path = os.path.relpath(full_path, base_dir).replace(os.sep, "/")
    try:
        # Exclusive create prevents overwriting a prior issue, including an
        # orphaned file left by a process failure during a previous attempt.
        with open(full_path, "x", encoding="utf-8", newline="") as certificate_file:
            certificate_file.write(document_html)
        result = execute_query("""
            INSERT INTO student_documents (
                document_id, student_id, document_type, title, file_path,
                mime_type, description, item_status, version, is_current,
                certificate_type, issuing_organization, issue_date, created_by, uploaded_at
            ) VALUES (
                %s, %s, 'CERTIFICATE', %s, %s,
                'text/html', %s, 'ISSUED', 1, 0,
                'NOC', 'Poornima College of Engineering', %s, %s, NOW()
            )
        """, (
            document_id, record["student_id"], f"NOC Certificate {reference_number}", relative_path,
            f"Request ID: {request_id}; Reference: {reference_number}", issue_date, session["user_id"]
        ))
        if isinstance(result, dict) and result.get("rowcount") != 1:
            raise RuntimeError("NOC certificate document record was not created exactly once.")
        log_approval_history(
            request_id=request_id,
            action="NOC_CERTIFICATE_ISSUED",
            actor_role="TPO",
            actor_user_id=session["user_id"],
            status_before="APPROVED",
            status_after="APPROVED",
            remarks=f"Certificate reference {reference_number}; document {document_id}."
        )
        create_notification(
            record["student_user_id"], "NOC Certificate Issued",
            f"Your approved NOC certificate {reference_number} is available in your request.",
            "REQUEST", "REQUEST", request_id, session["user_id"]
        )
    except Exception:
        # Best-effort cleanup for ordinary failures. A process or connection
        # failure at commit can still leave an orphan; exclusive creation then
        # fails closed and requires administrator reconciliation.
        try:
            os.remove(full_path)
        except OSError:
            pass
        raise

    return jsonify({
        "success": True,
        "message": "NOC certificate issued.",
        "document_id": document_id,
        "reference_number": reference_number,
        "issue_date": issue_date,
        "view_url": f"/api/requests/{request_id}/noc-certificate",
        "download_url": f"/api/requests/{request_id}/noc-certificate?download=1",
    }), 201


@requests_bp.route("/api/requests/<request_id>/noc-certificate", methods=["GET"])
@login_required
def api_view_noc_certificate(request_id):
    """Serve an issued PCE certificate only to its student or scoped staff."""
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
    document_id = _noc_certificate_document_id(request_id)
    record = fetch_one("""
        SELECT d.document_id, d.file_path, d.title, d.mime_type,
               r.request_id, r.student_id,
               s.campus_id AS student_campus_id, s.branch_id AS student_branch_id,
               s.course_id AS student_course_id
        FROM student_documents d
        JOIN students s ON s.student_id = d.student_id
        JOIN student_requests r ON r.student_id = s.student_id AND r.request_id = %s
        WHERE d.document_id = %s AND d.student_id = r.student_id
          AND d.document_type = 'CERTIFICATE' AND d.certificate_type = 'NOC'
          AND s.campus_id = %s AND r.request_type = 'NOC'
          AND r.status = 'APPROVED' AND r.final_status = 'APPROVED'
          AND r.hod_status = 'APPROVED' AND r.authority_status = 'APPROVED'
          AND r.tpo_status = 'APPROVED'
        LIMIT 1
    """, (request_id, document_id, campus_id))
    if not record:
        return jsonify({"success": False, "message": "NOC certificate not found."}), 404

    role = str(session.get("role_name", "")).upper().replace(" ", "_")
    if role == "STUDENT":
        student = get_current_student()
        if not student or student.get("student_id") != record["student_id"]:
            return jsonify({"success": False, "message": "Certificate access denied."}), 403
    elif role in ("ADMIN", "TPO", "HIGHER_AUTHORITY", "AUTHORITY", "HOD", "TUTOR"):
        if not _request_row_in_scope(role, session.get("user_id"), record):
            return jsonify({"success": False, "message": "Certificate not found or access denied."}), 404
    else:
        return jsonify({"success": False, "message": "Access forbidden."}), 403

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    full_path = os.path.abspath(os.path.join(base_dir, record["file_path"]))
    certificate_root = os.path.abspath(current_app.config.get("NOC_CERTIFICATE_DIR") or os.path.join(base_dir, "uploads", "noc_certificates"))
    if os.path.commonpath([certificate_root, full_path]) != certificate_root or not os.path.isfile(full_path):
        return jsonify({"success": False, "message": "NOC certificate file is unavailable."}), 404
    return send_from_directory(
        certificate_root, os.path.basename(full_path),
        mimetype="text/html", as_attachment=request.args.get("download") == "1",
        download_name=os.path.basename(full_path)
    )
