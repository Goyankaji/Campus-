/* STUDENT PLACEMENTS DIRECTORY JS */
var allDrives = [];

document.addEventListener("DOMContentLoaded", function () {
    loadDrives();
    setupFilters();
});

function loadDrives() {
    var grid = document.getElementById("drivesGrid");
    if (!grid) return;

    grid.innerHTML = '<div style="grid-column: 1/-1; text-align: center; padding: 40px; color: var(--text-muted);"><i class="fa-solid fa-spinner fa-spin" style="font-size: 24px; margin-bottom: 8px;"></i><br>Loading placement drives...</div>';

    fetch("/api/student/placements?status=ALL")
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (res.success) {
                allDrives = res.data || [];
                renderDrives(allDrives);
            }
        })
        .catch(function (err) {
            grid.innerHTML = '<div style="grid-column: 1/-1; text-align: center; color: var(--danger); padding: 40px;">Failed to load placement drives. Please try again.</div>';
        });
}

function renderDrives(drives) {
    var grid = document.getElementById("drivesGrid");
    if (!grid) return;

    if (drives.length === 0) {
        grid.innerHTML = '<div style="grid-column: 1/-1; text-align: center; padding: 48px; background: var(--bg-surface); border: 1px solid var(--border-color); border-radius: var(--radius-lg); color: var(--text-muted);"><i class="fa-solid fa-briefcase" style="font-size: 36px; margin-bottom: 12px; opacity: 0.5;"></i><br>No placement drives match your filter criteria.</div>';
        return;
    }

    grid.innerHTML = drives.map(function (d) {
        var eligBadge = d.is_eligible 
            ? '<span class="badge-pill badge-eligible" title="You meet all eligibility criteria"><i class="fa-solid fa-circle-check"></i> Eligible</span>'
            : '<span class="badge-pill badge-ineligible" title="' + escapeHtml(d.failure_reasons.join('; ')) + '"><i class="fa-solid fa-circle-xmark"></i> Not Eligible</span>';

        var actionBtn = '';
        if (d.has_applied) {
            actionBtn = '<span class="badge-pill badge-applied"><i class="fa-solid fa-check"></i> Applied (' + d.application_status + ')</span>';
        } else if (d.is_eligible && d.drive_status === "OPEN") {
            actionBtn = '<button type="button" class="btn-student btn-student-primary" onclick="openApplyModal(\'' + d.drive_id + '\', \'' + escapeHtml(d.drive_name) + '\')"><i class="fa-solid fa-paper-plane"></i> Apply Now</button>';
        } else {
            actionBtn = '<a href="/student/placements/' + d.drive_id + '" class="btn-student btn-student-outline">View Details</a>';
        }

        return '<div class="drive-card">' +
            '<div class="drive-card-header">' +
                '<div style="display: flex; align-items: center; gap: 14px;">' +
                    '<div class="drive-company-badge">' + escapeHtml((d.company_name || 'C').substring(0, 2).toUpperCase()) + '</div>' +
                    '<div>' +
                        '<div style="font-weight: 700; color: var(--text-main); font-size: 15px;">' + escapeHtml(d.company_name) + '</div>' +
                        '<div style="font-size: 12px; color: var(--text-muted);">' + escapeHtml(d.work_location || 'Pan India') + '</div>' +
                    '</div>' +
                '</div>' +
                eligBadge +
            '</div>' +
            '<div class="drive-card-body">' +
                '<div>' +
                    '<div style="font-size: 16px; font-weight: 700; color: var(--text-main);">' + escapeHtml(d.job_role) + '</div>' +
                    '<div style="font-size: 12.5px; color: var(--text-muted); margin-top: 4px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;">' + escapeHtml(d.job_description || 'High impact engineering role.') + '</div>' +
                '</div>' +
                '<div style="display: flex; flex-direction: column; gap: 6px; margin-top: 8px;">' +
                    '<div class="drive-meta-row">' +
                        '<span class="drive-meta-item"><i class="fa-solid fa-money-bill-wave"></i> Package:</span>' +
                        '<strong style="color: var(--success); font-size: 14px;">' + (d.package_lpa ? d.package_lpa + ' LPA' : 'Competitive') + '</strong>' +
                    '</div>' +
                    '<div class="drive-meta-row">' +
                        '<span class="drive-meta-item"><i class="fa-solid fa-graduation-cap"></i> Min CGPA:</span>' +
                        '<span>' + (d.minimum_cgpa ? d.minimum_cgpa.toFixed(2) : 'No min cutoff') + '</span>' +
                    '</div>' +
                    '<div class="drive-meta-row">' +
                        '<span class="drive-meta-item"><i class="fa-regular fa-calendar"></i> Drive Date:</span>' +
                        '<span>' + (d.drive_date || 'TBD') + '</span>' +
                    '</div>' +
                '</div>' +
            '</div>' +
            '<div class="drive-card-footer">' +
                '<a href="/student/placements/' + d.drive_id + '" style="font-size: 13px; color: var(--primary); font-weight: 600;">Details &amp; Rounds &rarr;</a>' +
                actionBtn +
            '</div>' +
        '</div>';
    }).join("");
}

function setupFilters() {
    var searchInput = document.getElementById("driveSearchInput");
    var eligFilter = document.getElementById("driveEligibilityFilter");

    function applyFilters() {
        var term = (searchInput ? searchInput.value : "").toLowerCase().trim();
        var elig = eligFilter ? eligFilter.value : "ALL";

        var filtered = allDrives.filter(function (d) {
            var matchesTerm = !term || 
                d.drive_name.toLowerCase().includes(term) || 
                d.company_name.toLowerCase().includes(term) || 
                d.job_role.toLowerCase().includes(term);

            var matchesElig = true;
            if (elig === "ELIGIBLE") matchesElig = d.is_eligible;
            if (elig === "INELIGIBLE") matchesElig = !d.is_eligible;

            return matchesTerm && matchesElig;
        });

        renderDrives(filtered);
    }

    if (searchInput) searchInput.addEventListener("input", applyFilters);
    if (eligFilter) eligFilter.addEventListener("change", applyFilters);
}

window.openApplyModal = function (driveId, driveName) {
    var modal = document.getElementById("applyModal");
    var titleEl = document.getElementById("applyModalDriveName");
    var idInput = document.getElementById("applyModalDriveId");

    if (titleEl) titleEl.textContent = driveName;
    if (idInput) idInput.value = driveId;
    if (modal) modal.classList.add("show");
};

window.closeApplyModal = function () {
    var modal = document.getElementById("applyModal");
    if (modal) modal.classList.remove("show");
};

window.confirmSubmitApplication = function () {
    var driveId = document.getElementById("applyModalDriveId").value;
    var btn = document.getElementById("confirmApplyBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Submitting..."; }

    fetch("/api/student/apply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ drive_id: driveId })
    })
    .then(function (res) { return res.json(); })
    .then(function (res) {
        if (btn) { btn.disabled = false; btn.textContent = "Confirm & Apply"; }
        closeApplyModal();

        if (res.success) {
            window.showStudentToast(res.message, "success");
            loadDrives();
        } else {
            window.showStudentToast(res.message, "error");
        }
    })
    .catch(function (err) {
        if (btn) { btn.disabled = false; btn.textContent = "Confirm & Apply"; }
        window.showStudentToast("Network error submitting application.", "error");
    });
};
