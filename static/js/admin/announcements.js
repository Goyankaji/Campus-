/* =========================================================
   CAMPUS ADMIN
   ANNOUNCEMENTS
========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    function () {

        initializeAnnouncements();

    }
);


/* =========================================================
   STATE
========================================================= */

let announcementPage = 1;

let announcementTotalPages = 1;

const announcementPageSize = 10;

let announcementFilters = {};


/* =========================================================
   INITIALIZE
========================================================= */

function initializeAnnouncements() {

    bindAnnouncementEvents();

    loadAnnouncementOptions();

    loadAnnouncements();

}


/* =========================================================
   EVENTS
========================================================= */

function bindAnnouncementEvents() {

    document
        .getElementById("createAnnouncementBtn")
        ?.addEventListener(
            "click",
            function () {

                openAnnouncementModal();

            }
        );


    document
        .getElementById("closeAnnouncementModal")
        ?.addEventListener(
            "click",
            closeAnnouncementModal
        );


    document
        .getElementById("cancelAnnouncementBtn")
        ?.addEventListener(
            "click",
            closeAnnouncementModal
        );


    document
        .getElementById("announcementModalOverlay")
        ?.addEventListener(
            "click",
            function (event) {

                if (
                    event.target === this
                ) {

                    closeAnnouncementModal();

                }

            }
        );


    document
        .getElementById("announcementForm")
        ?.addEventListener(
            "submit",
            saveAnnouncement
        );


    document
        .getElementById("applyAnnouncementFilters")
        ?.addEventListener(
            "click",
            function () {

                announcementPage = 1;

                collectAnnouncementFilters();

                loadAnnouncements();

            }
        );


    document
        .getElementById("resetAnnouncementFilters")
        ?.addEventListener(
            "click",
            resetAnnouncementFilters
        );


    document
        .getElementById("refreshAnnouncementsBtn")
        ?.addEventListener(
            "click",
            loadAnnouncements
        );


    document
        .getElementById("prevAnnouncementPage")
        ?.addEventListener(
            "click",
            function () {

                if (announcementPage > 1) {

                    announcementPage--;

                    loadAnnouncements();

                }

            }
        );


    document
        .getElementById("nextAnnouncementPage")
        ?.addEventListener(
            "click",
            function () {

                if (
                    announcementPage <
                    announcementTotalPages
                ) {

                    announcementPage++;

                    loadAnnouncements();

                }

            }
        );


    document
        .getElementById("closeAnnouncementDrawer")
        ?.addEventListener(
            "click",
            closeAnnouncementDrawer
        );


    document
        .getElementById("announcementDrawerOverlay")
        ?.addEventListener(
            "click",
            closeAnnouncementDrawer
        );


    document
        .getElementById("announcementSearch")
        ?.addEventListener(
            "keydown",
            function (event) {

                if (
                    event.key === "Enter"
                ) {

                    announcementPage = 1;

                    collectAnnouncementFilters();

                    loadAnnouncements();

                }

            }
        );

}


/* =========================================================
   FILTERS
========================================================= */

function collectAnnouncementFilters() {

    announcementFilters = {

        search:
            getValue(
                "announcementSearch"
            ),

        status:
            getValue(
                "announcementStatus"
            ),

        campus_id:
            getValue(
                "announcementCampus"
            )

    };

}


function resetAnnouncementFilters() {

    [
        "announcementSearch",
        "announcementStatus",
        "announcementCampus"
    ].forEach(
        function (id) {

            const element =
                document.getElementById(id);

            if (element) {

                element.value = "";

            }

        }
    );


    announcementPage = 1;

    announcementFilters = {};

    loadAnnouncements();

}


/* =========================================================
   LOAD ANNOUNCEMENTS
========================================================= */

async function loadAnnouncements() {

    showAnnouncementLoading();

    collectAnnouncementFilters();


    try {

        const params =
            new URLSearchParams({

                page:
                    announcementPage,

                page_size:
                    announcementPageSize,

                ...announcementFilters

            });


        const response =
            await fetch(
                "/api/admin/announcements?" +
                params.toString()
            );


        if (!response.ok) {

            throw new Error(
                "Unable to load announcements"
            );

        }


        const data =
            await response.json();


        if (!data.success) {

            throw new Error(
                data.message ||
                "Unable to load announcements"
            );

        }


        renderAnnouncementStats(
            data.stats || {}
        );


        renderAnnouncements(
            data.announcements || []
        );


        announcementTotalPages =
            Number(
                data.total_pages || 1
            );


        renderAnnouncementPagination();


    } catch (error) {

        console.error(error);

        showAnnouncementError(
            error.message
        );

    }

}


