# Phase 1 — User + Academic Scope

Implemented:
- Campus-aware academic option loading.
- HOD/Tutor creation with Position + Degree/Program + Department + Branch.
- Canonical `user_scope_assignments` record.
- HOD/Tutor synchronization into existing `faculty` + `faculty_branch_scope`.
- Higher Authority positions: Principal, Vice Principal, Proctor, Registrar, Director.
- Director is stored as GLOBAL scope; other higher authorities are CAMPUS scope.
- HOD request reads/actions now use the exact assigned branch when the canonical scope exists.

## Database migration

Run in MySQL after selecting the application database:

    SOURCE database/migrations/001_phase1_scope.sql;

The migration is intended for the current schema. The production database should already contain
`departments` and `branches.department_id`. If an older database does not have those objects,
bring the academic master data/schema up to the current version before using HOD/Tutor creation.

## Test

1. Restart Flask.
2. Open Admin -> User Management.
3. Select a campus and HOD.
4. Select Head of Department.
5. Select Degree/Program.
6. Select Department.
7. Select Branch.
8. Enter employee code and credentials.
9. Create the user.
10. Verify the `user_scope_assignments` row.
11. Log in as that HOD and verify only the assigned branch is visible.

Director:
- Select Higher Authority.
- Select Director.
- The canonical scope is GLOBAL.
- Director-wide data filtering will be wired into Phase 2 authorization before the Authority module is treated as complete.
