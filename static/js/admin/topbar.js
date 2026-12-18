/* =========================================================
   CAMPUS ADMIN PORTAL
   TOPBAR JS
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    initializeTheme();
    initializeMobileSidebar();
    initializeNotificationDropdown();
    initializeProfileDropdown();
    initializeGlobalSearch();
    initializeOutsideClick();

});


/* =========================================================
   1. THEME
========================================================= */

function initializeTheme() {

    const themeToggle = document.getElementById("themeToggle");

    if (!themeToggle) return;

    const savedTheme = localStorage.getItem("campus-admin-theme") || localStorage.getItem("campus-theme");

    /*
        Default = dark
        light  = html.light-mode
        dark   = no light-mode class
    */

    if (savedTheme === "light") {
        document.documentElement.classList.add("light-mode");
    } else {
        document.documentElement.classList.remove("light-mode");
    }

    updateThemeIcon();

    themeToggle.addEventListener("click", function () {

        document.documentElement.classList.toggle("light-mode");

        const isLight =
            document.documentElement.classList.contains("light-mode");

        localStorage.setItem(
            "campus-admin-theme",
            isLight ? "light" : "dark"
        );
        localStorage.setItem(
            "campus-theme",
            isLight ? "light" : "dark"
        );

        updateThemeIcon();

    });

}


function updateThemeIcon() {

    const themeToggle = document.getElementById("themeToggle");

    if (!themeToggle) return;

    const icon = themeToggle.querySelector("i");

    if (!icon) return;

    const isLight =
        document.documentElement.classList.contains("light-mode");

    if (isLight) {

        icon.className = "fa-solid fa-moon";

        themeToggle.setAttribute(
            "aria-label",
            "Switch to dark mode"
        );

        themeToggle.setAttribute(
            "title",
            "Dark mode"
        );

    } else {

        icon.className = "fa-solid fa-sun";

        themeToggle.setAttribute(
            "aria-label",
            "Switch to light mode"
        );

        themeToggle.setAttribute(
            "title",
            "Light mode"
        );

    }

}


/* =========================================================
   2. MOBILE SIDEBAR
========================================================= */

function initializeMobileSidebar() {

    const menuButton =
        document.getElementById("mobileMenuBtn");

    const sidebar =
        document.querySelector(".admin-sidebar");

    const overlay =
        document.querySelector(".admin-sidebar-overlay");

    const closeButton =
        document.querySelector(".admin-sidebar-close");

    if (!menuButton || !sidebar) return;


    menuButton.addEventListener("click", function () {

        sidebar.classList.add("mobile-open");

        if (overlay) {
            overlay.classList.add("show");
        }

        document.body.classList.add("sidebar-open");

    });


    if (closeButton) {

        closeButton.addEventListener("click", function () {
            closeMobileSidebar();
        });

    }


    if (overlay) {

        overlay.addEventListener("click", function () {
            closeMobileSidebar();
        });

    }


    /*
        Close sidebar when clicking a navigation link
        on mobile.
    */

    const sidebarLinks =
        sidebar.querySelectorAll("a");

    sidebarLinks.forEach(function (link) {

        link.addEventListener("click", function () {

            if (window.innerWidth <= 768) {
                closeMobileSidebar();
            }

        });

    });


    /*
        Close with ESC
    */

    document.addEventListener("keydown", function (event) {

        if (event.key === "Escape") {

            if (
                sidebar.classList.contains("mobile-open")
            ) {
                closeMobileSidebar();
            }

        }

    });

}


function closeMobileSidebar() {

    const sidebar =
        document.querySelector(".admin-sidebar");

    const overlay =
        document.querySelector(".admin-sidebar-overlay");

    if (sidebar) {
        sidebar.classList.remove("mobile-open");
    }

    if (overlay) {
        overlay.classList.remove("show");
    }

    document.body.classList.remove("sidebar-open");

}


/* =========================================================
   3. NOTIFICATION DROPDOWN
========================================================= */

function initializeNotificationDropdown() {

    const notificationButton =
        document.getElementById("notificationBtn");

    const notificationDropdown =
        document.getElementById("notificationDropdown");

    if (!notificationButton || !notificationDropdown) {
        return;
    }


    notificationButton.addEventListener(
        "click",
        function (event) {

            event.stopPropagation();

            closeProfileDropdown();

            notificationDropdown.classList.toggle("show");

        }
    );


    /*
        Mark all notifications as read
    */

    const markAllButton =
        document.getElementById("markAllNotifications");

    if (markAllButton) {

        markAllButton.addEventListener(
            "click",
            function (event) {

                event.stopPropagation();

                markNotificationsRead();

            }
        );

    }

}