/* =========================================================
   STATS
========================================================= */

function renderAnnouncementStats(stats) {

    setText(
        "totalAnnouncements",
        stats.total || 0
    );


    setText(
        "publishedAnnouncements",
        stats.published || 0
    );


    setText(
        "scheduledAnnouncements",
        stats.scheduled || 0
    );


    setText(
        "draftAnnouncements",
        stats.draft || 0
    );

}


/* =========================================================
   TABLE
========================================================= */

function renderAnnouncements(
    announcements
) {

    const tbody =
        document.getElementById(
            "announcementsTableBody"
        );

    const loading =
        document.getElementById(
            "announcementLoading"
        );

    const empty =
        document.getElementById(
            "announcementEmpty"
        );


    tbody.innerHTML = "";


    if (loading) {

        loading.style.display = "none";

    }


    if (!announcements.length) {

        if (empty) {

            empty.style.display = "flex";

        }

        updateAnnouncementCount(0);

        return;

    }


    if (empty) {

        empty.style.display = "none";

    }


    announcements.forEach(
        function (announcement) {

            tbody.appendChild(
                createAnnouncementRow(
                    announcement
                )
            );

        }
    );


    updateAnnouncementCount(
        announcements.length
    );

}


function createAnnouncementRow(
    announcement
) {

    const tr =
        document.createElement("tr");


    const status =
        String(
            announcement.status || ""
        ).toUpperCase();


    tr.innerHTML = `

        <td>

            <div class="announcement-cell">

                <div class="announcement-title">

                    ${escapeHtml(
                        announcement.title
                    )}

                </div>

                <div class="announcement-description">

                    ${escapeHtml(
                        announcement.description
                    )}

                </div>

            </div>

        </td>


        <td>
            ${escapeHtml(
                announcement.campus_name || "-"
            )}
        </td>


        <td>

            <span class="status-badge status-draft">

                ${escapeHtml(
                    announcement.target_summary ||
                    "Campus"
                )}

            </span>

        </td>


        <td>
            ${formatDateTime(
                announcement.publish_from
            )}
        </td>


        <td>
            ${formatDateTime(
                announcement.publish_until
            )}
        </td>


        <td>

            <span class="status-badge ${getStatusClass(status)}">

                ${formatStatus(status)}

            </span>

        </td>


        <td>
            ${escapeHtml(
                announcement.created_by_name || "-"
            )}
        </td>


        <td>

            <div class="action-group">

                <button
                    type="button"
                    class="action-btn view-announcement"
                    title="View">

                    👁

                </button>


                <button
                    type="button"
                    class="action-btn edit-announcement"
                    title="Edit">

                    ✎

                </button>


                <button
                    type="button"
                    class="action-btn toggle-announcement"
                    title="Publish / Archive">

                    ${status === "PUBLISHED"
                        ? "◼"
                        : "▶"}

                </button>


                <button
                    type="button"
                    class="action-btn delete-announcement"
                    title="Delete">

                    🗑

                </button>

            </div>

        </td>

    `;


    tr.querySelector(
        ".view-announcement"
    ).addEventListener(
        "click",
        function () {

            openAnnouncementDrawer(
                announcement.announcement_id
            );

        }
    );


    tr.querySelector(
        ".edit-announcement"
    ).addEventListener(
        "click",
        function () {

            editAnnouncement(
                announcement.announcement_id
            );

        }
    );


    tr.querySelector(
        ".toggle-announcement"
    ).addEventListener(
        "click",
        function () {

            toggleAnnouncement(
                announcement
            );

        }
    );


    tr.querySelector(
        ".delete-announcement"
    ).addEventListener(
        "click",
        function () {

            deleteAnnouncement(
                announcement.announcement_id
            );

        }
    );


    return tr;

}


/* =========================================================
   OPTIONS
========================================================= */

async function loadAnnouncementOptions() {

    try {

        const response =
            await fetch(
                "/api/admin/announcements/options"
            );


        if (!response.ok) {

            throw new Error(
                "Options unavailable"
            );

        }


        const data =
            await response.json();


        if (!data.success) {

            return;

        }


        fillSelect(
            "announcementCampus",
            data.campuses,
            "campus_id",
            "campus_name",
            "All Campuses"
        );


        fillSelect(
            "announcementFormCampus",
            data.campuses,
            "campus_id",
            "campus_name",
            "Select Campus"
        );


        fillSelect(
            "targetCampus",
            data.campuses,
            "campus_id",
            "campus_name",
            "No Campus Target"
        );


        fillSelect(
            "targetRole",
            data.roles,
            "role_id",
            "role_name",
            "No Role Target"
        );


        fillSelect(
            "targetCourse",
            data.courses,
            "course_id",
            "course_name",
            "No Course Target"
        );


        fillSelect(
            "targetBranch",
            data.branches,
            "branch_id",
            "branch_name",
            "No Branch Target"
        );


        fillSelect(
            "targetBatch",
            data.sessions,
            "session_id",
            "session_name",
            "No Batch Target"
        );


    } catch (error) {

        console.error(
            "Announcement options error:",
            error
        );

    }

}


