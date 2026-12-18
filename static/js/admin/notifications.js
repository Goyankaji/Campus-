/* =========================================================
   CAMPUS ADMIN — NOTIFICATIONS
   Actual DB Schema
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    const state = {
        notifications: [],
        filteredNotifications: [],
        currentNotification: null,
        editing: false
    };


    /* =====================================================
       ELEMENTS
    ===================================================== */

    const els = {

        total:
            document.getElementById("totalNotifications"),

        unread:
            document.getElementById("unreadNotifications"),

        read:
            document.getElementById("readNotifications"),

        typeCount:
            document.getElementById("notificationTypeCount"),


        search:
            document.getElementById("notificationSearch"),

        typeFilter:
            document.getElementById("notificationTypeFilter"),

        readFilter:
            document.getElementById("notificationReadFilter"),

        resultCount:
            document.getElementById("notificationsResultCount"),


        tableBody:
            document.getElementById("notificationsTableBody"),

        empty:
            document.getElementById("notificationsEmptyState"),

        loading:
            document.getElementById("notificationsLoading"),


        refresh:
            document.getElementById("refreshNotificationsBtn"),

        export:
            document.getElementById("exportNotificationsBtn"),

        create:
            document.getElementById("createNotificationBtn"),


        drawer:
            document.getElementById(
                "notificationDetailsDrawer"
            ),

        drawerOverlay:
            document.getElementById(
                "notificationDrawerOverlay"
            ),

        drawerClose:
            document.getElementById(
                "closeNotificationDrawer"
            ),

        drawerTitle:
            document.getElementById(
                "drawerNotificationTitle"
            ),

        drawerType:
            document.getElementById(
                "drawerNotificationType"
            ),

        drawerReadStatus:
            document.getElementById(
                "drawerNotificationReadStatus"
            ),

        drawerRecipient:
            document.getElementById(
                "drawerNotificationRecipient"
            ),

        drawerCreated:
            document.getElementById(
                "drawerNotificationCreated"
            ),

        drawerMessage:
            document.getElementById(
                "drawerNotificationMessage"
            ),

        drawerRelatedType:
            document.getElementById(
                "drawerRelatedEntityType"
            ),

        drawerRelatedId:
            document.getElementById(
                "drawerRelatedEntityId"
            ),

        drawerUserId:
            document.getElementById(
                "drawerUserId"
            ),


        modal:
            document.getElementById(
                "notificationModalOverlay"
            ),

        modalTitle:
            document.getElementById(
                "notificationModalTitle"
            ),

        modalClose:
            document.getElementById(
                "closeNotificationModal"
            ),

        modalCancel:
            document.getElementById(
                "cancelNotificationBtn"
            ),

        form:
            document.getElementById(
                "notificationForm"
            ),

        editId:
            document.getElementById(
                "editNotificationId"
            ),

        title:
            document.getElementById(
                "notificationTitle"
            ),

        type:
            document.getElementById(
                "notificationType"
            ),

        recipient:
            document.getElementById(
                "notificationRecipient"
            ),

        message:
            document.getElementById(
                "notificationMessage"
            ),

        relatedType:
            document.getElementById(
                "notificationRelatedType"
            ),

        relatedId:
            document.getElementById(
                "notificationRelatedId"
            ),

        save:
            document.getElementById(
                "saveNotificationBtn"
            ),


        toast:
            document.getElementById(
                "notificationToast"
            ),

        toastTitle:
            document.getElementById(
                "notificationToastTitle"
            ),

        toastMessage:
            document.getElementById(
                "notificationToastMessage"
            ),

        toastClose:
            document.getElementById(
                "closeNotificationToast"
            )

    };


    /* =====================================================
       INIT
    ===================================================== */

    loadNotifications();


    /* =====================================================
       EVENTS
    ===================================================== */

    els.search?.addEventListener(
        "input",
        applyFilters
    );


    els.typeFilter?.addEventListener(
        "change",
        applyFilters
    );


    els.readFilter?.addEventListener(
        "change",
        applyFilters
    );


    els.refresh?.addEventListener(
        "click",
        loadNotifications
    );


    els.export?.addEventListener(
        "click",
        exportNotifications
    );


    els.create?.addEventListener(
        "click",
        openCreateModal
    );


    els.drawerClose?.addEventListener(
        "click",
        closeDrawer
    );


    els.drawerOverlay?.addEventListener(
        "click",
        closeDrawer
    );


    els.modalClose?.addEventListener(
        "click",
        closeModal
    );


    els.modalCancel?.addEventListener(
        "click",
        closeModal
    );


    els.modal?.addEventListener(
        "click",
        function (event) {

            if (event.target === els.modal) {
                closeModal();
            }

        }
    );


    els.form?.addEventListener(
        "submit",
        saveNotification
    );


    els.toastClose?.addEventListener(
        "click",
        hideToast
    );


    /* =====================================================
       LOAD
    ===================================================== */

    async function loadNotifications() {

        setLoading(true);

        try {

            const response = await fetch(
                "/api/admin/notifications",
                {
                    method: "GET",

                    headers: {
                        "Accept":
                            "application/json"
                    },

                    credentials:
                        "same-origin"
                }
            );


            const data =
                await parseResponse(response);


            if (!response.ok) {

                throw new Error(
                    data.message ||
                    "Unable to load notifications."
                );

            }


            state.notifications =
                Array.isArray(data.notifications)
                    ? data.notifications
                    : [];


            updateStatistics();

            applyFilters();


        } catch (error) {

            console.error(
                "Notifications Error:",
                error
            );


            state.notifications = [];

            state.filteredNotifications = [];

            updateStatistics();

            renderNotifications();


            showToast(
                "Error",
                error.message ||
                "Unable to load notifications.",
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

        const search =
            String(
                els.search?.value || ""
            )
            .trim()
            .toLowerCase();


        const type =
            String(
                els.typeFilter?.value || ""
            )
            .trim()
            .toUpperCase();


        const readFilter =
            String(
                els.readFilter?.value || ""
            )
            .trim()
            .toUpperCase();


        state.filteredNotifications =
            state.notifications.filter(
                notification => {

                    const title =
                        String(
                            notification.title || ""
                        )
                        .toLowerCase();


                    const message =
                        String(
                            notification.message || ""
                        )
                        .toLowerCase();


                    const recipient =
                        String(
                            notification.recipient_username ||
                            notification.user_id ||
                            ""
                        )
                        .toLowerCase();


                    const notificationType =
                        String(
                            notification.notification_type ||
                            ""
                        )
                        .toUpperCase();


                    const isRead =
                        Number(
                            notification.is_read || 0
                        ) === 1;


                    const matchesSearch =
                        !search ||
                        title.includes(search) ||
                        message.includes(search) ||
                        recipient.includes(search);


                    const matchesType =
                        !type ||
                        notificationType === type;


                    const matchesRead =
                        !readFilter ||
                        (
                            readFilter === "READ" &&
                            isRead
                        ) ||
                        (
                            readFilter === "UNREAD" &&
                            !isRead
                        );


                    return (
                        matchesSearch &&
                        matchesType &&
                        matchesRead
                    );

                }
            );


        renderNotifications();

    }


    /* =====================================================
       STATISTICS
    ===================================================== */

    function updateStatistics() {

        const notifications =
            state.notifications;


        const total =
            notifications.length;


        const unread =
            notifications.filter(
                notification =>
                    Number(
                        notification.is_read || 0
                    ) === 0
            ).length;


        const read =
            notifications.filter(
                notification =>
                    Number(
                        notification.is_read || 0
                    ) === 1
            ).length;


        const types =
            new Set(
                notifications
                    .map(
                        notification =>
                            String(
                                notification.notification_type ||
                                ""
                            )
                            .trim()
                            .toUpperCase()
                    )
                    .filter(Boolean)
            );


        if (els.total) {
            els.total.textContent =
                total;
        }


        if (els.unread) {
            els.unread.textContent =
                unread;
        }


        if (els.read) {
            els.read.textContent =
                read;
        }


        if (els.typeCount) {
            els.typeCount.textContent =
                types.size;
        }

    }


    /* =====================================================
       TABLE
    ===================================================== */

    function renderNotifications() {

        if (!els.tableBody) {
            return;
        }


        els.tableBody.innerHTML = "";


        const notifications =
            state.filteredNotifications;


        if (els.resultCount) {

            els.resultCount.textContent =
                `Showing ${notifications.length} notification${
                    notifications.length === 1
                        ? ""
                        : "s"
                }`;

        }


        if (!notifications.length) {

            els.empty?.style.setProperty(
                "display",
                "flex"
            );


            els.tableBody.parentElement
                ?.classList.add(
                    "notifications-table-empty"
                );


            return;

        }


        els.empty?.style.setProperty(
            "display",
            "none"
        );


        els.tableBody.parentElement
            ?.classList.remove(
                "notifications-table-empty"
            );


        notifications.forEach(
            notification => {

                const row =
                    document.createElement("tr");


                const id =
                    notification.notification_id ||
                    "";


                const title =
                    notification.title ||
                    "Untitled Notification";


                const message =
                    notification.message ||
                    "";


                const type =
                    String(
                        notification.notification_type ||
                        "GENERAL"
                    )
                    .trim()
                    .toUpperCase();


                const userId =
                    notification.user_id ||
                    "—";

                const recipientLabel =
                    notification.recipient_username ||
                    shortenId(userId);

                const recipientTitle =
                    notification.recipient_email ||
                    userId;


                const isRead =
                    Number(
                        notification.is_read || 0
                    ) === 1;


                const relatedType =
                    notification.related_entity_type ||
                    "";


                const relatedId =
                    notification.related_entity_id ||
                    "";


                const created =
                    formatDateTime(
                        notification.created_at
                    );


                row.innerHTML = `

                    <td>

                        <div class="notification-title-cell">

                            <div class="notification-row-icon">

                                <i class="${getTypeIcon(type)}"></i>

                            </div>


                            <div class="notification-title-wrapper">

                                <span
                                    class="notification-title"
                                    title="${escapeAttribute(title)}"
                                >
                                    ${escapeHtml(title)}
                                </span>


                                <span
                                    class="notification-message-preview"
                                    title="${escapeAttribute(message)}"
                                >
                                    ${escapeHtml(message)}
                                </span>

                            </div>

                        </div>

                    </td>


                    <td>

                        <span
                            class="notification-type ${getTypeClass(type)}"
                        >
                            ${escapeHtml(
                                formatLabel(type)
                            )}
                        </span>

                    </td>


                    <td>

                        <span class="notification-audience">

                            <i class="fas fa-user"></i>

                            <span
                                title="${escapeAttribute(recipientTitle)}"
                            >
                                ${escapeHtml(recipientLabel)}
                            </span>

                        </span>

                    </td>


                    <td>

                        <span
                            class="notification-read-status ${
                                isRead
                                    ? "read"
                                    : "unread"
                            }"
                        >

                            <span
                                class="notification-read-dot"
                            ></span>

                            ${
                                isRead
                                    ? "Read"
                                    : "Unread"
                            }

                        </span>

                    </td>


                    <td>

                        ${
                            relatedType || relatedId

                                ? `

                                    <div
                                        class="notification-related-entity"
                                    >

                                        <span
                                            class="notification-related-type"
                                        >
                                            ${escapeHtml(
                                                formatLabel(
                                                    relatedType ||
                                                    "Related"
                                                )
                                            )}
                                        </span>


                                        ${
                                            relatedId
                                                ? `
                                                    <span
                                                        class="notification-related-id"
                                                        title="${escapeAttribute(relatedId)}"
                                                    >
                                                        ${escapeHtml(
                                                            shortenId(
                                                                relatedId,
                                                                16
                                                            )
                                                        )}
                                                    </span>
                                                  `
                                                : ""
                                        }

                                    </div>

                                  `

                                : `<span class="notification-date">—</span>`
                        }

                    </td>


                    <td>

                        <span class="notification-date">

                            ${escapeHtml(created)}

                        </span>

                    </td>


                    <td>

                        <div class="notification-actions">

                            <button
                                type="button"
                                class="notification-action-btn"
                                title="View"
                                data-action="view"
                                data-id="${escapeAttribute(id)}"
                            >

                                <i class="fas fa-eye"></i>

                            </button>


                            <button
                                type="button"
                                class="notification-action-btn"
                                title="Edit"
                                data-action="edit"
                                data-id="${escapeAttribute(id)}"
                            >

                                <i class="fas fa-edit"></i>

                            </button>


                            <button
                                type="button"
                                class="notification-action-btn"
                                title="${
                                    isRead
                                        ? "Mark Unread"
                                        : "Mark Read"
                                }"
                                data-action="read"
                                data-id="${escapeAttribute(id)}"
                            >

                                <i class="${
                                    isRead
                                        ? "fas fa-envelope"
                                        : "fas fa-envelope-open"
                                }"></i>

                            </button>

                        </div>

                    </td>

                `;


                els.tableBody.appendChild(row);

            }
        );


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


        buttons.forEach(
            button => {

                button.addEventListener(
                    "click",
                    async function () {

                        const action =
                            button.dataset.action;


                        const id =
                            button.dataset.id;


                        const notification =
                            findNotification(id);


                        if (!notification) {
                            return;
                        }


                        if (action === "view") {

                            openDrawer(
                                notification
                            );

                        }


                        if (action === "edit") {

                            openEditModal(
                                notification
                            );

                        }


                        if (action === "read") {

                            await toggleReadStatus(
                                notification
                            );

                        }

                    }
                );

            }
        );

    }


    /* =====================================================
       FIND
    ===================================================== */

    function findNotification(id) {

        return state.notifications.find(
            notification =>
                String(
                    notification.notification_id ||
                    ""
                ) === String(id)
        );

    }


    /* =====================================================
       DRAWER
    ===================================================== */

    function openDrawer(
        notification
    ) {

        state.currentNotification =
            notification;


        updateDrawer(
            notification
        );


        els.drawer?.classList.add(
            "open"
        );


        els.drawerOverlay?.classList.add(
            "open"
        );


        document.body.style.overflow =
            "hidden";

    }


    function updateDrawer(
        notification
    ) {

        const title =
            notification.title ||
            "Notification";


        const type =
            String(
                notification.notification_type ||
                "GENERAL"
            )
            .toUpperCase();


        const isRead =
            Number(
                notification.is_read || 0
            ) === 1;


        const userId =
            notification.user_id ||
            "—";


        if (els.drawerTitle) {

            els.drawerTitle.textContent =
                title;

        }


        if (els.drawerType) {

            els.drawerType.textContent =
                formatLabel(type);

        }


        if (els.drawerReadStatus) {

            els.drawerReadStatus.textContent =
                isRead
                    ? "Read"
                    : "Unread";

            els.drawerReadStatus.className =
                isRead
                    ? "drawer-read-status read"
                    : "drawer-read-status unread";

        }


        if (els.drawerRecipient) {

            els.drawerRecipient.textContent =
                shortenId(
                    userId,
                    20
                );

            els.drawerRecipient.title =
                userId;

        }


        if (els.drawerUserId) {

            els.drawerUserId.textContent =
                userId;

        }


        if (els.drawerCreated) {

            els.drawerCreated.textContent =
                formatDateTime(
                    notification.created_at
                );

        }


        if (els.drawerMessage) {

            els.drawerMessage.textContent =
                notification.message ||
                "No message available.";

        }


        if (els.drawerRelatedType) {

            els.drawerRelatedType.textContent =
                notification.related_entity_type ||
                "—";

        }


        if (els.drawerRelatedId) {

            els.drawerRelatedId.textContent =
                notification.related_entity_id ||
                "—";

        }

    }


    function closeDrawer() {

        els.drawer?.classList.remove(
            "open"
        );


        els.drawerOverlay?.classList.remove(
            "open"
        );


        document.body.style.overflow =
            "";


        state.currentNotification =
            null;

    }


    /* =====================================================
       CREATE
    ===================================================== */

    function openCreateModal() {

        state.editing = false;

        state.currentNotification =
            null;


        if (els.modalTitle) {

            els.modalTitle.textContent =
                "Create Notification";

        }


        els.form?.reset();


        if (els.editId) {

            els.editId.value =
                "";

        }


        if (els.type) {

            els.type.value =
                "GENERAL";

        }


        if (els.save) {

            els.save.innerHTML =
                '<i class="fas fa-save"></i> Save Notification';

        }


        openModal();

    }


    /* =====================================================
       EDIT
    ===================================================== */

    function openEditModal(
        notification
    ) {

        state.editing = true;

        state.currentNotification =
            notification;


        if (els.modalTitle) {

            els.modalTitle.textContent =
                "Edit Notification";

        }


        if (els.editId) {

            els.editId.value =
                notification.notification_id ||
                "";

        }


        if (els.title) {

            els.title.value =
                notification.title ||
                "";

        }


        if (els.type) {

            els.type.value =
                notification.notification_type ||
                "GENERAL";

        }


        if (els.recipient) {

            els.recipient.value =
                notification.user_id ||
                "";

        }


        if (els.message) {

            els.message.value =
                notification.message ||
                "";

        }


        if (els.relatedType) {

            els.relatedType.value =
                notification.related_entity_type ||
                "";

        }


        if (els.relatedId) {

            els.relatedId.value =
                notification.related_entity_id ||
                "";

        }


        if (els.save) {

            els.save.innerHTML =
                '<i class="fas fa-save"></i> Update Notification';

        }


        openModal();

    }


    /* =====================================================
       SAVE
    ===================================================== */

    async function saveNotification(
        event
    ) {

        event.preventDefault();


        const title =
            (
                els.title?.value ||
                ""
            ).trim();


        const type =
            (
                els.type?.value ||
                ""
            ).trim();


        const recipient =
            (
                els.recipient?.value ||
                ""
            ).trim();


        const message =
            (
                els.message?.value ||
                ""
            ).trim();


        const relatedType =
            (
                els.relatedType?.value ||
                ""
            ).trim();


        const relatedId =
            (
                els.relatedId?.value ||
                ""
            ).trim();


        const id =
            els.editId?.value ||
            "";


        if (!title) {

            showToast(
                "Validation Error",
                "Notification title is required.",
                "error"
            );

            return;

        }


        if (!type) {

            showToast(
                "Validation Error",
                "Notification type is required.",
                "error"
            );

            return;

        }


        if (!recipient) {

            showToast(
                "Validation Error",
                "Recipient User ID is required.",
                "error"
            );

            return;

        }


        if (!message) {

            showToast(
                "Validation Error",
                "Notification message is required.",
                "error"
            );

            return;

        }


        if (message.length > 10000) {

            showToast(
                "Validation Error",
                "Message is too long.",
                "error"
            );

            return;

        }


        const editing =
            Boolean(id);


        const url =
            editing
                ? `/api/admin/notifications/${encodeURIComponent(id)}`
                : "/api/admin/notifications";


        const method =
            editing
                ? "PUT"
                : "POST";


        setSaveLoading(true);


        try {

            const response =
                await fetch(
                    url,
                    {
                        method,

                        headers: {
                            "Content-Type":
                                "application/json",

                            "Accept":
                                "application/json"
                        },

                        credentials:
                            "same-origin",

                        body:
                            JSON.stringify({

                                title,

                                user_id:
                                    recipient,

                                message,

                                notification_type:
                                    type,

                                related_entity_type:
                                    relatedType ||
                                    null,

                                related_entity_id:
                                    relatedId ||
                                    null

                            })
                    }
                );


            const data =
                await parseResponse(
                    response
                );


            if (!response.ok) {

                throw new Error(
                    data.message ||
                    "Unable to save notification."
                );

            }


            closeModal();


            showToast(
                "Success",
                data.message ||
                (
                    editing
                        ? "Notification updated successfully."
                        : "Notification created successfully."
                )
            );


            await loadNotifications();


        } catch (error) {

            console.error(
                "Save Notification Error:",
                error
            );


            showToast(
                "Error",
                error.message ||
                "Unable to save notification.",
                "error"
            );


        } finally {

            setSaveLoading(false);

        }

    }


    /* =====================================================
       READ / UNREAD
    ===================================================== */

    async function toggleReadStatus(
        notification
    ) {

        const id =
            notification.notification_id ||
            "";


        if (!id) {
            return;
        }


        const currentRead =
            Number(
                notification.is_read || 0
            ) === 1;


        const newRead =
            currentRead
                ? 0
                : 1;


        try {

            const response =
                await fetch(
                    `/api/admin/notifications/${encodeURIComponent(id)}/read`,
                    {
                        method: "PUT",

                        headers: {
                            "Content-Type":
                                "application/json",

                            "Accept":
                                "application/json"
                        },

                        credentials:
                            "same-origin",

                        body:
                            JSON.stringify({
                                is_read:
                                    newRead
                            })
                    }
                );


            const data =
                await parseResponse(
                    response
                );


            if (!response.ok) {

                throw new Error(
                    data.message ||
                    "Unable to update read status."
                );

            }


            notification.is_read =
                newRead;


            updateStatistics();

            applyFilters();


            showToast(
                "Success",
                data.message ||
                (
                    newRead
                        ? "Notification marked as read."
                        : "Notification marked as unread."
                )
            );


        } catch (error) {

            console.error(
                "Read Status Error:",
                error
            );


            showToast(
                "Error",
                error.message ||
                "Unable to update read status.",
                "error"
            );

        }

    }


    /* =====================================================
       EXPORT
    ===================================================== */

    function exportNotifications() {

        const search =
            encodeURIComponent(
                (
                    els.search?.value ||
                    ""
                ).trim()
            );


        const type =
            encodeURIComponent(
                els.typeFilter?.value ||
                ""
            );


        const read =
            encodeURIComponent(
                els.readFilter?.value ||
                ""
            );


        const url =
            `/api/admin/notifications/export` +
            `?search=${search}` +
            `&type=${type}` +
            `&read=${read}`;


        window.location.href =
            url;

    }


    /* =====================================================
       MODAL
    ===================================================== */

    function openModal() {

        els.modal?.classList.add(
            "open"
        );


        document.body.style.overflow =
            "hidden";


        setTimeout(
            function () {

                els.title?.focus();

            },
            50
        );

    }


    function closeModal() {

        els.modal?.classList.remove(
            "open"
        );


        document.body.style.overflow =
            "";

    }


    /* =====================================================
       LOADING
    ===================================================== */

    function setLoading(
        loading
    ) {

        if (!els.loading) {
            return;
        }


        els.loading.style.display =
            loading
                ? "flex"
                : "none";


        if (loading) {

            els.empty?.style.setProperty(
                "display",
                "none"
            );

        }

    }


    function setSaveLoading(
        loading
    ) {

        if (!els.save) {
            return;
        }


        els.save.disabled =
            loading;


        if (loading) {

            els.save.innerHTML =
                '<i class="fas fa-spinner fa-spin"></i> Saving...';

        } else {

            els.save.innerHTML =
                state.editing
                    ? '<i class="fas fa-save"></i> Update Notification'
                    : '<i class="fas fa-save"></i> Save Notification';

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

            els.toastTitle.textContent =
                title;

        }


        if (els.toastMessage) {

            els.toastMessage.textContent =
                message;

        }


        const icon =
            els.toast.querySelector(
                ".notification-toast-icon i"
            );


        if (icon) {

            icon.className =
                type === "error"
                    ? "fas fa-exclamation-circle"
                    : "fas fa-check";

        }


        els.toast.classList.add(
            "show"
        );


        clearTimeout(
            toastTimer
        );


        toastTimer =
            setTimeout(
                hideToast,
                4000
            );

    }


    function hideToast() {

        els.toast?.classList.remove(
            "show"
        );

    }


    /* =====================================================
       ICONS
    ===================================================== */

    function getTypeIcon(
        type
    ) {

        switch (type) {

            case "PLACEMENT":
                return "fas fa-briefcase";

            case "ACADEMIC":
                return "fas fa-graduation-cap";

            case "SYSTEM":
                return "fas fa-cog";

            case "ANNOUNCEMENT":
                return "fas fa-bullhorn";

            case "ALERT":
                return "fas fa-triangle-exclamation";

            default:
                return "fas fa-bell";

        }

    }


    function getTypeClass(
        type
    ) {

        switch (type) {

            case "PLACEMENT":
                return "placement";

            case "ACADEMIC":
                return "academic";

            case "SYSTEM":
                return "system";

            case "ANNOUNCEMENT":
                return "announcement";

            default:
                return "general";

        }

    }


    /* =====================================================
       FORMAT
    ===================================================== */

    function formatLabel(
        value
    ) {

        return String(
            value || ""
        )
        .replace(
            /_/g,
            " "
        )
        .replace(
            /\b\w/g,
            character =>
                character.toUpperCase()
        );

    }


    function shortenId(
        value,
        length = 12
    ) {

        const text =
            String(value || "");


        if (
            !text ||
            text.length <= length
        ) {

            return text || "—";

        }


        return (
            text.substring(
                0,
                length
            ) +
            "..."
        );

    }


    /* =====================================================
       DATE
    ===================================================== */

    function formatDateTime(
        value
    ) {

        if (!value) {
            return "—";
        }


        let date;


        /*
         * MySQL DATETIME/TIMESTAMP
         * handling.
         */

        if (
            typeof value === "string" &&
            /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/
                .test(value)
        ) {

            date =
                new Date(
                    value.replace(
                        " ",
                        "T"
                    )
                );

        } else {

            date =
                new Date(value);

        }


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
       RESPONSE
    ===================================================== */

    async function parseResponse(
        response
    ) {

        const contentType =
            response.headers.get(
                "content-type"
            ) || "";


        if (
            contentType.includes(
                "application/json"
            )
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
       SECURITY
    ===================================================== */

    function escapeHtml(
        value
    ) {

        return String(
            value ?? ""
        )
        .replace(
            /&/g,
            "&amp;"
        )
        .replace(
            /</g,
            "&lt;"
        )
        .replace(
            />/g,
            "&gt;"
        )
        .replace(
            /"/g,
            "&quot;"
        )
        .replace(
            /'/g,
            "&#039;"
        );

    }


    function escapeAttribute(
        value
    ) {

        return escapeHtml(
            value
        );

    }

});