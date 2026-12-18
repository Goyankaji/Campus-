"""
=========================================================
CAMPUS PLACEMENT MANAGEMENT SYSTEM
HIGHER AUTHORITY PORTAL
ROUTES & CONTROLLER
Poornima College of Engineering
=========================================================
"""

import io
import csv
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
    Response,
)

from database.db_helper import fetch_one, fetch_all, execute_query
from routes.pce_scope import pce_user_access, resolve_pce_campus_id
from routes.requests_workflow import atomic_request_workflow, _request_row_in_scope, _request_scope_filter
from services.pce_excel_source import (
    load_pce_excel_data,
    load_pce_excel_companies,
    load_hod_excel_department_data,
    EXCEL_BRANCH_TO_HOD_CODE,
    extract_numeric_lpa,
)


def _clean_auth_student_name(first_name, last_name=None):
    parts = []
    for part in (first_name, last_name):
        s = str(part).strip() if part is not None else ""
        if s and s.lower() != "none":
            parts.append(s)
    return " ".join(parts)


def _safe_auth_int(value) -> int:
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return 0
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def _authority_mysql_lookup_maps(campus_id):
    """Read-only lookups mapping branch codes, company names, and drive names to MySQL IDs."""
    branch_map = {}
    if campus_id:
        for b in fetch_all(
            "SELECT b.branch_id, b.branch_code, b.branch_name FROM branches b JOIN courses c ON c.course_id=b.course_id WHERE c.campus_id=%s",
            (campus_id,),
        ) or []:
            code = str(b.get("branch_code") or "").strip().upper()
            if code:
                branch_map[code] = b

    company_map = {}
    for c in fetch_all("SELECT company_id, company_name, industry, location, status, website, company_code FROM companies") or []:
        cname = str(c.get("company_name") or "").strip().casefold()
        if cname:
            company_map[cname] = c

    drive_map = {}
    if campus_id:
        for d in fetch_all(
            "SELECT pd.drive_id, pd.drive_name, c.company_name FROM placement_drives pd JOIN companies c ON c.company_id=pd.company_id WHERE pd.campus_id=%s",
            (campus_id,),
        ) or []:
            dname = str(d.get("drive_name") or "").strip().casefold()
            cname = str(d.get("company_name") or "").strip().casefold()
            if dname:
                drive_map[(dname, cname)] = d["drive_id"]
                drive_map.setdefault((dname, ""), d["drive_id"])

    return branch_map, company_map, drive_map


def _authority_excel_overview_payload(campus_id):
    """Build consistent Authority placement overview & branch metrics from Excel."""
    excel_dash = load_pce_excel_data()
    excel_hod = load_hod_excel_department_data(None)
    excel_comp = load_pce_excel_companies()
    branch_map, company_map, _ = _authority_mysql_lookup_maps(campus_id)

    sm = excel_dash.get("student_metrics") or {}
    cm = excel_dash.get("company_metrics") or {}
    dm = excel_dash.get("drive_metrics") or {}
    pm = excel_dash.get("package_metrics") or {}

    total_students = int(sm.get("total_pce_students") or excel_hod.get("total_students") or 0)
    unique_on_campus = int(sm.get("unique_on_campus_students") or excel_hod.get("placed_students") or 0)
    off_campus = int(sm.get("off_campus_students") or excel_hod.get("off_campus_students") or 0)
    total_unique_placed = int(sm.get("total_unique_placed_students") or (unique_on_campus + off_campus))
    unplaced_students = max(0, total_students - total_unique_placed)
    placement_rate = round((unique_on_campus / total_students * 100), 1) if total_students > 0 else 0.0

    branches = []
    for excel_branch, bstats in (excel_hod.get("per_branch") or {}).items():
        bcode = str(bstats.get("branch_code") or EXCEL_BRANCH_TO_HOD_CODE.get(excel_branch, excel_branch)).upper()
        meta = branch_map.get(bcode, {})
        tot = int(bstats.get("total_students") or 0)
        plc = int(bstats.get("placed_students") or 0)
        lpas = [
            float(p["package_lpa"])
            for p in excel_hod.get("on_campus_placements", [])
            if str(p.get("branch_code") or "").upper() == bcode and p.get("package_lpa") is not None
        ]
        branches.append({
            "branch_id": meta.get("branch_id") or bcode,
            "branch_code": bcode,
            "branch_name": meta.get("branch_name") or excel_branch,
            "total_students": tot,
            "eligible_students": tot,
            "registered_students": tot,
            "placed_students": plc,
            "total_offers": int(bstats.get("total_offers") or 0),
            "placement_percentage": float(bstats.get("placement_rate") or 0.0),
            "min_package": round(min(lpas), 2) if lpas else 0.0,
            "avg_package": float(bstats.get("avg_package") or 0.0),
            "max_package": float(bstats.get("max_package") or 0.0),
        })
    branches.sort(key=lambda x: (-x["placed_students"], -x["total_students"], x["branch_code"]))

    on_campus = excel_hod.get("on_campus_placements") or []
    all_lpas = [float(p["package_lpa"]) for p in on_campus if p.get("package_lpa") is not None]
    tier_1 = sum(1 for v in all_lpas if v >= 10.0)
    tier_2 = sum(1 for v in all_lpas if 5.0 <= v < 10.0)
    tier_3 = sum(1 for v in all_lpas if v < 5.0)

    top_recruiters = []
    for rc in (excel_hod.get("top_companies") or [])[:5]:
        cname = rc.get("company_name") or ""
        meta = company_map.get(cname.casefold(), {})
        top_recruiters.append({
            "company_id": meta.get("company_id"),
            "company_name": cname,
            "industry": meta.get("industry") or "Technology",
            "offers_count": int(rc.get("hires_count") or 0),
            "max_package": float(rc.get("max_package") or 0.0),
            "avg_package": float(rc.get("avg_package") or 0.0),
        })

    return {
        "kpis": {
            "total_students": total_students,
            "eligible_students": total_students,
            "registered_students": total_students,
            "placed_students": unique_on_campus,
            "off_campus_students": off_campus,
            "total_unique_placed": total_unique_placed,
            "unplaced_students": unplaced_students,
            "placement_rate": placement_rate,
            "total_offers": int(sm.get("on_campus_selection_records") or excel_hod.get("placement_count") or 0),
            "avg_package": float(pm.get("average_package_lpa") or excel_hod.get("avg_package") or 0.0),
            "max_package": float(pm.get("highest_package_lpa") or excel_hod.get("max_package") or 0.0),
            "min_package": round(min(all_lpas), 2) if all_lpas else 0.0,
            "active_companies": int(cm.get("listed_parent_companies") or len(excel_comp.get("companies") or [])),
            "held_companies": int(cm.get("held_parent_companies") or 0),
            "active_drives": int(dm.get("listed_pending_drives") or 0),
            "held_drives": int(dm.get("held_drives") or 0),
            "total_drives": int(dm.get("total_drive_entries") or 0),
        },
        "branches": branches,
        "tiers": {
            "tier_1": tier_1,
            "tier_2": tier_2,
            "tier_3": tier_3,
        },
        "top_recruiters": top_recruiters,
        "excel_hod": excel_hod,
        "excel_dash": excel_dash,
        "excel_comp": excel_comp,
    }


authority_bp = Blueprint("authority", __name__, url_prefix="")


@authority_bp.before_request
def _enforce_pce_authority_boundary():
    if not session.get("user_id"):
        return None
    role = str(session.get("role_name") or "").upper()
    if role not in ("HIGHER_AUTHORITY", "HIGHER AUTHORITY", "AUTHORITY", "ADMIN"):
        return None
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return (jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503) if request.path.startswith("/api/") else ("PCE campus scope is unavailable", 503)
    access_role = "ADMIN" if role == "ADMIN" else "HIGHER_AUTHORITY"
    if not pce_user_access(access_role, session.get("user_id")):
        return (jsonify({"success": False, "message": "Access is restricted to the PCE placement scope"}), 403) if request.path.startswith("/api/") else ("Access is restricted to the PCE placement scope", 403)
    from flask import g
    g.pce_campus_id = campus_id


# =========================================================
# RBAC DECORATOR & USER CONTEXT
# =========================================================

