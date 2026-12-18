/* =========================================================
   CAMPUS PLACEMENT MANAGEMENT SYSTEM
   TUTOR (CLASS MENTOR) PORTAL - COMMON JAVASCRIPT
   Poornima College of Engineering
   ========================================================= */

document.addEventListener("DOMContentLoaded", () => {
    initTheme();
    setupMobileNav();
    fetchNotificationBadge();
});

// Theme Management (synchronized with campus-admin-theme)
function initTheme() {
    const savedTheme = localStorage.getItem("campus-admin-theme") || "dark";
    document.documentElement.setAttribute("data-theme", savedTheme);
    updateThemeIcon(savedTheme);
}

function toggleTheme() {
    const current = document.documentElement.getAttribute("data-theme") || "dark";
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("campus-admin-theme", next);
    updateThemeIcon(next);
}

function updateThemeIcon(theme) {
    const themeBtn = document.getElementById("themeToggleBtn");
    if (!themeBtn) return;
    const icon = themeBtn.querySelector("i");
    if (!icon) return;

    if (theme === "light") {
        icon.className = "fa-solid fa-moon";
        themeBtn.title = "Switch to Dark Mode";
    } else {
        icon.className = "fa-solid fa-sun";
        themeBtn.title = "Switch to Light Mode";
    }
}

// Mobile Sidebar
function setupMobileNav() {
    const toggleBtn = document.getElementById("mobileSidebarToggle");
    const sidebar = document.querySelector(".tutor-sidebar");
    if (toggleBtn && sidebar) {
        toggleBtn.addEventListener("click", () => {
            sidebar.classList.toggle("open");
        });
    }
}

// Notification Badge
async function fetchNotificationBadge() {
    try {
        const badge = document.getElementById("notifBadge");
        if (!badge) return;
        const res = await fetch("/api/tutor/notifications");
        const data = await res.json();
        if (data.success && data.notifications) {
            const unread = data.notifications.filter(n => !n.is_read).length;
            if (unread > 0) {
                badge.textContent = unread;
                badge.style.display = "inline-flex";
            } else {
                badge.style.display = "none";
            }
        }
    } catch (e) {
        console.error("Failed to fetch notification badge:", e);
    }
}

// Toast System
function showToast(message, type = "info") {
    let container = document.getElementById("toastContainer");
    if (!container) {
        container = document.createElement("div");
        container.id = "toastContainer";
        document.body.appendChild(container);
    }

    const toast = document.createElement("div");
    toast.className = `toast ${type}`;

    let iconClass = "fa-solid fa-circle-info";
    if (type === "success") iconClass = "fa-solid fa-circle-check";
    if (type === "danger" || type === "error") iconClass = "fa-solid fa-triangle-exclamation";
    if (type === "warning") iconClass = "fa-solid fa-circle-exclamation";

    toast.innerHTML = `<i class="${iconClass}"></i><span>${message}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.animation = "toastSlideIn 0.3s ease reverse";
        setTimeout(() => toast.remove(), 280);
    }, 3500);
}

// Helper: Escape HTML
function escapeHtml(str) {
    if (!str) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}
