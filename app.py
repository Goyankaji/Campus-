# =========================================================
# CAMPUS PLACEMENT MANAGEMENT SYSTEM
# MAIN FLASK APPLICATION
# POORNIMA COLLEGE OF ENGINEERING
# =========================================================

from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    session,
    redirect,
    url_for,
    make_response,
    flash,
    send_file
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
from decimal import Decimal
from functools import wraps
import os
import re
import sys
import threading
import time
import zlib

from database.db_helper import (
    get_db_connection,
    fetch_one,
    fetch_all,
    test_connection
)

# =========================================================
# 1. FLASK APP
# =========================================================

def _required_session_secret(environ=None):
    """Read the Flask session signing key without a source-code fallback."""
    environ = os.environ if environ is None else environ
    secret = environ.get("CAMPUS_SECRET_KEY")
    if secret and secret.strip():
        return secret

    runtime = str(
        environ.get("FLASK_ENV")
        or environ.get("APP_ENV")
        or environ.get("ENVIRONMENT")
        or ""
    ).strip().lower()
    if runtime in ("production", "prod"):
        raise RuntimeError(
            "CAMPUS_SECRET_KEY is required in production. Configure it as a secret environment variable."
        )
    raise RuntimeError(
        "CAMPUS_SECRET_KEY is required. Configure it in the application environment before startup."
    )

app = Flask(__name__)
app.config["SECRET_KEY"] = _required_session_secret()

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = str(
    os.environ.get("FLASK_ENV") or os.environ.get("APP_ENV")
    or os.environ.get("ENVIRONMENT") or ""
).strip().lower() in {"production", "prod"}

# Login throttling is intentionally process-local: it limits repeated attempts
# without changing the users schema or staff account state. Production should
# also apply an edge/proxy limit when the app runs with multiple workers.
_LOGIN_RATE_LIMIT = 5
_LOGIN_IP_RATE_LIMIT = 25
_LOGIN_RATE_WINDOW_SECONDS = 15 * 60
_LOGIN_FAILURES = {}
_LOGIN_FAILURES_LOCK = threading.Lock()


def _login_rate_key(remote_addr, login_id):
    return (str(remote_addr or "unknown"), str(login_id or "").strip().casefold())


def _login_rate_keys(remote_addr, login_id):
    ip = str(remote_addr or "unknown")
    return (_login_rate_key(ip, login_id), (ip, "*"))


def _login_is_limited(key, now=None):
    now = time.monotonic() if now is None else now
    with _LOGIN_FAILURES_LOCK:
        state = _LOGIN_FAILURES.get(key)
        if not state:
            return False
        failures, blocked_until = state
        if blocked_until > now:
            return True
        failures = [stamp for stamp in failures if now - stamp < _LOGIN_RATE_WINDOW_SECONDS]
        if not failures:
            _LOGIN_FAILURES.pop(key, None)
            return False
        _LOGIN_FAILURES[key] = (failures, 0)
        return False


def _record_login_failure(key, now=None):
    now = time.monotonic() if now is None else now
    with _LOGIN_FAILURES_LOCK:
        # Opportunistically discard stale entries and bound memory usage.
        if len(_LOGIN_FAILURES) > 10000:
            stale_before = now - _LOGIN_RATE_WINDOW_SECONDS
            for old_key, (stamps, blocked_until) in list(_LOGIN_FAILURES.items()):
                if blocked_until <= now and not any(stamp >= stale_before for stamp in stamps):
                    _LOGIN_FAILURES.pop(old_key, None)
        failures, blocked_until = _LOGIN_FAILURES.get(key, ([], 0))
        failures = [stamp for stamp in failures if now - stamp < _LOGIN_RATE_WINDOW_SECONDS]
        failures.append(now)
        _LOGIN_FAILURES[key] = (
            failures,
            now + _LOGIN_RATE_WINDOW_SECONDS
            if len(failures) >= (_LOGIN_IP_RATE_LIMIT if key[1] == "*" else _LOGIN_RATE_LIMIT)
            else 0,
        )