def authority_required(f):
    """Ensure user is logged in with HIGHER_AUTHORITY or ADMIN role."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Authentication required"}), 401
            flash("Please login to access the Higher Authority portal.", "error")
            return redirect(url_for("index"))

        role_name = str(session.get("role_name", "")).upper()
        if role_name not in ("HIGHER_AUTHORITY", "HIGHER AUTHORITY", "AUTHORITY", "ADMIN"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Access denied. Higher Authority privileges required."}), 403
            flash("Access denied. Higher Authority privileges required.", "error")
            return redirect(url_for("dashboard_redirect"))

        return f(*args, **kwargs)
    return decorated_function


def get_current_authority():
    """Fetch current Higher Authority user details."""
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


# =========================================================
# 1. PAGE ROUTES - DASHBOARD
# =========================================================

@authority_bp.route("/authority/dashboard", methods=["GET"])
@authority_required
def authority_dashboard():
    """Executive Dashboard with institutional KPIs and dual-approval queue."""
    user = get_current_authority()
    return render_template("authority/dashboard.html", user=user)


# =========================================================
# 2. PAGE ROUTES - PLACEMENT MANAGEMENT
# =========================================================

@authority_bp.route("/authority/companies", methods=["GET"])
@authority_required
def authority_companies():
    """Directory of corporate recruiting partners (read-only view)."""
    user = get_current_authority()
    return render_template("authority/companies.html", user=user)


@authority_bp.route("/authority/companies/<company_id>", methods=["GET"])
@authority_required
def authority_company_details(company_id):
    """Company recruitment profile, drives held, and placed alumni."""
    return redirect(f"/authority/company-progress/{company_id}")


@authority_bp.route("/authority/placement-drives", methods=["GET"])
@authority_required
def authority_placement_drives():
    """Campus placement drives directory (read-only monitoring)."""
    user = get_current_authority()
    return render_template("authority/placement_drives.html", user=user)


@authority_bp.route("/authority/placement-drives/<drive_id>", methods=["GET"])
@authority_required
def authority_drive_details(drive_id):
    """Placement drive details, rounds breakdown, and candidate rosters."""
    user = get_current_authority()
    return render_template("authority/drive_details.html", drive_id=drive_id, user=user)


@authority_bp.route("/authority/placement-overview", methods=["GET"])
@authority_required
def authority_placement_overview():
    """Executive placement analytics, branch stats, and tier distributions."""
    user = get_current_authority()
    return render_template("authority/placement_overview.html", user=user)


@authority_bp.route("/authority/placement-pipeline", methods=["GET"])
@authority_required
def authority_placement_pipeline():
    """Recruitment funnel pipeline with conversion and drop-off analytics."""
    user = get_current_authority()
    return render_template("authority/placement_pipeline.html", user=user)


# =========================================================
# 3. PAGE ROUTES - REPORTS
# =========================================================

@authority_bp.route("/authority/reports/branches", methods=["GET"])
@authority_required
def authority_reports_branches():
    """Academic branch-wise placement performance reports."""
    user = get_current_authority()
    return render_template("authority/reports_branches.html", user=user)


@authority_bp.route("/authority/reports/companies", methods=["GET"])
@authority_required
def authority_reports_companies():
    """Corporate recruiter hiring and compensation reports."""
    user = get_current_authority()
    return render_template("authority/reports_companies.html", user=user)


@authority_bp.route("/authority/reports/drives", methods=["GET"])
@authority_required
def authority_reports_drives():
    """Drive-by-drive recruitment yield and selection reports."""
    user = get_current_authority()
    return render_template("authority/reports_drives.html", user=user)


@authority_bp.route("/authority/reports/placements", methods=["GET"])
@authority_required
def authority_reports_placements():
    """Master institutional placements register with print and export."""
    user = get_current_authority()
    return render_template("authority/reports_placements.html", user=user)


# =========================================================
# 4. PAGE ROUTES - REQUESTS & DUAL APPROVAL
# =========================================================

@authority_bp.route("/authority/requests", methods=["GET"])
@authority_required
def authority_requests():
    """Directory of student requests awaiting dual approval."""
    user = get_current_authority()
    initial_type = request.args.get("type", "ALL")
    return render_template("authority/requests.html", user=user, initial_type=initial_type)


@authority_bp.route("/authority/requests/off-campus", methods=["GET"])
@authority_required
def authority_requests_off_campus():
    """Off-Campus placement verification queue."""
    user = get_current_authority()
    return render_template("authority/requests.html", user=user, initial_type="OFF_CAMPUS")


@authority_bp.route("/authority/requests/noc", methods=["GET"])
@authority_required
def authority_requests_noc():
    """Internship No Objection Certificate (NOC) sanction queue."""
    user = get_current_authority()
    return render_template("authority/requests.html", user=user, initial_type="NOC")


@authority_bp.route("/authority/requests/pre-placement", methods=["GET"])
@authority_required
def authority_requests_pre_placement():
    """Pre-Placement Offer (PPO) endorsement queue."""
    user = get_current_authority()
    return render_template("authority/requests.html", user=user, initial_type="PRE_PLACEMENT")


@authority_bp.route("/authority/requests/startup", methods=["GET"])
@authority_required
def authority_requests_startup():
    """Student entrepreneurship / startup recognition queue."""
    user = get_current_authority()
    return render_template("authority/requests.html", user=user, initial_type="STARTUP")


@authority_bp.route("/authority/requests/<request_id>", methods=["GET"])
@authority_required
def authority_request_details(request_id):
    """Detailed candidate dossier and dual-approval decision interface."""
    user = get_current_authority()
    return render_template("authority/request_details.html", request_id=request_id, user=user)


# =========================================================
# 5. PAGE ROUTES - COMMUNICATION & ACCOUNT
# =========================================================

@authority_bp.route("/authority/announcements", methods=["GET"])
@authority_required
def authority_announcements():
    """Institutional directives and placement circulars feed."""
    user = get_current_authority()
    return render_template("authority/announcements.html", user=user)


@authority_bp.route("/authority/notifications", methods=["GET"])
@authority_required
def authority_notifications():
    """Executive notification center."""
    user = get_current_authority()
    return render_template("authority/notifications.html", user=user)


@authority_bp.route("/authority/profile", methods=["GET"])
@authority_required
def authority_profile():
    """Executive profile and institutional credentials."""
    user = get_current_authority()
    return render_template("authority/profile.html", user=user)


@authority_bp.route("/authority/settings", methods=["GET"])
@authority_required
def authority_settings():
    """Theme, alerts, and security preferences."""
    user = get_current_authority()
    return render_template("authority/settings.html", user=user)


# =========================================================
# API ENDPOINTS - DASHBOARD & ANALYTICS
# =========================================================

@authority_bp.route("/api/authority/dashboard-stats", methods=["GET"])
@authority_required
def api_authority_dashboard_stats():
    """Executive dashboard analytics, KPI totals, recent feeds, and 6 Chart.js charts."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        scope = _request_scope_filter("HIGHER_AUTHORITY", session.get("user_id"))
        if not scope:
            return jsonify({"success": False, "message": "PCE request scope is unavailable"}), 403
        # 1. Student Requests Stats (Authoritative 3-level request queue)
        req_counts = fetch_one("""
            SELECT
                COUNT(*) as total_requests,
                COUNT(CASE WHEN authority_status = 'PENDING' AND final_status = 'AUTHORITY_PENDING' AND hod_status = 'APPROVED' THEN 1 END) as pending_authority_reviews,
                COUNT(CASE WHEN final_status IN ('FINAL_APPROVED', 'APPROVED') THEN 1 END) as final_approved,
                COUNT(CASE WHEN authority_status = 'APPROVED' THEN 1 END) as approved_by_authority,
                COUNT(CASE WHEN authority_status = 'REJECTED' OR final_status IN ('REJECTED', 'AUTHORITY_REJECTED') THEN 1 END) as rejected_requests
            FROM student_requests r JOIN students s ON s.student_id=r.student_id
            WHERE s.campus_id=%s
        """, (campus_id,)) or {}

        # 2. Authoritative Excel Institutional Placement Overview
        snap = _authority_excel_overview_payload(campus_id)
        po_kpis = snap["kpis"]
        excel_hod = snap["excel_hod"]
        excel_comp = snap["excel_comp"]

        # 3. Pending Queue (Awaiting Higher Authority Stage 2 action)
        pending_rows = fetch_all("""
            SELECT r.request_id, r.request_type, r.title, r.company_name, r.package_lpa,
                   r.hod_status, r.tpo_status, r.authority_status, r.final_status, r.submitted_at,
                   s.enrollment_no, s.first_name, s.last_name, b.branch_code
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE s.campus_id=%s AND r.authority_status = 'PENDING'
              AND r.final_status = 'AUTHORITY_PENDING' AND r.hod_status = 'APPROVED'
            ORDER BY r.submitted_at ASC
            LIMIT 10
        """, (campus_id,)) or []

        pending_queue = []
        for r in pending_rows:
            pending_queue.append({
                "request_id": r["request_id"],
                "request_type": r["request_type"],
                "title": r.get("title") or "",
                "company_name": r.get("company_name") or "",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "hod_status": r.get("hod_status") or "PENDING",
                "tpo_status": r.get("tpo_status") or "PENDING",
                "authority_status": r.get("authority_status") or "PENDING",
                "final_status": r.get("final_status") or "PENDING",
                "student_name": _clean_auth_student_name(r.get("first_name"), r.get("last_name")),
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "submitted_at_formatted": r["submitted_at"].strftime("%d %b %Y, %I:%M %p") if r.get("submitted_at") else ""
            })

        # 4. Recent Requests
        recent_rows = fetch_all("""
            SELECT r.request_id, r.request_type, r.title, r.company_name,
                   r.hod_status, r.tpo_status, r.authority_status, r.final_status, r.submitted_at,
                   s.enrollment_no, s.first_name, s.last_name
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            WHERE s.campus_id=%s
            ORDER BY r.submitted_at DESC
            LIMIT 10
        """, (campus_id,)) or []

        recent_requests = []
        for r in recent_rows:
            recent_requests.append({
                "request_id": r["request_id"],
                "request_type": r["request_type"],
                "title": r.get("title") or "",
                "company_name": r.get("company_name") or "",
                "hod_status": r.get("hod_status") or "PENDING",
                "tpo_status": r.get("tpo_status") or "PENDING",
                "authority_status": r.get("authority_status") or "PENDING",
                "final_status": r.get("final_status") or "PENDING",
                "student_name": _clean_auth_student_name(r.get("first_name"), r.get("last_name")),
                "enrollment_no": r.get("enrollment_no", ""),
                "submitted_at_formatted": r["submitted_at"].strftime("%d %b %Y, %I:%M %p") if r.get("submitted_at") else ""
            })

        # 5. Recent Placements Feed (from Excel)
        recent_placements = [
            {
                "placement_id": p["placement_id"],
                "student_name": p["student_name"],
                "enrollment_no": p["enrollment_no"],
                "branch_code": p["branch_code"],
                "company_name": p["company_name"],
                "package_lpa": float(p["package_lpa"] or 0.0),
                "date_formatted": p["placed_date_formatted"],
            }
            for p in (excel_hod.get("on_campus_placements") or [])[:5]
        ]

        # 6. Recent Drives Feed (from Excel)
        recent_drives = []
        for comp in (excel_comp.get("companies") or []):
            for dr in (comp.get("drive_entries") or []):
                recent_drives.append({
                    "drive_id": dr.get("drive_id"),
                    "drive_name": dr.get("company_name") or comp.get("company_name"),
                    "job_role": (dr.get("job_profiles") or [{}])[0].get("job_profile") or "—",
                    "company_name": comp.get("company_name"),
                    "package_lpa": None,
                    "package_text": dr.get("package_offered") or "TBD",
                    "drive_date_formatted": dr.get("placement_drive_date") or "TBD",
                    "status": dr.get("status") or "Listed",
                })
        recent_drives.sort(key=lambda x: 0 if x["status"] == "Held" else 1)
        recent_drives = recent_drives[:5]

        # 7. Six Visual Analytics Charts Data:
        type_rows = fetch_all("""
            SELECT r.request_type, COUNT(*) as count
            FROM student_requests r JOIN students s ON s.student_id=r.student_id
            WHERE s.campus_id=%s
            GROUP BY request_type
        """, (campus_id,)) or []
        req_type_counts = {r["request_type"]: r["count"] for r in type_rows}

        chart_req_status = {
            "labels": ["Pending Authority", "Final Approved", "Rejected"],
            "data": [
                int(req_counts.get("pending_authority_reviews", 0) or 0),
                int(req_counts.get("final_approved", 0) or 0),
                int(req_counts.get("rejected_requests", 0) or 0)
            ]
        }

        top_branches = sorted(snap["branches"], key=lambda x: -x["placed_students"])[:8]
        branch_chart = {
            "labels": [b["branch_code"] for b in top_branches],
            "counts": [b["placed_students"] for b in top_branches],
            "avg_packages": [b["avg_package"] for b in top_branches],
        }

        brackets = excel_hod.get("package_brackets") or {}
        top_partners = (excel_hod.get("top_companies") or [])[:6]
        partner_chart = {
            "labels": [r["company_name"] for r in top_partners],
            "counts": [r["hires_count"] for r in top_partners],
        }

        trend_rows = fetch_all("""
            SELECT DATE_FORMAT(submitted_at, '%b %Y') as month_label, COUNT(*) as count
            FROM student_requests r JOIN students s ON s.student_id=r.student_id
            WHERE s.campus_id=%s
            GROUP BY DATE_FORMAT(submitted_at, '%b %Y'), YEAR(submitted_at), MONTH(submitted_at)
            ORDER BY YEAR(submitted_at) ASC, MONTH(submitted_at) ASC
            LIMIT 6
        """, (campus_id,)) or []
        if not trend_rows:
            trend_rows = [{"month_label": "Current Period", "count": req_counts.get("total_requests", 0)}]
        trend_chart = {
            "labels": [r["month_label"] for r in trend_rows],
            "counts": [r["count"] for r in trend_rows]
        }

        return jsonify({
            "success": True,
            "stats": {
                "total_requests": int(req_counts.get("total_requests", 0) or 0),
                "pending_authority_reviews": int(req_counts.get("pending_authority_reviews", 0) or 0),
                "final_approved": int(req_counts.get("final_approved", 0) or 0),
                "approved_by_authority": int(req_counts.get("approved_by_authority", 0) or 0),
                "rejected_requests": int(req_counts.get("rejected_requests", 0) or 0),
            },
            "placement_overview": {
                "placed_students": po_kpis["placed_students"],
                "total_students": po_kpis["total_students"],
                "avg_package": po_kpis["avg_package"],
                "max_package": po_kpis["max_package"],
                "min_package": po_kpis["min_package"],
                "total_companies": po_kpis["active_companies"],
                "active_drives": po_kpis["held_drives"],
                "total_drives": po_kpis["total_drives"],
            },
            "charts": {
                "request_types": {
                    "labels": ["Off-Campus", "NOC", "Pre-Placement", "Startup"],
                    "data": [
                        int(req_type_counts.get("OFF_CAMPUS", 0)),
                        int(req_type_counts.get("NOC", 0)),
                        int(req_type_counts.get("PRE_PLACEMENT", 0)),
                        int(req_type_counts.get("STARTUP", 0))
                    ]
                },
                "request_status": chart_req_status,
                "branch_placements": branch_chart,
                "package_brackets": {
                    "labels": ["< 5 LPA", "5 - 10 LPA", "10 - 15 LPA", "> 15 LPA"],
                    "data": [
                        int(brackets.get("under_5", 0)),
                        int(brackets.get("5_to_10", 0)),
                        int(brackets.get("10_to_15", 0)),
                        int(brackets.get("above_15", 0)),
                    ]
                },
                "partner_hiring": partner_chart,
                "submission_trend": trend_chart
            },
            "pending_queue": pending_queue,
            "recent_requests": recent_requests,
            "recent_placements": recent_placements,
            "recent_drives": recent_drives
        })

    except Exception as e:
        current_app.logger.exception(f"Error in api_authority_dashboard_stats: {e}")
        return jsonify({"success": False, "message": "Failed to load dashboard metrics"}), 500


