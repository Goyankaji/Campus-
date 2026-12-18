"""Read-only, role-scoped company placement progress views."""
from flask import Blueprint, jsonify, render_template, request, session

from database.db_helper import fetch_all, fetch_one
from routes.pce_scope import pce_user_access, resolve_pce_campus_id

company_progress_bp = Blueprint("company_progress", __name__)

# The membership list is the verified campus-master identity for the business
# definition of Poornima Group. It is intentionally separate from the PCE
# authorization boundary used for the existing company/drive pages.
PG_CAMPUSES = {
    "PCE": ("9bac8d1a-6ac3-4731-b65e-9b91f5c46e48", "Poornima College of Engineering"),
    "PIET": ("74c0a6dd-1123-46eb-b9d0-d70e499f0328", "Poornima Institute of Engineering and Technology"),
    "JIET": ("e8cc2748-1290-4d27-9fc6-120ff214f2b0", "JIET, Jodhpur"),
    "PU": ("c1654379-018b-40f8-b78e-45ce222c816e", "Poornima University"),
}


def resolve_pg_campus_ids():
    """Return verified active PG campus IDs, or None if master identity drifts."""
    codes = tuple(PG_CAMPUSES)
    marks = ",".join(["%s"] * len(codes))
    rows = fetch_all(
        f"SELECT campus_id,campus_code,campus_name,status FROM campuses WHERE campus_code IN ({marks})",
        codes,
    )
    by_code = {}
    for row in rows:
        code = row.get("campus_code")
        if code in PG_CAMPUSES:
            if code in by_code:
                return None
            by_code[code] = row
    if set(by_code) != set(PG_CAMPUSES):
        return None
    for code, (campus_id, campus_name) in PG_CAMPUSES.items():
        row = by_code[code]
        if (row.get("campus_id") != campus_id or row.get("campus_name") != campus_name
                or row.get("status") != "ACTIVE"):
            return None
    return [PG_CAMPUSES[code][0] for code in PG_CAMPUSES]


def _deduplicate_selected_placements(rows):
    """Keep one final row per student/company/drive, preferring JOINED records."""
    status_rank = {"CONFIRMED": 1, "JOINED": 2}
    ordered = sorted(
        rows,
        key=lambda row: (
            status_rank.get(str(row.get("placement_status") or "").upper(), 0),
            str(row.get("placement_recorded_at") or ""),
            str(row.get("placement_id") or ""),
        ),
        reverse=True,
    )
    seen = set()
    result = []
    for row in ordered:
        key = (row.get("student_id"), row.get("company_id"), row.get("drive_id"))
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def _round_verification_for_placement(placement, round_rows):
    """Check every configured round when final per-application results exist."""
    application_id = placement.get("application_id")
    drive_id = placement.get("drive_id")
    if not application_id or not drive_id:
        return "Not Available", False
    if (placement.get("linked_application_student_id") != placement.get("student_id")
            or placement.get("linked_application_drive_id") != drive_id):
        return "Not Available", False

    configured_round_ids = {
        row.get("round_id") for row in round_rows
        if row.get("drive_id") == drive_id and row.get("round_id")
        and str(row.get("round_status") or "").upper() != "CANCELLED"
    }
    if not configured_round_ids:
        return "Not Available", False

    results_by_round = {}
    for row in round_rows:
        if row.get("drive_id") == drive_id and row.get("application_id") == application_id:
            results_by_round.setdefault(row.get("round_id"), []).append(
                str(row.get("result_status") or "").upper()
            )

    final_outcomes = {"PASSED", "FAILED", "ABSENT", "DISQUALIFIED"}
    statuses = []
    for round_id in configured_round_ids:
        values = results_by_round.get(round_id, [])
        # Missing, duplicate, pending, or unknown results are not complete
        # evidence. In that case the verified placement record remains primary.
        if len(values) != 1 or values[0] not in final_outcomes:
            return "Not Available", False
        statuses.append(values[0])
    if all(status == "PASSED" for status in statuses):
        return "Verified", False
    return "Round result conflict", True

def _route_role_allowed(route_role, session_role):
    expected = {"admin": ("ADMIN",), "tpo": ("TPO", "ADMIN"),
                "authority": ("HIGHER_AUTHORITY", "HIGHER AUTHORITY", "AUTHORITY", "ADMIN"),
                "hod": ("HOD", "ADMIN"), "tutor": ("TUTOR", "ADMIN")}.get(route_role, ())
    return session_role in expected


