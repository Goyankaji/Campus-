/**
 * HIGHER AUTHORITY PORTAL — COMMON JAVASCRIPT
 * Theme persistence, responsive navigation, notification badge, and alert toasts.
 */

(function () {
    // 1. Initialize Theme from localStorage
    const savedTheme = localStorage.getItem("campus-admin-theme") || localStorage.getItem("campus-theme") || "light";
    document.documentElement.setAttribute("data-theme", savedTheme);

    document.addEventListener("DOMContentLoaded", () => {
        updateThemeIcon(savedTheme);

        // Theme toggle button
        const themeBtn = document.getElementById("themeToggleBtn");
        if (themeBtn) {
            themeBtn.addEventListener("click", () => {
                const current = document.documentElement.getAttribute("data-theme") || "light";
                const nextTheme = current === "dark" ? "light" : "dark";
                document.documentElement.setAttribute("data-theme", nextTheme);
                localStorage.setItem("campus-admin-theme", nextTheme);
                localStorage.setItem("campus-theme", nextTheme);
                updateThemeIcon(nextTheme);
            });
        }

        // Mobile drawer toggle
        const menuToggle = document.getElementById("menuToggleBtn");
        const sidebar = document.querySelector(".authority-sidebar");
        if (menuToggle && sidebar) {
            menuToggle.addEventListener("click", (e) => {
                e.stopPropagation();
                sidebar.classList.toggle("open");
            });

            document.addEventListener("click", (e) => {
                if (sidebar.classList.contains("open") && !sidebar.contains(e.target) && e.target !== menuToggle) {
                    sidebar.classList.remove("open");
                }
            });
        }

        // Fetch unread notifications badge
        fetchNotificationBadge();
    });

    function updateThemeIcon(theme) {
        const icon = document.getElementById("themeIcon");
        if (icon) {
            if (theme === "dark") {
                icon.className = "fa-solid fa-sun";
            } else {
                icon.className = "fa-solid fa-moon";
            }
        }
    }

    async function fetchNotificationBadge() {
        try {
            const res = await fetch("/api/authority/notifications");
            const data = await res.json();
            if (data.success && data.notifications) {
                const unread = data.notifications.filter(n => !n.is_read).length;
                const badge = document.getElementById("notifBadge");
                if (badge) {
                    if (unread > 0) {
                        badge.textContent = unread > 99 ? "99+" : unread;
                        badge.style.display = "inline-flex";
                    } else {
                        badge.style.display = "none";
                    }
                }
            }
        } catch (e) {
            // silent fail
        }
    }
})();

// Global Utilities
function escapeHtml(str) {
    if (!str) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function showToast(message, type = "info") {
    let container = document.getElementById("toastContainer");
    if (!container) {
        container = document.createElement("div");
        container.id = "toastContainer";
        container.className = "toast-container";
        document.body.appendChild(container);
    }

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    let icon = "fa-circle-info";
    if (type === "success") icon = "fa-circle-check";
    if (type === "error") icon = "fa-circle-exclamation";

    toast.innerHTML = `<i class="fa-solid ${icon}"></i><span>${escapeHtml(message)}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = "0";
        toast.style.transform = "translateY(10px)";
        setTimeout(() => toast.remove(), 300);
    }, 3500);
}