# =========================================================
# API ENDPOINTS - COMPANIES (STRICT READ-ONLY)
# =========================================================

@authority_bp.route("/api/authority/companies", methods=["GET"])
@authority_required
def api_authority_get_companies():
    """List corporate recruitment partners using authoritative Excel data + MySQL profile IDs."""
    try:
        search = request.args.get("search", "").strip().lower()
        status = request.args.get("status", "").strip().upper()
        campus_id = resolve_pce_campus_id()
        _, company_map, _ = _authority_mysql_lookup_maps(campus_id)
        excel_data = load_pce_excel_companies()

        companies = []
        for comp in (excel_data.get("companies") or []):
            cname = comp.get("company_name") or ""
            meta = company_map.get(cname.casefold())
            if not meta:
                for dr in (comp.get("drive_entries") or []):
                    dname = str(dr.get("company_name") or "").strip().casefold()
                    if dname in company_map:
                        meta = company_map[dname]
                        break
            meta = meta or {}
            comp_status = str(meta.get("status") or ("ACTIVE" if comp.get("is_held") else "ACTIVE")).upper()
            industry = meta.get("industry") or "Technology"
            location = meta.get("location") or "Pan-India"

            if status and status != "ALL" and comp_status != status:
                continue
            if search and not (search in cname.lower() or search in industry.lower() or search in location.lower()):
                continue

            students = comp.get("students") or []
            packages = [float(s["package_lpa"]) for s in students if s.get("package_lpa") is not None]
            total_placed = _safe_auth_int(comp.get("selected_students")) or sum(_safe_auth_int(dr.get("pce_placed")) for dr in (comp.get("drive_entries") or []))
            total_apps = sum(_safe_auth_int((dr.get("round_statistics") or {}).get("students_nomination_received_pg_only")) for dr in (comp.get("drive_entries") or []))
            shortlisted = sum(_safe_auth_int((dr.get("round_statistics") or {}).get("first_round_cleared_pg_only")) for dr in (comp.get("drive_entries") or []))

            companies.append({
                "company_id": meta.get("company_id") or "",
                "company_code": meta.get("company_code") or "",
                "company_name": cname,
                "industry": industry,
                "website": meta.get("website") or "",
                "location": location,
                "status": comp_status,
                "contact_person": "",
                "contact_email": "",
                "total_drives": int(comp.get("drive_count") or len(comp.get("drive_entries") or [])),
                "total_applications": total_apps,
                "total_shortlisted": shortlisted,
                "total_placed": total_placed,
                "max_package": round(max(packages), 2) if packages else 0.0,
                "avg_package": round(sum(packages) / len(packages), 2) if packages else 0.0,
            })

        return jsonify({"success": True, "companies": companies})
    except Exception as e:
        current_app.logger.exception(f"Error fetching authority companies: {e}")
        return jsonify({"success": False, "message": "Failed to load corporate directory"}), 500


