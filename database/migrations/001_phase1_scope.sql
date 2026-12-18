-- ============================================================
-- CAMPUS PHASE 1
-- User / Academic / Higher Authority Scope
-- Idempotent migration for MySQL 8+
-- ============================================================

CREATE TABLE IF NOT EXISTS user_scope_assignments (
    user_id CHAR(36) NOT NULL,
    campus_id CHAR(36) NULL,
    scope_type ENUM('NONE','BRANCH','CAMPUS','GLOBAL') NOT NULL DEFAULT 'NONE',
    position VARCHAR(100) NULL,
    course_id CHAR(36) NULL,
    department_id CHAR(36) NULL,
    branch_id CHAR(36) NULL,
    employee_code VARCHAR(50) NULL,
    created_by CHAR(36) NULL,
    updated_by CHAR(36) NULL,
    created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    KEY idx_usa_campus (campus_id),
    KEY idx_usa_scope (scope_type),
    KEY idx_usa_course (course_id),
    KEY idx_usa_department (department_id),
    KEY idx_usa_branch (branch_id),
    KEY idx_usa_employee (employee_code),
    CONSTRAINT fk_usa_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    CONSTRAINT fk_usa_campus FOREIGN KEY (campus_id) REFERENCES campuses(campus_id) ON DELETE SET NULL,
    CONSTRAINT fk_usa_course FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE SET NULL,
    CONSTRAINT fk_usa_branch FOREIGN KEY (branch_id) REFERENCES branches(branch_id) ON DELETE SET NULL,
    CONSTRAINT fk_usa_created_by FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL,
    CONSTRAINT fk_usa_updated_by FOREIGN KEY (updated_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- The production database already contains departments and branches.department_id.
-- Run these only if your installation does NOT have them:
-- CREATE TABLE departments (...);
-- ALTER TABLE branches ADD COLUMN department_id CHAR(36) NULL;

-- Recommended indexes for the scope-aware student queries.
CREATE INDEX idx_students_campus_branch
    ON students (campus_id, branch_id);

CREATE INDEX idx_branches_course
    ON branches (course_id, branch_id);

-- Seed canonical scope rows for existing HOD/TUTOR faculty assignments.
INSERT INTO user_scope_assignments (
    user_id, campus_id, scope_type, position,
    branch_id, employee_code, created_by, updated_by
)
SELECT
    f.user_id,
    f.campus_id,
    'BRANCH',
    f.designation,
    fbs.branch_id,
    f.employee_id,
    f.created_by,
    f.updated_by
FROM faculty f
JOIN faculty_branch_scope fbs ON fbs.faculty_id = f.faculty_id
JOIN users u ON u.user_id = f.user_id
JOIN roles r ON r.role_id = u.role_id
WHERE UPPER(r.role_name) IN ('HOD','TUTOR')
ON DUPLICATE KEY UPDATE
    campus_id = VALUES(campus_id),
    scope_type = 'BRANCH',
    position = VALUES(position),
    branch_id = VALUES(branch_id),
    employee_code = VALUES(employee_code),
    updated_by = VALUES(updated_by);

-- Existing higher-authority users become campus-scoped by default.
-- Director rows must be changed to GLOBAL by setting position='Director'
-- in the User Management screen.
INSERT INTO user_scope_assignments (
    user_id, campus_id, scope_type, position, created_by, updated_by
)
SELECT
    u.user_id,
    u.campus_id,
    'CAMPUS',
    NULL,
    u.created_by,
    u.updated_by
FROM users u
JOIN roles r ON r.role_id = u.role_id
WHERE UPPER(r.role_name) IN ('HIGHER_AUTHORITY','AUTHORITY')
ON DUPLICATE KEY UPDATE
    campus_id = VALUES(campus_id),
    updated_by = VALUES(updated_by);
