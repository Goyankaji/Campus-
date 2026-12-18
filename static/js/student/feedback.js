/* STUDENT FEEDBACK & GRIEVANCE JS */
document.addEventListener("DOMContentLoaded", function () {
    setupFeedbackForm();
    setupGrievanceForm();
    loadMyTickets();
});

function setupFeedbackForm() {
    var form = document.getElementById("studentFeedbackForm");
    if (!form) return;

    // Star rating picker
    var stars = form.querySelectorAll(".star-rating-btn");
    var ratingInput = document.getElementById("ratingValueInput");

    stars.forEach(function (star, index) {
        star.addEventListener("click", function () {
            var val = index + 1;
            if (ratingInput) ratingInput.value = val;
            stars.forEach(function (s, i) {
                if (i <= index) {
                    s.classList.add("active");
                    s.style.color = "#f59e0b";
                } else {
                    s.classList.remove("active");
                    s.style.color = "var(--border-color-strong)";
                }
            });
        });
    });

    form.addEventListener("submit", function (e) {
        e.preventDefault();
        var payload = {
            subject: document.getElementById("feedbackSubject").value.trim(),
            message: document.getElementById("feedbackMessage").value.trim(),
            rating: parseInt(ratingInput ? ratingInput.value : 5)
        };

        fetch("/api/student/feedback", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        })
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (res.success) {
                window.showStudentToast(res.message, "success");
                form.reset();
            } else {
                window.showStudentToast(res.message, "error");
            }
        });
    });
}

function setupGrievanceForm() {
    var form = document.getElementById("studentGrievanceForm");
    if (!form) return;

    form.addEventListener("submit", function (e) {
        e.preventDefault();
        var payload = {
            subject: document.getElementById("grievanceSubject").value.trim(),
            message: document.getElementById("grievanceMessage").value.trim(),
            priority: document.getElementById("grievancePriority").value
        };

        fetch("/api/student/complaints", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        })
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (res.success) {
                window.showStudentToast(res.message, "success");
                form.reset();
                loadMyTickets();
            } else {
                window.showStudentToast(res.message, "error");
            }
        });
    });
}

function loadMyTickets() {
    var list = document.getElementById("myTicketsList");
    if (!list) return;

    fetch("/api/student/my-tickets")
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (!res.success) return;
            var tickets = res.data || [];

            if (tickets.length === 0) {
                list.innerHTML = '<div style="text-align: center; color: var(--text-dim); padding: 24px;">No grievance tickets filed yet.</div>';
                return;
            }

            list.innerHTML = tickets.map(function (t) {
                var statusColor = "var(--warning)";
                if (t.status === "RESOLVED") statusColor = "var(--success)";
                if (t.status === "CLOSED") statusColor = "var(--text-dim)";

                var responseHtml = t.response 
                    ? '<div style="background: var(--bg-hover); padding: 10px 14px; border-radius: var(--radius-sm); margin-top: 10px; font-size: 12.5px;"><strong style="color: var(--primary);">Official Admin Response:</strong><p style="color: var(--text-main); margin-top: 2px;">' + escapeHtml(t.response) + '</p></div>' 
                    : '<div style="font-size: 12px; color: var(--text-dim); margin-top: 6px;"><i class="fa-regular fa-clock"></i> Pending admin review</div>';

                return '<div style="background: var(--bg-surface-elevated); border: 1px solid var(--border-color); border-radius: var(--radius-md); padding: 16px; margin-bottom: 12px;">' +
                    '<div style="display: flex; justify-content: space-between; align-items: flex-start;">' +
                        '<div>' +
                            '<strong style="color: var(--text-main); font-size: 14px;">' + escapeHtml(t.subject) + '</strong>' +
                            '<div style="font-size: 12px; color: var(--text-muted); margin-top: 2px;">Category: ' + t.category + ' &bull; Priority: ' + t.priority + '</div>' +
                        '</div>' +
                        '<span style="font-size: 11.5px; font-weight: 700; color: ' + statusColor + '; padding: 3px 8px; border-radius: 4px; background: var(--bg-surface);">' + t.status + '</span>' +
                    '</div>' +
                    '<div style="font-size: 13px; color: var(--text-muted); margin-top: 8px;">' + escapeHtml(t.message) + '</div>' +
                    responseHtml +
                    '<div style="font-size: 11px; color: var(--text-dim); margin-top: 8px;">Submitted on ' + (t.created_at_formatted || '') + '</div>' +
                '</div>';
            }).join("");
        });
}
