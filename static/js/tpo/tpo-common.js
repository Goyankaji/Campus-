/* =========================================================
   CAMPUS PLACEMENT MANAGEMENT SYSTEM
   TPO PORTAL - COMMON JAVASCRIPT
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

    // Use shared theme key across entire portal ecosystem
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
    const toggleBtn = document.getElementById("tpoMobileMenuBtn");
    const sidebar = document.getElementById("tpoSidebar");
    const closeBtn = document.getElementById("tpoSidebarClose");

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

/* --- 3. DROPDOWNS --- */
function initializeDropdowns() {
    const dropdownTriggers = document.querySelectorAll("[data-tpo-dropdown]");

    dropdownTriggers.forEach(function (trigger) {
        trigger.addEventListener("click", function (e) {
            e.stopPropagation();
            const targetId = trigger.getAttribute("data-tpo-dropdown");
            const targetMenu = document.getElementById(targetId);

            document.querySelectorAll(".tpo-dropdown-menu.show").forEach(function (menu) {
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
        document.querySelectorAll(".tpo-dropdown-menu.show").forEach(function (menu) {
            menu.classList.remove("show");
        });
    });
}

/* --- 4. ACTIVE NAVIGATION LINK --- */
function initializeActiveNav() {
    const currentPath = window.location.pathname.toLowerCase().replace(/\/+$/, "") || "/";
    const currentSearch = window.location.search.toLowerCase();
    const currentFull = currentPath + currentSearch;
    const navItems = Array.from(document.querySelectorAll(".tpo-nav-item"));

    navItems.forEach((item) => item.classList.remove("active"));

    // 1. Exact full match including query string (e.g. /tpo/requests?type=noc, /tpo/reports?tab=branch)
    let matched = navItems.find((item) => {
        const href = (item.getAttribute("href") || "").toLowerCase().replace(/\/+$/, "");
        return href && href === currentFull;
    });

    // 2. Fallback for /tpo/reports without ?tab= -> highlight stats; /tpo/requests without ?type= handled in step 3
    if (!matched && currentPath === "/tpo/reports") {
        matched = navItems.find((item) => (item.getAttribute("href") || "").toLowerCase() === "/tpo/reports?tab=stats");
    }

    // 3. Exact pathname match (links without query params, avoiding /tpo/drives matching /tpo/drives/create)
    if (!matched) {
        matched = navItems.find((item) => {
            const raw = (item.getAttribute("href") || "").toLowerCase();
            if (!raw || raw.includes("?")) return false;
            return raw.replace(/\/+$/, "") === currentPath;
        });
    }

    // 4. Longest prefix match for detail sub-routes (e.g. /tpo/drives/<id>, /tpo/companies/<id>, /tpo/applications/<id>)
    if (!matched) {
        let bestLen = -1;
        navItems.forEach((item) => {
            const raw = (item.getAttribute("href") || "").toLowerCase();
            if (!raw || raw.includes("?")) return;
            const cleanHref = raw.replace(/\/+$/, "");
            if (cleanHref !== "/tpo/dashboard" && currentPath.startsWith(cleanHref + "/") && cleanHref.length > bestLen) {
                bestLen = cleanHref.length;
                matched = item;
            }
        });
    }

    if (matched) {
        matched.classList.add("active");
        if (typeof matched.scrollIntoView === "function") {
            matched.scrollIntoView({ block: "nearest" });
        }
    }
}

/* --- 5. NOTIFICATION BADGE --- */
async function fetchNotificationBadge() {
    const badge = document.getElementById("tpoNotifBadge");
    const navBadge = document.getElementById("tpoNotifNavBadge");
    const dropdownList = document.getElementById("tpoNotifDropdownList");

    try {
        const res = await fetch("/api/tpo/notifications?limit=5");
        if (!res.ok) return;
        const data = await res.json();

        if (data.success && data.notifications) {
            const unreadCount = data.unread_count || 0;

            if (badge) {
                badge.innerText = unreadCount;
                badge.style.display = unreadCount > 0 ? "inline-block" : "none";
            }
            if (navBadge) {
                navBadge.innerText = unreadCount;
                navBadge.style.display = unreadCount > 0 ? "inline-block" : "none";
            }

            if (dropdownList) {
                if (data.notifications.length === 0) {
                    dropdownList.innerHTML = `<div style="padding: 16px; text-align: center; color: var(--text-dim); font-size: 12.5px;">No notifications.</div>`;
                } else {
                    dropdownList.innerHTML = data.notifications.map(n => `
                        <div style="padding: 10px 14px; border-bottom: 1px solid var(--border-color); font-size: 12.5px; ${!n.is_read ? 'background: rgba(59,130,246,0.06);' : ''}">
                            <div style="font-weight: 700; color: var(--text-main);">${escapeHtml(n.title)}</div>
                            <div style="color: var(--text-muted); font-size: 11.5px; margin-top: 2px;">${escapeHtml(n.message)}</div>
                            <div style="color: var(--text-dim); font-size: 10px; margin-top: 4px;">${n.created_at_formatted || ''}</div>
                        </div>
                    `).join("");
                }
            }
        }
    } catch (e) {
        // Silently fail on network/auth issue
    }
}

/* --- 6. UTILITY FUNCTIONS --- */
function escapeHtml(str) {
    if (!str) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function showToast(message, type = "success") {
    const existing = document.getElementById("tpoToast");
    if (existing) existing.remove();

    const toast = document.createElement("div");
    toast.id = "tpoToast";
    toast.style.position = "fixed";
    toast.style.bottom = "24px";
    toast.style.right = "24px";
    toast.style.padding = "12px 20px";
    toast.style.borderRadius = "8px";
    toast.style.fontWeight = "600";
    toast.style.fontSize = "13.5px";
    toast.style.zIndex = "99999";
    toast.style.boxShadow = "0 8px 24px rgba(0,0,0,0.3)";
    toast.style.display = "flex";
    toast.style.alignItems = "center";
    toast.style.gap = "10px";
    toast.style.transition = "all 0.3s ease";

    if (type === "success") {
        toast.style.background = "#10b981";
        toast.style.color = "#ffffff";
        toast.innerHTML = `<i class="fa-solid fa-circle-check"></i> ${escapeHtml(message)}`;
    } else {
        toast.style.background = "#ef4444";
        toast.style.color = "#ffffff";
        toast.innerHTML = `<i class="fa-solid fa-circle-exclamation"></i> ${escapeHtml(message)}`;
    }

    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = "0";
        setTimeout(() => toast.remove(), 300);
    }, 3500);
}
