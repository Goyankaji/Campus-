/* STUDENT DASHBOARD JS */
document.addEventListener("DOMContentLoaded", function () {
    loadDashboardStats();
});

function loadDashboardStats() {
    fetch("/api/student/dashboard-stats")
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (!res.success) return;
            var d = res.data;

            var elDrives = document.getElementById("kpiEligibleDrives");
            if (elDrives) elDrives.textContent = d.eligible_drives;

            var elApps = document.getElementById("kpiActiveApplications");
            if (elApps) elApps.textContent = d.active_applications;

            var elOffers = document.getElementById("kpiOffersCount");
            if (elOffers) elOffers.textContent = d.offers_count;

            var elCgpa = document.getElementById("kpiCgpa");
            if (elCgpa) elCgpa.textContent = (d.cgpa !== null && d.cgpa !== undefined) ? Number(d.cgpa).toFixed(2) : "N/A";

            // Upcoming rounds
            var roundsList = document.getElementById("upcomingRoundsList");
            if (roundsList) {
                if (!d.upcoming_rounds || d.upcoming_rounds.length === 0) {
                    roundsList.innerHTML = '<div style="text-align: center; color: var(--text-dim); padding: 24px;">No upcoming rounds or interviews scheduled yet.</div>';
                } else {
                    roundsList.innerHTML = d.upcoming_rounds.map(function (r) {
                        return '<div class="timeline-item">' +
                            '<div class="timeline-bullet"></div>' +
                            '<div class="timeline-content">' +
                                '<div style="font-weight: 700; color: var(--text-main); font-size: 14px;">' + escapeHtml(r.round_name) + '</div>' +
                                '<div style="font-size: 12.5px; color: var(--text-muted); margin-top: 2px;">' + escapeHtml(r.company_name) + ' &bull; ' + escapeHtml(r.drive_name) + '</div>' +
                                '<div style="font-size: 11.5px; color: var(--primary); font-weight: 600; margin-top: 4px;"><i class="fa-regular fa-clock"></i> ' + (r.scheduled_at_formatted || '') + '</div>' +
                            '</div>' +
                        '</div>';
                    }).join("");
                }
            }

            // Recent applications
            var appsList = document.getElementById("recentApplicationsList");
            if (appsList) {
                if (!d.recent_applications || d.recent_applications.length === 0) {
                    appsList.innerHTML = `<div style="text-align: center; color: var(--text-dim); padding: 24px;">You haven't applied to any drives yet. <br><a href="/student/placements" style="color: var(--primary); font-weight: 600; text-decoration: underline; margin-top: 6px; display: inline-block;">Browse Available Drives</a></div>`;
                } else {
                    appsList.innerHTML = d.recent_applications.map(function (a) {
                        var badgeClass = "badge-applied";
                        if (a.application_status === "SHORTLISTED") badgeClass = "badge-shortlisted";
                        if (a.application_status === "REJECTED") badgeClass = "badge-ineligible";

                        return '<div style="display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; background: var(--bg-surface-elevated); border: 1px solid var(--border-color); border-radius: var(--radius-md); margin-bottom: 10px;">' +
                            '<div>' +
                                '<div style="font-weight: 700; color: var(--text-main); font-size: 13.5px;">' + escapeHtml(a.company_name) + '</div>' +
                                '<div style="font-size: 12px; color: var(--text-muted);">' + escapeHtml(a.job_role) + ' &bull; ' + (a.package_lpa ? a.package_lpa + ' LPA' : 'Best in Industry') + '</div>' +
                            '</div>' +
                            '<div style="text-align: right;">' +
                                '<span class="badge-pill ' + badgeClass + '">' + a.application_status + '</span>' +
                                '<div style="font-size: 11px; color: var(--text-dim); margin-top: 4px;">' + (a.applied_at_formatted || '') + '</div>' +
                            '</div>' +
                        '</div>';
                    }).join("");
                }
            }
        })
        .catch(function (err) {
            console.error("Dashboard error:", err);
        });
}
