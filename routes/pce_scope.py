"""Fail-closed helpers for the Main Project's PCE-only placement boundary."""
from database.db_helper import fetch_all, fetch_one

PCE_CAMPUS_ID = "9bac8d1a-6ac3-4731-b65e-9b91f5c46e48"
PCE_CAMPUS_CODE = "PCE"


def resolve_pce_campus_id():
    """Return the verified active PCE campus ID, or None when identity is unsafe."""
    rows = fetch_all(
        "SELECT campus_id, campus_code, campus_name, status FROM campuses WHERE campus_code=%s",
        (PCE_CAMPUS_CODE,),
    )
    if len(rows) != 1:
        return None
    row = rows[0]
    if (row.get("campus_id") != PCE_CAMPUS_ID or row.get("status") != "ACTIVE"
            or row.get("campus_code") != PCE_CAMPUS_CODE
            or row.get("campus_name") != "Poornima College of Engineering"):
        return None
    return PCE_CAMPUS_ID


def pce_user_access(role, user_id):
    """Check staff identity/scope; role-specific query scopes still must be applied."""
    campus_id = resolve_pce_campus_id()
    if not campus_id:
        return None
    role = str(role or "").strip().upper().replace(" ", "_")
    if role == "ADMIN":
        return {"campus_id": campus_id}
    if not user_id:
        return None
    user = fetch_one("""
        SELECT u.campus_id, UPPER(REPLACE(r.role_name, ' ', '_')) AS role_name
        FROM users u JOIN roles r ON CAST(r.role_id AS CHAR)=CAST(u.role_id AS CHAR)
        WHERE u.user_id=%s LIMIT 1
    """, (user_id,)) or {}
    actual = str(user.get("role_name") or "").upper().replace(" ", "_")
    role_aliases = {"HIGHER_AUTHORITY": {"HIGHER_AUTHORITY", "AUTHORITY"}}
    if actual != role and actual not in role_aliases.get(role, set()):
        return None
    if role == "TPO":
        return {"campus_id": campus_id} if user.get("campus_id") == campus_id else None
    if role == "HIGHER_AUTHORITY":
        assignments = fetch_all("""
            SELECT scope_type,campus_id,course_id,branch_id
            FROM user_scope_assignments WHERE user_id=%s
        """, (user_id,))
        if any(str(a.get("scope_type") or "").upper() == "GLOBAL" for a in assignments):
            return {"campus_id": campus_id, "global": True}
        allowed = [a for a in assignments if a.get("campus_id") == campus_id]
        return {"campus_id": campus_id, "assignments": allowed} if allowed else None
    if role == "HOD":
        from routes.hod import get_hod_scope
        scope = get_hod_scope(user_id)
        if not scope or scope.get("campus_id") != campus_id or not scope.get("branch_id"):
            return None
        branch = fetch_one("""
            SELECT b.branch_id FROM branches b JOIN courses c ON c.course_id=b.course_id
            WHERE b.branch_id=%s AND c.campus_id=%s
              AND (%s IS NULL OR c.course_id=%s) LIMIT 1
        """, (scope["branch_id"], campus_id, scope.get("course_id"), scope.get("course_id")))
        return {"campus_id": campus_id, "assignments": [scope]} if branch else None
    if role == "TUTOR":
        if user.get("campus_id") != campus_id:
            return None
        fac = fetch_one(
            """
            SELECT faculty_id
            FROM faculty
            WHERE user_id=%s AND faculty_type='TUTOR' AND campus_id=%s AND status='ACTIVE'
            LIMIT 1
            """,
            (user_id, campus_id),
        )
        if not fac:
            return None
        from routes.tutor import get_tutor_mentee_ids
        ids = get_tutor_mentee_ids(user_id)
        if not ids:
            return {"campus_id": campus_id, "mentee_ids": []}
        marks = ",".join(["%s"] * len(ids))
        rows = fetch_all(f"SELECT student_id FROM students WHERE campus_id=%s AND student_id IN ({marks})", tuple([campus_id] + list(ids)))
        return {"campus_id": campus_id, "mentee_ids": [r["student_id"] for r in rows]}
    return None