@authority_bp.route("/api/authority/companies/<company_id>", methods=["GET"])
@authority_required
def api_authority_get_company_details(company_id):
    """Retrieve full company profile, drives conducted, and placed students."""
    from routes.company_progress import api_company_progress
    return api_company_progress("authority", company_id)
    try:
        comp = fetch_one("""
            SELECT c.*,
                   COUNT(DISTINCT pd.drive_id) AS total_drives,
                   COUNT(DISTINCT p.placement_id) AS total_placed,
                   COALESCE(MAX(p.package_lpa), 0) AS max_package,
                   COALESCE(AVG(p.package_lpa), 0) AS avg_package
            FROM companies c
            LEFT JOIN placement_drives pd ON c.company_id = pd.company_id
            LEFT JOIN placements p ON c.company_id = p.company_id
            WHERE c.company_id = %s
            GROUP BY c.company_id
            LIMIT 1
        """, (company_id,))

        if not comp:
            return jsonify({"success": False, "message": "Company not found"}), 404

        # Drives conducted
        drives_rows = fetch_all("""
            SELECT pd.drive_id, pd.drive_name, pd.job_role, pd.package_lpa, pd.drive_date,
                   pd.drive_status, pd.application_deadline,
                   COUNT(DISTINCT pa.application_id) AS total_applicants,
                   COUNT(DISTINCT CASE WHEN pa.application_status = 'SHORTLISTED' THEN pa.application_id END) AS shortlisted_count,
                   COUNT(DISTINCT p.placement_id) AS placed_count
            FROM placement_drives pd
            LEFT JOIN placement_applications pa ON pd.drive_id = pa.drive_id
            LEFT JOIN placements p ON pd.drive_id = p.drive_id
            WHERE pd.company_id = %s
            GROUP BY pd.drive_id
            ORDER BY pd.drive_date DESC
        """, (company_id,))

        drives = []
        for d in drives_rows:
            drives.append({
                "drive_id": d["drive_id"],
                "drive_name": d["drive_name"],
                "job_role": d.get("job_role") or "General",
                "package_lpa": float(d["package_lpa"]) if d.get("package_lpa") else 0.0,
                "drive_date_formatted": d["drive_date"].strftime("%d %b %Y") if d.get("drive_date") else "TBD",
                "deadline_formatted": d["application_deadline"].strftime("%d %b %Y") if d.get("application_deadline") else "TBD",
                "status": d.get("drive_status", "OPEN"),
                "total_applicants": int(d.get("total_applicants", 0)),
                "shortlisted_count": int(d.get("shortlisted_count", 0)),
                "placed_count": int(d.get("placed_count", 0))
            })

        # Placed candidates
        placed_rows = fetch_all("""
            SELECT p.placement_id, p.package_lpa, p.placement_type, p.created_at,
                   s.enrollment_no, s.first_name, s.last_name, s.cgpa,
                   b.branch_code, b.branch_name,
                   pd.drive_name, pd.job_role
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN placement_drives pd ON p.drive_id = pd.drive_id
            WHERE p.company_id = %s
            ORDER BY p.package_lpa DESC, p.created_at DESC
        """, (company_id,))

        placed_students = []
        for p in placed_rows:
            placed_students.append({
                "placement_id": p["placement_id"],
                "student_name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
                "enrollment_no": p.get("enrollment_no", ""),
                "branch_code": p.get("branch_code", ""),
                "branch_name": p.get("branch_name", ""),
                "cgpa": float(p["cgpa"]) if p.get("cgpa") is not None else None,
                "package_lpa": float(p["package_lpa"]) if p.get("package_lpa") else 0.0,
                "placement_type": p.get("placement_type", "CAMPUS"),
                "drive_name": p.get("drive_name") or "Direct Selection",
                "job_role": p.get("job_role") or "Associate Engineer",
                "date_formatted": p["created_at"].strftime("%d %b %Y") if p.get("created_at") else ""
            })

        return jsonify({
            "success": True,
            "company": {
                "company_id": comp["company_id"],
                "company_code": comp.get("company_code") or "",
                "company_name": comp["company_name"],
                "industry": comp.get("industry") or "General",
                "website": comp.get("website") or "",
                "location": comp.get("location") or "Pan-India",
                "status": comp.get("status") or "ACTIVE",
                "contact_person": comp.get("contact_person") or "",
                "contact_email": comp.get("contact_email") or "",
                "contact_phone": comp.get("contact_phone") or "",
                "total_drives": int(comp.get("total_drives", 0)),
                "total_placed": int(comp.get("total_placed", 0)),
                "max_package": round(float(comp.get("max_package", 0)), 2),
                "avg_package": round(float(comp.get("avg_package", 0)), 2),
            },
            "drives": drives,
            "placed_students": placed_students
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching company details: {e}")
        return jsonify({"success": False, "message": "Failed to load company details"}), 500


# Write-blocking endpoints for Companies (Strict Read-Only Enforcement)
@authority_bp.route("/api/authority/companies", methods=["POST"])
@authority_bp.route("/api/authority/companies/<company_id>", methods=["PUT", "DELETE"])
@authority_required
def api_authority_block_company_write(company_id=None):
    """Enforce read-only constraint for Higher Authority role."""
    return jsonify({
        "success": False,
        "message": "Read-only access: Higher Authority role cannot create, edit, or delete corporate partner records."
    }), 403


# =========================================================
# API ENDPOINTS - PLACEMENT DRIVES (STRICT READ-ONLY)
# =========================================================

def _authority_excel_drives_rows(campus_id, search="", status="", company_id=""):
    _, company_map, drive_map = _authority_mysql_lookup_maps(campus_id)
    excel_comp = load_pce_excel_companies()
    drives = []
    for comp in (excel_comp.get("companies") or []):
        parent_name = comp.get("company_name") or ""
        parent_meta = company_map.get(parent_name.casefold(), {})
        for dr in (comp.get("drive_entries") or []):
            dr_name = dr.get("company_name") or parent_name
            cmeta = company_map.get(dr_name.casefold()) or parent_meta
            cid = cmeta.get("company_id") or ""
            if company_id and cid != company_id:
                continue

            dr_status = str(dr.get("status") or "Listed").strip()
            status_norm = "COMPLETED" if dr_status == "Held" else ("OPEN" if dr_status in ("Listed", "Pending") else dr_status.upper().replace(" ", "_"))
            if status and status != "ALL" and status.upper() not in (status_norm, dr_status.upper()):
                continue

            profiles = dr.get("job_profiles") or []
            role_names = [str(p.get("job_profile") or "").strip() for p in profiles if p.get("job_profile")]
            job_role = ", ".join(role_names) if role_names else "—"

            if search:
                hay = f"{dr_name} {parent_name} {job_role}".lower()
                if search.lower() not in hay:
                    continue

            pkg_lpa = extract_numeric_lpa(dr.get("package_offered"))
            rs = dr.get("round_statistics") or {}
            apps = _safe_auth_int(rs.get("students_nomination_received_pg_only"))
            shortlisted = _safe_auth_int(rs.get("first_round_cleared_pg_only"))
            placed = _safe_auth_int(dr.get("pce_placed"))
            sel_ratio = round((placed / apps * 100), 1) if apps > 0 else 0.0
            did = (
                drive_map.get((dr_name.casefold(), dr_name.casefold()))
                or drive_map.get((dr_name.casefold(), parent_name.casefold()))
                or drive_map.get((dr_name.casefold(), ""))
                or dr.get("drive_id")
            )
            drives.append({
                "drive_id": did,
                "excel_drive_id": dr.get("drive_id"),
                "drive_name": dr_name,
                "company_id": cid,
                "company_name": parent_name,
                "industry": cmeta.get("industry") or "Technology",
                "job_role": job_role,
                "package_lpa": pkg_lpa if pkg_lpa is not None else 0.0,
                "package_text": dr.get("package_offered") or "TBD",
                "work_location": cmeta.get("location") or "Pan-India",
                "minimum_cgpa": None,
                "minimum_backlogs": None,
                "graduation_year": 2027,
                "drive_date_formatted": dr.get("placement_drive_date") or "TBD",
                "deadline_formatted": dr.get("google_form_deadline") or "TBD",
                "drive_status": dr_status,
                "total_applicants": apps,
                "shortlisted_count": shortlisted,
                "rejected_count": max(0, apps - shortlisted) if apps and shortlisted else 0,
                "placed_count": placed,
                "rounds_count": sum(1 for k in ("first_round_cleared_pg_only", "second_round_cleared_pg_only", "students_appeared_pi_hr_pg_only") if rs.get(k) is not None),
                "selection_ratio": sel_ratio,
                "eligibility_criteria": dr.get("eligibility_criteria") or "",
                "eligible_course_branches": dr.get("eligible_course_branches") or "",
                "excel_row": dr.get("excel_row"),
                "serial_no": dr.get("serial_no"),
            })
    drives.sort(key=lambda x: (0 if x["drive_status"] == "Held" else 1, x.get("excel_row") or 9999))
    return drives


@authority_bp.route("/api/authority/placement-drives", methods=["GET"])
@authority_required
def api_authority_get_placement_drives():
    """List Batch 2027 placement drives from the authoritative Excel workbook."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        search = request.args.get("search", "").strip()
        status = request.args.get("status", "").strip().upper()
        company_id = request.args.get("company_id", "").strip()
        drives = _authority_excel_drives_rows(campus_id, search=search, status=status, company_id=company_id)
        return jsonify({"success": True, "drives": drives})
    except Exception as e:
        current_app.logger.exception(f"Error fetching placement drives: {e}")
        return jsonify({"success": False, "message": "Failed to load placement drives"}), 500


@authority_bp.route("/api/authority/placement-drives/<drive_id>", methods=["GET"])
@authority_required
def api_authority_get_drive_details(drive_id):
    """Retrieve full placement drive profile, rounds, and candidate stage rosters."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        if str(drive_id).startswith("excel-"):
            excel_drives = _authority_excel_drives_rows(campus_id)
            match = next((d for d in excel_drives if d.get("excel_drive_id") == drive_id or d.get("drive_id") == drive_id), None)
            if not match:
                return jsonify({"success": False, "message": "Drive not found"}), 404
            excel_comp = load_pce_excel_companies()
            placed_candidates = []
            for comp in (excel_comp.get("companies") or []):
                if (comp.get("company_name") or "").casefold() == (match.get("company_name") or "").casefold():
                    for st in (comp.get("students") or []):
                        placed_candidates.append({
                            "placement_id": f"excel-{st.get('registration_number', '')}",
                            "student_name": st.get("student_name") or "",
                            "enrollment_no": st.get("registration_number") or "",
                            "branch_code": st.get("branch") or "",
                            "package_lpa": float(st["package_lpa"]) if st.get("package_lpa") is not None else 0.0,
                            "date_formatted": match.get("drive_date_formatted") or "Batch 2027",
                        })
                    break
            return jsonify({
                "success": True,
                "drive": {
                    "drive_id": match["drive_id"],
                    "drive_name": match["drive_name"],
                    "company_id": match.get("company_id") or "",
                    "company_name": match["company_name"],
                    "industry": match.get("industry") or "",
                    "website": "",
                    "job_role": match.get("job_role") or "—",
                    "job_description": match.get("eligible_course_branches") or match.get("eligibility_criteria") or "",
                    "package_lpa": float(match.get("package_lpa") or 0.0),
                    "work_location": match.get("work_location") or "Pan-India",
                    "minimum_cgpa": None,
                    "minimum_backlogs": None,
                    "minimum_tenth_percentage": None,
                    "minimum_twelfth_percentage": None,
                    "graduation_year": 2027,
                    "drive_date_formatted": match.get("drive_date_formatted") or "TBD",
                    "deadline_formatted": match.get("deadline_formatted") or "TBD",
                    "drive_status": match.get("drive_status") or "Listed",
                },
                "rounds": [],
                "candidates": [],
                "shortlisted_candidates": [],
                "placed_candidates": placed_candidates,
                "stats": {
                    "total_applicants": int(match.get("total_applicants") or 0),
                    "shortlisted_count": int(match.get("shortlisted_count") or 0),
                    "placed_count": int(match.get("placed_count") or len(placed_candidates)),
                },
            })
        drive = fetch_one("""
            SELECT pd.*, c.company_name, c.industry, c.website, c.location as company_location
            FROM placement_drives pd
            JOIN companies c ON pd.company_id = c.company_id
            WHERE pd.drive_id = %s AND pd.campus_id=%s
            LIMIT 1
        """, (drive_id,campus_id))

        if not drive:
            return jsonify({"success": False, "message": "Drive not found"}), 404

        # Rounds
        rounds_rows = fetch_all("""
            SELECT pr.*,
                   COUNT(CASE WHEN rs.student_id IS NOT NULL THEN arr.result_id END) AS total_evaluated,
                   SUM(CASE WHEN rs.student_id IS NOT NULL AND arr.result_status = 'PASSED' THEN 1 ELSE 0 END) AS passed_count,
                   SUM(CASE WHEN rs.student_id IS NOT NULL AND arr.result_status = 'FAILED' THEN 1 ELSE 0 END) AS failed_count,
                   SUM(CASE WHEN rs.student_id IS NOT NULL AND arr.result_status = 'ON_HOLD' THEN 1 ELSE 0 END) AS hold_count
            FROM placement_rounds pr
            LEFT JOIN application_round_results arr ON pr.round_id = arr.round_id
            LEFT JOIN placement_applications pa ON pa.application_id = arr.application_id AND pa.drive_id = pr.drive_id
            LEFT JOIN students rs ON rs.student_id = pa.student_id AND rs.campus_id = %s
            WHERE pr.drive_id = %s
            GROUP BY pr.round_id
            ORDER BY pr.round_number ASC
        """, (campus_id, drive_id))

        rounds = []
        for r in rounds_rows:
            rounds.append({
                "round_id": r["round_id"],
                "round_number": r["round_number"],
                "round_name": r["round_name"],
                "description": r.get("description") or "",
                "scheduled_at_formatted": r["scheduled_at"].strftime("%d %b %Y, %I:%M %p") if r.get("scheduled_at") else "TBD",
                "status": r.get("status", "SCHEDULED"),
                "total_evaluated": int(r.get("total_evaluated", 0)),
                "passed_count": int(r.get("passed_count") or 0),
                "failed_count": int(r.get("failed_count") or 0),
                "hold_count": int(r.get("hold_count") or 0),
            })

        # Candidates roster (applications with round progression)
        candidates_rows = fetch_all("""
            SELECT pa.application_id, pa.application_status, pa.applied_at,
                   s.student_id, s.enrollment_no, s.first_name, s.last_name, s.cgpa, s.backlogs,
                   s.phone, s.email,
                   b.branch_code, b.branch_name,
                   (
                       SELECT pr.round_name
                       FROM application_round_results arr
                       JOIN placement_rounds pr ON arr.round_id = pr.round_id
                       WHERE arr.application_id = pa.application_id AND pr.drive_id = pa.drive_id
                       ORDER BY pr.round_number DESC
                       LIMIT 1
                   ) AS latest_round_name,
                   (
                       SELECT arr.result_status
                       FROM application_round_results arr
                       JOIN placement_rounds pr ON arr.round_id = pr.round_id
                       WHERE arr.application_id = pa.application_id AND pr.drive_id = pa.drive_id
                       ORDER BY pr.round_number DESC
                       LIMIT 1
                   ) AS latest_round_status,
                   (
                       SELECT arr.score
                       FROM application_round_results arr
                       JOIN placement_rounds pr ON arr.round_id = pr.round_id
                       WHERE arr.application_id = pa.application_id AND pr.drive_id = pa.drive_id
                       ORDER BY pr.round_number DESC
                       LIMIT 1
                   ) AS latest_score
            FROM placement_applications pa
            JOIN students s ON pa.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            WHERE pa.drive_id = %s AND s.campus_id=%s
            ORDER BY pa.applied_at DESC
        """, (drive_id,campus_id))

        candidates = []
        shortlisted_candidates = []
        placed_candidates = []

        # Check if any placed records exist for this drive
        drive_placed_students = fetch_all("""
            SELECT p.placement_id, p.package_lpa, p.created_at,
                   s.student_id, s.enrollment_no, s.first_name, s.last_name,
                   b.branch_code, b.branch_name
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            JOIN placement_drives pd ON pd.drive_id=p.drive_id
            WHERE p.drive_id = %s AND s.campus_id=%s AND pd.campus_id=%s
        """, (drive_id,campus_id,campus_id))

        for p in drive_placed_students:
            placed_candidates.append({
                "placement_id": p["placement_id"],
                "student_name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
                "enrollment_no": p.get("enrollment_no", ""),
                "branch_code": p.get("branch_code", ""),
                "package_lpa": float(p["package_lpa"]) if p.get("package_lpa") else 0.0,
                "date_formatted": p["created_at"].strftime("%d %b %Y") if p.get("created_at") else ""
            })

        for c in candidates_rows:
            cand_obj = {
                "application_id": c["application_id"],
                "student_id": c["student_id"],
                "student_name": f"{c.get('first_name', '')} {c.get('last_name', '')}".strip(),
                "enrollment_no": c.get("enrollment_no", ""),
                "branch_code": c.get("branch_code", ""),
                "branch_name": c.get("branch_name", ""),
                "cgpa": float(c["cgpa"]) if c.get("cgpa") is not None else None,
                "backlogs": c.get("backlogs", 0),
                "phone": c.get("phone", ""),
                "email": c.get("email", ""),
                "application_status": c.get("application_status", "APPLIED"),
                "applied_at_formatted": c["applied_at"].strftime("%d %b %Y, %I:%M %p") if c.get("applied_at") else "",
                "latest_round_name": c.get("latest_round_name") or "Application Submitted",
                "latest_round_status": c.get("latest_round_status") or "PENDING",
                "latest_score": float(c["latest_score"]) if c.get("latest_score") is not None else None
            }
            candidates.append(cand_obj)
            if c.get("application_status") == "SHORTLISTED":
                shortlisted_candidates.append(cand_obj)

        return jsonify({
            "success": True,
            "drive": {
                "drive_id": drive["drive_id"],
                "drive_name": drive["drive_name"],
                "company_id": drive["company_id"],
                "company_name": drive["company_name"],
                "industry": drive.get("industry") or "",
                "website": drive.get("website") or "",
                "job_role": drive.get("job_role") or "Associate Engineer",
                "job_description": drive.get("job_description") or "",
                "package_lpa": float(drive["package_lpa"]) if drive.get("package_lpa") else 0.0,
                "work_location": drive.get("work_location") or "Pan-India",
                "minimum_cgpa": float(drive["minimum_cgpa"]) if drive.get("minimum_cgpa") is not None else None,
                "minimum_backlogs": drive.get("minimum_backlogs", 0),
                "minimum_tenth_percentage": float(drive["minimum_tenth_percentage"]) if drive.get("minimum_tenth_percentage") else None,
                "minimum_twelfth_percentage": float(drive["minimum_twelfth_percentage"]) if drive.get("minimum_twelfth_percentage") else None,
                "graduation_year": drive.get("graduation_year") or 2026,
                "drive_date_formatted": drive["drive_date"].strftime("%d %b %Y") if drive.get("drive_date") else "TBD",
                "deadline_formatted": drive["application_deadline"].strftime("%d %b %Y, %I:%M %p") if drive.get("application_deadline") else "TBD",
                "drive_status": drive.get("drive_status", "OPEN")
            },
            "rounds": rounds,
            "candidates": candidates,
            "shortlisted_candidates": shortlisted_candidates,
            "placed_candidates": placed_candidates,
            "stats": {
                "total_applicants": len(candidates),
                "shortlisted_count": len(shortlisted_candidates),
                "placed_count": len(placed_candidates)
            }
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching drive details: {e}")
        return jsonify({"success": False, "message": "Failed to load drive details"}), 500


# Write-blocking endpoints for Placement Drives (Strict Read-Only Enforcement)
@authority_bp.route("/api/authority/placement-drives", methods=["POST"])
@authority_bp.route("/api/authority/placement-drives/<drive_id>", methods=["PUT", "DELETE"])
@authority_required
def api_authority_block_drive_write(drive_id=None):
    """Enforce read-only constraint for Higher Authority role."""
    return jsonify({
        "success": False,
        "message": "Read-only access: Higher Authority role cannot create, edit, or delete campus placement drives."
    }), 403


# =========================================================
# API ENDPOINTS - PLACEMENT OVERVIEW
# =========================================================

@authority_bp.route("/api/authority/placement-overview", methods=["GET"])
@authority_required
def api_authority_get_placement_overview():
    """Comprehensive institutional placement analytics sourced from the Batch 2027 Excel workbook."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        snap = _authority_excel_overview_payload(campus_id)
        return jsonify({
            "success": True,
            "kpis": snap["kpis"],
            "branches": snap["branches"],
            "tiers": snap["tiers"],
            "top_recruiters": snap["top_recruiters"],
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching placement overview: {e}")
        return jsonify({"success": False, "message": "Failed to load placement overview"}), 500


# =========================================================
# API ENDPOINTS - PLACEMENT PIPELINE (RECRUITMENT FUNNEL)
# =========================================================

@authority_bp.route("/api/authority/placement-pipeline", methods=["GET"])
@authority_required
def api_authority_get_placement_pipeline():
    """Stage-by-stage candidate funnel analytics across drives, branches, and companies."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        drive_id = request.args.get("drive_id", "").strip()
        branch_id = request.args.get("branch_id", "").strip()
        company_id = request.args.get("company_id", "").strip()

        # Build where clause for drive applications
        where_clauses = ["pd.campus_id=%s", "s.campus_id=%s"]
        params = [campus_id,campus_id]

        if drive_id:
            where_clauses.append("pa.drive_id = %s")
            params.append(drive_id)
        if company_id:
            where_clauses.append("pd.company_id = %s")
            params.append(company_id)
        if branch_id:
            where_clauses.append("s.branch_id = %s")
            params.append(branch_id)

        where_sql = " AND ".join(where_clauses)

        # Stage 1: Eligible Students
        elig_sql = "SELECT COUNT(DISTINCT s.student_id) as count FROM students s WHERE s.campus_id=%s AND s.status = 'ACTIVE' AND s.cgpa >= 6.0 AND s.backlogs = 0"
        elig_params = [campus_id]
        if branch_id:
            elig_sql += " AND s.branch_id = %s"
            elig_params.append(branch_id)
        eligible_count = (fetch_one(elig_sql, tuple(elig_params)) or {}).get("count", 0)

        # Stage 2: Applied / Registered
        app_sql = f"""
            SELECT COUNT(DISTINCT pa.application_id) as count
            FROM placement_applications pa
            JOIN placement_drives pd ON pa.drive_id = pd.drive_id
            JOIN students s ON pa.student_id = s.student_id
            WHERE {where_sql}
        """
        applied_count = (fetch_one(app_sql, tuple(params)) or {}).get("count", 0)

        # Stage 3: Assessment / Online Test (Passed Round 1)
        r1_sql = f"""
            SELECT COUNT(DISTINCT pa.application_id) as count
            FROM placement_applications pa
            JOIN placement_drives pd ON pa.drive_id = pd.drive_id
            JOIN students s ON pa.student_id = s.student_id
            JOIN application_round_results arr ON pa.application_id = arr.application_id
            JOIN placement_rounds pr ON arr.round_id = pr.round_id AND pr.drive_id = pa.drive_id AND pr.round_number = 1
            WHERE {where_sql} AND arr.result_status = 'PASSED'
        """
        online_test_passed = (fetch_one(r1_sql, tuple(params)) or {}).get("count", 0)

        # Stage 4: Technical Interview (Passed Round 2)
        r2_sql = f"""
            SELECT COUNT(DISTINCT pa.application_id) as count
            FROM placement_applications pa
            JOIN placement_drives pd ON pa.drive_id = pd.drive_id
            JOIN students s ON pa.student_id = s.student_id
            JOIN application_round_results arr ON pa.application_id = arr.application_id
            JOIN placement_rounds pr ON arr.round_id = pr.round_id AND pr.drive_id = pa.drive_id AND pr.round_number = 2
            WHERE {where_sql} AND arr.result_status = 'PASSED'
        """
        tech_interview_passed = (fetch_one(r2_sql, tuple(params)) or {}).get("count", 0)

        # Stage 5: Final / HR Round (Passed Round 3 or shortlist)
        r3_sql = f"""
            SELECT COUNT(DISTINCT pa.application_id) as count
            FROM placement_applications pa
            JOIN placement_drives pd ON pa.drive_id = pd.drive_id
            JOIN students s ON pa.student_id = s.student_id
            JOIN application_round_results arr ON pa.application_id = arr.application_id
            JOIN placement_rounds pr ON arr.round_id = pr.round_id AND pr.drive_id = pa.drive_id AND pr.round_number >= 3
            WHERE {where_sql} AND arr.result_status = 'PASSED'
        """
        hr_round_passed = (fetch_one(r3_sql, tuple(params)) or {}).get("count", 0)

        # Stage 6: Offered / Placed
        plc_where = ["s.campus_id=%s", "(p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pce_pd WHERE pce_pd.drive_id=p.drive_id AND pce_pd.campus_id=%s))"]
        plc_params = [campus_id,campus_id]
        if drive_id:
            plc_where.append("p.drive_id = %s")
            plc_params.append(drive_id)
        if company_id:
            plc_where.append("p.company_id = %s")
            plc_params.append(company_id)
        if branch_id:
            plc_where.append("s.branch_id = %s")
            plc_params.append(branch_id)
        plc_sql = f"""
            SELECT COUNT(DISTINCT p.placement_id) as count
            FROM placements p
            JOIN students s ON p.student_id = s.student_id
            WHERE {" AND ".join(plc_where)}
        """
        offered_placed = (fetch_one(plc_sql, tuple(plc_params)) or {}).get("count", 0)

        # Construct stages pipeline with conversion and drop-off rates
        raw_stages = [
            {"id": "eligible", "name": "1. Eligible Candidates", "count": int(eligible_count)},
            {"id": "applied", "name": "2. Registered / Applied", "count": int(applied_count)},
            {"id": "assessment", "name": "3. Online Assessment Cleared", "count": int(online_test_passed)},
            {"id": "technical", "name": "4. Technical Interview Cleared", "count": int(tech_interview_passed)},
            {"id": "hr_final", "name": "5. HR / Final Round Cleared", "count": int(hr_round_passed)},
            {"id": "placed", "name": "6. Offers Sanctioned & Placed", "count": int(offered_placed)},
        ]

        stages = []
        prev_count = None
        first_count = raw_stages[1]["count"] if raw_stages[1]["count"] > 0 else raw_stages[0]["count"]

        for idx, stg in enumerate(raw_stages):
            cnt = stg["count"]
            conv_rate = 100.0
            drop_count = 0
            drop_rate = 0.0

            if prev_count is not None and prev_count > 0:
                conv_rate = round((cnt / prev_count) * 100, 1)
                drop_count = max(0, prev_count - cnt)
                drop_rate = round((drop_count / prev_count) * 100, 1)
            elif prev_count == 0:
                conv_rate = 0.0
                drop_rate = 0.0

            retention_rate = round((cnt / first_count) * 100, 1) if first_count > 0 else 0.0

            stages.append({
                "stage_id": stg["id"],
                "stage_name": stg["name"],
                "count": cnt,
                "conversion_rate": conv_rate,
                "drop_count": drop_count,
                "drop_rate": drop_rate,
                "retention_rate": retention_rate
            })
            prev_count = cnt

        # Grouped pipeline by Drive (pre-aggregated per drive to avoid Cartesian blowups)
        drive_funnels_rows = fetch_all("""
            SELECT pd.drive_id, pd.drive_name, c.company_name, pd.job_role,
                   COALESCE(app_agg.applicants, 0) as applicants,
                   COALESCE(app_agg.shortlisted, 0) as shortlisted,
                   COALESCE(plc_agg.placed, 0) as placed
            FROM placement_drives pd
            JOIN companies c ON pd.company_id = c.company_id
            LEFT JOIN (
                SELECT pa.drive_id,
                       COUNT(*) as applicants,
                       SUM(CASE WHEN pa.application_status = 'SHORTLISTED' THEN 1 ELSE 0 END) as shortlisted
                FROM placement_applications pa
                JOIN students sa ON sa.student_id = pa.student_id
                WHERE sa.campus_id = %s
                GROUP BY pa.drive_id
            ) app_agg ON app_agg.drive_id = pd.drive_id
            LEFT JOIN (
                SELECT p.drive_id, COUNT(*) as placed
                FROM placements p
                JOIN students sp ON sp.student_id = p.student_id
                WHERE sp.campus_id = %s AND p.drive_id IS NOT NULL
                GROUP BY p.drive_id
            ) plc_agg ON plc_agg.drive_id = pd.drive_id
            WHERE pd.campus_id = %s
            ORDER BY pd.drive_date DESC
        """, (campus_id, campus_id, campus_id))

        drive_funnels = []
        for df in drive_funnels_rows:
            app_cnt = int(df.get("applicants", 0))
            sh_cnt = int(df.get("shortlisted", 0))
            pl_cnt = int(df.get("placed", 0))
            conv = round((pl_cnt / app_cnt * 100), 1) if app_cnt > 0 else 0.0
            drive_funnels.append({
                "drive_id": df["drive_id"],
                "drive_name": df["drive_name"],
                "company_name": df["company_name"],
                "job_role": df.get("job_role", ""),
                "applicants": app_cnt,
                "shortlisted": sh_cnt,
                "placed": pl_cnt,
                "conversion_rate": conv
            })

        # Options for dropdown filters
        drives_options = fetch_all("SELECT drive_id, drive_name FROM placement_drives WHERE campus_id=%s ORDER BY drive_date DESC", (campus_id,))
        companies_options = fetch_all("SELECT DISTINCT c.company_id,c.company_name FROM companies c JOIN placement_drives pd ON pd.company_id=c.company_id WHERE c.status = 'ACTIVE' AND pd.campus_id=%s ORDER BY c.company_name ASC", (campus_id,))
        branches_options = fetch_all("SELECT b.branch_id,b.branch_code,b.branch_name FROM branches b JOIN courses co ON co.course_id=b.course_id WHERE co.campus_id=%s ORDER BY b.branch_code ASC", (campus_id,))

        return jsonify({
            "success": True,
            "stages": stages,
            "drive_funnels": drive_funnels,
            "options": {
                "drives": drives_options,
                "companies": companies_options,
                "branches": branches_options
            }
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching placement pipeline: {e}")
        return jsonify({"success": False, "message": "Failed to load placement recruitment pipeline"}), 500


# =========================================================
# API ENDPOINTS - REPORTS & CSV EXPORTS
# =========================================================

# 1. Branch Reports
@authority_bp.route("/api/authority/reports/branches", methods=["GET"])
@authority_required
def api_authority_reports_branches():
    """Branch-wise placement performance metrics from Excel."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        snap = _authority_excel_overview_payload(campus_id)
        return jsonify({"success": True, "branches": snap["branches"]})
    except Exception as e:
        current_app.logger.exception(f"Error fetching branch reports: {e}")
        return jsonify({"success": False, "message": "Failed to load branch report"}), 500


@authority_bp.route("/api/authority/reports/branches/export", methods=["GET"])
@authority_required
def api_authority_reports_branches_export():
    """Export Branch Reports to CSV file from Excel."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        rows = _authority_excel_overview_payload(campus_id)["branches"]

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Branch Code", "Branch Name", "Total Students", "Eligible Students",
            "Registered Students", "Placed Students", "Placement %",
            "Min Package (LPA)", "Avg Package (LPA)", "Max Package (LPA)"
        ])

        for r in rows:
            writer.writerow([
                r["branch_code"],
                r["branch_name"],
                r["total_students"],
                r["eligible_students"],
                r["registered_students"],
                r["placed_students"],
                f"{r['placement_percentage']}%",
                f"{float(r['min_package']):.2f}",
                f"{float(r['avg_package']):.2f}",
                f"{float(r['max_package']):.2f}"
            ])

        filename = f"campus_branch_placement_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        current_app.logger.exception(f"Error exporting branch report CSV: {e}")
        return jsonify({"success": False, "message": "Failed to generate CSV export"}), 500


# 2. Company Reports
@authority_bp.route("/api/authority/reports/companies", methods=["GET"])
@authority_required
def api_authority_reports_companies():
    """Corporate recruiter hiring and compensation reports."""
    try:
        payload = api_authority_get_companies().get_json()
        companies = payload.get("companies", []) if payload else []
        return jsonify({"success": True, "companies": companies})
    except Exception as e:
        current_app.logger.exception(f"Error fetching company reports: {e}")
        return jsonify({"success": False, "message": "Failed to load company reports"}), 500


@authority_bp.route("/api/authority/reports/companies/export", methods=["GET"])
@authority_required
def api_authority_reports_companies_export():
    """Export Company Reports to CSV file."""
    try:
        payload = api_authority_reports_companies().get_json()
        scoped_rows = (payload or {}).get("companies", [])
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Company Name", "Industry / Sector", "Location", "Status", "Drives Held", "Total Applications", "Shortlisted", "Selections / Placed", "Avg Package (LPA)", "Highest Package (LPA)"])
        for r in scoped_rows:
            writer.writerow([r["company_name"], r["industry"], r["location"], r["status"], r["total_drives"], r["total_applications"], r["total_shortlisted"], r["total_placed"], f"{float(r['avg_package']):.2f}", f"{float(r['max_package']):.2f}"])
        filename = f"campus_company_placement_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})
        # Retain the legacy implementation below for reference only; the scoped
        # response above is the sole reachable export path.
        rows = fetch_all("""
            SELECT
                c.company_name, c.industry, c.location, c.status,
                COUNT(DISTINCT pd.drive_id) AS total_drives,
                COUNT(DISTINCT pa.application_id) AS total_applications,
                COUNT(DISTINCT CASE WHEN pa.application_status = 'SHORTLISTED' THEN pa.application_id END) AS total_shortlisted,
                COUNT(DISTINCT p.placement_id) AS total_placed,
                COALESCE(AVG(p.package_lpa), 0) AS avg_package,
                COALESCE(MAX(p.package_lpa), 0) AS max_package
            FROM companies c
            LEFT JOIN placement_drives pd ON c.company_id = pd.company_id
            LEFT JOIN placement_applications pa ON pd.drive_id = pa.drive_id
            LEFT JOIN placements p ON c.company_id = p.company_id
            GROUP BY c.company_id, c.company_name, c.industry, c.location, c.status
            ORDER BY total_placed DESC, total_applications DESC
        """)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Company Name", "Industry / Sector", "Location", "Status",
            "Drives Held", "Total Applications", "Shortlisted", "Selections / Placed",
            "Avg Package (LPA)", "Highest Package (LPA)"
        ])

        for r in rows:
            writer.writerow([
                r["company_name"],
                r.get("industry") or "General",
                r.get("location") or "Pan-India",
                r.get("status") or "ACTIVE",
                r["total_drives"],
                r["total_applications"],
                r["total_shortlisted"],
                r["total_placed"],
                f"{float(r['avg_package']):.2f}",
                f"{float(r['max_package']):.2f}"
            ])

        filename = f"campus_company_placement_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        current_app.logger.exception(f"Error exporting company report CSV: {e}")
        return jsonify({"success": False, "message": "Failed to generate CSV export"}), 500


# 3. Drive Reports
@authority_bp.route("/api/authority/reports/drives", methods=["GET"])
@authority_required
def api_authority_reports_drives():
    """Drive-by-drive recruitment yield and selection performance report from Excel."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        drives = _authority_excel_drives_rows(campus_id)
        return jsonify({"success": True, "drives": drives})
    except Exception as e:
        current_app.logger.exception(f"Error fetching drive reports: {e}")
        return jsonify({"success": False, "message": "Failed to load drive report"}), 500


@authority_bp.route("/api/authority/reports/drives/export", methods=["GET"])
@authority_required
def api_authority_reports_drives_export():
    """Export Drive Reports to CSV file from Excel."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        rows = _authority_excel_drives_rows(campus_id)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Drive Title", "Company Name", "Job Role", "Package (LPA)", "Drive Date",
            "Status", "Applicants", "Shortlisted", "Selections / Placed", "Selection Ratio"
        ])

        for r in rows:
            app_cnt = int(r["total_applicants"])
            plc_cnt = int(r["placed_count"])
            sel_ratio = f"{r['selection_ratio']}%"
            writer.writerow([
                r["drive_name"],
                r["company_name"],
                r.get("job_role") or "—",
                r.get("package_text") or (f"{float(r['package_lpa']):.2f}" if r.get("package_lpa") else "TBD"),
                r["drive_date_formatted"],
                r["drive_status"],
                app_cnt,
                r["shortlisted_count"],
                plc_cnt,
                sel_ratio
            ])

        filename = f"campus_placement_drives_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        current_app.logger.exception(f"Error exporting drive report CSV: {e}")
        return jsonify({"success": False, "message": "Failed to generate CSV export"}), 500