function fillSelect(
    id,
    items,
    valueKey,
    textKey,
    firstText
) {

    const select =
        document.getElementById(id);


    if (!select) return;


    select.innerHTML = "";


    const first =
        document.createElement("option");


    first.value = "";

    first.textContent =
        firstText;


    select.appendChild(first);


    (items || []).forEach(
        function (item) {

            const option =
                document.createElement(
                    "option"
                );

            option.value =
                item[valueKey];

            option.textContent =
                item[textKey];

            select.appendChild(
                option
            );

        }
    );

}


/* =========================================================
   CREATE
========================================================= */

function openAnnouncementModal(
    announcement = null
) {

    const overlay =
        document.getElementById(
            "announcementModalOverlay"
        );


    const form =
        document.getElementById(
            "announcementForm"
        );


    form.reset();


    document.getElementById(
        "announcementId"
    ).value =
        announcement?.announcement_id || "";


    document.getElementById(
        "announcementModalTitle"
    ).textContent =
        announcement
            ? "Edit Announcement"
            : "Create Announcement";


    if (announcement) {

        document.getElementById(
            "announcementTitle"
        ).value =
            announcement.title || "";


        document.getElementById(
            "announcementDescription"
        ).value =
            announcement.description || "";


        document.getElementById(
            "announcementFormCampus"
        ).value =
            announcement.campus_id || "";


        document.getElementById(
            "announcementFormStatus"
        ).value =
            announcement.status || "DRAFT";


        document.getElementById(
            "announcementPublishFrom"
        ).value =
            toDatetimeLocal(
                announcement.publish_from
            );


        document.getElementById(
            "announcementPublishUntil"
        ).value =
            toDatetimeLocal(
                announcement.publish_until
            );

    }


    overlay.classList.add("show");

}


function closeAnnouncementModal() {

    document
        .getElementById(
            "announcementModalOverlay"
        )
        ?.classList.remove("show");

}


/* =========================================================
   SAVE
========================================================= */

