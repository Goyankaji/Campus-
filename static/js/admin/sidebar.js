/* =========================================================
   CAMPUS ADMIN PORTAL
   SIDEBAR JS
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    initializeSidebarNavigation();
    initializeSidebarSections();
    initializeSidebarActiveState();
    initializeSidebarBadges();
    initializeSidebarTooltips();

});


/* =========================================================
   1. SIDEBAR NAVIGATION
========================================================= */

function initializeSidebarNavigation() {

    const sidebar = document.querySelector(".admin-sidebar");

    if (!sidebar) return;

    const links = sidebar.querySelectorAll(
        ".admin-sidebar-nav a"
    );

    links.forEach(function (link) {

        link.addEventListener("click", function () {

            /*
                Mobile par menu automatically close
            */

            if (window.innerWidth <= 768) {

                sidebar.classList.remove("mobile-open");

                const overlay =
                    document.querySelector(
                        ".admin-sidebar-overlay"
                    );

                if (overlay) {
                    overlay.classList.remove("show");
                }

                document.body.classList.remove(
                    "sidebar-open"
                );

            }

        });

    });

}


/* =========================================================
   2. SIDEBAR COLLAPSIBLE SECTIONS
========================================================= */

function initializeSidebarSections() {

    const sectionButtons =
        document.querySelectorAll(
            ".admin-sidebar-section-toggle"
        );

    sectionButtons.forEach(function (button) {

        button.addEventListener(
            "click",
            function (event) {

                event.preventDefault();

                const section =
                    button.closest(
                        ".admin-sidebar-section"
                    );

                if (!section) return;

                const menu =
                    section.querySelector(
                        ".admin-sidebar-submenu"
                    );

                if (!menu) return;

                const isOpen =
                    section.classList.contains("open");


                /*
                    Close other sections
                */

                document
                    .querySelectorAll(
                        ".admin-sidebar-section.open"
                    )
                    .forEach(function (otherSection) {

                        if (otherSection !== section) {

                            otherSection.classList.remove(
                                "open"
                            );

                        }

                    });


                /*
                    Toggle current
                */

                section.classList.toggle(
                    "open",
                    !isOpen
                );

            }
        );

    });

}


/* =========================================================
   3. ACTIVE SIDEBAR ITEM
========================================================= */

function initializeSidebarActiveState() {

    const currentPath =
        window.location.pathname;

    const links =
        document.querySelectorAll(
            ".admin-sidebar-nav a"
        );

    if (!links.length) return;


    let exactMatchFound = false;


    /*
        First priority:
        Exact URL match
    */

    links.forEach(function (link) {

        const href =
            link.getAttribute("href");

        if (!href || href === "#") return;

        let linkPath = href;

        try {
            linkPath =
                new URL(
                    href,
                    window.location.origin
                ).pathname;
        } catch (error) {
            return;
        }


        if (linkPath === currentPath) {

            link.classList.add("active");

            exactMatchFound = true;

            const parentSection =
                link.closest(
                    ".admin-sidebar-section"
                );

            if (parentSection) {
                parentSection.classList.add("open");
            }

        }

    });


    /*
        If exact match doesn't exist,
        find parent path match.
    */

    if (!exactMatchFound) {

        links.forEach(function (link) {

            const href =
                link.getAttribute("href");

            if (!href || href === "#") return;

            let linkPath = href;

            try {
                linkPath =
                    new URL(
                        href,
                        window.location.origin
                    ).pathname;
            } catch (error) {
                return;
            }


            if (
                linkPath !== "/" &&
                currentPath.startsWith(linkPath)
            ) {

                link.classList.add("active");

                const parentSection =
                    link.closest(
                        ".admin-sidebar-section"
                    );

                if (parentSection) {
                    parentSection.classList.add("open");
                }

            }

        });

    }

}


/* =========================================================
   4. SIDEBAR BADGES
========================================================= */

function initializeSidebarBadges() {
    refreshSidebarBadges();
}

