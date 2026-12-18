import sys
import os
import uuid

sys.path.insert(0, r"d:\CampusPlacementManager2\CampusPlacementManager2")
from database.db_helper import execute_query, fetch_one, fetch_all
from werkzeug.security import generate_password_hash

print("Starting Database Migration for Student Requests & Dual Approval...")

# 1. Create student_requests table
execute_query("""
CREATE TABLE IF NOT EXISTS student_requests (
    request_id CHAR(36) PRIMARY KEY,
    student_id CHAR(36) NOT NULL,
    request_type ENUM('OFF_CAMPUS', 'NOC', 'PRE_PLACEMENT', 'STARTUP') NOT NULL,
    
    title VARCHAR(200) NULL,
    company_name VARCHAR(150) NULL,
    job_role VARCHAR(150) NULL,
    package_lpa DECIMAL(6,2) NULL,
    location VARCHAR(150) NULL,
    start_date DATE NULL,
    end_date DATE NULL,
    category VARCHAR(100) NULL,
    stage VARCHAR(50) NULL,
    team_members TEXT NULL,
    description TEXT NULL,
    document_path VARCHAR(500) NULL,
    
    status ENUM(
        'PENDING',
        'TPO_PENDING',
        'TPO_APPROVED',
        'AUTHORITY_PENDING',
        'APPROVED',
        'TPO_REJECTED',
        'AUTHORITY_REJECTED',
        'CANCELLED'
    ) NOT NULL DEFAULT 'TPO_PENDING',
    
    tpo_status ENUM('PENDING', 'APPROVED', 'REJECTED') NOT NULL DEFAULT 'PENDING',
    tpo_user_id CHAR(36) NULL,
    tpo_action_at TIMESTAMP NULL,
    tpo_remarks TEXT NULL,
    
    authority_status ENUM('PENDING', 'APPROVED', 'REJECTED') NOT NULL DEFAULT 'PENDING',
    authority_user_id CHAR(36) NULL,
    authority_action_at TIMESTAMP NULL,
    authority_remarks TEXT NULL,
    
    final_status ENUM('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED') NOT NULL DEFAULT 'PENDING',
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finalized_at TIMESTAMP NULL,
    
    created_by CHAR(36) NOT NULL,
    updated_by CHAR(36) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    
    INDEX idx_req_student (student_id),
    INDEX idx_req_type (request_type),
    INDEX idx_req_status (status),
    INDEX idx_req_final (final_status),
    INDEX idx_req_tpo_status (tpo_status),
    INDEX idx_req_auth_status (authority_status),
    
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE,
    FOREIGN KEY (created_by) REFERENCES users(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""")
print("[OK] student_requests table created or verified.")

# 2. Create request_approval_history table
execute_query("""
CREATE TABLE IF NOT EXISTS request_approval_history (
    history_id CHAR(36) PRIMARY KEY,
    request_id CHAR(36) NOT NULL,
    action VARCHAR(50) NOT NULL,
    actor_role VARCHAR(50) NOT NULL,
    actor_user_id CHAR(36) NOT NULL,
    status_before VARCHAR(50) NOT NULL,
    status_after VARCHAR(50) NOT NULL,
    remarks TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_hist_req (request_id),
    INDEX idx_hist_created (created_at),
    
    FOREIGN KEY (request_id) REFERENCES student_requests(request_id) ON DELETE CASCADE,
    FOREIGN KEY (actor_user_id) REFERENCES users(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""")
print("[OK] request_approval_history table created or verified.")

# 3. Create upload directory
upload_dir = os.path.join(r"d:\CampusPlacementManager2\CampusPlacementManager2", "uploads", "requests")
os.makedirs(upload_dir, exist_ok=True)
print(f"[OK] Uploads directory ready: {upload_dir}")

# 4. Seed demo users for roles if not already present
admin_user = fetch_one("SELECT user_id, campus_id FROM users WHERE username = 'admin'")
admin_id = admin_user['user_id'] if admin_user else str(uuid.uuid4())
campus_id = admin_user['campus_id'] if admin_user else None

roles_map = {r['role_name']: r['role_id'] for r in fetch_all("SELECT role_id, role_name FROM roles")}
demo_accounts = [
    ("tpo", "tpo@poornima.org", "TPO", "password123"),
    ("authority", "authority@poornima.org", "HIGHER_AUTHORITY", "password123"),
    ("hod", "hod@poornima.org", "HOD", "password123"),
    ("tutor", "tutor@poornima.org", "TUTOR", "password123"),
]

for username, email, role_name, password in demo_accounts:
    role_id = roles_map.get(role_name)
    existing = fetch_one("SELECT user_id FROM users WHERE username = %s", (username,))
    if not existing:
        new_uid = str(uuid.uuid4())
        pw_hash = generate_password_hash(password)
        execute_query("""
            INSERT INTO users (
                user_id, campus_id, username, email, password_hash,
                role_id, must_change_password, account_status, created_by
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, 0, 'ACTIVE', %s
            )
        """, (new_uid, campus_id, username, email, pw_hash, role_id, admin_id))
        print(f"[OK] Seeded demo user: {username} ({role_name})")
    else:
        print(f"[EXISTS] User {username} already exists.")

print("\nDatabase Migration Completed Successfully!")