/* =========================================================
   MARK NOTIFICATIONS READ
========================================================= */

function markNotificationsRead() {

    const badge =
        document.querySelector(".admin-notification-badge");

    if (badge) {

        badge.textContent = "0";

        badge.style.display = "none";

    }

    const unreadItems =
        document.querySelectorAll(
            ".admin-notification-item.unread"
        );

    unreadItems.forEach(function (item) {

        item.classList.remove("unread");

    });


    /*
        Backend API can be connected later.

        Example:

        fetch("/api/admin/notifications/read-all", {
            method: "PATCH"
        });
    */

}


/* =========================================================
   4. PROFILE DROPDOWN
========================================================= */

function initializeProfileDropdown() {

    const profileButton =
        document.getElementById("profileBtn");

    const profileDropdown =
        document.getElementById("profileDropdown");

    if (!profileButton || !profileDropdown) {
        return;
    }


    profileButton.addEventListener(
        "click",
        function (event) {

            event.stopPropagation();

            closeNotificationDropdown();

            const isOpen =
                profileDropdown.classList.toggle("show");

            profileButton.classList.toggle(
                "active",
                isOpen
            );

        }
    );

}


/* =========================================================
   CLOSE PROFILE
========================================================= */

function closeProfileDropdown() {

    const dropdown =
        document.getElementById("profileDropdown");

    const button =
        document.getElementById("profileBtn");

    if (dropdown) {
        dropdown.classList.remove("show");
    }

    if (button) {
        button.classList.remove("active");
    }

}


/* =========================================================
   CLOSE NOTIFICATIONS
========================================================= */

function closeNotificationDropdown() {

    const dropdown =
        document.getElementById("notificationDropdown");

    if (dropdown) {
        dropdown.classList.remove("show");
    }

}


/* =========================================================
   5. GLOBAL SEARCH
========================================================= */

function initializeGlobalSearch() {

    const searchInput =
        document.getElementById("globalSearch");

    const searchResults =
        document.getElementById("globalSearchResults");

    if (!searchInput) return;


    /*
        Ctrl + K
    */

    document.addEventListener("keydown", function (event) {

        if (
            (event.ctrlKey || event.metaKey) &&
            event.key.toLowerCase() === "k"
        ) {

            event.preventDefault();

            searchInput.focus();

            searchInput.select();

        }

    });


    /*
        Search typing
    */

    searchInput.addEventListener(
        "input",
        function () {

            const query =
                searchInput.value.trim().toLowerCase();

            if (!query) {

                if (searchResults) {
                    searchResults.classList.remove("show");
                    searchResults.innerHTML = "";
                }

                return;
            }

            performGlobalSearch(query);

        }
    );


    /*
        Enter key
    */

    searchInput.addEventListener(
        "keydown",
        function (event) {

            if (event.key === "Enter") {

                event.preventDefault();

                const query =
                    searchInput.value.trim();

                if (!query) return;

                performGlobalSearch(
                    query.toLowerCase(),
                    true
                );

            }

        }
    );

}


/* =========================================================
   GLOBAL SEARCH
========================================================= */