def _scope(role, user_id):
    """Return SQL predicates and bind values for drives and students; fail closed."""
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return None
    if role == "ADMIN":
        return {"drive": "pd.campus_id=%s", "drive_params": [campus_id], "student": "s.campus_id=%s", "student_params": [campus_id], "mentee": None}

    normalized_role = str(role or "").upper().replace(" ", "_")
    if normalized_role == "AUTHORITY":
        normalized_role = "HIGHER_AUTHORITY"
    access = pce_user_access(normalized_role, user_id)
    if not access:
        return None

    user = fetch_one("""
        SELECT u.campus_id, r.role_name FROM users u
        LEFT JOIN roles r ON CAST(r.role_id AS CHAR)=CAST(u.role_id AS CHAR)
        WHERE u.user_id=%s LIMIT 1
    """, (user_id,)) or {}
    actual = str(user.get("role_name") or "").upper()
    expected_role = "HIGHER_AUTHORITY" if normalized_role == "HIGHER_AUTHORITY" else normalized_role
    if actual != expected_role and not (expected_role == "HIGHER_AUTHORITY" and actual in ("HIGHER AUTHORITY", "AUTHORITY")):
        return None
    if role == "TPO":
        return {"drive": "pd.campus_id=%s", "drive_params": [campus_id], "student": "s.campus_id=%s", "student_params": [campus_id], "mentee": None}

    if role in ("HIGHER_AUTHORITY", "HIGHER AUTHORITY", "AUTHORITY"):
        scopes = access.get("assignments", [])
        if not scopes:
            if access.get("global"):
                return {"drive": "pd.campus_id=%s", "drive_params": [campus_id], "student": "s.campus_id=%s", "student_params": [campus_id], "mentee": None}
            return None
        drive_parts, drive_params, student_parts, student_params = [], [], [], []
        for assignment in scopes:
            kind, cid, bid = str(assignment.get("scope_type") or "").upper(), assignment.get("campus_id"), assignment.get("branch_id")
            if kind == "CAMPUS" and cid == campus_id:
                drive_parts.append("pd.campus_id=%s")
                drive_params.append(cid)
                student_parts.append("s.campus_id=%s")
                student_params.append(cid)
            elif kind == "BRANCH" and cid == campus_id and bid:
                course_id = assignment.get("course_id")
                app_course = " AND sx.course_id=%s" if course_id else ""
                placement_course = " AND sx.course_id=%s" if course_id else ""
                eligible_course = " AND ebm.course_id=%s" if course_id else ""
                drive_parts.append("(pd.campus_id=%s AND (EXISTS (SELECT 1 FROM placement_applications ax JOIN students sx ON sx.student_id=ax.student_id WHERE ax.drive_id=pd.drive_id AND sx.campus_id=%s AND sx.branch_id=%s" + app_course + ") OR EXISTS (SELECT 1 FROM placements px JOIN students sx ON sx.student_id=px.student_id WHERE px.drive_id=pd.drive_id AND sx.campus_id=%s AND sx.branch_id=%s" + placement_course + ") OR EXISTS (SELECT 1 FROM drive_eligible_branches eb JOIN branches ebm ON ebm.branch_id=eb.branch_id WHERE eb.drive_id=pd.drive_id AND eb.branch_id=%s" + eligible_course + "))) ")
                drive_params.extend([cid, cid, bid] + ([course_id] if course_id else []) + [cid, bid] + ([course_id] if course_id else []) + [bid] + ([course_id] if course_id else []))
                student_parts.append("(s.campus_id=%s AND s.branch_id=%s" + (" AND s.course_id=%s" if course_id else "") + ")")
                student_params.extend([cid, bid] + ([course_id] if course_id else []))
        if not drive_parts:
            return None
        return {"drive": "(" + " OR ".join(drive_parts) + ")", "drive_params": drive_params,
                "student": "(" + " OR ".join(student_parts) + ")", "student_params": student_params, "mentee": None}

    if role == "HOD":
        from routes.hod import get_hod_scope
        scope = get_hod_scope(user_id)
        if not scope or scope.get("campus_id") != campus_id or not scope.get("branch_id"):
            return None
        cid, bid = scope["campus_id"], scope["branch_id"]
        course_id = scope.get("course_id")
        app_course = " AND sx.course_id=%s" if course_id else ""
        placement_course = " AND sx.course_id=%s" if course_id else ""
        eligible_course = " AND ebm.course_id=%s" if course_id else ""
        return {
            "drive": "pd.campus_id=%s AND (EXISTS (SELECT 1 FROM placement_applications ax JOIN students sx ON sx.student_id=ax.student_id WHERE ax.drive_id=pd.drive_id AND sx.campus_id=%s AND sx.branch_id=%s" + app_course + ") OR EXISTS (SELECT 1 FROM placements px JOIN students sx ON sx.student_id=px.student_id WHERE px.drive_id=pd.drive_id AND sx.campus_id=%s AND sx.branch_id=%s" + placement_course + ") OR EXISTS (SELECT 1 FROM drive_eligible_branches eb JOIN branches ebm ON ebm.branch_id=eb.branch_id WHERE eb.drive_id=pd.drive_id AND eb.branch_id=%s" + eligible_course + "))",
            "drive_params": [cid, cid, bid] + ([course_id] if course_id else []) + [cid, bid] + ([course_id] if course_id else []) + [bid] + ([course_id] if course_id else []),
            "student": "s.campus_id=%s AND s.branch_id=%s" + (" AND s.course_id=%s" if course_id else ""),
            "student_params": [cid, bid] + ([course_id] if course_id else []), "mentee": None}

    if role == "TUTOR":
        from routes.tutor import get_tutor_mentee_ids
        ids = access.get("mentee_ids", [])
        if not ids:
            return {"drive": "1=0", "drive_params": [], "student": "1=0", "student_params": [], "mentee": []}
        marks = ",".join(["%s"] * len(ids))
        return {"drive": f"(pd.campus_id=%s AND (EXISTS (SELECT 1 FROM placement_applications ax JOIN students sx ON sx.student_id=ax.student_id WHERE ax.drive_id=pd.drive_id AND sx.campus_id=%s AND ax.student_id IN ({marks})) OR EXISTS (SELECT 1 FROM placements px JOIN students sx ON sx.student_id=px.student_id WHERE px.drive_id=pd.drive_id AND sx.campus_id=%s AND px.student_id IN ({marks}))))",
                "drive_params": [campus_id,campus_id] + list(ids) + [campus_id] + list(ids), "student": f"s.campus_id=%s AND s.student_id IN ({marks})", "student_params": [campus_id] + list(ids), "mentee": ids}
    return None


