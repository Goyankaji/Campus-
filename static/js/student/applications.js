/* STUDENT APPLICATIONS TRACKER JS */
document.addEventListener("DOMContentLoaded", function () {
    loadApplications();
});

function loadApplications() {
    var container = document.getElementById("applicationsContainer");
    if (!container) return;

    container.innerHTML = '<div style="text-align: center; padding: 40px; color: var(--text-muted);"><i class="fa-solid fa-spinner fa-spin" style="font-size: 24px;"></i><br>Loading your applications...</div>';

    fetch("/api/student/applications")
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (!res.success) return;
            var apps = res.data || [];

            if (apps.length === 0) {
                container.innerHTML = '<div style="text-align: center; padding: 60px 20px; background: var(--bg-surface); border: 1px solid var(--border-color); border-radius: var(--radius-lg);"><i class="fa-solid fa-folder-open" style="font-size: 40px; color: var(--text-dim); margin-bottom: 14px;"></i><h3 style="font-size: 16px; color: var(--text-main);">No Applications Found</h3><p style="color: var(--text-muted); font-size: 13.5px; margin-top: 6px;">You have not applied for any placement drives yet.</p><a href="/student/placements" class="btn-student btn-student-primary" style="margin-top: 16px;"><i class="fa-solid fa-briefcase"></i> Explore Placement Drives</a></div>';
                return;
            }

            container.innerHTML = apps.map(function (a) {
                var badgeClass = "badge-applied";
                if (a.application_status === "SHORTLISTED") badgeClass = "badge-shortlisted";
                if (a.application_status === "REJECTED") badgeClass = "badge-ineligible";

                var roundsHtml = '';
                if (a.rounds && a.rounds.length > 0) {
                    roundsHtml = '<div style="margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--border-color);">' +
                        '<div style="font-size: 12.5px; font-weight: 700; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 10px;">Selection Process &amp; Rounds</div>' +
                        '<div style="display: flex; flex-direction: column; gap: 8px;">' +
                        a.rounds.map(function (r) {
                            var statusIcon = '<i class="fa-regular fa-clock" style="color: var(--text-dim);"></i>';
                            if (r.result_status === "PASSED") statusIcon = '<i class="fa-solid fa-check-circle" style="color: var(--success);"></i>';
                            if (r.result_status === "FAILED") statusIcon = '<i class="fa-solid fa-times-circle" style="color: var(--danger);"></i>';
                            if (r.result_status === "SCHEDULED") statusIcon = '<i class="fa-solid fa-calendar-check" style="color: var(--primary);"></i>';

                            return '<div style="display: flex; align-items: center; justify-content: space-between; font-size: 13px; background: var(--bg-surface-elevated); padding: 8px 12px; border-radius: var(--radius-sm);">' +
                                '<div style="display: flex; align-items: center; gap: 8px;">' + statusIcon + '<span>Round ' + r.round_number + ': <strong>' + escapeHtml(r.round_name) + '</strong></span></div>' +
                                '<span style="font-size: 12px; font-weight: 600; color: var(--text-muted);">' + (r.result_status || 'PENDING') + '</span>' +
                            '</div>';
                        }).join("") +
                        '</div></div>';
                }

                return '<div class="student-card" style="margin-bottom: 20px;">' +
                    '<div style="display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px;">' +
                        '<div>' +
                            '<div style="font-size: 18px; font-weight: 700; color: var(--text-main);">' + escapeHtml(a.company_name) + '</div>' +
                            '<div style="font-size: 13.5px; color: var(--text-muted); margin-top: 2px;">' + escapeHtml(a.job_role) + ' &bull; ' + (a.package_lpa ? a.package_lpa + ' LPA' : 'Best in Industry') + '</div>' +
                            '<div style="font-size: 12px; color: var(--text-dim); margin-top: 6px;">Applied on: ' + (a.applied_at_formatted || 'N/A') + '</div>' +
                        '</div>' +
                        '<div style="display: flex; align-items: center; gap: 10px;">' +
                            '<span class="badge-pill ' + badgeClass + '">' + a.application_status + '</span>' +
                            '<a href="/student/placements/' + a.drive_id + '" class="btn-student btn-student-outline" style="padding: 6px 12px; font-size: 12.5px;">View Drive</a>' +
                        '</div>' +
                    '</div>' +
                    roundsHtml +
                '</div>';
            }).join("");
        })
        .catch(function (err) {
            container.innerHTML = '<div style="color: var(--danger); text-align: center; padding: 24px;">Failed to load applications.</div>';
        });
}
