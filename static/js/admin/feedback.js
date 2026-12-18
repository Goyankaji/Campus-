/* =========================================================
   CAMPUS ADMIN
   FEEDBACK MANAGEMENT
========================================================= */

document.addEventListener("DOMContentLoaded", () => {

    const state = {
        allFeedback: [],
        filteredFeedback: [],
        currentPage: 1,
        pageSize: 10,
        currentFeedback: null,
        users: []
    };

    initialize();


    /* =====================================================
       INITIALIZE
    ===================================================== */

    async function initialize() {

        bindEvents();

        await Promise.all([
            loadFeedback(),
            loadFeedbackUsers()
        ]);

    }


    /* =====================================================
       EVENTS
    ===================================================== */

    function bindEvents() {

        document
            .getElementById("refreshFeedbackBtn")
            ?.addEventListener(
                "click",
                () => loadFeedback()
            );


        document
            .getElementById("exportFeedbackBtn")
            ?.addEventListener(
                "click",
                exportFeedback
            );


        document
            .getElementById("feedbackSearch")
            ?.addEventListener(
                "input",
                applyFilters
            );


        document
            .getElementById("feedbackCategory")
            ?.addEventListener(
                "change",
                applyFilters
            );


        document
            .getElementById("feedbackPriority")
            ?.addEventListener(
                "change",
                applyFilters
            );


        document
            .getElementById("feedbackStatus")
            ?.addEventListener(
                "change",
                applyFilters
            );


        document
            .getElementById("resetFeedbackFilters")
            ?.addEventListener(
                "click",
                resetFilters
            );


        document
            .getElementById("prevFeedbackPage")
            ?.addEventListener(
                "click",
                () => {

                    if (state.currentPage > 1) {

                        state.currentPage--;

                        renderTable();

                    }

                }
            );


        document
            .getElementById("nextFeedbackPage")
            ?.addEventListener(
                "click",
                () => {

                    const totalPages =
                        Math.max(
                            1,
                            Math.ceil(
                                state.filteredFeedback.length /
                                state.pageSize
                            )
                        );

                    if (
                        state.currentPage <
                        totalPages
                    ) {

                        state.currentPage++;

                        renderTable();

                    }

                }
            );


        document
            .getElementById("closeFeedbackDrawer")
            ?.addEventListener(
                "click",
                closeDrawer
            );


        document
            .getElementById("feedbackDrawerOverlay")
            ?.addEventListener(
                "click",
                closeDrawer
            );

    }


    /* =====================================================
       LOAD FEEDBACK
    ===================================================== */

    async function loadFeedback() {

        setLoading(true);

        try {

            const response =
                await fetch(
                    "/api/admin/feedback"
                );

            const result =
                await response.json();

            if (!response.ok) {

                throw new Error(
                    result.message ||
                    "Unable to load feedback."
                );

            }

            state.allFeedback =
                Array.isArray(result.feedback)
                    ? result.feedback
                    : [];

            buildCategoryFilter();

            updateStats();

            applyFilters();

        } catch (error) {

            console.error(
                "Feedback load error:",
                error
            );

            state.allFeedback = [];

            updateStats();

            applyFilters();

            showToast(
                error.message ||
                "Unable to load feedback.",
                "error"
            );

        } finally {

            setLoading(false);

        }

    }


    /* =====================================================
       LOAD USERS FOR ASSIGNMENT
    ===================================================== */

    async function loadFeedbackUsers() {

        try {

            const response =
                await fetch(
                    "/api/admin/feedback/users"
                );

            if (!response.ok) {
                return;
            }

            const result =
                await response.json();

            state.users =
                Array.isArray(result.users)
                    ? result.users
                    : [];

        } catch (error) {

            console.error(
                "Feedback users error:",
                error
            );

        }

    }


    /* =====================================================
       CATEGORY FILTER
    ===================================================== */

    function buildCategoryFilter() {

        const select =
            document.getElementById(
                "feedbackCategory"
            );

        if (!select) {
            return;
        }

        const current =
            select.value;

        const categories =
            [
                ...new Set(
                    state.allFeedback
                        .map(item =>
                            item.category
                        )
                        .filter(Boolean)
                )
            ]
            .sort(
                (a, b) =>
                    String(a).localeCompare(
                        String(b)
                    )
            );

        select.innerHTML =
            `<option value="">All Categories</option>`;

        categories.forEach(
            category => {

                const option =
                    document.createElement(
                        "option"
                    );

                option.value =
                    category;

                option.textContent =
                    category;

                select.appendChild(
                    option
                );

            }
        );

        if (
            categories.includes(current)
        ) {

            select.value = current;

        }

    }


    /* =====================================================
       FILTER
    ===================================================== */

    function applyFilters() {

        const search =
            (
                document.getElementById(
                    "feedbackSearch"
                )?.value || ""
            )
            .trim()
            .toLowerCase();

        const category =
            document.getElementById(
                "feedbackCategory"
            )?.value || "";

        const priority =
            document.getElementById(
                "feedbackPriority"
            )?.value || "";

        const status =
            document.getElementById(
                "feedbackStatus"
            )?.value || "";


        state.filteredFeedback =
            state.allFeedback.filter(
                item => {

                    const searchable = [
                        item.subject,
                        item.message,
                        item.category,
                        item.username,
                        item.email,
                        item.campus_name
                    ]
                    .filter(Boolean)
                    .join(" ")
                    .toLowerCase();


                    if (
                        search &&
                        !searchable.includes(search)
                    ) {
                        return false;
                    }


                    if (
                        category &&
                        String(
                            item.category || ""
                        ) !== category
                    ) {
                        return false;
                    }


                    if (
                        priority &&
                        String(
                            item.priority || ""
                        ) !== priority
                    ) {
                        return false;
                    }


                    if (
                        status &&
                        String(
                            item.status || ""
                        ) !== status
                    ) {
                        return false;
                    }


                    return true;

                }
            );

        state.currentPage = 1;

        renderTable();

    }


    /* =====================================================
       RESET
    ===================================================== */

    function resetFilters() {

        const search =
            document.getElementById(
                "feedbackSearch"
            );

        const category =
            document.getElementById(
                "feedbackCategory"
            );

        const priority =
            document.getElementById(
                "feedbackPriority"
            );

        const status =
            document.getElementById(
                "feedbackStatus"
            );


        if (search) search.value = "";
        if (category) category.value = "";
        if (priority) priority.value = "";
        if (status) status.value = "";

        applyFilters();

    }


    /* =====================================================
       STATS
    ===================================================== */

    function updateStats() {

        const total =
            state.allFeedback.length;

        const open =
            state.allFeedback.filter(
                item =>
                    item.status === "OPEN"
            ).length;

        const review =
            state.allFeedback.filter(
                item =>
                    item.status === "IN_REVIEW"
            ).length;

        const resolved =
            state.allFeedback.filter(
                item =>
                    item.status === "RESOLVED"
            ).length;


        setText(
            "totalFeedback",
            total
        );

        setText(
            "openFeedback",
            open
        );

        setText(
            "reviewFeedback",
            review
        );

        setText(
            "resolvedFeedback",
            resolved
        );

    }


    /* =====================================================
       TABLE
    ===================================================== */

    function renderTable() {

        const tbody =
            document.getElementById(
                "feedbackTableBody"
            );

        const empty =
            document.getElementById(
                "feedbackEmpty"
            );

        const wrapper =
            document.getElementById(
                "feedbackTableWrapper"
            );


        if (!tbody) {
            return;
        }


        const total =
            state.filteredFeedback.length;


        const totalPages =
            Math.max(
                1,
                Math.ceil(
                    total /
                    state.pageSize
                )
            );


        if (
            state.currentPage >
            totalPages
        ) {

            state.currentPage =
                totalPages;

        }


        const start =
            (
                state.currentPage - 1
            ) *
            state.pageSize;


        const rows =
            state.filteredFeedback.slice(
                start,
                start + state.pageSize
            );


        tbody.innerHTML = "";


        if (!rows.length) {

            if (wrapper) {
                wrapper.style.display = "none";
            }

            if (empty) {
                empty.style.display = "block";
            }

        } else {

            if (wrapper) {
                wrapper.style.display = "block";
            }

            if (empty) {
                empty.style.display = "none";
            }


            rows.forEach(
                feedback => {

                    tbody.appendChild(
                        createFeedbackRow(
                            feedback
                        )
                    );

                }
            );

        }


        setText(
            "feedbackResultCount",
            `${total} result${total === 1 ? "" : "s"}`
        );


        renderPagination(
            totalPages
        );

    }


    /* =====================================================
       TABLE ROW
    ===================================================== */

    function createFeedbackRow(
        feedback
    ) {

        const tr =
            document.createElement(
                "tr"
            );


        const userName =
            feedback.username ||
            feedback.email ||
            "Unknown User";


        const initials =
            getInitials(
                userName
            );


        const priority =
            String(
                feedback.priority ||
                "MEDIUM"
            )
            .toLowerCase();


        const status =
            String(
                feedback.status ||
                "OPEN"
            )
            .toLowerCase();


        const rating =
            feedback.rating !== null &&
            feedback.rating !== undefined &&
            feedback.rating !== ""
                ? `
                    <span class="feedback-rating">
                        <i class="fas fa-star"></i>
                        ${escapeHtml(feedback.rating)}
                    </span>
                  `
                : `<span style="color:#9ca3af;">—</span>`;


        tr.innerHTML = `

            <td>

                <div class="feedback-user">

                    <div class="feedback-user-avatar">
                        ${escapeHtml(initials)}
                    </div>

                    <div>

                        <div class="feedback-user-name">
                            ${escapeHtml(userName)}
                        </div>

                        <div class="feedback-user-email">
                            ${escapeHtml(
                                feedback.email || ""
                            )}
                        </div>

                    </div>

                </div>

            </td>


            <td>

                <div class="feedback-subject">

                    <div class="feedback-subject-title">
                        ${escapeHtml(
                            feedback.subject || "Untitled"
                        )}
                    </div>

                    <div class="feedback-subject-message">
                        ${escapeHtml(
                            feedback.message || ""
                        )}
                    </div>

                </div>

            </td>


            <td>
                ${escapeHtml(
                    feedback.category || "General"
                )}
            </td>


            <td>

                <span class="
                    feedback-badge
                    ${priority}
                ">
                    ${escapeHtml(
                        formatLabel(
                            feedback.priority ||
                            "MEDIUM"
                        )
                    )}
                </span>

            </td>


            <td>
                ${rating}
            </td>


            <td>

                <span class="
                    feedback-badge
                    ${status}
                ">
                    ${escapeHtml(
                        formatLabel(
                            feedback.status ||
                            "OPEN"
                        )
                    )}
                </span>

            </td>


            <td>
                ${escapeHtml(
                    formatDate(
                        feedback.created_at
                    )
                )}
            </td>


            <td>

                <button
                    type="button"
                    class="feedback-view-btn"
                    data-feedback-id="${escapeHtml(
                        feedback.feedback_id
                    )}">

                    <i class="fas fa-eye"></i>

                    View

                </button>

            </td>

        `;


        tr.querySelector(
            ".feedback-view-btn"
        )?.addEventListener(
            "click",
            () => openDrawer(feedback)
        );


        return tr;

    }


    /* =====================================================
       DRAWER
    ===================================================== */

    function openDrawer(feedback) {

        state.currentFeedback =
            feedback;


        const drawer =
            document.getElementById(
                "feedbackDetailsDrawer"
            );

        const overlay =
            document.getElementById(
                "feedbackDrawerOverlay"
            );

        const subject =
            document.getElementById(
                "drawerFeedbackSubject"
            );

        const body =
            document.getElementById(
                "feedbackDrawerBody"
            );


        if (!drawer || !body) {
            return;
        }


        if (subject) {

            subject.textContent =
                feedback.subject ||
                "Feedback";

        }


        body.innerHTML =
            buildDrawerHTML(
                feedback
            );


        drawer.classList.add(
            "open"
        );

        overlay?.classList.add(
            "open"
        );


        bindDrawerEvents();

    }


    function buildDrawerHTML(
        feedback
    ) {

        const userName =
            feedback.username ||
            feedback.email ||
            "Unknown User";


        const assignedTo =
            feedback.assigned_to ||
            "";


        const response =
            feedback.response ||
            "";


        const status =
            feedback.status ||
            "OPEN";


        const assignedOptions =
            state.users
                .map(
                    user => {

                        const selected =
                            String(
                                user.user_id
                            ) === String(
                                assignedTo
                            )
                                ? "selected"
                                : "";

                        return `
                            <option
                                value="${escapeHtml(
                                    user.user_id
                                )}"
                                ${selected}>
                                ${escapeHtml(
                                    user.username ||
                                    user.email ||
                                    user.user_id
                                )}
                            </option>
                        `;

                    }
                )
                .join("");


        return `

            <div class="drawer-info-grid">

                <div class="drawer-info-item">

                    <label>User</label>

                    <strong>
                        ${escapeHtml(userName)}
                    </strong>

                </div>


                <div class="drawer-info-item">

                    <label>Campus</label>

                    <strong>
                        ${escapeHtml(
                            feedback.campus_name ||
                            "—"
                        )}
                    </strong>

                </div>


                <div class="drawer-info-item">

                    <label>Category</label>

                    <strong>
                        ${escapeHtml(
                            feedback.category ||
                            "General"
                        )}
                    </strong>

                </div>


                <div class="drawer-info-item">

                    <label>Priority</label>

                    <strong>
                        ${escapeHtml(
                            feedback.priority ||
                            "MEDIUM"
                        )}
                    </strong>

                </div>


                <div class="drawer-info-item">

                    <label>Rating</label>

                    <strong>
                        ${feedback.rating ?? "—"}
                    </strong>

                </div>


                <div class="drawer-info-item">

                    <label>Created</label>

                    <strong>
                        ${escapeHtml(
                            formatDate(
                                feedback.created_at
                            )
                        )}
                    </strong>

                </div>

            </div>


            <div class="drawer-section">

                <div class="drawer-section-title">
                    Message
                </div>

                <div class="drawer-message">
                    ${escapeHtml(
                        feedback.message ||
                        "No message provided."
                    )}
                </div>

            </div>


            <div class="drawer-section">

                <label
                    class="feedback-assign-label">
                    Assigned To
                </label>

                <select
                    class="feedback-assign-select"
                    id="drawerAssignedTo">

                    <option value="">
                        Unassigned
                    </option>

                    ${assignedOptions}

                </select>

            </div>


            <div class="drawer-section">

                <label
                    class="feedback-status-label">
                    Status
                </label>

                <select
                    class="feedback-status-select"
                    id="drawerFeedbackStatus">

                    <option
                        value="OPEN"
                        ${status === "OPEN" ? "selected" : ""}>
                        Open
                    </option>

                    <option
                        value="IN_REVIEW"
                        ${status === "IN_REVIEW" ? "selected" : ""}>
                        In Review
                    </option>

                    <option
                        value="RESOLVED"
                        ${status === "RESOLVED" ? "selected" : ""}>
                        Resolved
                    </option>

                    <option
                        value="CLOSED"
                        ${status === "CLOSED" ? "selected" : ""}>
                        Closed
                    </option>

                </select>

            </div>


            <div class="drawer-section">

                <label
                    class="feedback-response-label">
                    Admin Response
                </label>

                <textarea
                    class="feedback-response-input"
                    id="drawerFeedbackResponse"
                    placeholder="Write your response...">${escapeHtml(
                        response
                    )}</textarea>

            </div>


            <div class="drawer-actions">

                <button
                    type="button"
                    class="drawer-action-btn primary"
                    id="saveFeedbackBtn">

                    <i class="fas fa-save"></i>
                    Save

                </button>


                <button
                    type="button"
                    class="drawer-action-btn success"
                    id="resolveFeedbackBtn">

                    <i class="fas fa-check"></i>
                    Resolve

                </button>

            </div>

        `;

    }


    /* =====================================================
       DRAWER EVENTS
    ===================================================== */

    function bindDrawerEvents() {

        document
            .getElementById(
                "saveFeedbackBtn"
            )
            ?.addEventListener(
                "click",
                saveFeedback
            );


        document
            .getElementById(
                "resolveFeedbackBtn"
            )
            ?.addEventListener(
                "click",
                resolveFeedback
            );

    }


    /* =====================================================
       SAVE
    ===================================================== */

    async function saveFeedback() {

        if (!state.currentFeedback) {
            return;
        }


        const assignedTo =
            document.getElementById(
                "drawerAssignedTo"
            )?.value || null;


        const status =
            document.getElementById(
                "drawerFeedbackStatus"
            )?.value || "OPEN";


        const response =
            document.getElementById(
                "drawerFeedbackResponse"
            )?.value || "";


        await updateFeedback({
            assigned_to: assignedTo,
            status: status,
            response: response
        });

    }


    /* =====================================================
       RESOLVE
    ===================================================== */

    async function resolveFeedback() {

        if (!state.currentFeedback) {
            return;
        }


        const assignedTo =
            document.getElementById(
                "drawerAssignedTo"
            )?.value || null;


        const response =
            document.getElementById(
                "drawerFeedbackResponse"
            )?.value || "";


        await updateFeedback({

            assigned_to: assignedTo,

            status: "RESOLVED",

            response: response

        });

    }


    /* =====================================================
       UPDATE API
    ===================================================== */

    async function updateFeedback(
        payload
    ) {

        const feedbackId =
            state.currentFeedback.feedback_id;


        try {

            const response =
                await fetch(
                    `/api/admin/feedback/${encodeURIComponent(
                        feedbackId
                    )}`,
                    {
                        method: "PUT",
                        headers: {
                            "Content-Type":
                                "application/json"
                        },
                        body:
                            JSON.stringify(
                                payload
                            )
                    }
                );


            const result =
                await response.json();


            if (!response.ok) {

                throw new Error(
                    result.message ||
                    "Unable to update feedback."
                );

            }


            showToast(
                result.message ||
                "Feedback updated successfully.",
                "success"
            );


            closeDrawer();

            await loadFeedback();


        } catch (error) {

            console.error(
                "Feedback update error:",
                error
            );

            showToast(
                error.message ||
                "Unable to update feedback.",
                "error"
            );

        }

    }


    /* =====================================================
       CLOSE DRAWER
    ===================================================== */

    function closeDrawer() {

        document
            .getElementById(
                "feedbackDetailsDrawer"
            )
            ?.classList.remove(
                "open"
            );


        document
            .getElementById(
                "feedbackDrawerOverlay"
            )
            ?.classList.remove(
                "open"
            );

    }


    /* =====================================================
       EXPORT
    ===================================================== */

    function exportFeedback() {

        const params =
            new URLSearchParams();


        const search =
            document.getElementById(
                "feedbackSearch"
            )?.value || "";


        const category =
            document.getElementById(
                "feedbackCategory"
            )?.value || "";


        const priority =
            document.getElementById(
                "feedbackPriority"
            )?.value || "";


        const status =
            document.getElementById(
                "feedbackStatus"
            )?.value || "";


        if (search) {
            params.set(
                "search",
                search
            );
        }

        if (category) {
            params.set(
                "category",
                category
            );
        }

        if (priority) {
            params.set(
                "priority",
                priority
            );
        }

        if (status) {
            params.set(
                "status",
                status
            );
        }


        window.location.href =
            `/api/admin/feedback/export?${params.toString()}`;

    }


    /* =====================================================
       PAGINATION
    ===================================================== */

    function renderPagination(
        totalPages
    ) {

        const container =
            document.getElementById(
                "feedbackPagination"
            );


        const previous =
            document.getElementById(
                "prevFeedbackPage"
            );


        const next =
            document.getElementById(
                "nextFeedbackPage"
            );


        if (!container) {
            return;
        }


        container.innerHTML = "";


        if (previous) {

            previous.disabled =
                state.currentPage <= 1;

        }


        if (next) {

            next.disabled =
                state.currentPage >=
                totalPages;

        }


        for (
            let page = 1;
            page <= totalPages;
            page++
        ) {

            const button =
                document.createElement(
                    "button"
                );


            button.type =
                "button";


            button.className =
                "feedback-page-number" +
                (
                    page === state.currentPage
                        ? " active"
                        : ""
                );


            button.textContent =
                page;


            button.addEventListener(
                "click",
                () => {

                    state.currentPage =
                        page;

                    renderTable();

                }
            );


            container.appendChild(
                button
            );

        }

    }


    /* =====================================================
       LOADING
    ===================================================== */

    function setLoading(
        loading
    ) {

        const element =
            document.getElementById(
                "feedbackLoading"
            );


        const wrapper =
            document.getElementById(
                "feedbackTableWrapper"
            );


        const empty =
            document.getElementById(
                "feedbackEmpty"
            );


        if (loading) {

            if (element) {
                element.style.display =
                    "flex";
            }

            if (wrapper) {
                wrapper.style.display =
                    "none";
            }

            if (empty) {
                empty.style.display =
                    "none";
            }

        } else {

            if (element) {
                element.style.display =
                    "none";
            }

        }

    }


    /* =====================================================
       TOAST
    ===================================================== */

    function showToast(
        message,
        type = "info"
    ) {

        const toast =
            document.getElementById(
                "feedbackToast"
            );


        if (!toast) {
            return;
        }


        toast.textContent =
            message;


        toast.className =
            `feedback-toast show ${type}`;


        setTimeout(
            () => {

                toast.classList.remove(
                    "show"
                );

            },
            3000
        );

    }


    /* =====================================================
       HELPERS
    ===================================================== */

    function setText(
        id,
        value
    ) {

        const element =
            document.getElementById(
                id
            );

        if (element) {

            element.textContent =
                value;

        }

    }


    function getInitials(
        value
    ) {

        const parts =
            String(
                value || "U"
            )
            .trim()
            .split(/\s+/)
            .filter(Boolean);


        if (!parts.length) {
            return "U";
        }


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


    function formatLabel(
        value
    ) {

        return String(
            value || ""
        )
        .replaceAll(
            "_",
            " "
        )
        .toLowerCase()
        .replace(
            /\b\w/g,
            char =>
                char.toUpperCase()
        );

    }


    function formatDate(
        value
    ) {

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


        return date.toLocaleDateString(
            "en-IN",
            {
                day: "2-digit",
                month: "short",
                year: "numeric"
            }
        );

    }


    function escapeHtml(
        value
    ) {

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

});