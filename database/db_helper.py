# =========================================================
# CAMPUS PLACEMENT MANAGEMENT SYSTEM
# DATABASE HELPER
# MySQL Connection Utilities
# =========================================================

import os
from pathlib import Path
import tempfile
import threading
import mysql.connector
from mysql.connector import Error, pooling
from contextvars import ContextVar
from contextlib import contextmanager


def _load_local_dotenv():
    """Load key=value pairs from .env into os.environ without overriding real env vars."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if key:
                os.environ.setdefault(key, val)
    except Exception:
        pass


_load_local_dotenv()


# A request workflow can opt into one connection shared by its writes and
# reads. Ordinary callers retain the existing one-query-per-connection model.
_ACTIVE_TRANSACTION = ContextVar("campus_db_transaction", default=None)
_TRANSACTION_FAILED = ContextVar("campus_db_transaction_failed", default=False)
_ACTIVE_COMPANY_CREATION_LOCKS = ContextVar("campus_company_creation_locks", default=None)

COMPANY_CREATION_LOCK_NAME = "campus_placement:company_master:create:v1"
COMPANY_CREATION_LOCK_TIMEOUT_SECONDS = 10


class CompanyCreationLockTimeoutError(RuntimeError):
    """Raised when the cross-process MySQL company creation lock is unavailable."""


def _release_company_creation_locks(connection, lock_names):
    if not lock_names:
        return
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True, buffered=True)
        for lock_name in reversed(lock_names):
            cursor.execute("SELECT RELEASE_LOCK(%s) AS released", (lock_name,))
            row = cursor.fetchone() or {}
            released = row.get("released") if isinstance(row, dict) else row[0]
            if released != 1:
                # Closing the MySQL session is the final safe release mechanism.
                raise RuntimeError("MySQL company creation lock could not be released cleanly.")
    finally:
        if cursor:
            cursor.close()


@contextmanager
def company_creation_lock(connection=None, timeout_seconds=COMPANY_CREATION_LOCK_TIMEOUT_SECONDS):
    """Serialize company name checks/inserts across app processes using MySQL GET_LOCK.

    The lock is kept until the surrounding transaction commits or rolls back when
    used inside ``transaction()``. Callers with a manually managed connection
    should commit/rollback inside this context so the lock covers the transaction.
    """
    active_connection = _ACTIVE_TRANSACTION.get()
    connection = connection or active_connection
    if connection is None:
        raise RuntimeError("Company creation lock requires an active database connection.")

    cursor = connection.cursor(dictionary=True, buffered=True)
    acquired = False
    try:
        cursor.execute("SELECT GET_LOCK(%s, %s) AS acquired",
                       (COMPANY_CREATION_LOCK_NAME, int(timeout_seconds)))
        row = cursor.fetchone() or {}
        value = row.get("acquired") if isinstance(row, dict) else row[0]
        acquired = value == 1
    finally:
        cursor.close()

    if not acquired:
        raise CompanyCreationLockTimeoutError("Company creation is busy; retry shortly.")

    lock_list = _ACTIVE_COMPANY_CREATION_LOCKS.get()
    defer_release = active_connection is connection and lock_list is not None
    if defer_release:
        lock_list.append(COMPANY_CREATION_LOCK_NAME)
    try:
        yield connection
    finally:
        if not defer_release:
            _release_company_creation_locks(connection, [COMPANY_CREATION_LOCK_NAME])


def transaction_active():
    return _ACTIVE_TRANSACTION.get() is not None


@contextmanager
def transaction():
    """Run related database operations on one connection and commit once."""
    if transaction_active():
        # Nested workflow helpers participate in the outer transaction.
        yield _ACTIVE_TRANSACTION.get()
        return

    connection = get_db_connection()
    if connection is None:
        raise RuntimeError("Unable to connect to MySQL database.")
    token = _ACTIVE_TRANSACTION.set(connection)
    failed_token = _TRANSACTION_FAILED.set(False)
    lock_token = _ACTIVE_COMPANY_CREATION_LOCKS.set([])
    try:
        if hasattr(connection, "start_transaction"):
            connection.start_transaction()
        yield connection
        if _TRANSACTION_FAILED.get():
            connection.rollback()
            raise RuntimeError("Transaction aborted after a database operation failed.")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        held_locks = _ACTIVE_COMPANY_CREATION_LOCKS.get() or []
        try:
            _release_company_creation_locks(connection, held_locks)
        except Exception:
            # Discard the underlying MySQL socket so session-scoped advisory locks are released.
            try:
                raw_cnx = getattr(connection, "_cnx", None)
                if raw_cnx is not None:
                    raw_cnx.close()
                elif hasattr(connection, "disconnect"):
                    connection.disconnect()
                else:
                    connection.close()
            except Exception:
                pass
            _TRANSACTION_FAILED.reset(failed_token)
            _ACTIVE_COMPANY_CREATION_LOCKS.reset(lock_token)
            _ACTIVE_TRANSACTION.reset(token)
            raise
        _TRANSACTION_FAILED.reset(failed_token)
        _ACTIVE_COMPANY_CREATION_LOCKS.reset(lock_token)
        _ACTIVE_TRANSACTION.reset(token)
        connection.close()


def _mark_transaction_failed():
    if transaction_active():
        _TRANSACTION_FAILED.set(True)


# =========================================================
# DATABASE CONFIGURATION
# =========================================================

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "127.0.0.1"),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "campus_placement"),
    "port": int(os.environ.get("DB_PORT", "3306")),
}

_SSL_CA_FILE_CACHE = None


def _build_mysql_connect_kwargs():
    """Build connection kwargs dynamically from DB_CONFIG and optional cloud TLS settings."""
    global _SSL_CA_FILE_CACHE
    kwargs = {
        "host": DB_CONFIG["host"],
        "user": DB_CONFIG["user"],
        "password": DB_CONFIG["password"],
        "database": DB_CONFIG["database"],
        "port": int(DB_CONFIG["port"]),
        "connect_timeout": int(os.environ.get("DB_CONNECT_TIMEOUT", "10")),
    }
    ssl_ca = os.environ.get("DB_SSL_CA", "").strip()
    ssl_ca_pem = os.environ.get("DB_SSL_CA_PEM", "").strip()
    if ssl_ca:
        kwargs["ssl_ca"] = ssl_ca
    elif ssl_ca_pem:
        if not _SSL_CA_FILE_CACHE or not os.path.isfile(_SSL_CA_FILE_CACHE):
            pem_text = ssl_ca_pem.replace("\\n", "\n")
            tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".pem", delete=False, encoding="utf-8")
            tmp.write(pem_text)
            tmp.close()
            _SSL_CA_FILE_CACHE = tmp.name
        kwargs["ssl_ca"] = _SSL_CA_FILE_CACHE
    elif str(os.environ.get("DB_SSL_REQUIRED", "")).strip().lower() in ("1", "true", "yes"):
        kwargs["ssl_disabled"] = False
    return kwargs

_POOL_LOCK = threading.Lock()
_POOL_CACHE = {}


def _get_connection_pool():
    pool_key = (
        DB_CONFIG.get("host"),
        DB_CONFIG.get("port"),
        DB_CONFIG.get("user"),
        DB_CONFIG.get("database"),
    )
    pool = _POOL_CACHE.get(pool_key)
    if pool is not None:
        return pool
    with _POOL_LOCK:
        pool = _POOL_CACHE.get(pool_key)
        if pool is None:
            pool_name = f"campus_pool_{abs(hash(pool_key)) % 100000}"
            pool_size = int(os.environ.get("DB_POOL_SIZE", "20"))
            pool = pooling.MySQLConnectionPool(
                pool_name=pool_name,
                pool_size=pool_size,
                pool_reset_session=True,
                **_build_mysql_connect_kwargs(),
            )
            _POOL_CACHE[pool_key] = pool
        return pool


# =========================================================
# 1. GET DATABASE CONNECTION
# =========================================================

def get_db_connection():
    """Return a pooled MySQL connection, falling back to direct connect if pool is full."""
    try:
        try:
            connection = _get_connection_pool().get_connection()
        except pooling.PoolError:
            connection = mysql.connector.connect(**_build_mysql_connect_kwargs())

        if not connection.is_connected():
            connection.ping(reconnect=True, attempts=1, delay=0)

        if connection.is_connected():
            return connection

        return None

    except Error as e:

        print("Database connection error:", e)

        return None


# =========================================================
# 2. FETCH ALL
# =========================================================

def fetch_all(query, params=None):
    """
    Execute SELECT query and return all rows as dictionaries.
    """

    connection = None
    cursor = None

    try:

        connection = _ACTIVE_TRANSACTION.get() or get_db_connection()

        if connection is None:
            raise Exception("Unable to connect to MySQL database.")

        cursor = connection.cursor(
            dictionary=True,
            buffered=True
        )

        cursor.execute(
            query,
            params or ()
        )

        return cursor.fetchall()

    except Exception as e:

        _mark_transaction_failed()

        print("fetch_all error:", e)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection and not transaction_active():
            connection.close()


# =========================================================
# 3. FETCH ONE
# =========================================================

def fetch_one(query, params=None):
    """
    Execute SELECT query and return one row as dictionary.
    """

    connection = None
    cursor = None

    try:

        connection = _ACTIVE_TRANSACTION.get() or get_db_connection()

        if connection is None:
            raise Exception("Unable to connect to MySQL database.")

        cursor = connection.cursor(
            dictionary=True,
            buffered=True
        )

        cursor.execute(
            query,
            params or ()
        )

        return cursor.fetchone()

    except Exception as e:

        _mark_transaction_failed()

        print("fetch_one error:", e)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection and not transaction_active():
            connection.close()


# =========================================================
# 4. EXECUTE QUERY
# =========================================================

def execute_query(
    query,
    params=None,
    fetch=False,
    commit=True
):
    """
    Execute INSERT / UPDATE / DELETE query.

    If fetch=True, returns fetched rows.
    """

    connection = None
    cursor = None

    try:

        connection = _ACTIVE_TRANSACTION.get() or get_db_connection()

        if connection is None:
            raise Exception("Unable to connect to MySQL database.")

        cursor = connection.cursor(
            dictionary=True,
            buffered=True
        )

        cursor.execute(
            query,
            params or ()
        )

        if commit and not transaction_active():
            connection.commit()

        if fetch:
            return cursor.fetchall()

        return {
            "rowcount": cursor.rowcount,
            "lastrowid": cursor.lastrowid
        }

    except Exception as e:

        _mark_transaction_failed()

        if connection and not transaction_active():
            connection.rollback()

        print("execute_query error:", e)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection and not transaction_active():
            connection.close()


# =========================================================
# 5. EXECUTE MANY
# =========================================================

def execute_many(
    query,
    params_list,
    commit=True
):
    """
    Execute the same query for multiple parameter sets.
    """

    connection = None
    cursor = None

    try:

        connection = get_db_connection()

        if connection is None:
            raise Exception("Unable to connect to MySQL database.")

        cursor = connection.cursor()

        cursor.executemany(
            query,
            params_list
        )

        if commit:
            connection.commit()

        return cursor.rowcount

    except Exception as e:

        if connection:
            connection.rollback()

        print("execute_many error:", e)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# 6. TRANSACTION
# =========================================================

def execute_transaction(queries):
    """
    Execute multiple queries inside one transaction.

    queries format:

    [
        (query1, params1),
        (query2, params2)
    ]
    """

    connection = None
    cursor = None

    try:

        connection = get_db_connection()

        if connection is None:
            raise Exception("Unable to connect to MySQL database.")

        cursor = connection.cursor(
            dictionary=True
        )

        results = []

        for query, params in queries:

            cursor.execute(
                query,
                params or ()
            )

            results.append({
                "rowcount": cursor.rowcount,
                "lastrowid": cursor.lastrowid
            })

        connection.commit()

        return results

    except Exception as e:

        if connection:
            connection.rollback()

        print("execute_transaction error:", e)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# 7. TEST DATABASE CONNECTION
# =========================================================

def test_connection():

    connection = None

    try:

        connection = get_db_connection()

        if connection and connection.is_connected():

            return True

        return False

    except Exception as e:

        print("Database test error:", e)

        return False

    finally:

        if connection:
            connection.close()


# =========================================================
# 8. DATABASE INFORMATION
# =========================================================

def get_database_info():

    connection = None
    cursor = None

    try:

        connection = get_db_connection()

        if connection is None:
            raise Exception("Unable to connect to database.")

        cursor = connection.cursor(
            dictionary=True
        )

        cursor.execute(
            "SELECT DATABASE() AS database_name"
        )

        database = cursor.fetchone()

        cursor.execute(
            "SELECT VERSION() AS mysql_version"
        )

        version = cursor.fetchone()

        return {
            "database": database["database_name"],
            "mysql_version": version["mysql_version"]
        }

    except Exception as e:

        print("get_database_info error:", e)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# 9. DIRECT TEST
# =========================================================

if __name__ == "__main__":

    print()
    print("=" * 55)
    print(" CAMPUS DATABASE CONNECTION TEST")
    print("=" * 55)
    print()

    try:

        if test_connection():

            print("✓ MySQL connection successful")

            info = get_database_info()

            print(
                "Database:",
                info["database"]
            )

            print(
                "MySQL:",
                info["mysql_version"]
            )

        else:

            print("✗ MySQL connection failed")

    except Exception as e:

        print("✗ Error:", e)

    print()
    print("=" * 55)