# 4. Placement Master Reports
@authority_bp.route("/api/authority/reports/placements", methods=["GET"])
@authority_required
def api_authority_reports_placements():
    """Master institutional placements register sourced from Excel."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        search = request.args.get("search", "").strip().lower()
        branch_code = request.args.get("branch", "").strip().upper()
        min_pkg = request.args.get("min_pkg", "").strip()
        max_pkg = request.args.get("max_pkg", "").strip()

        _, company_map, _ = _authority_mysql_lookup_maps(campus_id)
        excel_hod = load_hod_excel_department_data(None)
        cgpa_rows = fetch_all("SELECT enrollment_no, cgpa, student_id FROM students WHERE campus_id=%s", (campus_id,)) or []
        stu_meta = {str(s.get("enrollment_no") or "").strip().upper(): s for s in cgpa_rows}

        min_v = float(min_pkg) if min_pkg else None
        max_v = float(max_pkg) if max_pkg else None

        placements = []
        for p in (excel_hod.get("placements") or []):
            bcode = str(p.get("branch_code") or "").upper()
            if branch_code and branch_code != "ALL" and bcode != branch_code:
                continue
            pkg = float(p["package_lpa"]) if p.get("package_lpa") is not None else 0.0
            if min_v is not None and pkg < min_v:
                continue
            if max_v is not None and pkg > max_v:
                continue
            if search:
                hay = " ".join([
                    str(p.get("enrollment_no") or ""),
                    str(p.get("student_name") or ""),
                    str(p.get("company_name") or ""),
                    str(p.get("designation") or ""),
                ]).lower()
                if search not in hay:
                    continue

            reg = str(p.get("enrollment_no") or "").upper()
            sm = stu_meta.get(reg, {})
            cname = p.get("company_name") or ""
            cmeta = company_map.get(cname.casefold()) or company_map.get(str(p.get("parent_company") or "").casefold()) or {}
            placements.append({
                "placement_id": p["placement_id"],
                "student_id": sm.get("student_id") or reg,
                "enrollment_no": reg,
                "student_name": p.get("student_name") or "",
                "cgpa": float(sm["cgpa"]) if sm.get("cgpa") is not None else None,
                "branch_code": bcode,
                "branch_name": p.get("branch_name") or "",
                "company_id": cmeta.get("company_id") or "",
                "company_name": cname,
                "job_role": p.get("designation") or "—",
                "drive_name": "Off-Campus" if p.get("placement_type") == "OFF_CAMPUS" else cname,
                "package_lpa": pkg,
                "placement_type": p.get("placement_type") or "ON_CAMPUS",
                "placement_status": "CONFIRMED",
                "date_formatted": p.get("placed_date_formatted") or "",
            })

        return jsonify({"success": True, "placements": placements})
    except Exception as e:
        current_app.logger.exception(f"Error fetching placements report: {e}")
        return jsonify({"success": False, "message": "Failed to load placements report"}), 500


@authority_bp.route("/api/authority/reports/placements/export", methods=["GET"])
@authority_required
def api_authority_reports_placements_export():
    """Export Master Placements Report to CSV file from Excel."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        excel_hod = load_hod_excel_department_data(None)
        cgpa_rows = fetch_all("SELECT enrollment_no, cgpa FROM students WHERE campus_id=%s", (campus_id,)) or []
        cgpa_map = {str(s.get("enrollment_no") or "").strip().upper(): s.get("cgpa") for s in cgpa_rows}

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Enrollment No", "Student Name", "Branch", "CGPA", "Company Name",
            "Job Role", "Package (LPA)", "Placement Type", "Status", "Confirmation Date"
        ])

        for p in (excel_hod.get("placements") or []):
            reg = str(p.get("enrollment_no") or "").upper()
            cg = cgpa_map.get(reg)
            writer.writerow([
                reg,
                p.get("student_name") or "",
                p.get("branch_code") or "",
                f"{float(cg):.2f}" if cg is not None else "",
                p.get("company_name") or "",
                p.get("designation") or "—",
                f"{float(p['package_lpa']):.2f}" if p.get("package_lpa") is not None else "",
                p.get("placement_type") or "ON_CAMPUS",
                "CONFIRMED",
                p.get("placed_date_formatted") or "",
            ])

        filename = f"campus_master_placements_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        current_app.logger.exception(f"Error exporting master placements CSV: {e}")
        return jsonify({"success": False, "message": "Failed to generate CSV export"}), 500