function performGlobalSearch(
    query,
    navigate = false
) {

    const searchResults =
        document.getElementById(
            "globalSearchResults"
        );

    if (!searchResults) return;


    /*
        Admin modules.

        Ye frontend search hai.
        Actual database-wide search later
        backend ke through connect karenge.
    */

    const modules = [

        {
            title: "Placement Overview",
            subtitle: "Placement statistics and overview",
            icon: "fa-chart-line",
            url: "/admin/placement-overview"
        },

        {
            title: "Companies",
            subtitle: "Manage placement companies",
            icon: "fa-building",
            url: "/admin/companies"
        },

        {
            title: "Placement Drives",
            subtitle: "Manage placement drives",
            icon: "fa-briefcase",
            url: "/admin/placement-drives"
        },

        {
            title: "Placement Analytics",
            subtitle: "Placement performance analytics",
            icon: "fa-chart-pie",
            url: "/admin/analytics/placement"
        },

        {
            title: "Company Analytics",
            subtitle: "Company-wise analytics",
            icon: "fa-building-circle-check",
            url: "/admin/analytics/company"
        },

        {
            title: "College Analytics",
            subtitle: "College-wise analytics",
            icon: "fa-school",
            url: "/admin/analytics/college"
        },

        {
            title: "Student Management",
            subtitle: "Students, sections and academic data",
            icon: "fa-user-graduate",
            url: "/admin/students"
        },

        {
            title: "Off-Campus",
            subtitle: "Manage off-campus placements",
            icon: "fa-location-dot",
            url: "/admin/off-campus"
        },

        {
            title: "NOC Management",
            subtitle: "Manage NOC requests",
            icon: "fa-file-circle-check",
            url: "/admin/noc"
        },

        {
            title: "Pre-Placed Students",
            subtitle: "Manage pre-placed students",
            icon: "fa-user-check",
            url: "/admin/pre-placed"
        },

        {
            title: "Startup Students",
            subtitle: "Manage startup students",
            icon: "fa-rocket",
            url: "/admin/startup-students"
        },

        {
            title: "User Management",
            subtitle: "Manage portal users",
            icon: "fa-users",
            url: "/admin/users"
        },

        {
            title: "Role Management",
            subtitle: "Manage roles and permissions",
            icon: "fa-user-shield",
            url: "/admin/roles"
        },

        {
            title: "Notifications",
            subtitle: "System notifications",
            icon: "fa-bell",
            url: "/admin/notifications"
        },

        {
            title: "Community",
            subtitle: "Community moderation",
            icon: "fa-comments",
            url: "/admin/community_moderation"
        },

        {
            title: "Feedback",
            subtitle: "Student and faculty feedback",
            icon: "fa-comment-dots",
            url: "/admin/feedback"
        },

        {
            title: "Announcements",
            subtitle: "Manage announcements",
            icon: "fa-bullhorn",
            url: "/admin/announcements"
        },

        {
            title: "Settings",
            subtitle: "Admin portal settings",
            icon: "fa-gear",
            url: "/admin/settings"
        }

    ];


    const results =
        modules.filter(function (module) {

            return (
                module.title
                    .toLowerCase()
                    .includes(query) ||

                module.subtitle
                    .toLowerCase()
                    .includes(query)
            );

        });


    /*
        ENTER
    */

    if (navigate) {

        if (results.length > 0) {
            window.location.href =
                results[0].url;
        }

        return;

    }


    /*
        No results
    */

    if (results.length === 0) {

        searchResults.innerHTML = `
            <div class="admin-notification-empty">
                <i class="fa-solid fa-magnifying-glass"></i>
                <span>No module found</span>
            </div>
        `;

        searchResults.classList.add("show");

        return;

    }


    /*
        Render results
    */

    searchResults.innerHTML =
        results.map(function (module) {

            return `
                <a
                    href="${module.url}"
                    class="admin-search-result-item"
                >

                    <div class="admin-search-result-icon">
                        <i class="fa-solid ${module.icon}"></i>
                    </div>

                    <div class="admin-search-result-content">

                        <div class="admin-search-result-title">
                            ${module.title}
                        </div>

                        <div class="admin-search-result-subtitle">
                            ${module.subtitle}
                        </div>

                    </div>

                </a>
            `;

        }).join("");


    searchResults.classList.add("show");

}


/* =========================================================
   6. OUTSIDE CLICK
========================================================= */

function initializeOutsideClick() {

    document.addEventListener(
        "click",
        function (event) {

            const notificationDropdown =
                document.getElementById(
                    "notificationDropdown"
                );

            const notificationButton =
                document.getElementById(
                    "notificationBtn"
                );

            const profileDropdown =
                document.getElementById(
                    "profileDropdown"
                );

            const profileButton =
                document.getElementById(
                    "profileBtn"
                );

            const searchResults =
                document.getElementById(
                    "globalSearchResults"
                );

            const searchInput =
                document.getElementById(
                    "globalSearch"
                );


            /*
                Notification
            */

            if (
                notificationDropdown &&
                notificationButton &&
                !notificationDropdown.contains(event.target) &&
                !notificationButton.contains(event.target)
            ) {

                closeNotificationDropdown();

            }


            /*
                Profile
            */

            if (
                profileDropdown &&
                profileButton &&
                !profileDropdown.contains(event.target) &&
                !profileButton.contains(event.target)
            ) {

                closeProfileDropdown();

            }


            /*
                Search
            */

            if (
                searchResults &&
                searchInput &&
                !searchResults.contains(event.target) &&
                !searchInput.contains(event.target)
            ) {

                searchResults.classList.remove("show");

            }

        }
    );

}


/* =========================================================
   7. WINDOW RESIZE
========================================================= */

window.addEventListener(
    "resize",
    function () {

        if (window.innerWidth > 768) {
            closeMobileSidebar();
        }

    }
);