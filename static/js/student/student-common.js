/* =========================================================
   CAMPUS PLACEMENT MANAGEMENT SYSTEM
   STUDENT PORTAL - COMMON JAVASCRIPT
   Poornima College of Engineering
========================================================= */

document.addEventListener("DOMContentLoaded", function () {
    initializeTheme();
    initializeMobileSidebar();
    initializeDropdowns();
    initializeActiveNav();
    fetchNotificationBadge();
});

/* --- 1. THEME SWITCHER --- */
function initializeTheme() {
    const themeToggle = document.getElementById("themeToggle");
    if (!themeToggle) return;

    // Use same localStorage key as Admin portal for seamless parity
    const savedTheme = localStorage.getItem("campus-admin-theme") || localStorage.getItem("campus-theme");

    if (savedTheme === "light") {
        document.documentElement.classList.add("light-mode");
    } else {
        document.documentElement.classList.remove("light-mode");
    }

    updateThemeIcon();

    themeToggle.addEventListener("click", function () {
        document.documentElement.classList.toggle("light-mode");
        const isLight = document.documentElement.classList.contains("light-mode");
        localStorage.setItem("campus-admin-theme", isLight ? "light" : "dark");
        localStorage.setItem("campus-theme", isLight ? "light" : "dark");
        updateThemeIcon();
    });
}

function updateThemeIcon() {
    const themeToggle = document.getElementById("themeToggle");
    if (!themeToggle) return;

    const icon = themeToggle.querySelector("i");
    if (!icon) return;

    const isLight = document.documentElement.classList.contains("light-mode");
    if (isLight) {
        icon.className = "fa-solid fa-moon";
        themeToggle.setAttribute("title", "Switch to dark mode");
    } else {
        icon.className = "fa-solid fa-sun";
        themeToggle.setAttribute("title", "Switch to light mode");
    }
}

/* --- 2. MOBILE SIDEBAR --- */
function initializeMobileSidebar() {
    const toggleBtn = document.getElementById("studentMobileMenuBtn");
    const sidebar = document.getElementById("studentSidebar");
    const closeBtn = document.getElementById("studentSidebarClose");

    if (toggleBtn && sidebar) {
        toggleBtn.addEventListener("click", function (e) {
            e.stopPropagation();
            sidebar.classList.toggle("open");
        });
    }

    if (closeBtn && sidebar) {
        closeBtn.addEventListener("click", function () {
            sidebar.classList.remove("open");
        });
    }

    document.addEventListener("click", function (e) {
        if (sidebar && sidebar.classList.contains("open")) {
            if (!sidebar.contains(e.target) && (!toggleBtn || !toggleBtn.contains(e.target))) {
                sidebar.classList.remove("open");
            }
        }
    });
}

/* --- 3. DROPDOWNS (Profile & Notifications) --- */
function initializeDropdowns() {
    const dropdownTriggers = document.querySelectorAll("[data-student-dropdown]");

    dropdownTriggers.forEach(function (trigger) {
        trigger.addEventListener("click", function (e) {
            e.stopPropagation();
            const targetId = trigger.getAttribute("data-student-dropdown");
            const targetMenu = document.getElementById(targetId);

            // Close other open dropdowns
            document.querySelectorAll(".student-dropdown-menu.show").forEach(function (menu) {
                if (menu !== targetMenu) {
                    menu.classList.remove("show");
                }
            });

            if (targetMenu) {
                targetMenu.classList.toggle("show");
            }
        });
    });

    document.addEventListener("click", function () {
        document.querySelectorAll(".student-dropdown-menu.show").forEach(function (menu) {
            menu.classList.remove("show");
        });
    });
}

/* --- 4. ACTIVE NAVIGATION LINK --- */
function initializeActiveNav() {
    const currentPath = window.location.pathname.toLowerCase();
    const navItems = document.querySelectorAll(".student-nav-item");

    navItems.forEach(function (item) {
        const href = item.getAttribute("href");
        if (href) {
            const itemPath = href.toLowerCase();
            if (currentPath === itemPath || (itemPath !== "/student/dashboard" && currentPath.startsWith(itemPath))) {
                item.classList.add("active");
            } else {
                item.classList.remove("active");
            }
        }
    });
}

/* --- 5. NOTIFICATION BADGE POLLING --- */
function fetchNotificationBadge() {
    fetch("/api/student/notifications")
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (data.success) {
                const unread = data.unread_count || 0;
                const dot = document.getElementById("studentNotifBadge");
                const navBadge = document.getElementById("studentNotifNavBadge");

                if (dot) {
                    if (unread > 0) {
                        dot.textContent = unread > 99 ? "99+" : unread;
                        dot.style.display = "flex";
                    } else {
                        dot.style.display = "none";
                    }
                }

                if (navBadge) {
                    if (unread > 0) {
                        navBadge.textContent = unread;
                        navBadge.style.display = "inline-block";
                    } else {
                        navBadge.style.display = "none";
                    }
                }

                // Render in dropdown if present
                const previewList = document.getElementById("studentNotifDropdownList");
                if (previewList && data.data) {
                    if (data.data.length === 0) {
                        previewList.innerHTML = '<div style="padding: 16px; text-align: center; color: var(--text-dim); font-size: 13px;">No notifications</div>';
                    } else {
                        previewList.innerHTML = data.data.slice(0, 5).map(function (n) {
                            return '<div style="padding: 10px 16px; border-bottom: 1px solid var(--border-color); font-size: 12.5px; opacity: ' + (n.is_read ? '0.7' : '1') + ';">' +
                                '<div style="font-weight: 600; color: var(--text-main);">' + escapeHtml(n.title) + '</div>' +
                                '<div style="color: var(--text-muted); margin-top: 2px;">' + escapeHtml(n.message) + '</div>' +
                                '<div style="color: var(--text-dim); font-size: 11px; margin-top: 4px;">' + (n.created_at_formatted || '') + '</div>' +
                            '</div>';
                        }).join("");
                    }
                }
            }
        })
        .catch(function (err) {
            console.warn("Unable to fetch notification badge:", err);
        });
}

/* --- 6. TOAST NOTIFICATIONS --- */
window.showStudentToast = function (message, type) {
    type = type || "info";
    let container = document.querySelector(".student-toast-container");
    if (!container) {
        container = document.createElement("div");
        container.className = "student-toast-container";
        document.body.appendChild(container);
    }

    const toast = document.createElement("div");
    toast.className = "student-toast";

    let icon = "fa-circle-info";
    let color = "var(--info)";
    if (type === "success") { icon = "fa-circle-check"; color = "var(--success)"; }
    else if (type === "error") { icon = "fa-circle-exclamation"; color = "var(--danger)"; }
    else if (type === "warning") { icon = "fa-triangle-exclamation"; color = "var(--warning)"; }

    toast.innerHTML = '<i class="fa-solid ' + icon + '" style="color: ' + color + '; font-size: 16px;"></i><span>' + escapeHtml(message) + '</span>';
    container.appendChild(toast);

    setTimeout(function () {
        toast.style.opacity = "0";
        toast.style.transform = "translateX(100%)";
        toast.style.transition = "all 0.3s ease";
        setTimeout(function () { toast.remove(); }, 300);
    }, 4000);
};

function escapeHtml(str) {
    if (!str) return "";
    var div = document.createElement("div");
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
}