def _can_view_company(company_id, scope):
    if not scope:
        return False
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return False
    if scope["drive"] == "1=1" and scope["student"] == "1=1":
        return bool(fetch_one("SELECT company_id FROM companies WHERE company_id=%s LIMIT 1", (company_id,)))
    row = fetch_one(f"""
        SELECT c.company_id FROM companies c
        WHERE c.company_id=%s AND EXISTS (
            SELECT 1 FROM placement_drives pd
            WHERE pd.company_id=c.company_id AND ({scope['drive']})
        ) LIMIT 1
    """, tuple([company_id] + scope["drive_params"]))
    # Tutor/branch views may have direct placements without a drive.
    if row:
        return True
    p = fetch_one(f"""
        SELECT c.company_id FROM companies c
        WHERE c.company_id=%s AND EXISTS (
            SELECT 1 FROM placements p JOIN students s ON s.student_id=p.student_id
            WHERE p.company_id=c.company_id AND ({scope['student']})
              AND (p.drive_id IS NULL OR EXISTS (
                  SELECT 1 FROM placement_drives pce_pd
                  WHERE pce_pd.drive_id=p.drive_id AND pce_pd.campus_id=%s
              ))
        ) LIMIT 1
    """, tuple([company_id] + scope["student_params"] + [campus_id]))
    if p:
        return True
    # Companies created by a PCE-campus user are valid PCE companies before
    # the first drive exists. This applies only to campus-wide scopes; HOD and
    # Tutor access still requires a scoped drive or mentee placement.
    if scope.get("drive") == "pd.campus_id=%s" and scope.get("student") == "s.campus_id=%s":
        created_here = fetch_one("""
            SELECT c.company_id FROM companies c
            JOIN users creator ON creator.user_id=c.created_by
            WHERE c.company_id=%s AND creator.campus_id=%s LIMIT 1
        """, (company_id, campus_id))
        return bool(created_here)
    return False