async function refreshSidebarBadges() {
    try {
        const res = await fetch("/api/admin/sidebar-counts", {
            headers: { "Accept": "application/json" },
        });
        if (!res.ok) return;
        const body = await res.json();
        const counts = body && body.counts ? body.counts : {};
        document.querySelectorAll("[data-badge-key]").forEach(function (badge) {
            const key = badge.getAttribute("data-badge-key");
            const val = counts[key];
            if (val === undefined || val === null || val === "") {
                return;
            }
            badge.textContent = String(val);
            badge.style.display = "inline-flex";
        });
    } catch (e) {
        // Leave default badge placeholder quietly on transient failures
    }
}

window.refreshSidebarBadges = refreshSidebarBadges;


/* =========================================================
   5. SIDEBAR TOOLTIPS
========================================================= */

function initializeSidebarTooltips() {

    const sidebar =
        document.querySelector(".admin-sidebar");

    if (!sidebar) return;


    const items =
        sidebar.querySelectorAll(
            ".admin-sidebar-nav a"
        );


    items.forEach(function (item) {

        const label =
            item.querySelector(
                ".admin-sidebar-label"
            );

        if (!label) return;

        const text =
            label.textContent.trim();

        if (!text) return;

        item.setAttribute(
            "data-tooltip",
            text
        );

    });

}


/* =========================================================
   6. SIDEBAR SCROLL POSITION
========================================================= */

function initializeSidebarScroll() {

    const sidebar =
        document.querySelector(".admin-sidebar");

    if (!sidebar) return;


    const savedPosition =
        sessionStorage.getItem(
            "campus-admin-sidebar-scroll"
        );


    if (savedPosition) {

        sidebar.scrollTop =
            parseInt(savedPosition, 10);

    }


    sidebar.addEventListener(
        "scroll",
        function () {

            sessionStorage.setItem(
                "campus-admin-sidebar-scroll",
                sidebar.scrollTop
            );

        }
    );

}


/* =========================================================
   7. KEYBOARD NAVIGATION
========================================================= */

document.addEventListener(
    "keydown",
    function (event) {

        /*
            ESC closes mobile sidebar
        */

        if (event.key === "Escape") {

            const sidebar =
                document.querySelector(
                    ".admin-sidebar"
                );

            const overlay =
                document.querySelector(
                    ".admin-sidebar-overlay"
                );

            if (sidebar) {
                sidebar.classList.remove(
                    "mobile-open"
                );
            }

            if (overlay) {
                overlay.classList.remove(
                    "show"
                );
            }

            document.body.classList.remove(
                "sidebar-open"
            );

        }

    }
);


/* =========================================================
   8. MOBILE SIDEBAR OVERLAY
========================================================= */

function initializeSidebarOverlay() {

    const overlay =
        document.querySelector(
            ".admin-sidebar-overlay"
        );

    const sidebar =
        document.querySelector(
            ".admin-sidebar"
        );

    if (!overlay || !sidebar) return;


    overlay.addEventListener(
        "click",
        function () {

            sidebar.classList.remove(
                "mobile-open"
            );

            overlay.classList.remove(
                "show"
            );

            document.body.classList.remove(
                "sidebar-open"
            );

        }
    );

}


/* =========================================================
   9. WINDOW RESIZE
========================================================= */

window.addEventListener(
    "resize",
    function () {

        if (window.innerWidth > 768) {

            const sidebar =
                document.querySelector(
                    ".admin-sidebar"
                );

            const overlay =
                document.querySelector(
                    ".admin-sidebar-overlay"
                );

            if (sidebar) {
                sidebar.classList.remove(
                    "mobile-open"
                );
            }

            if (overlay) {
                overlay.classList.remove(
                    "show"
                );
            }

            document.body.classList.remove(
                "sidebar-open"
            );

        }

    }
);


/* =========================================================
   10. INITIALIZE EXTRA FEATURES
========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    function () {

        initializeSidebarScroll();
        initializeSidebarOverlay();

    }
);