# =========================================================
# API ENDPOINTS - STUDENT REQUESTS & DUAL APPROVAL
# =========================================================

@authority_bp.route("/api/authority/requests", methods=["GET"])
@authority_required
def api_authority_get_requests():
    """Directory of all dual-approval student requests with search & filtering."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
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
                   u_tpo.username AS tpo_username
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN campuses c ON s.campus_id = c.campus_id
            LEFT JOIN users u_tpo ON r.tpo_user_id = u_tpo.user_id
            WHERE {scope[0]}
        """
        params = list(scope[1])

        if r_type and r_type.upper() != "ALL":
            sql += " AND r.request_type = %s"
            params.append(r_type.upper())

        if status and status.upper() != "ALL":
            if status.upper() == "PENDING":
                sql += """ AND (
                    (r.request_type = 'NOC' AND r.hod_status = 'APPROVED' AND r.authority_status = 'PENDING' AND r.final_status = 'AUTHORITY_PENDING')
                    OR
                    (r.request_type != 'NOC' AND r.authority_status = 'PENDING' AND r.final_status = 'PENDING')
                )"""
            elif status.upper() == "APPROVED":
                sql += " AND r.authority_status = 'APPROVED'"
            elif status.upper() == "REJECTED":
                sql += " AND r.authority_status = 'REJECTED'"
            else:
                sql += " AND (r.status = %s OR r.final_status = %s)"
                params.extend([status.upper(), status.upper()])

        if search:
            sql += " AND (s.enrollment_no LIKE %s OR s.first_name LIKE %s OR s.last_name LIKE %s OR r.title LIKE %s OR r.company_name LIKE %s)"
            p = f"%{search}%"
            params.extend([p, p, p, p, p])

        sql += " ORDER BY CASE WHEN r.authority_status = 'PENDING' AND r.final_status = 'PENDING' THEN 0 ELSE 1 END, r.submitted_at DESC"
        rows = fetch_all(sql, tuple(params))

        items = []
        for r in rows:
            items.append({
                "request_id": r["request_id"],
                "request_type": r["request_type"],
                "title": r.get("title") or "",
                "company_name": r.get("company_name") or "",
                "package_lpa": float(r["package_lpa"]) if r.get("package_lpa") else None,
                "tpo_status": r.get("tpo_status", "PENDING"),
                "authority_status": r.get("authority_status", "PENDING"),
                "final_status": r.get("final_status", "PENDING"),
                "student_name": f"{r.get('first_name', '')} {r.get('last_name', '')}".strip(),
                "enrollment_no": r.get("enrollment_no", ""),
                "branch_code": r.get("branch_code", ""),
                "branch_name": r.get("branch_name", ""),
                "cgpa": float(r["cgpa"]) if r.get("cgpa") is not None else None,
                "tpo_username": r.get("tpo_username") or "",
                "submitted_at_formatted": r["submitted_at"].strftime("%d %b %Y, %I:%M %p") if r.get("submitted_at") else "",
                "tpo_action_at_formatted": r["tpo_action_at"].strftime("%d %b %Y, %I:%M %p") if r.get("tpo_action_at") else "",
                "authority_action_at_formatted": r["authority_action_at"].strftime("%d %b %Y, %I:%M %p") if r.get("authority_action_at") else ""
            })

        return jsonify({"success": True, "data": items})
    except Exception as e:
        current_app.logger.exception(f"Error fetching authority requests: {e}")
        return jsonify({"success": False, "message": "Failed to load requests"}), 500