def _clear_login_failures(key):
    with _LOGIN_FAILURES_LOCK:
        _LOGIN_FAILURES.pop(key, None)


def _email_candidate_is_valid(email):
    """Validate email shape while refusing generated local placeholder IDs."""
    normalized = str(email or "").strip()
    domain = normalized.rpartition("@")[2].casefold()
    if not normalized or domain == "local" or domain.endswith(".local"):
        return False
    return bool(re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", normalized))


@app.before_request
def _enforce_student_first_login_password_change():
    if (str(session.get("role_name") or "").strip().upper() != "STUDENT"
            or not session.get("must_change_password")):
        return None
    if request.endpoint in {"index", "login", "logout", "change_password", "static"}:
        return None
    if request.path.startswith("/api/"):
        return jsonify({
            "success": False,
            "message": "Change your password before using the student portal.",
            "code": "PASSWORD_CHANGE_REQUIRED",
        }), 403
    return redirect(url_for("change_password"))


# =========================================================
# 2. LOGIN PAGE
# =========================================================

@app.route("/")
def index():

    if session.get("user_id"):
        return redirect(url_for("dashboard_redirect"))

    return render_template("index.html")


# =========================================================
# 3. LOGIN
# =========================================================

@app.route("/login", methods=["POST"])
def login():

    username = request.form.get(
        "username",
        ""
    ).strip()

    password = request.form.get(
        "password",
        ""
    )

    remember = request.form.get(
        "remember"
    )


    # -----------------------------------------------------
    # Generic failure + per-IP/per-login rate limit
    # -----------------------------------------------------
    failure_message = "Invalid login credentials or account unavailable."
    rate_keys = _login_rate_keys(request.remote_addr, username)
    if not username or not password:
        flash(failure_message, "error")
        return redirect(url_for("index"))
    if any(_login_is_limited(key) for key in rate_keys):
        flash(failure_message, "error")
        return redirect(url_for("index"))

    try:
        user = fetch_one(
            """
            SELECT u.user_id, u.campus_id, u.username, u.email, u.password_hash,
                   u.role_id, u.must_change_password, u.account_status, r.role_name
            FROM users u
            LEFT JOIN roles r ON CAST(r.role_id AS CHAR)=CAST(u.role_id AS CHAR)
            WHERE u.username=%s OR u.email=%s
            LIMIT 1
            """,
            (username, username),
        )
    except Exception:
        app.logger.exception("Login database error")
        flash(failure_message, "error")
        return redirect(url_for("index"))

    if not user or str(user.get("account_status") or "").upper() != "ACTIVE":
        for key in rate_keys:
            _record_login_failure(key)
        flash(failure_message, "error")
        return redirect(url_for("index"))

    role_name = str(user.get("role_name") or "").strip()
    if not role_name:
        role_name = get_role_name(user.get("role_id"))

    if str(role_name or "").strip().upper() == "STUDENT":
        # Students may authenticate only with a manually verified email that
        # matches both account and PCE student profile. PENDING->ACTIVE is the
        # existing Admin attestation after checking the official source.
        try:
            from routes.pce_scope import resolve_pce_campus_id
            campus_id = resolve_pce_campus_id()
            account_email = str(user.get("email") or "").strip()
            if (not campus_id or not _email_candidate_is_valid(account_email)
                    or username.casefold() != account_email.casefold()):
                raise ValueError("Student email is not verified for login.")
            linked_students = fetch_all(
                """
                SELECT student_id, registration_no
                FROM students
                WHERE user_id=%s AND campus_id=%s AND status='ACTIVE'
                  AND UPPER(COALESCE(student_status,''))='ACTIVE'
                  AND LOWER(TRIM(email))=LOWER(TRIM(%s))
                LIMIT 2
                """,
                (user["user_id"], campus_id, account_email),
            )
            if len(linked_students) != 1:
                raise ValueError("Student identity is not verified for login.")
        except Exception:
            for key in rate_keys:
                _record_login_failure(key)
            flash(failure_message, "error")
            return redirect(url_for("index"))

    try:
        password_valid = check_password_hash(user.get("password_hash"), password)
    except Exception:
        password_valid = False
    if not password_valid:
        for key in rate_keys:
            _record_login_failure(key)
        flash(failure_message, "error")
        return redirect(url_for("index"))

    _clear_login_failures(rate_keys[0])


    if not role_name:

        role_name = get_role_name(
            user.get("role_id")
        )


    # =====================================================
    # CREATE SESSION
    # =====================================================

    session.clear()

    session["user_id"] = user["user_id"]

    session["campus_id"] = user["campus_id"]

    session["username"] = user["username"]

    session["email"] = user["email"]

    session["role_id"] = user["role_id"]

    session["role_name"] = role_name

    session["must_change_password"] = bool(
        user.get("must_change_password")
    )


    # -----------------------------------------------------
    # Remember me
    # -----------------------------------------------------

    session.permanent = bool(
        remember
    )


    # =====================================================
    # UPDATE LAST LOGIN
    # =====================================================

    try:

        from database.db_helper import execute_query

        execute_query(
            """
            UPDATE users
            SET last_login_at = CURRENT_TIMESTAMP
            WHERE user_id = %s
            """,
            (user["user_id"],)
        )

    except Exception:

        # Login should not fail only because
        # last_login_at update failed.
        app.logger.exception(
            "Unable to update last_login_at"
        )


    # =====================================================
    # PASSWORD CHANGE REQUIRED
    # =====================================================

    if session["must_change_password"]:

        flash(
            "Please change your password before continuing.",
            "warning"
        )

        return redirect(
            url_for("change_password")
        )


    # =====================================================
    # REDIRECT TO DASHBOARD
    # =====================================================

    return redirect(
        url_for("dashboard_redirect")
    )


# =========================================================
# 4. ROLE NAME HELPER
# =========================================================

def get_role_name(role_id):

    try:

        role = fetch_one(
            """
            SELECT
                role_id,
                role_name
            FROM roles
            WHERE CAST(role_id AS CHAR) = %s
            LIMIT 1
            """,
            (
                str(role_id),
            )
        )

        if role:

            return role.get(
                "role_name"
            )

    except Exception:

        app.logger.exception(
            "Unable to fetch role"
        )


    return None


# =========================================================
# 5. DASHBOARD REDIRECT
# =========================================================

@app.route("/dashboard")
def dashboard_redirect():

    if not session.get("user_id"):

        return redirect(
            url_for("index")
        )


    role = session.get(
        "role_name"
    )


    if not role:

        role = get_role_name(
            session.get("role_id")
        )


    # -----------------------------------------------------
    # Admin
    # -----------------------------------------------------

    if role and role.lower() == "admin":

        return redirect(
            url_for("admin_dashboard")
        )


    # -----------------------------------------------------
    # Student
    # -----------------------------------------------------

    if role and role.lower() == "student":

        return redirect(
            url_for("student_dashboard")
        )


    # -----------------------------------------------------
    # TPO
    # -----------------------------------------------------

    if role and role.lower() == "tpo":

        return redirect(
            url_for("tpo_dashboard")
        )


    # -----------------------------------------------------
    # HOD
    # -----------------------------------------------------

    if role and role.lower() == "hod":

        return redirect(
            url_for("hod_dashboard")
        )


    # -----------------------------------------------------
    # Tutor
    # -----------------------------------------------------

    if role and role.lower() == "tutor":

        return redirect(
            url_for("tutor_dashboard")
        )


    # -----------------------------------------------------
    # Higher Authority
    # -----------------------------------------------------

    if role and role.lower() in (
        "higher authority",
        "higher_authority",
        "authority"
    ):

        return redirect(
            url_for("authority_dashboard")
        )


    flash(
        "Your account role is not configured correctly.",
        "error"
    )

    session.clear()

    return redirect(
        url_for("index")
    )


# =========================================================
# 8. CHANGE PASSWORD
# =========================================================

@app.route(
    "/change-password",
    methods=["GET", "POST"]
)
def change_password():

    # -----------------------------------------------------
    # Login required
    # -----------------------------------------------------

    if not session.get("user_id"):

        return redirect(
            url_for("index")
        )


    # -----------------------------------------------------
    # GET
    # -----------------------------------------------------

    if request.method == "GET":

        return render_template(
            "change_password.html"
        )


    # -----------------------------------------------------
    # POST
    # -----------------------------------------------------

    current_password = request.form.get(
        "current_password",
        ""
    )

    new_password = request.form.get(
        "new_password",
        ""
    )

    confirm_password = request.form.get(
        "confirm_password",
        ""
    )


    # -----------------------------------------------------
    # Validation
    # -----------------------------------------------------

    if not current_password:

        flash(
            "Please enter your current password.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if not new_password:

        flash(
            "Please enter a new password.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if new_password != confirm_password:

        flash(
            "New password and confirm password do not match.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    # -----------------------------------------------------
    # Password requirements
    # -----------------------------------------------------

    if len(new_password) < 8:

        flash(
            "Password must contain at least 8 characters.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if not any(
        char.isupper()
        for char in new_password
    ):

        flash(
            "Password must contain at least one uppercase letter.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if not any(
        char.islower()
        for char in new_password
    ):

        flash(
            "Password must contain at least one lowercase letter.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if not any(
        char.isdigit()
        for char in new_password
    ):

        flash(
            "Password must contain at least one number.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if not any(
        not char.isalnum()
        for char in new_password
    ):

        flash(
            "Password must contain at least one special character.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    # -----------------------------------------------------
    # Get current user
    # -----------------------------------------------------

    user = fetch_one(
        """
        SELECT u.user_id, u.password_hash, r.role_name,
               s.registration_no
        FROM users u
        LEFT JOIN roles r ON CAST(r.role_id AS CHAR)=CAST(u.role_id AS CHAR)
        LEFT JOIN students s ON s.user_id=u.user_id
        WHERE u.user_id = %s
        LIMIT 1
        """,
        (
            session["user_id"],
        )
    )


    if not user:

        session.clear()

        flash(
            "User account could not be found.",
            "error"
        )

        return redirect(
            url_for("index")
        )


    # -----------------------------------------------------
    # Verify old password
    # -----------------------------------------------------

    if not check_password_hash(
        user["password_hash"],
        current_password
    ):

        flash(
            "Current password is incorrect.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    if str(user.get("role_name") or "").strip().upper() == "STUDENT":
        registration_no = str(user.get("registration_no") or "").strip()
        if not registration_no:
            flash("Student account could not be verified.", "error")
            return redirect(url_for("change_password"))
        if new_password == current_password:
            flash("Choose a password different from your current password.", "error")
            return redirect(url_for("change_password"))
        if new_password.strip().casefold() == registration_no.casefold():
            flash("The registration number cannot be used as the new password.", "error")
            return redirect(url_for("change_password"))


    # -----------------------------------------------------
    # Generate new hash
    # -----------------------------------------------------

    from werkzeug.security import generate_password_hash

    new_password_hash = generate_password_hash(
        new_password
    )


    # -----------------------------------------------------
    # Update database
    # -----------------------------------------------------

    try:

        from database.db_helper import execute_query

        execute_query(
            """
            UPDATE users
            SET
                password_hash = %s,
                must_change_password = 0,
                updated_by = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s
            """,
            (
                new_password_hash,
                session["user_id"],
                session["user_id"]
            )
        )

    except Exception:

        app.logger.exception(
            "Password update failed"
        )

        flash(
            "Unable to update password. Please try again.",
            "error"
        )

        return redirect(
            url_for("change_password")
        )


    # -----------------------------------------------------
    # Success
    # -----------------------------------------------------

    session["must_change_password"] = False


    flash(
        "Password changed successfully.",
        "success"
    )


    # -----------------------------------------------------
    # Admin dashboard
    # -----------------------------------------------------

    if (
        session.get("role_name")
        and
        session["role_name"].lower() == "admin"
    ):

        return redirect(
            url_for("admin_dashboard")
        )


    return redirect(
        url_for("dashboard_redirect")
    )


# =========================================================
# 9. LOGOUT
# =========================================================

@app.route("/logout")
def logout():

    session.clear()

    flash(
        "You have been logged out successfully.",
        "success"
    )

    return redirect(
        url_for("index")
    )


# =========================================================
# 10. DATABASE TEST
# =========================================================

@app.route("/db-test")
def db_test():

    try:

        if test_connection():

            return {
                "success": True,
                "message": "MySQL connection successful"
            }


        return {
            "success": False,
            "message": "MySQL connection failed"
        }, 500


    except Exception as e:

        return {
            "success": False,
            "message": str(e)
        }, 500


# =========================================================
# 11. FUTURE PORTALS
# =========================================================






# Higher Authority portal routes are managed in routes.authority (authority_bp)


@app.route("/admin/requests")
def admin_requests():
    if not session.get("user_id"):
        return redirect(url_for("index"))
    role_name = str(session.get("role_name", "")).upper()
    if role_name != "ADMIN":
        flash("Access denied. Admin privileges required.", "error")
        return redirect(url_for("dashboard_redirect"))
    return render_template("admin/student_requests.html")


# HOD portal routes are managed in routes.hod (hod_bp)


# Tutor portal routes are managed in routes.tutor (tutor_bp)


# =========================================================
# 12. ERROR HANDLERS
# =========================================================

@app.errorhandler(404)
def page_not_found(error):

    return """
    <h1>404 - Page Not Found</h1>
    """, 404


@app.errorhandler(500)
def internal_server_error(error):

    app.logger.exception(
        "Internal server error"
    )

    return """
    <h1>500 - Internal Server Error</h1>
    <p>Please check the Flask terminal.</p>
    """, 500


# =========================================================
# 7. REGISTER BLUEPRINTS
# =========================================================

from routes.admin import admin_bp
from routes.student import student_bp
from routes.requests_workflow import requests_bp
from routes.tpo import tpo_bp
from routes.authority import authority_bp
from routes.hod import hod_bp
from routes.tutor import tutor_bp
from routes.company_progress import company_progress_bp
from routes.mentor_assignments import mentor_assignments_bp

app.register_blueprint(admin_bp)
app.register_blueprint(student_bp)
app.register_blueprint(requests_bp)
app.register_blueprint(tpo_bp)
app.register_blueprint(authority_bp)
app.register_blueprint(hod_bp)
app.register_blueprint(tutor_bp)
app.register_blueprint(company_progress_bp)
app.register_blueprint(mentor_assignments_bp)

# Maintain backwards compatibility for url_for without blueprint prefix
for rule in list(app.url_map.iter_rules()):
    for prefix in ("admin.", "student.", "requests_workflow.", "tpo.", "authority.", "hod.", "tutor."):
        if rule.endpoint.startswith(prefix):
            unprefixed = rule.endpoint[len(prefix):]
            app.view_functions[unprefixed] = app.view_functions[rule.endpoint]
            app.url_map._rules_by_endpoint.setdefault(unprefixed, []).extend(
                app.url_map._rules_by_endpoint[rule.endpoint]
            )


# =========================================================
# RESPONSE COMPRESSION & EXCEL CACHE PRE-WARMING
# =========================================================

_COMPRESSIBLE_PREFIXES = ("application/json", "text/html", "text/css", "application/javascript", "text/csv")

_PREPAINT_THEME_SNIPPET = (
    '<style id="campus-prepaint-css">html.campus-prepaint,html.campus-prepaint *{transition:none!important}</style>'
    '<script>(function(){try{var d=document.documentElement;d.classList.add("campus-prepaint");'
    'var s=localStorage.getItem("campus-admin-theme")||localStorage.getItem("campus-theme")||"";'
    'var p=(location.pathname||"").toLowerCase();'
    'var light=(s==="light")||(!s&&p.indexOf("/authority")===0);'
    'if(light){d.classList.add("light-mode");d.setAttribute("data-theme","light");d.style.backgroundColor="#f1f5f9";d.style.colorScheme="light";}'
    'else{d.classList.remove("light-mode");d.setAttribute("data-theme","dark");d.style.backgroundColor="#0b0f19";d.style.colorScheme="dark";}'
    'var done=false;var clear=function(){if(done)return;done=true;d.classList.remove("campus-prepaint");d.style.backgroundColor="";};'
    'document.addEventListener("DOMContentLoaded",function(){requestAnimationFrame(function(){requestAnimationFrame(clear);});},{once:true});'
    'setTimeout(clear,1200);}catch(e){}})();</script>'
)


@app.after_request
def _compress_large_response(response):
    """Inject pre-paint theme guard on HTML pages and gzip-compress large responses."""
    if (
        response.direct_passthrough
        or response.status_code < 200
        or response.status_code >= 300
        or "Content-Encoding" in response.headers
    ):
        return response
    ctype = (response.mimetype or "").lower()
    if ctype == "text/html":
        html_bytes = response.get_data()
        if html_bytes and b"<head>" in html_bytes and b"campus-prepaint-css" not in html_bytes:
            updated_bytes = html_bytes.replace(b"<head>", b"<head>" + _PREPAINT_THEME_SNIPPET.encode("utf-8"), 1)
            response.set_data(updated_bytes)
            response.headers["Content-Length"] = str(len(updated_bytes))

    accept_encoding = request.headers.get("Accept-Encoding", "")
    if "gzip" not in accept_encoding.lower():
        return response
    if not any(ctype.startswith(p) for p in _COMPRESSIBLE_PREFIXES):
        return response
    data = response.get_data()
    if not data or len(data) < 1024:
        return response
    # Produce RFC 1952 gzip payload using zlib wbits=31 (fast level 5)
    compressed = zlib.compress(data, level=5, wbits=31)
    if len(compressed) >= len(data):
        return response
    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed))
    vary = response.headers.get("Vary")
    if not vary:
        response.headers["Vary"] = "Accept-Encoding"
    elif "accept-encoding" not in vary.lower():
        response.headers["Vary"] = f"{vary}, Accept-Encoding"
    return response


def _start_excel_prewarm_thread():
    """Pre-warm authoritative Excel caches in background so the first UI click is instant."""
    if "unittest" in sys.modules or "pytest" in sys.modules or app.testing:
        return
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        def _worker():
            try:
                from services.pce_excel_source import prewarm_excel_caches
                prewarm_excel_caches()
            except Exception:
                pass
        t = threading.Thread(target=_worker, name="excel-prewarm", daemon=True)
        t.start()


_start_excel_prewarm_thread()

# =========================================================
# 13. APPLICATION START
# =========================================================

if __name__ == "__main__":

    print()
    print("=" * 60)
    print(" CAMPUS PLACEMENT MANAGEMENT SYSTEM")
    print(" POORNIMA COLLEGE OF ENGINEERING")
    print("=" * 60)

    print()
    print("Testing MySQL connection...")

    try:

        if test_connection():

            print("[OK] MySQL connection successful")

        else:

            print("[FAIL] MySQL connection failed")

    except Exception as e:

        print("[FAIL] Database error:")
        print(e)


    print()
    print("Login:")
    print("http://127.0.0.1:5000/")

    print()
    print("Database test:")
    print("http://127.0.0.1:5000/db-test")

    print()
    print("=" * 60)


    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=str(os.environ.get("FLASK_ENV", "")).strip().lower() not in {"production", "prod"}
    )
