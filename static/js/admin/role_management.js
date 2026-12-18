/* =========================================================
   CAMPUS ADMIN — ROLE MANAGEMENT
========================================================= */

document.addEventListener("DOMContentLoaded", () => {

    const state = {
        roles: [],
        filteredRoles: [],
        currentRole: null,
        editing: false
    };

    const els = {
        totalRoles: document.getElementById("totalRoles"),
        activeRoles: document.getElementById("activeRoles"),
        inactiveRoles: document.getElementById("inactiveRoles"),
        assignedUsers: document.getElementById("assignedUsers"),

        search: document.getElementById("roleSearch"),
        statusFilter: document.getElementById("roleStatusFilter"),
        resultCount: document.getElementById("rolesResultCount"),

        tableBody: document.getElementById("rolesTableBody"),
        emptyState: document.getElementById("rolesEmptyState"),
        loading: document.getElementById("rolesLoading"),

        refreshBtn: document.getElementById("refreshRolesBtn"),
        exportBtn: document.getElementById("exportRolesBtn"),
        addBtn: document.getElementById("addRoleBtn"),

        drawer: document.getElementById("roleDetailsDrawer"),
        drawerOverlay: document.getElementById("roleDrawerOverlay"),
        closeDrawer: document.getElementById("closeRoleDrawer"),

        drawerRoleName: document.getElementById("drawerRoleName"),
        drawerRoleId: document.getElementById("drawerRoleId"),
        drawerRoleStatus: document.getElementById("drawerRoleStatus"),
        drawerRoleDescription: document.getElementById("drawerRoleDescription"),
        drawerAssignedUsers: document.getElementById("drawerAssignedUsers"),
        drawerCreatedAt: document.getElementById("drawerCreatedAt"),
        drawerUserCount: document.getElementById("drawerUserCount"),
        assignedUsersList: document.getElementById("assignedUsersList"),
        assignedUsersEmpty: document.getElementById("assignedUsersEmpty"),

        drawerEditBtn: document.getElementById("drawerEditRoleBtn"),
        drawerToggleBtn: document.getElementById("drawerToggleStatusBtn"),

        modalOverlay: document.getElementById("roleModalOverlay"),
        modalTitle: document.getElementById("roleModalTitle"),
        modalClose: document.getElementById("closeRoleModal"),
        modalCancel: document.getElementById("cancelRoleBtn"),

        form: document.getElementById("roleForm"),
        editRoleId: document.getElementById("editRoleId"),
        roleId: document.getElementById("roleId"),
        roleName: document.getElementById("roleName"),
        description: document.getElementById("roleDescription"),
        status: document.getElementById("roleStatus"),
        saveBtn: document.getElementById("saveRoleBtn"),

        toast: document.getElementById("roleToast"),
        toastTitle: document.getElementById("toastTitle"),
        toastMessage: document.getElementById("toastMessage"),
        closeToast: document.getElementById("closeToast")
    };


    /* =====================================================
       INIT
    ===================================================== */

    loadRoles();


    /* =====================================================
       EVENTS
    ===================================================== */

    els.search?.addEventListener("input", applyFilters);

    els.statusFilter?.addEventListener("change", applyFilters);

    els.refreshBtn?.addEventListener("click", loadRoles);

    els.exportBtn?.addEventListener("click", exportRoles);

    els.addBtn?.addEventListener("click", () => {
        openAddRoleModal();
    });


    els.closeDrawer?.addEventListener("click", closeDrawer);

    els.drawerOverlay?.addEventListener("click", closeDrawer);

    els.drawerEditBtn?.addEventListener("click", () => {

        if (!state.currentRole) {
            return;
        }

        const role = state.currentRole;

        closeDrawer();
        openEditRoleModal(role);

    });


    els.drawerToggleBtn?.addEventListener("click", async () => {

        if (!state.currentRole) {
            return;
        }

        await toggleRoleStatus(
            state.currentRole.role_id,
            state.currentRole.status
        );

    });


    els.modalClose?.addEventListener("click", closeModal);

    els.modalCancel?.addEventListener("click", closeModal);


    els.modalOverlay?.addEventListener("click", (event) => {

        if (event.target === els.modalOverlay) {
            closeModal();
        }

    });


    /*
     * FORM SUBMIT
     * The Save/Update button is type="submit".
     */
    els.form?.addEventListener("submit", saveRole);


    els.closeToast?.addEventListener("click", hideToast);


    /* =====================================================
       LOAD ROLES
    ===================================================== */

    async function loadRoles() {

        setLoading(true);

        try {

            const response = await fetch(
                "/api/admin/role-management",
                {
                    method: "GET",
                    headers: {
                        "Accept": "application/json"
                    },
                    credentials: "same-origin"
                }
            );


            const data = await parseResponse(response);


            if (!response.ok) {
                throw new Error(
                    data.message || "Unable to load roles."
                );
            }


            state.roles = Array.isArray(data.roles)
                ? data.roles
                : [];


            updateStatistics();

            applyFilters();


        } catch (error) {

            console.error(
                "Role Management load error:",
                error
            );

            state.roles = [];
            state.filteredRoles = [];

            updateStatistics();
            renderRoles();

            showToast(
                "Error",
                error.message || "Unable to load roles.",
                "error"
            );

        } finally {

            setLoading(false);

        }

    }


    /* =====================================================
       FILTERS
    ===================================================== */

    function applyFilters() {

        const searchText =
            (els.search?.value || "")
                .trim()
                .toLowerCase();

        const status =
            els.statusFilter?.value || "";


        state.filteredRoles = state.roles.filter(role => {

            const roleName =
                String(role.role_name || "")
                    .toLowerCase();

            const roleId =
                String(role.role_id || "")
                    .toLowerCase();

            const description =
                String(role.description || "")
                    .toLowerCase();


            const matchesSearch =
                !searchText ||
                roleName.includes(searchText) ||
                roleId.includes(searchText) ||
                description.includes(searchText);


            const matchesStatus =
                !status ||
                String(role.status || "").toUpperCase() === status;


            return matchesSearch && matchesStatus;

        });


        renderRoles();

    }


    /* =====================================================
       STATISTICS
    ===================================================== */

    function updateStatistics() {

        const total = state.roles.length;

        const active = state.roles.filter(
            role =>
                String(role.status || "").toUpperCase() === "ACTIVE"
        ).length;

        const inactive = state.roles.filter(
            role =>
                String(role.status || "").toUpperCase() === "INACTIVE"
        ).length;


        const assigned = state.roles.reduce(
            (sum, role) =>
                sum + Number(role.assigned_users || 0),
            0
        );


        if (els.totalRoles) {
            els.totalRoles.textContent = total;
        }

        if (els.activeRoles) {
            els.activeRoles.textContent = active;
        }

        if (els.inactiveRoles) {
            els.inactiveRoles.textContent = inactive;
        }

        if (els.assignedUsers) {
            els.assignedUsers.textContent = assigned;
        }

    }


    /* =====================================================
       RENDER TABLE
    ===================================================== */

    function renderRoles() {

        if (!els.tableBody) {
            return;
        }


        els.tableBody.innerHTML = "";


        if (els.resultCount) {

            els.resultCount.textContent =
                `Showing ${state.filteredRoles.length} role${
                    state.filteredRoles.length === 1 ? "" : "s"
                }`;

        }


        if (!state.filteredRoles.length) {

            if (els.emptyState) {
                els.emptyState.style.display = "flex";
            }

            return;

        }


        if (els.emptyState) {
            els.emptyState.style.display = "none";
        }


        state.filteredRoles.forEach(role => {

            const row = document.createElement("tr");

            const roleName =
                escapeHtml(role.role_name || "Unnamed Role");

            const roleId =
                escapeHtml(role.role_id || "—");

            const description =
                escapeHtml(
                    role.description || "No description available"
                );

            const assignedUsers =
                Number(role.assigned_users || 0);

            const status =
                String(role.status || "INACTIVE")
                    .toUpperCase();

            const createdAt =
                formatDate(role.created_at);


            row.innerHTML = `

                <td>
                    <div class="role-name-cell">

                        <div class="role-avatar">
                            ${getInitials(role.role_name)}
                        </div>

                        <div class="role-name-wrapper">

                            <span class="role-name">
                                ${roleName}
                            </span>

                            <span class="role-name-subtitle">
                                System Role
                            </span>

                        </div>

                    </div>
                </td>


                <td>
                    <span class="role-id">
                        ${roleId}
                    </span>
                </td>


                <td>
                    <div
                        class="role-description"
                        title="${description}">
                        ${description}
                    </div>
                </td>


                <td>

                    <span
                        class="assigned-user-count"
                        title="View assigned users">

                        <i class="fas fa-users"></i>

                        ${assignedUsers}

                    </span>

                </td>


                <td>

                    <span
                        class="role-status ${
                            status === "ACTIVE"
                                ? "active"
                                : "inactive"
                        }">

                        ${status === "ACTIVE"
                            ? "Active"
                            : "Inactive"}

                    </span>

                </td>


                <td>
                    ${createdAt}
                </td>


                <td>

                    <div class="role-actions">

                        <button
                            type="button"
                            class="role-action-btn"
                            title="View role"
                            data-action="view"
                            data-role-id="${escapeAttribute(role.role_id)}">

                            <i class="fas fa-eye"></i>

                        </button>


                        <button
                            type="button"
                            class="role-action-btn"
                            title="Edit role"
                            data-action="edit"
                            data-role-id="${escapeAttribute(role.role_id)}">

                            <i class="fas fa-edit"></i>

                        </button>


                        <button
                            type="button"
                            class="role-action-btn ${
                                status === "ACTIVE"
                                    ? "danger"
                                    : ""
                            }"
                            title="${
                                status === "ACTIVE"
                                    ? "Deactivate role"
                                    : "Activate role"
                            }"
                            data-action="toggle"
                            data-role-id="${escapeAttribute(role.role_id)}">

                            <i class="fas ${
                                status === "ACTIVE"
                                    ? "fa-ban"
                                    : "fa-check"
                            }"></i>

                        </button>

                    </div>

                </td>

            `;


            els.tableBody.appendChild(row);

        });


        bindTableActions();

    }


    /* =====================================================
       TABLE ACTIONS
    ===================================================== */

    function bindTableActions() {

        const buttons =
            els.tableBody.querySelectorAll(
                "[data-action]"
            );


        buttons.forEach(button => {

            button.addEventListener("click", async () => {

                const action =
                    button.dataset.action;

                const roleId =
                    button.dataset.roleId;


                const role =
                    state.roles.find(
                        item =>
                            String(item.role_id) === String(roleId)
                    );


                if (!role) {
                    return;
                }


                if (action === "view") {

                    await openDrawer(role);

                }


                if (action === "edit") {

                    openEditRoleModal(role);

                }


                if (action === "toggle") {

                    await toggleRoleStatus(
                        role.role_id,
                        role.status
                    );

                }

            });

        });

    }


    /* =====================================================
       OPEN DRAWER
    ===================================================== */

    async function openDrawer(role) {

        state.currentRole = role;


        if (els.drawerRoleName) {
            els.drawerRoleName.textContent =
                role.role_name || "Role";
        }

        if (els.drawerRoleId) {
            els.drawerRoleId.textContent =
                role.role_id || "—";
        }

        if (els.drawerRoleDescription) {
            els.drawerRoleDescription.textContent =
                role.description || "No description available";
        }

        if (els.drawerRoleStatus) {

            els.drawerRoleStatus.textContent =
                String(role.status || "INACTIVE");

        }

        if (els.drawerAssignedUsers) {

            els.drawerAssignedUsers.textContent =
                Number(role.assigned_users || 0);

        }

        if (els.drawerUserCount) {

            els.drawerUserCount.textContent =
                Number(role.assigned_users || 0);

        }

        if (els.drawerCreatedAt) {

            els.drawerCreatedAt.textContent =
                formatDate(role.created_at);

        }


        if (els.drawerToggleBtn) {

            if (
                String(role.role_id).toUpperCase() === "ADMIN"
            ) {

                els.drawerToggleBtn.disabled = true;
                els.drawerToggleBtn.textContent =
                    "System Role";

            } else {

                els.drawerToggleBtn.disabled = false;

                els.drawerToggleBtn.innerHTML =
                    String(role.status).toUpperCase() === "ACTIVE"
                        ? '<i class="fas fa-ban"></i> Deactivate'
                        : '<i class="fas fa-check"></i> Activate';

            }

        }


        openDrawerUI();


        await loadAssignedUsers(role.role_id);

    }


    /* =====================================================
       LOAD ASSIGNED USERS
    ===================================================== */

    async function loadAssignedUsers(roleId) {

        if (!els.assignedUsersList) {
            return;
        }


        els.assignedUsersList.innerHTML = `
            <div class="roles-loading">
                <div class="roles-spinner"></div>
                <span>Loading users...</span>
            </div>
        `;


        if (els.assignedUsersEmpty) {
            els.assignedUsersEmpty.style.display = "none";
        }


        try {

            const response = await fetch(
                `/api/admin/role-management/${encodeURIComponent(roleId)}/users`,
                {
                    method: "GET",
                    headers: {
                        "Accept": "application/json"
                    },
                    credentials: "same-origin"
                }
            );


            const data =
                await parseResponse(response);


            if (!response.ok) {
                throw new Error(
                    data.message ||
                    "Unable to load assigned users."
                );
            }


            const users =
                Array.isArray(data.users)
                    ? data.users
                    : [];


            renderAssignedUsers(users);


        } catch (error) {

            console.error(
                "Assigned users error:",
                error
            );


            els.assignedUsersList.innerHTML = `
                <div class="assigned-users-empty">
                    <i class="fas fa-exclamation-circle"></i>
                    <p>
                        ${escapeHtml(
                            error.message ||
                            "Unable to load users."
                        )}
                    </p>
                </div>
            `;

        }

    }


    /* =====================================================
       RENDER ASSIGNED USERS
    ===================================================== */

    function renderAssignedUsers(users) {

        els.assignedUsersList.innerHTML = "";


        if (els.drawerUserCount) {
            els.drawerUserCount.textContent =
                users.length;
        }


        if (!users.length) {

            if (els.assignedUsersEmpty) {
                els.assignedUsersEmpty.style.display = "block";
            }

            return;

        }


        if (els.assignedUsersEmpty) {
            els.assignedUsersEmpty.style.display = "none";
        }


        users.forEach(user => {

            const item =
                document.createElement("div");

            item.className =
                "assigned-user-item";


            const username =
                user.username ||
                user.email ||
                "User";


            const email =
                user.email || "No email";


            item.innerHTML = `

                <div class="assigned-user-avatar">
                    ${getInitials(username)}
                </div>

                <div class="assigned-user-info">

                    <span class="assigned-user-name">
                        ${escapeHtml(username)}
                    </span>

                    <span class="assigned-user-email">
                        ${escapeHtml(email)}
                    </span>

                </div>

            `;


            els.assignedUsersList.appendChild(item);

        });

    }


    /* =====================================================
       ADD ROLE
    ===================================================== */

    function openAddRoleModal() {

        state.editing = false;
        state.currentRole = null;


        if (els.modalTitle) {
            els.modalTitle.textContent =
                "Add New Role";
        }


        if (els.form) {
            els.form.reset();
        }


        if (els.editRoleId) {
            els.editRoleId.value = "";
        }


        if (els.roleId) {
            els.roleId.disabled = false;
            els.roleId.value = "";
        }


        if (els.status) {
            els.status.value = "ACTIVE";
        }


        if (els.saveBtn) {

            els.saveBtn.innerHTML =
                '<i class="fas fa-save"></i> Save Role';

        }


        openModal();

    }


    /* =====================================================
       EDIT ROLE
    ===================================================== */

    function openEditRoleModal(role) {

        state.editing = true;
        state.currentRole = role;


        if (els.modalTitle) {
            els.modalTitle.textContent =
                "Edit Role";
        }


        if (els.editRoleId) {
            els.editRoleId.value =
                role.role_id || "";
        }


        if (els.roleId) {

            els.roleId.value =
                role.role_id || "";

            /*
             * Role ID is the primary key and may be referenced
             * by users. Therefore it is not editable.
             */
            els.roleId.disabled = true;

        }


        if (els.roleName) {
            els.roleName.value =
                role.role_name || "";
        }


        if (els.description) {
            els.description.value =
                role.description || "";
        }


        if (els.status) {
            els.status.value =
                String(role.status || "ACTIVE").toUpperCase();
        }


        if (els.saveBtn) {

            els.saveBtn.innerHTML =
                '<i class="fas fa-save"></i> Update Role';

        }


        openModal();

    }


    /* =====================================================
       SAVE ROLE
    ===================================================== */

    async function saveRole(event) {

        event?.preventDefault();

        if (els.saveBtn?.disabled) {
            return;
        }

        console.log(
            "ROLE SAVE: started",
            {
                editing: state.editing,
                roleId: els.editRoleId?.value || els.roleId?.value || ""
            }
        );


        const roleId =
            (
                els.editRoleId?.value ||
                els.roleId?.value ||
                ""
            ).trim().toUpperCase();


        const roleName =
            (els.roleName?.value || "").trim();


        const description =
            (els.description?.value || "").trim();


        const status =
            (els.status?.value || "ACTIVE").toUpperCase();


        if (!roleId) {

            showToast(
                "Validation Error",
                "Role ID is required.",
                "error"
            );

            return;

        }


        if (!/^[A-Z0-9_]+$/.test(roleId)) {

            showToast(
                "Validation Error",
                "Role ID can contain only uppercase letters, numbers and underscores.",
                "error"
            );

            return;

        }


        if (!roleName) {

            showToast(
                "Validation Error",
                "Role name is required.",
                "error"
            );

            return;

        }


        if (roleName.length > 50) {

            showToast(
                "Validation Error",
                "Role name cannot exceed 50 characters.",
                "error"
            );

            return;

        }


        if (
            status !== "ACTIVE" &&
            status !== "INACTIVE"
        ) {

            showToast(
                "Validation Error",
                "Invalid role status.",
                "error"
            );

            return;

        }


        const isEditing =
            state.editing;


        const url = isEditing
            ? `/api/admin/role-management/${encodeURIComponent(roleId)}`
            : "/api/admin/role-management";


        const method =
            isEditing ? "PUT" : "POST";


        setSaveLoading(true);


        try {

            const response = await fetch(
                url,
                {
                    method,
                    headers: {
                        "Content-Type": "application/json",
                        "Accept": "application/json"
                    },
                    credentials: "same-origin",
                    body: JSON.stringify({
                        role_id: roleId,
                        role_name: roleName,
                        description,
                        status
                    })
                }
            );


            const data =
                await parseResponse(response);


            if (!response.ok) {
                throw new Error(
                    data.message ||
                    "Unable to save role."
                );
            }


            closeModal();


            showToast(
                "Success",
                data.message ||
                (
                    isEditing
                        ? "Role updated successfully."
                        : "Role created successfully."
                )
            );


            await loadRoles();


            /*
             * If drawer was showing the same role,
             * refresh its data.
             */
            if (
                state.currentRole &&
                String(state.currentRole.role_id) === roleId
            ) {

                const updatedRole =
                    state.roles.find(
                        role =>
                            String(role.role_id) === roleId
                    );

                if (updatedRole) {
                    await openDrawer(updatedRole);
                }

            }


        } catch (error) {

            console.error(
                "Save role error:",
                error
            );


            showToast(
                "Error",
                error.message ||
                "Unable to save role.",
                "error"
            );

        } finally {

            setSaveLoading(false);

        }

    }


    /* =====================================================
       TOGGLE STATUS
    ===================================================== */

    async function toggleRoleStatus(roleId, currentStatus) {

        const normalizedId =
            String(roleId || "").toUpperCase();


        /*
         * ADMIN is a protected system role.
         */
        if (normalizedId === "ADMIN") {

            showToast(
                "Protected Role",
                "The ADMIN role cannot be deactivated.",
                "error"
            );

            return;

        }


        const oldStatus =
            String(currentStatus || "INACTIVE")
                .toUpperCase();


        const newStatus =
            oldStatus === "ACTIVE"
                ? "INACTIVE"
                : "ACTIVE";


        const actionText =
            newStatus === "ACTIVE"
                ? "activate"
                : "deactivate";


        const confirmed =
            window.confirm(
                `Are you sure you want to ${actionText} the "${roleId}" role?`
            );


        if (!confirmed) {
            return;
        }


        try {

            const response = await fetch(
                `/api/admin/role-management/${encodeURIComponent(roleId)}/status`,
                {
                    method: "PUT",
                    headers: {
                        "Content-Type": "application/json",
                        "Accept": "application/json"
                    },
                    credentials: "same-origin",
                    body: JSON.stringify({
                        status: newStatus
                    })
                }
            );


            const data =
                await parseResponse(response);


            if (!response.ok) {
                throw new Error(
                    data.message ||
                    "Unable to change role status."
                );
            }


            showToast(
                "Success",
                data.message ||
                `Role ${actionText}d successfully.`
            );


            await loadRoles();


            if (
                state.currentRole &&
                String(state.currentRole.role_id) ===
                    String(roleId)
            ) {

                const updatedRole =
                    state.roles.find(
                        role =>
                            String(role.role_id) ===
                            String(roleId)
                    );


                if (updatedRole) {

                    state.currentRole =
                        updatedRole;

                    await openDrawer(updatedRole);

                }

            }


        } catch (error) {

            console.error(
                "Toggle role error:",
                error
            );


            showToast(
                "Error",
                error.message ||
                "Unable to change role status.",
                "error"
            );

        }

    }


    /* =====================================================
       EXPORT
    ===================================================== */

    function exportRoles() {

        const search =
            encodeURIComponent(
                (els.search?.value || "").trim()
            );

        const status =
            encodeURIComponent(
                els.statusFilter?.value || ""
            );


        const url =
            `/api/admin/role-management/export?search=${search}&status=${status}`;


        window.location.href = url;

    }


    /* =====================================================
       MODAL UI
    ===================================================== */

    function openModal() {

        if (!els.modalOverlay) {
            return;
        }

        els.modalOverlay.classList.add("open");

        document.body.style.overflow = "hidden";

        setTimeout(() => {

            if (state.editing) {

                els.roleName?.focus();

            } else {

                els.roleId?.focus();

            }

        }, 50);

    }


    function closeModal() {

        if (!els.modalOverlay) {
            return;
        }

        els.modalOverlay.classList.remove("open");

        document.body.style.overflow = "";

    }


    /* =====================================================
       DRAWER UI
    ===================================================== */

    function openDrawerUI() {

        els.drawer?.classList.add("open");

        els.drawerOverlay?.classList.add("open");

        document.body.style.overflow = "hidden";

    }


    function closeDrawer() {

        els.drawer?.classList.remove("open");

        els.drawerOverlay?.classList.remove("open");

        document.body.style.overflow = "";

        state.currentRole = null;

    }


    /* =====================================================
       LOADING
    ===================================================== */

    function setLoading(isLoading) {

        if (!els.loading) {
            return;
        }


        els.loading.style.display =
            isLoading ? "flex" : "none";


        if (isLoading) {

            if (els.emptyState) {
                els.emptyState.style.display = "none";
            }

        }

    }


    function setSaveLoading(isLoading) {

        if (!els.saveBtn) {
            return;
        }


        els.saveBtn.disabled =
            isLoading;


        if (isLoading) {

            els.saveBtn.innerHTML =
                '<i class="fas fa-spinner fa-spin"></i> Saving...';

        } else {

            els.saveBtn.innerHTML =
                state.editing
                    ? '<i class="fas fa-save"></i> Update Role'
                    : '<i class="fas fa-save"></i> Save Role';

        }

    }


    /* =====================================================
       TOAST
    ===================================================== */

    let toastTimer = null;


    function showToast(
        title,
        message,
        type = "success"
    ) {

        if (!els.toast) {
            return;
        }


        if (els.toastTitle) {
            els.toastTitle.textContent = title;
        }


        if (els.toastMessage) {
            els.toastMessage.textContent = message;
        }


        const icon =
            els.toast.querySelector(".role-toast-icon i");


        if (icon) {

            icon.className =
                type === "error"
                    ? "fas fa-exclamation-circle"
                    : "fas fa-check";

        }


        els.toast.classList.add("show");


        clearTimeout(toastTimer);


        toastTimer =
            setTimeout(() => {
                hideToast();
            }, 4000);

    }


    function hideToast() {

        els.toast?.classList.remove("show");

    }


    /* =====================================================
       RESPONSE PARSER
    ===================================================== */

    async function parseResponse(response) {

        const contentType =
            response.headers.get("content-type") || "";


        if (
            contentType.includes("application/json")
        ) {

            return await response.json();

        }


        const text =
            await response.text();


        return {
            message:
                text ||
                `Request failed with status ${response.status}`
        };

    }


    /* =====================================================
       HELPERS
    ===================================================== */

    function getInitials(value) {

        const text =
            String(value || "R")
                .trim();


        if (!text) {
            return "R";
        }


        const parts =
            text.split(/\s+/).filter(Boolean);


        if (parts.length === 1) {

            return parts[0]
                .substring(0, 2)
                .toUpperCase();

        }


        return (
            parts[0][0] +
            parts[parts.length - 1][0]
        ).toUpperCase();

    }


    function formatDate(value) {

        if (!value) {
            return "—";
        }


        const date =
            new Date(value);


        if (Number.isNaN(date.getTime())) {

            return String(value);

        }


        return date.toLocaleDateString(
            "en-IN",
            {
                day: "2-digit",
                month: "short",
                year: "numeric"
            }
        );

    }


    function escapeHtml(value) {

        return String(value ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");

    }


    function escapeAttribute(value) {

        return String(value ?? "")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");

    }

});