@authority_bp.route("/api/authority/requests/<request_id>", methods=["GET"])
@authority_required
def api_authority_get_request_details(request_id):
    """Retrieve full request dossier, candidate academic profile, and immutable approval history."""
    try:
        campus_id = resolve_pce_campus_id()
        if not campus_id:
            return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
        if not _request_scope_filter("HIGHER_AUTHORITY", session.get("user_id")):
            return jsonify({"success": False, "message": "PCE request scope is unavailable"}), 403
        req_item = fetch_one("""
            SELECT r.*,
                   s.enrollment_no, s.first_name, s.last_name, s.cgpa, s.backlogs,
                   s.phone, s.email as student_email,
                   s.branch_id, s.course_id,
                   b.branch_name, b.branch_code, c.campus_name
            FROM student_requests r
            JOIN students s ON r.student_id = s.student_id
            LEFT JOIN branches b ON s.branch_id = b.branch_id
            LEFT JOIN campuses c ON s.campus_id = c.campus_id
            WHERE r.request_id = %s AND s.campus_id=%s
            LIMIT 1
        """, (request_id,campus_id))

        if not req_item:
            return jsonify({"success": False, "message": "Request not found"}), 404
        scope_req = dict(req_item)
        scope_req.update({
            "student_id": req_item.get("student_id"),
            "student_campus_id": campus_id,
            "student_branch_id": req_item.get("branch_id"),
            "student_course_id": req_item.get("course_id"),
        })
        if not _request_row_in_scope("HIGHER_AUTHORITY", session.get("user_id"), scope_req):
            return jsonify({"success": False, "message": "Request not found"}), 404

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

        student_data = {
            "student_name": _clean_auth_student_name(req_item.get("first_name"), req_item.get("last_name")),
            "enrollment_no": req_item.get("enrollment_no", ""),
            "branch_name": req_item.get("branch_name") or "",
            "branch_code": req_item.get("branch_code") or "",
            "campus_name": req_item.get("campus_name") or "",
            "cgpa": float(req_item["cgpa"]) if req_item.get("cgpa") is not None else None,
            "backlogs": req_item.get("backlogs", 0),
            "phone": req_item.get("phone") or "",
            "email": req_item.get("student_email") or ""
        }

        # Immutable approval history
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

        can_act = (
            req_item.get("hod_status") == "APPROVED"
            and req_item.get("authority_status") == "PENDING"
            and req_item.get("final_status") == "AUTHORITY_PENDING"
        )

        return jsonify({
            "success": True,
            "request": req_data,
            "student": student_data,
            "history": history,
            "can_act": can_act
        })
    except Exception as e:
        current_app.logger.exception(f"Error fetching request dossier: {e}")
        return jsonify({"success": False, "message": "Failed to load request dossier"}), 500


