/* =========================================================
   CAMPUS ADMIN
   USER MANAGEMENT
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    const state = {

        rows: [],

        roles: [],

        campuses: [],

        filtered: [],

        page: 1,

        perPage: 10,

        selectedUserId: null,

        selectedUserRole: null

    };


    const $ = id =>
        document.getElementById(id);


    /* =====================================================
       INITIAL LOAD
    ===================================================== */

    loadUsers();


    /* =====================================================
       SEARCH / FILTER
    ===================================================== */

    $("userSearch")?.addEventListener(
        "input",
        function () {

            state.page = 1;

            applyFilters();

        }
    );


    $("roleFilter")?.addEventListener(
        "change",
        function () {

            state.page = 1;

            applyFilters();

        }
    );


    $("statusFilter")?.addEventListener(
        "change",
        function () {

            state.page = 1;

            applyFilters();

        }
    );


    /* =====================================================
       HEADER
    ===================================================== */

    $("refreshUsersBtn")?.addEventListener(
        "click",
        loadUsers
    );


    $("exportUsersBtn")?.addEventListener(
        "click",
        exportUsers
    );


    $("addUserBtn")?.addEventListener(
        "click",
        openAddUserModal
    );


    $("closeAddUser")?.addEventListener(
        "click",
        closeAddUserModal
    );


    $("cancelAddUser")?.addEventListener(
        "click",
        closeAddUserModal
    );


    $("addUserOverlay")?.addEventListener(
        "click",
        function (event) {

            if (
                event.target ===
                $("addUserOverlay")
            ) {

                closeAddUserModal();

            }

        }
    );


    $("addUserForm")?.addEventListener(
        "submit",
        createUser
    );

    $("newCampus")?.addEventListener("change", async function () {
        await loadAcademicOptions(this.value);
        updateScopeFields();
    });

    $("newRole")?.addEventListener("change", function () {
        updateScopeFields();
    });


    /* =====================================================
       PAGINATION
    ===================================================== */

    $("usersPrevPage")?.addEventListener(
        "click",
        function () {

            if (state.page > 1) {

                state.page--;

                renderTable();

            }

        }
    );


    $("usersNextPage")?.addEventListener(
        "click",
        function () {

            const totalPages =
                Math.max(
                    1,
                    Math.ceil(
                        state.filtered.length /
                        state.perPage
                    )
                );


            if (state.page < totalPages) {

                state.page++;

                renderTable();

            }

        }
    );


    /* =====================================================
       DRAWER
    ===================================================== */

    $("closeUserDrawer")?.addEventListener(
        "click",
        closeDrawer
    );


    $("userDrawerOverlay")?.addEventListener(
        "click",
        closeDrawer
    );


    $("saveRoleBtn")?.addEventListener(
        "click",
        saveRole
    );


    $("saveStatusBtn")?.addEventListener(
        "click",
        saveStatus
    );


    /* =====================================================
       LOAD USERS
    ===================================================== */

    async function loadUsers() {

        try {

            $("refreshUsersBtn").disabled = true;


            const response =
                await fetch(
                    "/api/admin/user-management",
                    {
                        credentials:
                            "same-origin"
                    }
                );


            const result =
                await response.json();


            if (
                !response.ok ||
                result.success === false
            ) {

                throw new Error(
                    result.error ||
                    "Unable to load users"
                );

            }


            state.rows =
                Array.isArray(result.data)
                    ? result.data
                    : [];


            state.roles =
                Array.isArray(result.roles)
                    ? result.roles
                    : [];


            state.campuses =
                Array.isArray(result.campuses)
                    ? result.campuses
                    : [];


            buildRoleFilters();

            buildCampusOptions();

            updateStats();

            applyFilters();


        } catch (error) {

            console.error(
                "USER MANAGEMENT:",
                error
            );


            showEmpty(
                error.message ||
                "Unable to load users."
            );


        } finally {

            $("refreshUsersBtn").disabled =
                false;

        }

    }


    /* =====================================================
       ROLE OPTIONS
    ===================================================== */

    function buildRoleFilters() {

        const filter =
            $("roleFilter");


        if (filter) {

            filter.innerHTML =
                `<option value="">
                    All Roles
                </option>`;


            state.roles.forEach(role => {

                const option =
                    document.createElement(
                        "option"
                    );


                option.value =
                    role.role_id;


                option.textContent =
                    role.role_name;


                filter.appendChild(option);

            });

        }


        const drawerRole =
            $("drawerRoleSelect");


        if (drawerRole) {

            drawerRole.innerHTML = "";


            state.roles.forEach(role => {

                const option =
                    document.createElement(
                        "option"
                    );


                option.value =
                    role.role_id;


                option.textContent =
                    role.role_name;


                drawerRole.appendChild(option);

            });

        }


        populateNewRoleSelect();

    }


    function populateNewRoleSelect() {

        const select =
            $("newRole");


        if (!select) return;


        const curVal =
            select.value;


        select.innerHTML =
            `<option value="">
                Select Role
            </option>`;


        state.roles.forEach(role => {

            const option =
                document.createElement(
                    "option"
                );


            option.value =
                role.role_id;


            option.textContent =
                role.role_name;


            select.appendChild(option);

        });


        if (curVal) {
            select.value = curVal;
        }

    }


    async function ensureRolesLoaded() {

        if (!Array.isArray(state.roles) || state.roles.length === 0) {

            try {

                const response =
                    await fetch(
                        "/api/admin/roles",
                        {
                            credentials:
                                "same-origin"
                        }
                    );


                const result =
                    await response.json();


                if (
                    response.ok &&
                    result.success &&
                    Array.isArray(result.roles)
                ) {

                    state.roles =
                        result.roles;

                    buildRoleFilters();

                }

            } catch (error) {

                console.error(
                    "LOAD ROLES ERROR:",
                    error
                );

            }

        }

    }


    /* =====================================================
       CAMPUS OPTIONS
    ===================================================== */

    function buildCampusOptions() {

        const select =
            $("newCampus");


        if (!select) return;


        select.innerHTML =
            `<option value="">
                Select Campus
            </option>`;


        state.campuses.forEach(campus => {

            const option =
                document.createElement(
                    "option"
                );


            option.value =
                campus.campus_id;


            option.textContent =
                campus.campus_name;


            select.appendChild(option);

        });

    }


    /* =====================================================
       STATS
    ===================================================== */

    function updateStats() {

        $("totalUsers").textContent =
            state.rows.length;


        $("activeUsers").textContent =
            countStatus("ACTIVE");


        $("pendingUsers").textContent =
            countStatus("PENDING");


        $("blockedUsers").textContent =
            countStatus("BLOCKED");


        $("inactiveUsers").textContent =
            countStatus("INACTIVE");

    }


    function countStatus(status) {

        return state.rows.filter(
            row =>
                String(
                    row.account_status ||
                    ""
                ).toUpperCase() === status
        ).length;

    }


    /* =====================================================
       FILTERS
    ===================================================== */

    function applyFilters() {

        const search =
            (
                $("userSearch").value ||
                ""
            )
            .trim()
            .toLowerCase();


        const role =
            $("roleFilter").value;


        const status =
            $("statusFilter").value;


        state.filtered =
            state.rows.filter(row => {

                const searchable = [

                    row.username,

                    row.email,

                    row.role_name,

                    row.campus_name

                ]
                    .join(" ")
                    .toLowerCase();


                return (

                    (!search ||
                        searchable.includes(search))

                    &&

                    (!role ||
                        String(row.role_id) ===
                        String(role))

                    &&

                    (!status ||
                        row.account_status ===
                        status)

                );

            });


        renderTable();

    }


    /* =====================================================
       RENDER TABLE
    ===================================================== */

    function renderTable() {

        const tbody =
            $("usersTableBody");


        const totalPages =
            Math.max(
                1,
                Math.ceil(
                    state.filtered.length /
                    state.perPage
                )
            );


        if (state.page > totalPages) {

            state.page =
                totalPages;

        }


        const start =
            (state.page - 1) *
            state.perPage;


        const rows =
            state.filtered.slice(
                start,
                start + state.perPage
            );


        if (!rows.length) {

            showEmpty(
                "No users found."
            );


            updatePagination(
                0,
                totalPages
            );


            return;

        }


        tbody.innerHTML =
            rows.map(row => `

                <tr>

                    <td>

                        <div class="user-name">
                            ${escapeHtml(
                                row.username
                            )}
                        </div>

                        <span class="user-sub">
                            ${escapeHtml(
                                row.user_id
                            )}
                        </span>

                    </td>


                    <td>
                        ${escapeHtml(
                            row.email
                        )}
                    </td>


                    <td>
                        ${escapeHtml(
                            row.campus_name ||
                            "—"
                        )}
                    </td>


                    <td>

                        <span class="user-role">

                            ${escapeHtml(
                                row.role_name ||
                                row.role_id ||
                                "—"
                            )}

                        </span>

                    </td>


                    <td>

                        ${statusBadge(
                            row.account_status
                        )}

                    </td>


                    <td>
                        ${formatDateTime(
                            row.last_login_at
                        )}
                    </td>


                    <td>
                        ${formatDateTime(
                            row.created_at
                        )}
                    </td>


                    <td>

                        <button
                            type="button"
                            class="user-view-btn"
                            data-id="${escapeHtml(
                                row.user_id
                            )}"
                            title="View User">

                            👁

                        </button>

                    </td>

                </tr>

            `).join("");


        tbody
            .querySelectorAll(
                ".user-view-btn"
            )
            .forEach(button => {

                button.addEventListener(
                    "click",
                    function () {

                        openUser(
                            button.dataset.id
                        );

                    }
                );

            });


        updatePagination(
            state.filtered.length,
            totalPages
        );

    }


    function showEmpty(message) {

        $("usersTableBody").innerHTML = `

            <tr>

                <td
                    colspan="8"
                    class="users-empty">

                    ${escapeHtml(message)}

                </td>

            </tr>

        `;

    }


    /* =====================================================
       OPEN USER
    ===================================================== */

    async function openUser(userId) {

        try {

            state.selectedUserId =
                userId;


            openDrawer();


            const response =
                await fetch(
                    `/api/admin/user-management/${encodeURIComponent(
                        userId
                    )}`,
                    {
                        credentials:
                            "same-origin"
                    }
                );


            const result =
                await response.json();


            if (
                !response.ok ||
                result.success === false
            ) {

                throw new Error(
                    result.error ||
                    "Unable to load user"
                );

            }


            fillDrawer(
                result.data
            );


        } catch (error) {

            console.error(error);

            $("drawerUsername").textContent =
                "Unable to load";

        }

    }


    /* =====================================================
       FILL DRAWER
    ===================================================== */

    function fillDrawer(user) {

        state.selectedUserRole =
            String(user.role_name || "").trim().toUpperCase();

        $("drawerUsername").textContent =
            user.username ||
            "User";


        $("drawerProfileName").textContent =
            user.username ||
            "—";


        $("drawerProfileEmail").textContent =
            user.email ||
            "—";


        $("drawerAvatar").textContent =
            (
                user.username ||
                "U"
            )
            .charAt(0)
            .toUpperCase();


        $("detailUsername").textContent =
            user.username ||
            "—";


        $("detailEmail").textContent =
            user.email ||
            "—";


        $("detailRole").textContent =
            user.role_name ||
            user.role_id ||
            "—";


        $("detailCampus").textContent =
            user.campus_name ||
            "—";


        $("detailLastLogin").textContent =
            formatDateTime(
                user.last_login_at
            );


        $("detailCreated").textContent =
            formatDateTime(
                user.created_at
            );


        $("detailPasswordChange").textContent =
            Number(
                user.must_change_password
            ) === 1
                ? "Required"
                : "Not Required";


        setStatusBadge(
            $("detailStatus"),
            user.account_status
        );


        $("drawerRoleSelect").value =
            String(
                user.role_id
            );


        $("drawerStatusSelect").value =
            user.account_status ||
            "PENDING";


        /*
         * Self protection is enforced server-side.
         * The frontend additionally disables controls
         * when a current user id is available.
         */

        const currentUserId =
            getCurrentUserId();


        const isSelf =
            currentUserId &&
            String(currentUserId) ===
            String(user.user_id);


        $("drawerRoleSelect").disabled =
            Boolean(isSelf);


        $("drawerStatusSelect").disabled =
            Boolean(isSelf);


        $("saveRoleBtn").disabled =
            Boolean(isSelf);


        $("saveStatusBtn").disabled =
            Boolean(isSelf);

    }


    /* =====================================================
       DRAWER
    ===================================================== */

    function openDrawer() {

        $("userDrawer")
            .classList.add("active");


        $("userDrawerOverlay")
            .classList.add("active");

    }


    function closeDrawer() {

        $("userDrawer")
            .classList.remove("active");


        $("userDrawerOverlay")
            .classList.remove("active");

    }


    /* =====================================================
       ADD USER MODAL
    ===================================================== */

    async function openAddUserModal() {

        clearAddUserForm();

        await ensureRolesLoaded();

        populateNewRoleSelect();

        buildCampusOptions();

        $("addUserOverlay")
            .classList.add("active");


        setTimeout(
            () =>
                $("newUsername")?.focus(),
            100
        );

    }


    function closeAddUserModal() {

        $("addUserOverlay")
            .classList.remove("active");

    }


    function clearAddUserForm() {

        const form =
            $("addUserForm");

        if (form) {
            form.reset();
        }

        const roleSelect =
            $("newRole");

        if (roleSelect) {
            roleSelect.value = "";
        }

        const campusSelect =
            $("newCampus");

        if (campusSelect) {
            campusSelect.value = "";
        }

        const statusSelect =
            $("newAccountStatus");

        if (statusSelect) {
            statusSelect.value = "ACTIVE";
        }

        const pwdCheck =
            $("newMustChangePassword");

        if (pwdCheck) {
            pwdCheck.checked = true;
        }

        clearAddUserError();

    }


    function showAddUserError(message) {

        const error =
            $("addUserError");


        error.textContent =
            message;


        error.classList.add(
            "active"
        );

    }


    function clearAddUserError() {

        const error =
            $("addUserError");


        error.textContent = "";

        error.classList.remove(
            "active"
        );

    }


    /* =====================================================
       CREATE USER
    ===================================================== */

    /* =====================================================
       PHASE 1 — SCOPE FORM
    ===================================================== */

    function selectedRoleName() {
        const select = $("newRole");
        if (!select || select.selectedIndex < 0) return "";
        return (select.options[select.selectedIndex]?.textContent || "").trim().toUpperCase();
    }

    function updateScopeFields() {
        const role = selectedRoleName();
        const academic = role === "HOD" || role === "TUTOR" ||
                         role.includes("HEAD OF DEPARTMENT") ||
                         role.includes("TUTOR");
        const authority = role === "HIGHER_AUTHORITY" ||
                          role === "AUTHORITY" ||
                          role.includes("HIGHER AUTHORITY");

        const academicBox = $("academicScopeFields");
        const authorityBox = $("authorityScopeFields");
        if (academicBox) academicBox.hidden = !academic;
        if (authorityBox) authorityBox.hidden = !authority;

        const pos = $("newPosition");
        const authPos = $("newAuthorityPosition");
        if (pos) {
            pos.disabled = !academic;
            if (academic) {
                const isHod = role === "HOD" || role.includes("HEAD OF DEPARTMENT");
                pos.innerHTML = isHod
                    ? '<option value="">Select Position</option><option value="Head of Department">Head of Department</option>'
                    : '<option value="">Select Position</option><option value="Tutor / Class Mentor">Tutor / Class Mentor</option>';
            }
        }
        if (authPos) authPos.disabled = !authority;
    }

    function fillSelect(id, items, valueKey, labelFn, placeholder) {
        const select = $(id);
        if (!select) return;
        select.innerHTML = "";
        const first = document.createElement("option");
        first.value = "";
        first.textContent = placeholder;
        select.appendChild(first);
        (items || []).forEach(item => {
            const option = document.createElement("option");
            option.value = item[valueKey];
            option.textContent = labelFn(item);
            if (item.disabled) option.disabled = true;
            select.appendChild(option);
        });
    }

    async function loadAcademicOptions(campusId) {
        if (!campusId) {
            fillSelect("newCourse", [], "course_id", () => "", "Select Degree / Program");
            fillSelect("newDepartment", [], "department_id", () => "", "Select Department");
            fillSelect("newBranch", [], "branch_id", () => "", "Select Branch");
            return;
        }

        try {
            const response = await fetch(
                `/api/admin/user-management/options?campus_id=${encodeURIComponent(campusId)}`,
                { credentials: "same-origin" }
            );
            const result = await response.json();
            if (!response.ok || result.success === false) {
                throw new Error(result.error || "Unable to load academic options.");
            }

            fillSelect(
                "newCourse",
                result.courses,
                "course_id",
                x => `${x.course_name} (${x.course_code})`,
                "Select Degree / Program"
            );
            fillSelect(
                "newDepartment",
                result.departments,
                "department_id",
                x => `${x.department_name} (${x.department_code})`,
                "Select Department"
            );
            fillSelect(
                "newBranch",
                result.branches,
                "branch_id",
                x => `${x.branch_name} (${x.branch_code})`,
                "Select Branch"
            );
        } catch (error) {
            console.error("ACADEMIC OPTIONS:", error);
            showAddUserError(error.message || "Unable to load academic options.");
        }
    }

    async function createUser(event) {

        event.preventDefault();


        clearAddUserError();


        const username =
            $("newUsername")
                .value
                .trim();


        const email =
            $("newEmail")
                .value
                .trim();


        const campusId =
            $("newCampus")
                .value;


        const roleId =
            $("newRole")
                .value;


        const password =
            $("newPassword")
                .value;


        const confirmPassword =
            $("confirmPassword")
                .value;


        const accountStatus =
            $("newAccountStatus")
                .value;


        const mustChangePassword =
            $("newMustChangePassword")
                .checked;

        const roleSelect = $("newRole");
        const roleName = roleSelect?.options[roleSelect.selectedIndex]?.textContent?.trim().toUpperCase() || "";

        const isAcademicRole = roleName === "HOD" || roleName === "TUTOR" ||
                               roleName.includes("HEAD OF DEPARTMENT") ||
                               roleName.includes("TUTOR");
        const isAuthorityRole = roleName === "HIGHER_AUTHORITY" ||
                                roleName === "AUTHORITY" ||
                                roleName.includes("HIGHER AUTHORITY");

        const position = isAcademicRole ? ($("newPosition")?.value || "") : ($("newAuthorityPosition")?.value || "");
        const courseId = $("newCourse")?.value || "";
        const departmentId = $("newDepartment")?.value || "";
        const branchId = $("newBranch")?.value || "";
        const employeeCode = isAcademicRole
            ? ($("newEmployeeCode")?.value || "").trim()
            : ($("newAuthorityEmployeeCode")?.value || "").trim();


        if (!username) {

            showAddUserError(
                "Username is required."
            );

            return;

        }


        if (!email) {

            showAddUserError(
                "Email is required."
            );

            return;

        }


        if (!campusId) {

            showAddUserError(
                "Please select a campus."
            );

            return;

        }


        if (!roleId) {

            showAddUserError(
                "Please select a role."
            );

            return;

        }


        if (isAcademicRole && (!position || !courseId || !departmentId || !branchId)) {
            showAddUserError("For HOD/Tutor, Position, Degree/Program, Department and Branch are required.");
            return;
        }

        if (isAuthorityRole && !position) {
            showAddUserError("Please select the Higher Authority position.");
            return;
        }

        if (password.length < 8) {

            showAddUserError(
                "Password must contain at least 8 characters."
            );

            return;

        }


        if (
            password !==
            confirmPassword
        ) {

            showAddUserError(
                "Passwords do not match."
            );

            return;

        }


        try {

            const button =
                $("createUserBtn");


            button.disabled = true;

            button.textContent =
                "Creating...";


            const response =
                await fetch(
                    "/api/admin/user-management",
                    {

                        method: "POST",

                        headers: {
                            "Content-Type":
                                "application/json"
                        },

                        credentials:
                            "same-origin",

                        body:
                            JSON.stringify({

                                username:
                                    username,

                                email:
                                    email,

                                campus_id:
                                    campusId,

                                role_id:
                                    roleId,

                                password:
                                    password,

                                account_status:
                                    accountStatus,

                                must_change_password:
                                    mustChangePassword,

                                position:
                                    position,

                                course_id:
                                    courseId,

                                department_id:
                                    departmentId,

                                branch_id:
                                    branchId,

                                employee_code:
                                    employeeCode

                            })

                    }
                );


            const result =
                await response.json();


            if (
                !response.ok ||
                result.success === false
            ) {

                throw new Error(
                    result.error ||
                    "Unable to create user."
                );

            }


            closeAddUserModal();


            alert(
                "User created successfully."
            );


            await loadUsers();


        } catch (error) {

            console.error(
                "CREATE USER:",
                error
            );


            showAddUserError(
                error.message ||
                "Unable to create user."
            );


        } finally {

            $("createUserBtn").disabled =
                false;

            $("createUserBtn").textContent =
                "Create User";

        }

    }


    /* =====================================================
       UPDATE ROLE
    ===================================================== */

    async function saveRole() {

        const userId =
            state.selectedUserId;


        const roleId =
            $("drawerRoleSelect")
                .value;


        if (!userId || !roleId) {

            return;

        }

        const selectedRoleLabel = $("drawerRoleSelect")
            .selectedOptions?.[0]?.textContent?.trim()?.toUpperCase() || "";
        let officialEmailVerified = false;
        if (selectedRoleLabel === "STUDENT") {
            officialEmailVerified = window.confirm(
                "Confirm that you checked this student's email against an authoritative Poornima record before assigning the Student role."
            );
            if (!officialEmailVerified) return;
        }


        try {

            const button =
                $("saveRoleBtn");


            button.disabled = true;


            const response =
                await fetch(
                    `/api/admin/user-management/${encodeURIComponent(
                        userId
                    )}/role`,
                    {

                        method: "PUT",

                        headers: {
                            "Content-Type":
                                "application/json"
                        },

                        credentials:
                            "same-origin",

                        body:
                            JSON.stringify({
                                role_id:
                                    roleId,
                                official_email_verified:
                                    officialEmailVerified
                            })

                    }
                );


            const result =
                await response.json();


            if (
                !response.ok ||
                result.success === false
            ) {

                throw new Error(
                    result.error ||
                    "Unable to update role."
                );

            }


            alert(
                "User role updated successfully."
            );


            await loadUsers();

            await openUser(
                userId
            );


        } catch (error) {

            console.error(error);


            alert(
                error.message ||
                "Unable to update role."
            );


        } finally {

            $("saveRoleBtn").disabled =
                false;

        }

    }


    /* =====================================================
       UPDATE STATUS
    ===================================================== */

    async function saveStatus() {

        const userId =
            state.selectedUserId;


        const status =
            $("drawerStatusSelect")
                .value;


        if (!userId || !status) {

            return;

        }

        let officialEmailVerified = false;
        if (status === "ACTIVE" && state.selectedUserRole === "STUDENT") {
            officialEmailVerified = window.confirm(
                "Confirm that you checked this student's email against an authoritative Poornima record. The student account will be enabled only after this verification."
            );
            if (!officialEmailVerified) return;
        }


        try {

            const button =
                $("saveStatusBtn");


            button.disabled = true;


            const response =
                await fetch(
                    `/api/admin/user-management/${encodeURIComponent(
                        userId
                    )}/status`,
                    {

                        method: "PUT",

                        headers: {
                            "Content-Type":
                                "application/json"
                        },

                        credentials:
                            "same-origin",

                        body:
                            JSON.stringify({

                                account_status:
                                    status,

                                official_email_verified:
                                    officialEmailVerified

                            })

                    }
                );


            const result =
                await response.json();


            if (
                !response.ok ||
                result.success === false
            ) {

                throw new Error(
                    result.error ||
                    "Unable to update status."
                );

            }


            alert(
                "Account status updated successfully."
            );


            await loadUsers();

            await openUser(
                userId
            );


        } catch (error) {

            console.error(error);


            alert(
                error.message ||
                "Unable to update status."
            );


        } finally {

            $("saveStatusBtn").disabled =
                false;

        }

    }


    /* =====================================================
       EXPORT
    ===================================================== */

    async function exportUsers() {

        try {

            const response =
                await fetch(
                    "/api/admin/user-management/export",
                    {
                        credentials:
                            "same-origin"
                    }
                );


            if (!response.ok) {

                const result =
                    await response.json()
                        .catch(() => ({}));


                throw new Error(
                    result.error ||
                    "Export failed."
                );

            }


            const blob =
                await response.blob();


            const url =
                URL.createObjectURL(
                    blob
                );


            const link =
                document.createElement(
                    "a"
                );


            link.href =
                url;


            link.download =
                "user_management.csv";


            document.body.appendChild(
                link
            );


            link.click();


            link.remove();


            URL.revokeObjectURL(
                url
            );


        } catch (error) {

            console.error(error);


            alert(
                error.message ||
                "Unable to export users."
            );

        }

    }


    /* =====================================================
       PAGINATION
    ===================================================== */

    function updatePagination(
        count,
        totalPages
    ) {

        const start =
            count === 0
                ? 0
                :
                (
                    (state.page - 1) *
                    state.perPage
                ) + 1;


        const end =
            Math.min(
                state.page *
                state.perPage,
                count
            );


        $("usersResultCount").textContent =
            count === 0
                ? "Showing 0 results"
                : `Showing ${start}-${end} of ${count}`;


        $("usersPageInfo").textContent =
            `Page ${state.page} of ${totalPages}`;


        $("usersPrevPage").disabled =
            state.page <= 1;


        $("usersNextPage").disabled =
            state.page >= totalPages;

    }


    /* =====================================================
       STATUS BADGE
    ===================================================== */

    function statusBadge(status) {

        const value =
            String(
                status ||
                "PENDING"
            ).toUpperCase();


        return `
            <span class="user-status ${value.toLowerCase()}">
                ${escapeHtml(value)}
            </span>
        `;

    }


    function setStatusBadge(
        element,
        status
    ) {

        const value =
            String(
                status ||
                "PENDING"
            ).toUpperCase();


        element.className =
            `user-status ${value.toLowerCase()}`;


        element.textContent =
            value;

    }


    /* =====================================================
       DATE
    ===================================================== */

    function formatDateTime(value) {

        if (!value) {

            return "—";

        }


        const date =
            new Date(value);


        if (
            Number.isNaN(
                date.getTime()
            )
        ) {

            return String(value);

        }


        return date.toLocaleString(
            "en-IN",
            {
                day: "2-digit",
                month: "short",
                year: "numeric",
                hour: "2-digit",
                minute: "2-digit"
            }
        );

    }


    /* =====================================================
       CURRENT USER
    ===================================================== */

    function getCurrentUserId() {

        const element =
            document.querySelector(
                "[data-user-id]"
            );


        return element
            ? element.dataset.userId
            : null;

    }


    /* =====================================================
       ESCAPE HTML
    ===================================================== */

    function escapeHtml(value) {

        return String(
            value ?? ""
        )
            .replaceAll(
                "&",
                "&amp;"
            )
            .replaceAll(
                "<",
                "&lt;"
            )
            .replaceAll(
                ">",
                "&gt;"
            )
            .replaceAll(
                '"',
                "&quot;"
            )
            .replaceAll(
                "'",
                "&#039;"
            );

    }


    /* =====================================================
       ESC KEY
    ===================================================== */

    document.addEventListener(
        "keydown",
        function (event) {

            if (
                event.key === "Escape"
            ) {

                closeDrawer();

                closeAddUserModal();

            }

        }
    );

});
