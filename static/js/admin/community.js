/* =========================================================
   CAMPUS ADMIN
   COMMUNITY MANAGEMENT
========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    () => {

        const state = {

            posts: [],

            filteredPosts: [],

            currentPage: 1,

            pageSize: 10,

            currentPost: null

        };


        initialize();


        /* =================================================
           INITIALIZE
        ================================================= */

        async function initialize() {

            bindEvents();

            await loadCommunity();

        }


        /* =================================================
           EVENTS
        ================================================= */

        function bindEvents() {

            document
                .getElementById(
                    "refreshCommunityBtn"
                )
                ?.addEventListener(
                    "click",
                    loadCommunity
                );


            document
                .getElementById(
                    "exportCommunityBtn"
                )
                ?.addEventListener(
                    "click",
                    exportCommunity
                );


            document
                .getElementById(
                    "communitySearch"
                )
                ?.addEventListener(
                    "input",
                    applyFilters
                );


            document
                .getElementById(
                    "communityCategory"
                )
                ?.addEventListener(
                    "change",
                    applyFilters
                );


            document
                .getElementById(
                    "communityStatus"
                )
                ?.addEventListener(
                    "change",
                    applyFilters
                );


            document
                .getElementById(
                    "resetCommunityFilters"
                )
                ?.addEventListener(
                    "click",
                    resetFilters
                );


            document
                .getElementById(
                    "prevCommunityPage"
                )
                ?.addEventListener(
                    "click",
                    () => {

                        if (
                            state.currentPage > 1
                        ) {

                            state.currentPage--;

                            renderTable();

                        }

                    }
                );


            document
                .getElementById(
                    "nextCommunityPage"
                )
                ?.addEventListener(
                    "click",
                    () => {

                        const totalPages =
                            Math.max(
                                1,
                                Math.ceil(
                                    state.filteredPosts.length /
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
                .getElementById(
                    "closeCommunityDrawer"
                )
                ?.addEventListener(
                    "click",
                    closeDrawer
                );


            document
                .getElementById(
                    "communityDrawerOverlay"
                )
                ?.addEventListener(
                    "click",
                    closeDrawer
                );

        }


        /* =================================================
           LOAD
        ================================================= */

        async function loadCommunity() {

            setLoading(true);

            try {

                const response =
                    await fetch(
                        "/api/admin/community"
                    );


                const result =
                    await response.json();


                if (!response.ok) {

                    throw new Error(
                        result.message ||
                        "Unable to load community."
                    );

                }


                state.posts =
                    Array.isArray(
                        result.posts
                    )
                        ? result.posts
                        : [];


                updateStats();

                applyFilters();

            }
            catch (error) {

                console.error(
                    "Community error:",
                    error
                );


                state.posts = [];

                updateStats();

                applyFilters();


                showToast(
                    error.message ||
                    "Unable to load community.",
                    "error"
                );

            }
            finally {

                setLoading(false);

            }

        }


        /* =================================================
           FILTER
        ================================================= */

        function applyFilters() {

            const search =
                (
                    document
                        .getElementById(
                            "communitySearch"
                        )
                        ?.value ||
                    ""
                )
                .trim()
                .toLowerCase();


            const category =
                document
                    .getElementById(
                        "communityCategory"
                    )
                    ?.value ||
                "";


            const status =
                document
                    .getElementById(
                        "communityStatus"
                    )
                    ?.value ||
                "";


            state.filteredPosts =
                state.posts.filter(
                    post => {

                        const searchable = [

                            post.title,

                            post.content,

                            post.username,

                            post.email,

                            post.category,

                            post.campus_name

                        ]
                            .filter(Boolean)
                            .join(" ")
                            .toLowerCase();


                        if (
                            search &&
                            !searchable.includes(
                                search
                            )
                        ) {

                            return false;

                        }


                        if (
                            category &&
                            post.category !== category
                        ) {

                            return false;

                        }


                        if (
                            status &&
                            post.status !== status
                        ) {

                            return false;

                        }


                        return true;

                    }
                );


            state.currentPage = 1;

            renderTable();

        }


        /* =================================================
           RESET
        ================================================= */

        function resetFilters() {

            document
                .getElementById(
                    "communitySearch"
                )
                .value = "";


            document
                .getElementById(
                    "communityCategory"
                )
                .value = "";


            document
                .getElementById(
                    "communityStatus"
                )
                .value = "";


            applyFilters();

        }


        /* =================================================
           STATS
        ================================================= */

        function updateStats() {

            setText(
                "totalCommunityPosts",
                state.posts.length
            );


            setText(
                "publishedCommunityPosts",
                state.posts.filter(
                    post =>
                        post.status === "PUBLISHED"
                ).length
            );


            setText(
                "flaggedCommunityPosts",
                state.posts.filter(
                    post =>
                        post.status === "FLAGGED"
                ).length
            );


            setText(
                "hiddenCommunityPosts",
                state.posts.filter(
                    post =>
                        post.status === "HIDDEN"
                ).length
            );

        }


        /* =================================================
           TABLE
        ================================================= */

        function renderTable() {

            const tbody =
                document.getElementById(
                    "communityTableBody"
                );


            const wrapper =
                document.getElementById(
                    "communityTableWrapper"
                );


            const empty =
                document.getElementById(
                    "communityEmpty"
                );


            if (!tbody) {
                return;
            }


            const total =
                state.filteredPosts.length;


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
                    state.currentPage -
                    1
                ) *
                state.pageSize;


            const rows =
                state.filteredPosts.slice(
                    start,
                    start + state.pageSize
                );


            tbody.innerHTML = "";


            if (!rows.length) {

                wrapper.style.display =
                    "none";

                empty.style.display =
                    "block";

            }
            else {

                wrapper.style.display =
                    "block";

                empty.style.display =
                    "none";


                rows.forEach(
                    post => {

                        tbody.appendChild(
                            createRow(post)
                        );

                    }
                );

            }


            setText(
                "communityResultCount",
                `${total} result${total === 1 ? "" : "s"}`
            );


            renderPagination(
                totalPages
            );

        }


        /* =================================================
           ROW
        ================================================= */

        function createRow(post) {

            const tr =
                document.createElement(
                    "tr"
                );


            const author =
                post.username ||
                post.email ||
                "Unknown User";


            const initials =
                getInitials(
                    author
                );


            const status =
                String(
                    post.status ||
                    "PUBLISHED"
                )
                .toLowerCase();


            tr.innerHTML = `

                <td>

                    <div class="community-author">

                        <div
                            class="community-author-avatar"
                        >
                            ${escapeHtml(initials)}
                        </div>

                        <div>

                            <div
                                class="community-author-name"
                            >
                                ${escapeHtml(author)}
                            </div>

                            <div
                                class="community-author-email"
                            >
                                ${escapeHtml(
                                    post.email || ""
                                )}
                            </div>

                        </div>

                    </div>

                </td>


                <td>

                    <div class="community-post">

                        <div
                            class="community-post-title"
                        >
                            ${escapeHtml(
                                post.title
                            )}
                        </div>

                        <div
                            class="community-post-content"
                        >
                            ${escapeHtml(
                                post.content
                            )}
                        </div>

                    </div>

                </td>


                <td>
                    ${escapeHtml(
                        formatLabel(
                            post.category ||
                            "GENERAL"
                        )
                    )}
                </td>


                <td>
                    ${escapeHtml(
                        post.comment_count ||
                        0
                    )}
                </td>


                <td>

                    <span
                        class="
                            community-badge
                            ${status}
                        "
                    >
                        ${escapeHtml(
                            formatLabel(
                                post.status ||
                                "PUBLISHED"
                            )
                        )}
                    </span>

                </td>


                <td>
                    ${escapeHtml(
                        formatDate(
                            post.created_at
                        )
                    )}
                </td>


                <td>

                    <button
                        type="button"
                        class="community-view-btn"
                    >

                        <i class="fas fa-eye"></i>

                        View

                    </button>

                </td>

            `;


            tr.querySelector(
                ".community-view-btn"
            )
            ?.addEventListener(
                "click",
                () => openDrawer(post)
            );


            return tr;

        }


        /* =================================================
           DRAWER
        ================================================= */

        function openDrawer(post) {

            state.currentPost =
                post;


            const drawer =
                document.getElementById(
                    "communityDrawer"
                );


            const overlay =
                document.getElementById(
                    "communityDrawerOverlay"
                );


            const title =
                document.getElementById(
                    "drawerCommunityTitle"
                );


            const body =
                document.getElementById(
                    "communityDrawerBody"
                );


            if (!drawer || !body) {
                return;
            }


            title.textContent =
                post.title ||
                "Post Details";


            body.innerHTML =
                buildDrawer(
                    post
                );


            drawer.classList.add(
                "open"
            );


            overlay.classList.add(
                "open"
            );


            bindDrawerActions();

        }


        function buildDrawer(post) {

            const status =
                post.status ||
                "PUBLISHED";


            return `

                <div class="community-info-grid">

                    <div class="community-info-item">

                        <label>
                            Author
                        </label>

                        <strong>
                            ${escapeHtml(
                                post.username ||
                                post.email ||
                                "Unknown"
                            )}
                        </strong>

                    </div>


                    <div class="community-info-item">

                        <label>
                            Campus
                        </label>

                        <strong>
                            ${escapeHtml(
                                post.campus_name ||
                                "—"
                            )}
                        </strong>

                    </div>


                    <div class="community-info-item">

                        <label>
                            Category
                        </label>

                        <strong>
                            ${escapeHtml(
                                formatLabel(
                                    post.category ||
                                    "GENERAL"
                                )
                            )}
                        </strong>

                    </div>


                    <div class="community-info-item">

                        <label>
                            Status
                        </label>

                        <strong>
                            ${escapeHtml(
                                formatLabel(status)
                            )}
                        </strong>

                    </div>


                    <div class="community-info-item">

                        <label>
                            Comments
                        </label>

                        <strong>
                            ${escapeHtml(
                                post.comment_count ||
                                0
                            )}
                        </strong>

                    </div>


                    <div class="community-info-item">

                        <label>
                            Created
                        </label>

                        <strong>
                            ${escapeHtml(
                                formatDate(
                                    post.created_at
                                )
                            )}
                        </strong>

                    </div>

                </div>


                <div class="community-drawer-section">

                    <div
                        class="
                            community-drawer-section-title
                        "
                    >
                        Post Content
                    </div>

                    <div
                        class="community-drawer-content"
                    >
                        ${escapeHtml(
                            post.content ||
                            ""
                        )}
                    </div>

                </div>


                <div class="community-drawer-section">

                    <div
                        class="
                            community-drawer-section-title
                        "
                    >
                        Comments
                    </div>

                    <div id="communityComments">

                        <div
                            style="
                                color:#9ca3af;
                                font-size:11px;
                            "
                        >
                            Loading comments...
                        </div>

                    </div>

                </div>


                <div class="community-actions">

                    ${
                        post.is_pinned
                        ? `
                            <button
                                type="button"
                                class="
                                    community-action-btn
                                "
                                data-action="unpin"
                            >
                                <i class="fas fa-thumbtack"></i>
                                Unpin
                            </button>
                        `
                        : `
                            <button
                                type="button"
                                class="
                                    community-action-btn
                                    primary
                                "
                                data-action="pin"
                            >
                                <i class="fas fa-thumbtack"></i>
                                Pin
                            </button>
                        `
                    }


                    ${
                        status !== "PUBLISHED"
                        ? `
                            <button
                                type="button"
                                class="
                                    community-action-btn
                                    primary
                                "
                                data-action="publish"
                            >
                                <i class="fas fa-check"></i>
                                Publish
                            </button>
                        `
                        : ""
                    }


                    ${
                        status !== "HIDDEN"
                        ? `
                            <button
                                type="button"
                                class="
                                    community-action-btn
                                    warning
                                "
                                data-action="hide"
                            >
                                <i class="fas fa-eye-slash"></i>
                                Hide
                            </button>
                        `
                        : ""
                    }


                    ${
                        status !== "FLAGGED"
                        ? `
                            <button
                                type="button"
                                class="
                                    community-action-btn
                                    warning
                                "
                                data-action="flag"
                            >
                                <i class="fas fa-flag"></i>
                                Flag
                            </button>
                        `
                        : ""
                    }


                    ${
                        status !== "DELETED"
                        ? `
                            <button
                                type="button"
                                class="
                                    community-action-btn
                                    danger
                                "
                                data-action="delete"
                            >
                                <i class="fas fa-trash"></i>
                                Delete
                            </button>
                        `
                        : ""
                    }

                </div>

            `;

        }


        /* =================================================
           DRAWER ACTIONS
        ================================================= */

        function bindDrawerActions() {

            document
                .querySelectorAll(
                    "[data-action]"
                )
                .forEach(
                    button => {

                        button.addEventListener(
                            "click",
                            () => {

                                updatePost(
                                    button.dataset.action
                                );

                            }
                        );

                    }
                );


            loadComments();

        }


        /* =================================================
           COMMENTS
        ================================================= */

        async function loadComments() {

            if (!state.currentPost) {
                return;
            }


            const container =
                document.getElementById(
                    "communityComments"
                );


            if (!container) {
                return;
            }


            try {

                const response =
                    await fetch(
                        `/api/admin/community/${encodeURIComponent(
                            state.currentPost.post_id
                        )}/comments`
                    );


                const result =
                    await response.json();


                if (!response.ok) {
                    throw new Error(
                        result.message ||
                        "Unable to load comments."
                    );
                }


                const comments =
                    Array.isArray(
                        result.comments
                    )
                        ? result.comments
                        : [];


                if (!comments.length) {

                    container.innerHTML = `
                        <div
                            style="
                                color:#9ca3af;
                                font-size:11px;
                            "
                        >
                            No comments yet.
                        </div>
                    `;

                    return;

                }


                container.innerHTML =
                    comments
                        .map(
                            comment => `

                                <div
                                    class="
                                        community-comment
                                    "
                                >

                                    <div
                                        class="
                                            community-comment-header
                                        "
                                    >

                                        <span
                                            class="
                                                community-comment-user
                                            "
                                        >
                                            ${escapeHtml(
                                                comment.username ||
                                                comment.email ||
                                                "User"
                                            )}
                                        </span>

                                        <span
                                            class="
                                                community-comment-date
                                            "
                                        >
                                            ${escapeHtml(
                                                formatDate(
                                                    comment.created_at
                                                )
                                            )}
                                        </span>

                                    </div>

                                    <div
                                        class="
                                            community-comment-text
                                        "
                                    >
                                        ${escapeHtml(
                                            comment.comment
                                        )}
                                    </div>

                                </div>

                            `
                        )
                        .join("");

            }
            catch (error) {

                console.error(
                    "Comments error:",
                    error
                );


                container.innerHTML = `
                    <div
                        style="
                            color:#dc2626;
                            font-size:11px;
                        "
                    >
                        Unable to load comments.
                    </div>
                `;

            }

        }


        /* =================================================
           UPDATE POST
        ================================================= */

        async function updatePost(
            action
        ) {

            if (!state.currentPost) {
                return;
            }


            const actionMap = {

                pin: "PIN",

                unpin: "UNPIN",

                publish: "PUBLISHED",

                hide: "HIDDEN",

                flag: "FLAGGED",

                delete: "DELETED"

            };


            const mappedAction =
                actionMap[action];


            if (!mappedAction) {
                return;
            }


            try {

                const response =
                    await fetch(
                        `/api/admin/community/${encodeURIComponent(
                            state.currentPost.post_id
                        )}`,
                        {
                            method: "PUT",

                            headers: {
                                "Content-Type":
                                    "application/json"
                            },

                            body:
                                JSON.stringify({
                                    action:
                                        mappedAction
                                })
                        }
                    );


                const result =
                    await response.json();


                if (!response.ok) {

                    throw new Error(
                        result.message ||
                        "Unable to update post."
                    );

                }


                showToast(
                    result.message ||
                    "Post updated successfully.",
                    "success"
                );


                closeDrawer();

                await loadCommunity();

            }
            catch (error) {

                console.error(
                    "Post update error:",
                    error
                );


                showToast(
                    error.message ||
                    "Unable to update post.",
                    "error"
                );

            }

        }


        /* =================================================
           EXPORT
        ================================================= */

        function exportCommunity() {

            const params =
                new URLSearchParams();


            const search =
                document.getElementById(
                    "communitySearch"
                )?.value ||
                "";


            const category =
                document.getElementById(
                    "communityCategory"
                )?.value ||
                "";


            const status =
                document.getElementById(
                    "communityStatus"
                )?.value ||
                "";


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


            if (status) {
                params.set(
                    "status",
                    status
                );
            }


            window.location.href =
                `/api/admin/community/export?${params.toString()}`;

        }


        /* =================================================
           PAGINATION
        ================================================= */

        function renderPagination(
            totalPages
        ) {

            const container =
                document.getElementById(
                    "communityPagination"
                );


            const previous =
                document.getElementById(
                    "prevCommunityPage"
                );


            const next =
                document.getElementById(
                    "nextCommunityPage"
                );


            if (!container) {
                return;
            }


            container.innerHTML = "";


            previous.disabled =
                state.currentPage <= 1;


            next.disabled =
                state.currentPage >=
                totalPages;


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
                    "community-page-number" +
                    (
                        page ===
                        state.currentPage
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


        /* =================================================
           LOADING
        ================================================= */

        function setLoading(
            loading
        ) {

            const loadingElement =
                document.getElementById(
                    "communityLoading"
                );


            const wrapper =
                document.getElementById(
                    "communityTableWrapper"
                );


            const empty =
                document.getElementById(
                    "communityEmpty"
                );


            if (loading) {

                loadingElement.style.display =
                    "flex";

                wrapper.style.display =
                    "none";

                empty.style.display =
                    "none";

            }
            else {

                loadingElement.style.display =
                    "none";

            }

        }


        /* =================================================
           TOAST
        ================================================= */

        function showToast(
            message,
            type = "info"
        ) {

            const toast =
                document.getElementById(
                    "communityToast"
                );


            if (!toast) {
                return;
            }


            toast.textContent =
                message;


            toast.className =
                `community-toast show ${type}`;


            setTimeout(
                () => {

                    toast.classList.remove(
                        "show"
                    );

                },
                3000
            );

        }


        /* =================================================
           CLOSE DRAWER
        ================================================= */

        function closeDrawer() {

            document
                .getElementById(
                    "communityDrawer"
                )
                ?.classList.remove(
                    "open"
                );


            document
                .getElementById(
                    "communityDrawerOverlay"
                )
                ?.classList.remove(
                    "open"
                );

        }


        /* =================================================
           HELPERS
        ================================================= */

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
                    value ||
                    "U"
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
                parts[
                    parts.length - 1
                ][0]
            ).toUpperCase();

        }


        function formatLabel(
            value
        ) {

            return String(
                value ||
                ""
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
                value ??
                ""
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

    }
);