@authority_bp.route("/api/authority/requests/<request_id>/action", methods=["POST"])
@authority_required
@atomic_request_workflow
def api_authority_request_action(request_id):
    """Execute dual-approval action (APPROVE/REJECT) with mandatory remarks on reject."""
    data = request.get_json() or {}
    action = str(data.get("action", "")).upper()
    remarks = str(data.get("remarks", "")).strip()

    if action not in ("APPROVE", "REJECT"):
        return jsonify({"success": False, "message": "Invalid action. Must be APPROVE or REJECT."}), 400

    if action == "REJECT" and not remarks:
        return jsonify({"success": False, "message": "Mandatory remarks are required when rejecting a candidate request."}), 400

    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
    req = fetch_one("""
        SELECT r.*, s.first_name, s.last_name, s.enrollment_no, s.user_id as student_user_id,
               s.campus_id AS student_campus_id, s.branch_id AS student_branch_id,
               s.course_id AS student_course_id
        FROM student_requests r
        JOIN students s ON r.student_id = s.student_id
        WHERE r.request_id = %s AND s.campus_id=%s
        FOR UPDATE
    """, (request_id,campus_id))
    if not req:
        return jsonify({"success": False, "message": "Request not found."}), 404
    if not _request_row_in_scope("HIGHER_AUTHORITY", session.get("user_id"), req):
        return jsonify({"success": False, "message": "Request not found."}), 404

    # --- SPECIAL 3-LEVEL WORKFLOW FOR NOC ---
    if req["request_type"] == "NOC":
        if req.get("hod_status") != "APPROVED":
            return jsonify({
                "success": False,
                "message": "Cannot act on NOC request: Department HOD approval is required first."
            }), 400

        if req.get("authority_status") != "PENDING" or req.get("final_status") not in ("AUTHORITY_PENDING", "PENDING"):
            return jsonify({
                "success": False,
                "message": f"NOC request is not awaiting Authority decision (Current status: {req.get('status')})."
            }), 400
    else:
        if req["final_status"] != "PENDING" or req["authority_status"] != "PENDING":
            return jsonify({
                "success": False,
                "message": f"Request is not awaiting Authority decision (Current status: {req.get('status', 'CLOSED')})."
            }), 400

    user_id = session.get("user_id")
    status_before = req["status"]

    if action == "APPROVE":
        if req["tpo_status"] == "APPROVED":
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
            status_after = "TPO_PENDING"
            final_status = "PENDING"
            execute_query("""
                UPDATE student_requests
                SET authority_status = 'APPROVED', authority_user_id = %s, authority_action_at = NOW(),
                    authority_remarks = %s, status = 'TPO_PENDING', updated_at = NOW()
                WHERE request_id = %s
            """, (user_id, remarks, request_id))

        # Log to immutable history
        hist_id = str(uuid.uuid4())
        execute_query("""
            INSERT INTO request_approval_history (
                history_id, request_id, action, actor_role, actor_user_id,
                status_before, status_after, remarks, created_at
            ) VALUES (%s, %s, 'AUTHORITY_APPROVED', 'HIGHER_AUTHORITY', %s, %s, %s, %s, NOW())
        """, (hist_id, request_id, user_id, status_before, status_after,
              remarks or ("Sanctioned by Higher Authority. Dual Approval Complete." if final_status == "APPROVED" else "Sanctioned by Higher Authority. Awaiting TPO review.")))

        # Create placement record if dual approved
        if final_status == "APPROVED":
            from routes.requests_workflow import create_placement_from_approved_request
            try:
                create_placement_from_approved_request(req, user_id)
            except Exception as ex:
                current_app.logger.warning(f"Auto placement creation error: {ex}")

        # Notify student
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            notif_id = str(uuid.uuid4())
            if final_status == "APPROVED":
                notif_msg = f"Congratulations! Your request '{req['title']}' has received FINAL APPROVAL (Both TPO & Higher Authority sanctioned)."
            else:
                notif_msg = f"Your request '{req['title']}' has been SANCTIONED by Higher Authority and is awaiting TPO verification."
            execute_query("""
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notification_type,
                    related_entity_type, related_entity_id, is_read, created_by, created_at
                ) VALUES (%s, %s, %s, %s, 'REQUEST', 'REQUEST', %s, 0, %s, NOW())
            """, (notif_id, stu["user_id"], f"Authority Decision: {req['request_type']}", notif_msg, request_id, user_id))

        return jsonify({
            "success": True,
            "message": "Both approvals complete! Request is FINAL APPROVED." if final_status == "APPROVED" else "Request sanctioned by Higher Authority.",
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

        hist_id = str(uuid.uuid4())
        execute_query("""
            INSERT INTO request_approval_history (
                history_id, request_id, action, actor_role, actor_user_id,
                status_before, status_after, remarks, created_at
            ) VALUES (%s, %s, 'AUTHORITY_REJECTED', 'HIGHER_AUTHORITY', %s, %s, %s, %s, NOW())
        """, (hist_id, request_id, user_id, status_before, status_after, remarks))

        # Notify student
        stu = fetch_one("SELECT user_id FROM students WHERE student_id = %s", (req["student_id"],))
        if stu:
            notif_id = str(uuid.uuid4())
            execute_query("""
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notification_type,
                    related_entity_type, related_entity_id, is_read, created_by, created_at
                ) VALUES (%s, %s, %s, %s, 'REQUEST', 'REQUEST', %s, 0, %s, NOW())
            """, (notif_id, stu["user_id"], f"Authority Rejection: {req['request_type']}",
                  f"Your request '{req['title']}' was rejected by Higher Authority. Reason: {remarks}", request_id, user_id))

        return jsonify({
            "success": True,
            "message": "Request rejected by Higher Authority.",
            "status": status_after
        })


# =========================================================
# API ENDPOINTS - ANNOUNCEMENTS & NOTIFICATIONS
# =========================================================

@authority_bp.route("/api/authority/announcements", methods=["GET", "POST"])
@authority_required
def api_authority_announcements():
    """List or broadcast institutional directives/announcements."""
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503

    if request.method == "POST":
        data = request.get_json() or {}
        title = data.get("title", "").strip()
        description = data.get("description", "").strip()

        if not title or not description:
            return jsonify({"success": False, "message": "Title and description are required"}), 400

        try:
            ann_id = str(uuid.uuid4())
            user_id = session.get("user_id")
            execute_query("""
                INSERT INTO announcements (
                    announcement_id, campus_id, title, description,
                    status, created_by, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, 'PUBLISHED', %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, (ann_id, campus_id, title, description, user_id))

            return jsonify({"success": True, "message": "Executive directive published successfully"})
        except Exception as e:
            current_app.logger.exception(f"Error publishing announcement: {e}")
            return jsonify({"success": False, "message": "Failed to publish announcement"}), 500

    # GET
    try:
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
                "description": r.get("description") or r.get("content") or "",
                "author_name": r.get("author_name") or "Higher Authority Office",
                "created_at_formatted": r["created_at"].strftime("%d %b %Y, %I:%M %p") if r.get("created_at") else ""
            })

        return jsonify({"success": True, "announcements": announcements})
    except Exception as e:
        current_app.logger.exception(f"Error loading announcements: {e}")
        return jsonify({"success": False, "message": "Failed to load announcements"}), 500


@authority_bp.route("/api/authority/notifications", methods=["GET"])
@authority_required
def api_authority_notifications():
    """Retrieve notifications directed to current Higher Authority user."""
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


@authority_bp.route("/api/authority/notifications/read-all", methods=["POST"])
@authority_required
def api_authority_notifications_read_all():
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


@authority_bp.route("/api/authority/profile", methods=["POST"])
@authority_required
def api_authority_update_profile():
    """Update contact email for current Higher Authority user."""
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