async function saveAnnouncement(
    event
) {

    event.preventDefault();


    const id =
        getValue(
            "announcementId"
        );


    const targets = [];


    addTarget(
        targets,
        "ROLE",
        getValue("targetRole")
    );


    addTarget(
        targets,
        "CAMPUS",
        getValue("targetCampus")
    );


    addTarget(
        targets,
        "COURSE",
        getValue("targetCourse")
    );


    addTarget(
        targets,
        "BRANCH",
        getValue("targetBranch")
    );


    addTarget(
        targets,
        "BATCH",
        getValue("targetBatch")
    );


    const payload = {

        title:
            getValue(
                "announcementTitle"
            ),

        description:
            getValue(
                "announcementDescription"
            ),

        campus_id:
            getValue(
                "announcementFormCampus"
            ),

        publish_from:
            getValue(
                "announcementPublishFrom"
            ),

        publish_until:
            getValue(
                "announcementPublishUntil"
            ),

        status:
            getValue(
                "announcementFormStatus"
            ),

        targets: targets

    };


    if (
        !payload.title ||
        !payload.description ||
        !payload.campus_id
    ) {

        alert(
            "Title, description and campus are required."
        );

        return;

    }


    const url =
        id
            ? "/api/admin/announcements/" + id
            : "/api/admin/announcements";


    const method =
        id ? "PUT" : "POST";


    try {

        const response =
            await fetch(
                url,
                {

                    method: method,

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


        const data =
            await response.json();


        if (!response.ok ||
            !data.success) {

            throw new Error(
                data.message ||
                "Unable to save announcement"
            );

        }


        closeAnnouncementModal();

        loadAnnouncements();


        alert(
            id
                ? "Announcement updated successfully."
                : "Announcement created successfully."
        );


    } catch (error) {

        console.error(error);

        alert(
            error.message
        );

    }

}


function addTarget(
    array,
    type,
    id
) {

    if (!id) return;


    array.push({

        target_type: type,

        target_id: id

    });

}


/* =========================================================
   EDIT
========================================================= */

async function editAnnouncement(id) {

    try {

        const response =
            await fetch(
                "/api/admin/announcements/" +
                id
            );


        const data =
            await response.json();


        if (!data.success) {

            throw new Error(
                data.message
            );

        }


        openAnnouncementModal(
            data.announcement
        );


        clearTargetSelections();


        (data.targets || []).forEach(
            function (target) {

                const map = {

                    ROLE:
                        "targetRole",

                    CAMPUS:
                        "targetCampus",

                    COURSE:
                        "targetCourse",

                    BRANCH:
                        "targetBranch",

                    BATCH:
                        "targetBatch"

                };


                const element =
                    document.getElementById(
                        map[target.target_type]
                    );


                if (element) {

                    element.value =
                        target.target_id;

                }

            }
        );


    } catch (error) {

        alert(
            error.message
        );

    }

}


function clearTargetSelections() {

    [
        "targetRole",
        "targetCampus",
        "targetCourse",
        "targetBranch",
        "targetBatch"
    ].forEach(
        function (id) {

            const element =
                document.getElementById(id);

            if (element) {

                element.value = "";

            }

        }
    );

}


/* =========================================================
   PUBLISH / ARCHIVE
========================================================= */

async function toggleAnnouncement(
    announcement
) {

    const current =
        String(
            announcement.status || ""
        ).toUpperCase();


    let newStatus;


    if (current === "PUBLISHED") {

        newStatus = "ARCHIVED";

    } else {

        newStatus = "PUBLISHED";

    }


    if (
        !confirm(
            `Change announcement status to ${newStatus}?`
        )
    ) {

        return;

    }


    try {

        const response =
            await fetch(
                "/api/admin/announcements/" +
                announcement.announcement_id,
                {

                    method: "PUT",

                    headers: {
                        "Content-Type":
                            "application/json"
                    },

                    body:
                        JSON.stringify({
                            status: newStatus
                        })

                }
            );


        const data =
            await response.json();


        if (!response.ok ||
            !data.success) {

            throw new Error(
                data.message
            );

        }


        loadAnnouncements();


    } catch (error) {

        alert(
            error.message
        );

    }

}


/* =========================================================
   DELETE
========================================================= */

async function deleteAnnouncement(id) {

    if (
        !confirm(
            "Are you sure you want to delete this announcement?"
        )
    ) {

        return;

    }


    try {

        const response =
            await fetch(
                "/api/admin/announcements/" +
                id,
                {

                    method: "DELETE"

                }
            );


        const data =
            await response.json();


        if (!response.ok ||
            !data.success) {

            throw new Error(
                data.message
            );

        }


        loadAnnouncements();


    } catch (error) {

        alert(
            error.message
        );

    }

}


/* =========================================================
   DRAWER
========================================================= */

async function openAnnouncementDrawer(
    id
) {

    const drawer =
        document.getElementById(
            "announcementDrawer"
        );

    const overlay =
        document.getElementById(
            "announcementDrawerOverlay"
        );

    const body =
        document.getElementById(
            "announcementDrawerBody"
        );


    body.innerHTML =
        "Loading...";


    drawer.classList.add("show");

    overlay.classList.add("show");


    try {

        const response =
            await fetch(
                "/api/admin/announcements/" +
                id
            );


        const data =
            await response.json();


        if (!data.success) {

            throw new Error(
                data.message
            );

        }


        const a =
            data.announcement;


        const targets =
            data.targets || [];


        body.innerHTML = `

            <div class="drawer-title">

                ${escapeHtml(
                    a.title
                )}

            </div>


            <div class="drawer-description">

                ${escapeHtml(
                    a.description
                )}

            </div>


            <div class="drawer-detail-grid">

                ${drawerDetail(
                    "Campus",
                    a.campus_name
                )}

                ${drawerDetail(
                    "Status",
                    formatStatus(a.status)
                )}

                ${drawerDetail(
                    "Publish From",
                    formatDateTime(a.publish_from)
                )}

                ${drawerDetail(
                    "Publish Until",
                    formatDateTime(a.publish_until)
                )}

                ${drawerDetail(
                    "Created By",
                    a.created_by_name
                )}

                ${drawerDetail(
                    "Created At",
                    formatDateTime(a.created_at)
                )}

            </div>


            <div class="target-section">

                <div class="target-heading">

                    <h3>
                        Target Audience
                    </h3>

                </div>

                ${
                    targets.length
                    ?
                    targets.map(
                        function (target) {

                            return `
                                <div class="drawer-detail"
                                     style="margin-top:8px;">

                                    <label>
                                        ${escapeHtml(
                                            target.target_type
                                        )}
                                    </label>

                                    <strong>
                                        ${escapeHtml(
                                            target.target_name ||
                                            target.target_id
                                        )}
                                    </strong>

                                </div>
                            `;

                        }
                    ).join("")
                    :
                    `
                        <div class="target-note">
                            No specific target configured.
                        </div>
                    `
                }

            </div>

        `;


    } catch (error) {

        body.innerHTML =
            `<p>${escapeHtml(
                error.message
            )}</p>`;

    }

}


function drawerDetail(
    label,
    value
) {

    return `

        <div class="drawer-detail">

            <label>
                ${escapeHtml(label)}
            </label>

            <strong>
                ${escapeHtml(
                    value || "-"
                )}
            </strong>

        </div>

    `;

}


function closeAnnouncementDrawer() {

    document
        .getElementById(
            "announcementDrawer"
        )
        ?.classList.remove("show");


    document
        .getElementById(
            "announcementDrawerOverlay"
        )
        ?.classList.remove("show");

}


/* =========================================================
   PAGINATION
========================================================= */

function renderAnnouncementPagination() {

    const container =
        document.getElementById(
            "announcementPagination"
        );


    const previous =
        document.getElementById(
            "prevAnnouncementPage"
        );


    const next =
        document.getElementById(
            "nextAnnouncementPage"
        );


    container.innerHTML = "";


    previous.disabled =
        announcementPage <= 1;


    next.disabled =
        announcementPage >=
        announcementTotalPages;


    for (
        let i = 1;
        i <= announcementTotalPages;
        i++
    ) {

        const button =
            document.createElement(
                "span"
            );


        button.className =
            "page-number" +
            (
                i === announcementPage
                    ? " active"
                    : ""
            );


        button.textContent = i;


        button.addEventListener(
            "click",
            function () {

                announcementPage = i;

                loadAnnouncements();

            }
        );


        container.appendChild(
            button
        );

    }

}


/* =========================================================
   UI HELPERS
========================================================= */

function showAnnouncementLoading() {

    const tbody =
        document.getElementById(
            "announcementsTableBody"
        );


    const loading =
        document.getElementById(
            "announcementLoading"
        );


    const empty =
        document.getElementById(
            "announcementEmpty"
        );


    tbody.innerHTML = "";


    loading.style.display =
        "flex";


    empty.style.display =
        "none";

}


function showAnnouncementError(
    message
) {

    const loading =
        document.getElementById(
            "announcementLoading"
        );


    loading.style.display =
        "flex";


    loading.innerHTML = `

        <h3>
            Unable to load announcements
        </h3>

        <p>
            ${escapeHtml(message)}
        </p>

    `;

}


function updateAnnouncementCount(
    count
) {

    setText(
        "announcementCount",
        count
    );


    setText(
        "announcementResultText",
        `Showing ${count} announcements`
    );

}


function setText(
    id,
    value
) {

    const element =
        document.getElementById(id);


    if (element) {

        element.textContent =
            value;

    }

}


function getValue(id) {

    return (
        document.getElementById(id)
            ?.value
            ?.trim()
        || ""
    );

}


/* =========================================================
   FORMAT
========================================================= */

function getStatusClass(status) {

    if (status === "PUBLISHED") {

        return "status-published";

    }

    if (status === "ARCHIVED") {

        return "status-archived";

    }

    return "status-draft";

}


function formatStatus(status) {

    return String(
        status || "-"
    )
        .replaceAll("_", " ")
        .toLowerCase()
        .replace(
            /\b\w/g,
            function (char) {

                return char.toUpperCase();

            }
        );

}


function formatDateTime(value) {

    if (!value) return "-";


    const date =
        new Date(
            value
        );


    if (isNaN(date.getTime())) {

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


function toDatetimeLocal(value) {

    if (!value) return "";


    const date =
        new Date(value);


    if (isNaN(date.getTime())) {

        return "";

    }


    const pad =
        function (number) {

            return String(number)
                .padStart(2, "0");

        };


    return (
        date.getFullYear() +
        "-" +
        pad(date.getMonth() + 1) +
        "-" +
        pad(date.getDate()) +
        "T" +
        pad(date.getHours()) +
        ":" +
        pad(date.getMinutes())
    );

}


/* =========================================================
   ESCAPE
========================================================= */

function escapeHtml(value) {

    if (
        value === null ||
        value === undefined
    ) {

        return "";

    }


    return String(value)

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