@company_progress_bp.route("/<role>/company-progress/<company_id>")
def company_progress_page(role, company_id):
    session_role = str(session.get("role_name") or "").upper()
    if not session.get("user_id"):
        return ("Authentication required", 401)
    if not _route_role_allowed(role, session_role):
        return ("Access denied", 403)
    scope = _scope(session_role, session["user_id"])
    if not resolve_pce_campus_id():
        return ("PCE campus scope is unavailable", 503)
    if not _can_view_company(company_id, scope):
        return ("Company not found in your authorized PCE scope", 404)
    return render_template("company_progress.html", role=role, company_id=company_id)


@company_progress_bp.route("/api/company-progress/<role>/<company_id>")
def api_company_progress(role, company_id):
    session_role = str(session.get("role_name") or "").upper()
    if not session.get("user_id"):
        return jsonify({"success": False, "message": "Authentication required"}), 401
    if not _route_role_allowed(role, session_role):
        return jsonify({"success": False, "message": "Access denied"}), 403
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return jsonify({"success": False, "message": "PCE campus scope is unavailable"}), 503
    scope = _scope(session_role, session["user_id"])
    if not _can_view_company(company_id, scope):
        return jsonify({"success": False, "message": "Company not found in your authorized scope"}), 404

    company = fetch_one("SELECT company_id, company_name, company_code, industry, website, location, contact_person, contact_email, status FROM companies WHERE company_id=%s LIMIT 1", (company_id,))
    pg_campus_ids = resolve_pg_campus_ids()
    drive_params = [company_id] + scope["drive_params"]
    drives = fetch_all(f"""
        SELECT pd.drive_id,pd.company_id,pd.campus_id,pd.drive_name,pd.job_role,pd.job_description,
               pd.package_lpa,pd.drive_date,pd.application_deadline,pd.drive_status,
               pd.minimum_cgpa,pd.minimum_backlogs,pd.minimum_tenth_percentage,
               pd.minimum_twelfth_percentage,pd.graduation_year,
               ca.campus_name,ca.campus_code,ca.campus_type
        FROM placement_drives pd
        LEFT JOIN campuses ca ON ca.campus_id=pd.campus_id
        WHERE pd.company_id=%s AND ({scope['drive']})
        ORDER BY pd.drive_date DESC,pd.created_at DESC
    """, tuple(drive_params))
    drive_ids = [d["drive_id"] for d in drives]
    if not drive_ids:
        drive_ids_for_filter = ["__none__"]
    else:
        drive_ids_for_filter = drive_ids
    marks = ",".join(["%s"] * len(drive_ids_for_filter))
    student_cond = scope["student"]
    student_params = scope["student_params"]

    # Read the explicit relationship mappings. An empty relation is not
    # treated as unrestricted: the schema has no explicit "all students"
    # eligibility mode, so eligible-student totals remain unavailable.
    if drive_ids:
        drive_marks = ",".join(["%s"] * len(drive_ids))
        eligible_courses = fetch_all(f"""
            SELECT de_course.drive_id,c.course_id,c.course_name,c.course_code
            FROM drive_eligible_courses de_course JOIN courses c ON c.course_id=de_course.course_id
            WHERE de_course.drive_id IN ({drive_marks}) ORDER BY c.course_name
        """, tuple(drive_ids))
        eligible_branches = fetch_all(f"""
            SELECT deb.drive_id,b.branch_id,b.branch_name,b.branch_code,c.course_name
            FROM drive_eligible_branches deb JOIN branches b ON b.branch_id=deb.branch_id
            LEFT JOIN courses c ON c.course_id=b.course_id
            WHERE deb.drive_id IN ({drive_marks}) ORDER BY b.branch_name
        """, tuple(drive_ids))
        eligible_sessions = fetch_all(f"""
            SELECT deb.drive_id,acs.session_id,acs.session_name,acs.start_date,acs.end_date
            FROM drive_eligible_batches deb JOIN academic_sessions acs ON acs.session_id=deb.session_id
            WHERE deb.drive_id IN ({drive_marks}) ORDER BY acs.start_date
        """, tuple(drive_ids))
    else:
        eligible_courses, eligible_branches, eligible_sessions = [], [], []
    courses_by_drive, branches_by_drive, sessions_by_drive = {}, {}, {}
    for row in eligible_courses:
        courses_by_drive.setdefault(row["drive_id"], []).append(row)
    for row in eligible_branches:
        branches_by_drive.setdefault(row["drive_id"], []).append(row)
    for row in eligible_sessions:
        sessions_by_drive.setdefault(row["drive_id"], []).append(row)

    for d in drives:
        course_rows = courses_by_drive.get(d["drive_id"], [])
        branch_rows = branches_by_drive.get(d["drive_id"], [])
        session_rows = sessions_by_drive.get(d["drive_id"], [])
        criteria = []
        if d.get("minimum_cgpa") is not None:
            criteria.append(f"Minimum CGPA {d['minimum_cgpa']}")
        if d.get("minimum_backlogs") is not None:
            criteria.append(f"Maximum backlogs {d['minimum_backlogs']}")
        if d.get("minimum_tenth_percentage") is not None:
            criteria.append(f"Minimum 10th percentage {d['minimum_tenth_percentage']}%")
        if d.get("minimum_twelfth_percentage") is not None:
            criteria.append(f"Minimum 12th percentage {d['minimum_twelfth_percentage']}%")
        if d.get("graduation_year") is not None:
            criteria.append(f"Graduation year {d['graduation_year']}")
        if d.get("job_description"):
            d["recorded_drive_description"] = str(d["job_description"]).strip()
        else:
            d["recorded_drive_description"] = None
        criteria.append("Eligible courses: " + (", ".join(x["course_name"] for x in course_rows) if course_rows else "Not Recorded"))
        criteria.append("Eligible branches: " + (", ".join(x["branch_code"] or x["branch_name"] for x in branch_rows) if branch_rows else "Not Recorded"))
        criteria.append("Eligible academic sessions: " + (", ".join(x["session_name"] for x in session_rows) if session_rows else "Not Recorded"))
        d.update({
            "eligible_course_names": [x["course_name"] for x in course_rows],
            "eligible_branch_names": [x["branch_code"] or x["branch_name"] for x in branch_rows],
            "eligible_session_names": [x["session_name"] for x in session_rows],
            "eligibility_criteria_text": "; ".join(criteria),
            "eligibility_scope_recorded": bool(course_rows or branch_rows or session_rows),
            "eligible_students": None,
            "eligible_students_pg": None,
            "nominated_pg": None,
            "participated_pg": None,
            "first_round_cleared_pg": None,
            "second_round_cleared_pg": None,
            "pi_hr_appeared_pg": None,
        })

    applications = fetch_all(f"""
        SELECT pa.application_id,pa.drive_id,pa.student_id,pa.application_status
        FROM placement_applications pa JOIN placement_drives pd ON pd.drive_id=pa.drive_id
        JOIN students s ON s.student_id=pa.student_id
        WHERE pd.company_id=%s AND pd.drive_id IN ({marks}) AND ({scope['drive']}) AND ({student_cond})
    """, tuple([company_id] + drive_ids_for_filter + scope["drive_params"] + student_params))
    placements = fetch_all(f"""
        SELECT p.placement_id,p.student_id,p.drive_id,p.application_id,p.company_id,
               COALESCE(p.package_lpa,pd.package_lpa) AS package_lpa,p.placement_type,p.placement_status,p.joining_date,
               p.created_at AS placement_recorded_at,
               s.student_name,s.first_name,s.last_name,s.registration_no,s.enrollment_no,s.campus_id,s.course_id,s.branch_id,
               s.student_batch_session,s.session_id,acs.session_name,
               b.branch_code,b.branch_name,co.course_name,ca.campus_name,ca.campus_code,
               pd.drive_name,pd.job_role,pd.drive_status,
               pa.student_id AS linked_application_student_id,pa.drive_id AS linked_application_drive_id
        FROM placements p JOIN students s ON s.student_id=p.student_id
        LEFT JOIN branches b ON b.branch_id=s.branch_id LEFT JOIN courses co ON co.course_id=s.course_id
        LEFT JOIN campuses ca ON ca.campus_id=s.campus_id
        LEFT JOIN academic_sessions acs ON acs.session_id=s.session_id
        LEFT JOIN placement_drives pd ON pd.drive_id=p.drive_id
        LEFT JOIN placement_applications pa ON pa.application_id=p.application_id
            WHERE p.company_id=%s AND ({student_cond}) AND (p.drive_id IS NULL OR (p.drive_id IN ({marks}) AND EXISTS (SELECT 1 FROM placement_drives pdc WHERE pdc.drive_id=p.drive_id AND pdc.campus_id=%s)))
        ORDER BY CASE UPPER(p.placement_status) WHEN 'JOINED' THEN 2 WHEN 'CONFIRMED' THEN 1 ELSE 0 END DESC,
                 p.created_at DESC,p.placement_id DESC
    """, tuple([company_id] + student_params + drive_ids_for_filter + [campus_id]))
    round_rows = fetch_all(f"""
        SELECT pr.round_id,pr.drive_id,pr.round_number,pr.round_name,pr.status AS round_status,
               arr.application_id,arr.result_status
        FROM placement_rounds pr JOIN placement_drives pd ON pd.drive_id=pr.drive_id
        LEFT JOIN application_round_results arr ON arr.round_id=pr.round_id
        LEFT JOIN placement_applications pa ON pa.application_id=arr.application_id
        LEFT JOIN students s ON s.student_id=pa.student_id
        WHERE pd.company_id=%s AND pd.drive_id IN ({marks}) AND ({scope['drive']})
          AND (arr.application_id IS NULL OR ({student_cond}))
    """, tuple([company_id] + drive_ids_for_filter + scope["drive_params"] + student_params))

    # PG round-clearance aggregates are campus-group scoped and return no
    # student identifiers to the client. Applications link each student to a
    # drive, and both sides are checked against the verified PG campus set.
    if pg_campus_ids and drive_ids:
        pg_campus_marks = ",".join(["%s"] * len(pg_campus_ids))
        pg_round_rows = fetch_all(f"""
            SELECT pr.drive_id,pr.round_number,arr.application_id,pa.student_id,arr.result_status
            FROM placement_rounds pr
            JOIN placement_drives pd ON pd.drive_id=pr.drive_id
            JOIN application_round_results arr ON arr.round_id=pr.round_id
            JOIN placement_applications pa ON pa.application_id=arr.application_id AND pa.drive_id=pd.drive_id
            JOIN students s ON s.student_id=pa.student_id
            WHERE pd.company_id=%s AND pd.drive_id IN ({marks}) AND ({scope['drive']})
              AND s.campus_id IN ({pg_campus_marks})
        """, tuple([company_id] + drive_ids_for_filter + scope["drive_params"] + pg_campus_ids))
    else:
        pg_round_rows = []

    pg_round_progress = {}
    for row in pg_round_rows:
        drive_id = row["drive_id"]
        try:
            round_number = int(row.get("round_number"))
        except (TypeError, ValueError):
            continue
        if round_number not in (1, 2):
            continue
        bucket = pg_round_progress.setdefault(drive_id, {}).setdefault(
            round_number, {"recorded": False, "passed": set()}
        )
        bucket["recorded"] = True
        if str(row.get("result_status") or "").upper() == "PASSED":
            bucket["passed"].add(row["student_id"])

    apps_by_drive = {}
    for a in applications:
        apps_by_drive.setdefault(a["drive_id"], []).append(a)
    placements_by_drive = {}
    for p in placements:
        placements_by_drive.setdefault(p.get("drive_id"), []).append(p)
    rounds_by_drive = {}
    for rr in round_rows:
        if rr["round_id"]:
            key = rr["round_id"]
            bucket = rounds_by_drive.setdefault(key, {"drive_id": rr["drive_id"], "round_number": rr["round_number"], "round_name": rr["round_name"], "result_count": 0, "passed": set(), "rejected": set(), "pending": set()})
            if rr["application_id"]:
                bucket["result_count"] += 1
                st = str(rr.get("result_status") or "").upper()
                if st == "PASSED": bucket["passed"].add(rr["application_id"])
                elif st in ("FAILED", "DISQUALIFIED"): bucket["rejected"].add(rr["application_id"])
                elif st in ("PENDING", "SCHEDULED", "ON_HOLD"): bucket["pending"].add(rr["application_id"])

    selected_statuses = {"CONFIRMED", "JOINED"}
    final_placement_rows = [p for p in placements if str(p.get("placement_status") or "").upper() in selected_statuses]
    round_conflict_count = 0
    round_checked_rows = []
    for p in final_placement_rows:
        p["round_verification"], has_round_conflict = _round_verification_for_placement(p, round_rows)
        if has_round_conflict:
            round_conflict_count += 1
            continue
        round_checked_rows.append(p)
    selection_rows = _deduplicate_selected_placements(round_checked_rows)
    all_app_students = {a["student_id"] for a in applications}
    selected_students = {p["student_id"] for p in selection_rows}
    rejected_students = {a["student_id"] for a in applications if str(a.get("application_status") or "").upper() == "REJECTED"}
    pending_students = {a["student_id"] for a in applications if str(a.get("application_status") or "").upper() in ("APPLIED", "SHORTLISTED") and a["student_id"] not in selected_students and a["student_id"] not in rejected_students}

    drive_stats = []
    for d in drives:
        apps = apps_by_drive.get(d["drive_id"], [])
        ps = [p for p in selection_rows if p.get("drive_id") == d["drive_id"]]
        app_students = {a["student_id"] for a in apps}
        final_students = {p["student_id"] for p in ps}
        rejected = {a["student_id"] for a in apps if str(a.get("application_status") or "").upper() == "REJECTED"}
        pending = {a["student_id"] for a in apps if str(a.get("application_status") or "").upper() in ("APPLIED", "SHORTLISTED") and a["student_id"] not in final_students and a["student_id"] not in rejected}
        d.update({"application_count": len(apps), "unique_applicants": len(app_students), "nominated": None, "participated": None,
                  "selected": len(final_students), "rejected": len(rejected), "pending": len(pending),
                  "selection_percent": round(len(final_students) * 100 / len(app_students), 1) if app_students else None})
        first_result = pg_round_progress.get(d["drive_id"], {}).get(1)
        second_result = pg_round_progress.get(d["drive_id"], {}).get(2)
        d["first_round_cleared_pg"] = len(first_result["passed"]) if first_result and first_result["recorded"] else None
        d["second_round_cleared_pg"] = len(second_result["passed"]) if second_result and second_result["recorded"] else None
        d["eligible_students_pg"] = None
        d["nominated_pg"] = None
        d["participated_pg"] = None
        d["pi_hr_appeared_pg"] = None
        drive_stats.append(d)

    rounds = []
    for v in sorted(rounds_by_drive.values(), key=lambda x: (str(x["drive_id"]), x["round_number"] or 0)):
        outcomes = len(v["passed"] | v["rejected"])
        rounds.append({"drive_id": v["drive_id"], "round_number": v["round_number"], "round_name": v["round_name"],
                       "appearing": None, "passed": len(v["passed"]) if v["result_count"] else None,
                       "rejected": len(v["rejected"]) if v["result_count"] else None,
                       "pending": len(v["pending"]) if v["result_count"] else None,
                       "pass_percent": round(len(v["passed"]) * 100 / outcomes, 1) if outcomes else None})

    drive_filter = request.args.get("drive_id", "").strip()
    branch_filter = request.args.get("branch_id", "").strip()
    course_filter = request.args.get("course_id", "").strip()
    status_filter = request.args.get("status", "").strip().upper()
    chosen = selection_rows
    if drive_filter:
        chosen = [p for p in chosen if str(p.get("drive_id")) == drive_filter]
    if branch_filter:
        chosen = [p for p in chosen if str(p.get("branch_id")) == branch_filter]
    if course_filter:
        chosen = [p for p in chosen if str(p.get("course_id")) == course_filter]
    if status_filter:
        chosen = [p for p in chosen if str(p.get("placement_status") or "").upper() == status_filter]
    for p in chosen:
        p["student_name"] = p.get("student_name") or " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x)
        p["group_name"] = "Poornima Group" if pg_campus_ids and p.get("campus_id") in pg_campus_ids else None
        p["selection_date"] = None  # Placements has no dedicated final-selection date column.
        p.pop("placement_recorded_at", None)
        p.pop("linked_application_student_id", None)
        p.pop("linked_application_drive_id", None)
        p["package_lpa"] = float(p["package_lpa"]) if p.get("package_lpa") is not None else None

    branch_options = fetch_all(f"""SELECT DISTINCT b.branch_id,b.branch_name,b.branch_code FROM branches b JOIN students s ON s.branch_id=b.branch_id JOIN placements p ON p.student_id=s.student_id WHERE p.company_id=%s AND ({student_cond}) AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pce_pd WHERE pce_pd.drive_id=p.drive_id AND pce_pd.campus_id=%s)) ORDER BY b.branch_name""", tuple([company_id] + student_params + [campus_id]))
    course_options = fetch_all(f"""SELECT DISTINCT co.course_id,co.course_name FROM courses co JOIN students s ON s.course_id=co.course_id JOIN placements p ON p.student_id=s.student_id WHERE p.company_id=%s AND ({student_cond}) AND (p.drive_id IS NULL OR EXISTS (SELECT 1 FROM placement_drives pce_pd WHERE pce_pd.drive_id=p.drive_id AND pce_pd.campus_id=%s)) ORDER BY co.course_name""", tuple([company_id] + student_params + [campus_id]))
    # Include explicit mapped options even before a placement exists in that branch/course.
    branch_by_id = {x["branch_id"]: x for x in branch_options}
    for row in eligible_branches:
        branch_by_id[row["branch_id"]] = {"branch_id": row["branch_id"], "branch_name": row["branch_name"], "branch_code": row["branch_code"]}
    course_by_id = {x["course_id"]: x for x in course_options}
    for row in eligible_courses:
        course_by_id[row["course_id"]] = {"course_id": row["course_id"], "course_name": row["course_name"]}
    branch_options = sorted(branch_by_id.values(), key=lambda x: x.get("branch_name") or "")
    course_options = sorted(course_by_id.values(), key=lambda x: x.get("course_name") or "")
    campus_by_id = {}
    for row in drives:
        campus_id = row.get("campus_id")
        if campus_id:
            campus_by_id[campus_id] = {"campus_id": campus_id, "campus_name": row.get("campus_name"), "campus_code": row.get("campus_code")}
    for row in selection_rows:
        campus_id = row.get("campus_id")
        if campus_id:
            campus_by_id[campus_id] = {"campus_id": campus_id, "campus_name": row.get("campus_name"), "campus_code": row.get("campus_code")}

    return jsonify({"success": True, "company": company, "summary": {
        "drive_count": len(drives), "eligible_students": None, "eligible_students_pg": None,
        "unique_applicants": len(all_app_students), "application_count": len(applications),
        "unique_selected": len(selected_students), "rejected_students": len(rejected_students), "pending_students": len(pending_students),
        "nominated": None, "participated": None,
        "selection_percent": round(len(selected_students) * 100 / len(all_app_students), 1) if all_app_students else None,
        "nomination_note": "Not Available: no nomination records or nomination state are stored.",
        "participation_note": "Not Available: no attendance/participation records are stored.",
        "eligibility_note": "Not Available: eligibility mappings are empty and no explicit unrestricted eligibility rule is stored.",
        "group_note": ("Poornima Group membership is verified from the PCE, PIET, JIET (Jodhpur), and PU campus master records. PG-labeled values use only those four campus IDs."
                       if pg_campus_ids else "Not Available: one or more verified Poornima Group campus master records are missing, inactive, duplicated, or mismatched."),
        "pg_eligibility_note": "Not Available: drive course, branch, and academic-session eligibility mappings are not recorded for these drives.",
        "pg_nomination_note": "Not Available: the database has no distinct nomination record/state; applications are not counted as nominations.",
        "pg_participation_note": "Not Available: no attendance or participation records are stored.",
        "pg_round_note": "Round clearances use recorded PASSED results for round numbers 1 and 2 and PG-campus students only.",
        "pg_pi_hr_appearance_note": "Not Available: no PI/HR attendance or appearance field is stored.",
        "selection_round_note": (f"{round_conflict_count} confirmed/joined placement record(s) were excluded because complete recorded round outcomes include a non-passing result."
                                 if round_conflict_count else "Confirmed/joined placement records are listed. Complete round results are checked where available; incomplete or absent round data is marked Not Available."),
    }, "drives": drive_stats, "rounds": rounds, "selected_students": chosen,
        "branches": branch_options, "courses": course_options,
        "campuses": sorted(campus_by_id.values(), key=lambda x: x.get("campus_name") or ""),
        "batches": sorted({p.get("student_batch_session") for p in selection_rows if p.get("student_batch_session")}),
        "academic_sessions": sorted({p.get("session_name") for p in selection_rows if p.get("session_name")}),
        "group_membership_available": bool(pg_campus_ids),
        "pg_campuses": ([{"campus_code": code, "campus_id": campus_id, "campus_name": name}
                         for code, (campus_id, name) in PG_CAMPUSES.items()] if pg_campus_ids else []),
        "round_data_available": bool(round_rows), "selection_date_available": False})
