/**
 * Campus Admin Portal — Placement Drives
 * Poornima College of Engineering
 * Complete Enterprise UI/UX Redesign (Task 3)
 */

(function () {
    "use strict";

    // State
    let allDrives = [];
    let filteredDrives = [];
    let currentPage = 1;
    let pageSize = 25;
    let searchQuery = "";
    let statusFilter = "";
    let sortBy = "sno_asc";
    let activeDrive = null;

    // Helper: format blank cells as em dash
    function formatCell(val) {
        if (val === null || val === undefined || String(val).trim() === "" || String(val).trim() === "None") {
            return "—";
        }
        return String(val);
    }

    // Helper: extract letter monogram
    function getMonogram(name) {
        if (!name) return "D";
        const clean = name.replace(/[^a-zA-Z0-9]/g, "").trim();
        return clean ? clean.charAt(0).toUpperCase() : "D";
    }

    // Helper: format metric value
    function formatMetric(val) {
        if (val === null || val === undefined || String(val).trim() === "" || String(val).trim() === "None") {
            return "—";
        }
        return String(val);
    }

    // Initialize
    document.addEventListener("DOMContentLoaded", function () {
        initEventListeners();
        if (typeof window.initExcelSyncButton === "function") {
            window.initExcelSyncButton("openExcelSyncBtn", async function () {
                await fetchPlacementDrives();
            });
        }
        fetchPlacementDrives();
    });

    function initEventListeners() {
        // Search Input
        const searchInput = document.getElementById("driveSearch");
        const clearBtn = document.getElementById("clearDriveSearch");

        if (searchInput) {
            searchInput.addEventListener("input", function (e) {
                searchQuery = (e.target.value || "").trim().toLowerCase();
                if (clearBtn) {
                    clearBtn.style.display = searchQuery ? "inline-flex" : "none";
                }
                currentPage = 1;
                applyFiltersAndSort();
            });

            searchInput.addEventListener("keydown", function (e) {
                if (e.key === "Escape") {
                    searchInput.value = "";
                    searchQuery = "";
                    if (clearBtn) clearBtn.style.display = "none";
                    currentPage = 1;
                    applyFiltersAndSort();
                }
            });
        }

        if (clearBtn) {
            clearBtn.addEventListener("click", function () {
                if (searchInput) {
                    searchInput.value = "";
                    searchInput.focus();
                }
                searchQuery = "";
                clearBtn.style.display = "none";
                currentPage = 1;
                applyFiltersAndSort();
            });
        }

        // Status Filter
        const statusSelect = document.getElementById("driveStatusFilter");
        if (statusSelect) {
            statusSelect.addEventListener("change", function (e) {
                statusFilter = e.target.value;
                currentPage = 1;
                applyFiltersAndSort();
            });
        }

        // Sort Selector
        const sortSelect = document.getElementById("driveSortBy");
        if (sortSelect) {
            sortSelect.addEventListener("change", function (e) {
                sortBy = e.target.value;
                applyFiltersAndSort();
            });
        }

        // Per Page Selector
        const perPageSelect = document.getElementById("drivesPerPage");
        if (perPageSelect) {
            perPageSelect.addEventListener("change", function (e) {
                pageSize = parseInt(e.target.value, 10) || 25;
                currentPage = 1;
                renderDrivesTable();
            });
        }

        // Refresh Button
        const refreshBtn = document.getElementById("refreshDrivesBtn");
        if (refreshBtn) {
            refreshBtn.addEventListener("click", function () {
                fetchPlacementDrives();
            });
        }

        // Modal Tab Switching
        const tabOverview = document.getElementById("btnTabOverview");
        const tabStats = document.getElementById("btnTabStats");
        const panelOverview = document.getElementById("tabOverview");
        const panelStats = document.getElementById("tabStats");

        if (tabOverview && tabStats) {
            tabOverview.addEventListener("click", function () {
                tabOverview.classList.add("active");
                tabStats.classList.remove("active");
                if (panelOverview) panelOverview.classList.add("active");
                if (panelStats) panelStats.classList.remove("active");
            });

            tabStats.addEventListener("click", function () {
                tabStats.classList.add("active");
                tabOverview.classList.remove("active");
                if (panelStats) panelStats.classList.add("active");
                if (panelOverview) panelOverview.classList.remove("active");
            });
        }

        // Modal Close Buttons & Backdrop Click
        document.querySelectorAll("[data-close-detail]").forEach(function (el) {
            el.addEventListener("click", closeDriveDetail);
        });

        // Global Escape Key to close modal
        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape") {
                const modal = document.getElementById("driveDetailModal");
                if (modal && modal.classList.contains("show")) {
                    closeDriveDetail();
                }
            }
        });
    }

    // Fetch drives from API
    async function fetchPlacementDrives() {
        const tableBody = document.getElementById("drivesTableBody");
        if (tableBody) {
            tableBody.innerHTML = `
                <tr>
                    <td colspan="9" class="table-loading" style="text-align: center; padding: 40px;">
                        <i class="fa-solid fa-spinner fa-spin" style="font-size: 20px; color: #6d4aff; margin-right: 8px;"></i>
                        <span>Loading placement drives from Excel source...</span>
                    </td>
                </tr>
            `;
        }

        try {
            const res = await fetch("/api/admin/placement-drives");
            if (!res.ok) {
                throw new Error(`HTTP error ${res.status}`);
            }
            const body = await res.json();
            if (!body.success) {
                throw new Error(body.message || "Failed to load drives");
            }

            const data = body.data || {};
            allDrives = data.drives || [];

            // Update Summary Stats Cards
            const stats = data.stats || {};
            const heldDrives = Number(stats.held_drives || 0);
            const pendingDrives = Number(stats.pending_drives || 0);
            const totalDrives = Number(stats.total_drives || allDrives.length);
            const pceSelections = Number(stats.total_pce_selections || 0);

            const heldEl = document.getElementById("heldDrivesCount");
            const pendingEl = document.getElementById("pendingDrivesCount");
            const totalEl = document.getElementById("totalDrivesCount");
            const pceEl = document.getElementById("totalPceSelectionsCount");

            if (heldEl) heldEl.textContent = heldDrives;
            if (pendingEl) pendingEl.textContent = pendingDrives;
            if (totalEl) totalEl.textContent = totalDrives;
            if (pceEl) pceEl.textContent = pceSelections;

            const statusSelect = document.getElementById("driveStatusFilter");
            if (statusSelect) {
                const zeroNom = Number(stats.zero_nomination_drives || 0);
                const postponed = Number(stats.postponed_drives || 0);
                const labels = {
                    "": `All Statuses (${totalDrives})`,
                    "Held": `Held Drives (${heldDrives})`,
                    "Pending": `Listed / Pending (${pendingDrives})`,
                    "Zero Nomination": `Zero Nomination (${zeroNom})`,
                    "Postponed": `Postponed (${postponed})`,
                };
                Array.from(statusSelect.options).forEach(function (opt) {
                    if (labels[opt.value] !== undefined) {
                        opt.textContent = labels[opt.value];
                    }
                });
            }

            applyFiltersAndSort();
        } catch (err) {
            console.error("Error fetching placement drives:", err);
            if (tableBody) {
                tableBody.innerHTML = `
                    <tr>
                        <td colspan="9" style="text-align: center; color: #e11d48; padding: 30px;">
                            <i class="fa-solid fa-circle-exclamation" style="margin-right: 8px;"></i>
                            Failed to load placement drives: ${err.message}. Please refresh.
                        </td>
                    </tr>
                `;
            }
        }
    }

    // Filter & Sort
    function applyFiltersAndSort() {
        filteredDrives = allDrives.filter(function (d) {
            // Status filter
            if (statusFilter === "Held") {
                if (!d.is_held) return false;
            } else if (statusFilter === "Pending") {
                if (d.is_held) return false;
            } else if (statusFilter === "Zero Nomination") {
                if (d.status !== "Zero Nomination") return false;
            } else if (statusFilter === "Postponed") {
                if (d.status !== "Postponed") return false;
            }

            // Search query filter
            if (searchQuery) {
                const cname = (d.company_name || "").toLowerCase();
                const pname = (d.parent_company || "").toLowerCase();
                const jrole = (d.job_role || "").toLowerCase();
                const ecode = String(d.employee_code || "").toLowerCase();
                const branches = (d.eligible_course_branches || "").toLowerCase();
                if (
                    !cname.includes(searchQuery) &&
                    !pname.includes(searchQuery) &&
                    !jrole.includes(searchQuery) &&
                    !ecode.includes(searchQuery) &&
                    !branches.includes(searchQuery)
                ) {
                    return false;
                }
            }

            return true;
        });

        // Sorting
        filteredDrives.sort(function (a, b) {
            if (sortBy === "sno_asc") {
                const aSno = a.serial_no !== null ? a.serial_no : 999999;
                const bSno = b.serial_no !== null ? b.serial_no : 999999;
                if (aSno !== bSno) return aSno - bSno;
                return (a.excel_row || 0) - (b.excel_row || 0);
            } else if (sortBy === "sno_desc") {
                const aSno = a.serial_no !== null ? a.serial_no : -1;
                const bSno = b.serial_no !== null ? b.serial_no : -1;
                if (aSno !== bSno) return bSno - aSno;
                return (b.excel_row || 0) - (a.excel_row || 0);
            } else if (sortBy === "name_asc") {
                return (a.company_name || "").localeCompare(b.company_name || "");
            } else if (sortBy === "date_desc") {
                const aDate = a.placement_drive_date || a.drive_date || "";
                const bDate = b.placement_drive_date || b.drive_date || "";
                return bDate.localeCompare(aDate);
            } else if (sortBy === "row_asc") {
                return (a.excel_row || 0) - (b.excel_row || 0);
            }
            return 0;
        });

        renderDrivesTable();
    }

    // Render Table
    function renderDrivesTable() {
        const tableBody = document.getElementById("drivesTableBody");
        const countEl = document.getElementById("driveCount");
        if (!tableBody) return;

        const total = filteredDrives.length;
        if (total === 0) {
            tableBody.innerHTML = `
                <tr>
                    <td colspan="9" style="text-align: center; color: #64748b; padding: 40px;">
                        <i class="fa-solid fa-folder-open" style="font-size: 24px; margin-bottom: 8px; display: block; color: #94a3b8;"></i>
                        No placement drives found matching your criteria.
                    </td>
                </tr>
            `;
            if (countEl) countEl.textContent = "Showing 0 of 0 placement drives";
            renderPagination(0);
            return;
        }

        const maxPage = Math.ceil(total / pageSize);
        if (currentPage > maxPage) currentPage = maxPage;
        if (currentPage < 1) currentPage = 1;

        const startIdx = (currentPage - 1) * pageSize;
        const endIdx = Math.min(startIdx + pageSize, total);
        const paged = filteredDrives.slice(startIdx, endIdx);

        if (countEl) {
            countEl.textContent = `Showing ${startIdx + 1} to ${endIdx} of ${total} placement drives`;
        }

        let html = "";
        paged.forEach(function (drive) {
            const driveId = drive.drive_id || `excel-${drive.serial_no}-${drive.excel_row}`;
            const cname = drive.company_name || "—";
            const pname = drive.parent_company || "";
            const isPhase = pname && pname.toLowerCase() !== cname.toLowerCase();
            const sno = drive.serial_no;
            const snoMarkup = sno !== null && sno !== undefined
                ? `<span class="sno-badge">${sno}</span>`
                : `<span class="sno-badge pending">—</span>`;

            // Status Badge
            const status = drive.status || (drive.is_held ? "Held" : "Pending");
            let statusClass = "status-pending";
            if (status === "Held") statusClass = "status-held";
            else if (status === "Zero Nomination") statusClass = "status-zero-nomination";
            else if (status === "Postponed") statusClass = "status-postponed";

            // Job Profiles Tags
            const profiles = drive.job_profiles || [];
            let profilesMarkup = "—";
            if (profiles.length > 0) {
                profilesMarkup = `<div class="profiles-tag-wrap">` + profiles.map(function (p) {
                    const profTitle = p.job_profile || "Role";
                    return `<span class="profile-tag" title="${profTitle}">${profTitle}</span>`;
                }).join("") + `</div>`;
            } else if (drive.job_role) {
                profilesMarkup = `<div class="profiles-tag-wrap"><span class="profile-tag" title="${drive.job_role}">${drive.job_role}</span></div>`;
            }

            // Package Badge
            const pkg = drive.package_offered || drive.package_lpa;
            const pkgMarkup = pkg
                ? `<span class="package-badge"><i class="fa-solid fa-tag"></i> ${pkg}</span>`
                : `<span class="package-badge empty">—</span>`;

            // Dates & Codes
            const driveDate = formatCell(drive.placement_drive_date || drive.drive_date);
            const deadline = formatCell(drive.google_form_deadline || drive.application_deadline);
            const empCode = formatCell(drive.employee_code);

            html += `
                <tr class="drive-table-row" data-drive-id="${driveId}">
                    <td class="td-sno">${snoMarkup}</td>
                    <td class="td-company">
                        <div class="company-cell">
                            <div class="company-monogram">${getMonogram(cname)}</div>
                            <div class="company-title-wrap">
                                <button type="button" class="company-name-link" data-view-drive="${driveId}">${cname}</button>
                                ${isPhase ? `<span class="parent-company-hint"><i class="fa-regular fa-building"></i> Parent: ${pname}</span>` : ""}
                            </div>
                        </div>
                    </td>
                    <td class="td-profiles">${profilesMarkup}</td>
                    <td class="td-emp" style="text-align: center;">${empCode}</td>
                    <td class="td-date">${driveDate}</td>
                    <td class="td-deadline">${deadline}</td>
                    <td class="td-package">${pkgMarkup}</td>
                    <td class="td-status" style="text-align: center;">
                        <span class="status-pill ${statusClass}">${status}</span>
                    </td>
                    <td class="td-action" style="text-align: center;">
                        <button type="button" class="drive-view-btn" data-view-drive="${driveId}">
                            <i class="fa-regular fa-eye"></i> View Details
                        </button>
                    </td>
                </tr>
            `;
        });

        tableBody.innerHTML = html;

        // Attach View Details Click Listeners
        tableBody.querySelectorAll("[data-view-drive]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const did = btn.getAttribute("data-view-drive");
                openDriveDetail(did);
            });
        });

        renderPagination(total);
    }

    // Pagination
    function renderPagination(total) {
        const nav = document.getElementById("drivePagination");
        if (!nav) return;

        const maxPage = Math.ceil(total / pageSize);
        if (maxPage <= 1) {
            nav.innerHTML = "";
            return;
        }

        let html = "";
        // Prev button
        html += `<button type="button" ${currentPage === 1 ? "disabled" : ""} data-page="${currentPage - 1}" aria-label="Previous page">
            <i class="fa-solid fa-chevron-left"></i>
        </button>`;

        // Page logic with ellipsis
        const pages = [];
        if (maxPage <= 7) {
            for (let i = 1; i <= maxPage; i++) pages.push(i);
        } else {
            pages.push(1);
            if (currentPage > 3) pages.push("...");
            const start = Math.max(2, currentPage - 1);
            const end = Math.min(maxPage - 1, currentPage + 1);
            for (let i = start; i <= end; i++) pages.push(i);
            if (currentPage < maxPage - 2) pages.push("...");
            pages.push(maxPage);
        }

        pages.forEach(function (p) {
            if (p === "...") {
                html += `<span class="ellipsis">…</span>`;
            } else {
                html += `<button type="button" class="${p === currentPage ? "active" : ""}" data-page="${p}">${p}</button>`;
            }
        });

        // Next button
        html += `<button type="button" ${currentPage === maxPage ? "disabled" : ""} data-page="${currentPage + 1}" aria-label="Next page">
            <i class="fa-solid fa-chevron-right"></i>
        </button>`;

        nav.innerHTML = html;

        nav.querySelectorAll("button[data-page]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const target = parseInt(btn.getAttribute("data-page"), 10);
                if (target >= 1 && target <= maxPage && target !== currentPage) {
                    currentPage = target;
                    renderDrivesTable();
                }
            });
        });
    }

    // Open Drive Detail Modal
    function openDriveDetail(driveId) {
        const drive = allDrives.find(function (d) {
            return d.drive_id === driveId || String(d.excel_row) === String(driveId);
        });

        if (!drive) {
            console.error("Drive not found:", driveId);
            return;
        }

        activeDrive = drive;

        // Modal Header
        const cname = drive.company_name || "—";
        const pname = drive.parent_company || "";
        const sno = drive.serial_no;
        const row = drive.excel_row;
        const status = drive.status || (drive.is_held ? "Held" : "Pending");

        const titleEl = document.getElementById("detailDriveTitle");
        const monoEl = document.getElementById("detailMonogram");
        const statusEl = document.getElementById("detailDriveStatusPill");
        const snoBadgeEl = document.getElementById("detailSnoBadge");
        const rowBadgeEl = document.getElementById("detailRowBadge");
        const parentBadgeEl = document.getElementById("detailParentBadge");

        if (titleEl) titleEl.textContent = cname;
        if (monoEl) monoEl.textContent = getMonogram(cname);

        if (statusEl) {
            statusEl.textContent = status;
            statusEl.className = "modal-drive-status-pill";
            if (status === "Held") statusEl.classList.add("status-held");
            else if (status === "Zero Nomination") statusEl.classList.add("status-zero-nomination");
            else if (status === "Postponed") statusEl.classList.add("status-postponed");
            else statusEl.classList.add("status-pending");
        }

        if (snoBadgeEl) {
            snoBadgeEl.textContent = sno !== null && sno !== undefined ? `Excel S.No: ${sno}` : "S.No: —";
        }
        if (rowBadgeEl) {
            rowBadgeEl.textContent = row ? `Excel Row: ${row}` : "";
        }
        if (parentBadgeEl) {
            parentBadgeEl.textContent = pname ? `Parent: ${pname}` : "";
            parentBadgeEl.style.display = pname ? "inline-block" : "none";
        }

        // Tab 1 Quick Grid
        const driveDateEl = document.getElementById("detailDriveDate");
        const deadlineEl = document.getElementById("detailDeadline");
        const pkgEl = document.getElementById("detailPackage");
        const empCodeEl = document.getElementById("detailEmpCode");
        const parentCompanyEl = document.getElementById("detailParentCompany");
        const pceSelEl = document.getElementById("detailPceSelections");

        if (driveDateEl) driveDateEl.textContent = formatCell(drive.placement_drive_date || drive.drive_date);
        if (deadlineEl) deadlineEl.textContent = formatCell(drive.google_form_deadline || drive.application_deadline);
        if (pkgEl) pkgEl.textContent = formatCell(drive.package_offered || drive.package_lpa);

        const empName = drive.employee_name ? ` (${drive.employee_name})` : "";
        if (empCodeEl) empCodeEl.textContent = drive.employee_code ? `${drive.employee_code}${empName}` : "—";
        if (parentCompanyEl) parentCompanyEl.textContent = formatCell(pname);
        if (pceSelEl) pceSelEl.textContent = formatMetric(drive.pce_placed);

        // Eligible Courses & Criteria
        const coursesEl = document.getElementById("detailEligibleCourses");
        const criteriaEl = document.getElementById("detailEligibilityCriteria");

        if (coursesEl) coursesEl.textContent = formatCell(drive.eligible_course_branches);
        if (criteriaEl) criteriaEl.textContent = formatCell(drive.eligibility_criteria);

        // Round Stats
        const roundSec = document.getElementById("detailRoundStatsSection");
        const roundGrid = document.getElementById("detailRoundStatsGrid");
        const roundStats = drive.round_statistics || {};
        const hasRoundStats = Object.values(roundStats).some(function (v) { return v !== null && v !== undefined; });

        if (roundSec && roundGrid) {
            if (hasRoundStats) {
                roundSec.style.display = "block";
                roundGrid.innerHTML = `
                    <div class="round-stat-item">
                        <span>Eligible Students (PG)</span>
                        <strong>${formatMetric(roundStats.eligible_students_pg_only)}</strong>
                    </div>
                    <div class="round-stat-item">
                        <span>Nominations Received</span>
                        <strong>${formatMetric(roundStats.students_nomination_received_pg_only)}</strong>
                    </div>
                    <div class="round-stat-item">
                        <span>Students Participated</span>
                        <strong>${formatMetric(roundStats.students_participated_pg_only)}</strong>
                    </div>
                    <div class="round-stat-item">
                        <span>First Round Cleared</span>
                        <strong>${formatMetric(roundStats.first_round_cleared_pg_only)}</strong>
                    </div>
                    <div class="round-stat-item">
                        <span>Second Round Cleared</span>
                        <strong>${formatMetric(roundStats.second_round_cleared_pg_only)}</strong>
                    </div>
                    <div class="round-stat-item">
                        <span>Appeared in PI / HR</span>
                        <strong>${formatMetric(roundStats.students_appeared_pi_hr_pg_only)}</strong>
                    </div>
                `;
            } else {
                roundSec.style.display = "none";
            }
        }

        // Tab 2: Job Profiles & Campus Table
        const profilesListEl = document.getElementById("detailJobProfilesList");
        const campusTableBody = document.getElementById("detailCampusTableBody");

        const profiles = drive.job_profiles || [];
        if (profilesListEl) {
            if (profiles.length === 0) {
                profilesListEl.innerHTML = `<div class="criteria-content-box">No specific job profiles recorded.</div>`;
            } else {
                profilesListEl.innerHTML = profiles.map(function (p) {
                    const profTitle = p.job_profile || "Standard Profile";
                    const profPkg = p.package_offered || drive.package_offered || "—";
                    return `
                        <div class="profile-card-item">
                            <span class="profile-card-name"><i class="fa-solid fa-briefcase" style="color: #6d4aff; margin-right: 8px;"></i>${profTitle}</span>
                            <span class="profile-card-pkg">${profPkg}</span>
                        </div>
                    `;
                }).join("");
            }
        }

        // Campus Placements Table (Exact 5 Excel columns: Col P, Q, R, S, T)
        if (campusTableBody) {
            if (profiles.length === 0) {
                // Single row from drive
                campusTableBody.innerHTML = `
                    <tr>
                        <td>All Profiles</td>
                        <td>${formatMetric(drive.pg_jiet_placed)}</td>
                        <td class="td-pce-highlight">${formatMetric(drive.pce_placed)}</td>
                        <td>${formatMetric(drive.piet_placed)}</td>
                        <td>${formatMetric(drive.pu_placed)}</td>
                        <td>${formatMetric(drive.jiet_placed)}</td>
                    </tr>
                `;
            } else {
                let rowsHtml = "";
                profiles.forEach(function (p) {
                    rowsHtml += `
                        <tr>
                            <td>${p.job_profile || "Profile"}</td>
                            <td>${formatMetric(p.pg_jiet_placed)}</td>
                            <td class="td-pce-highlight">${formatMetric(p.pce_placed)}</td>
                            <td>${formatMetric(p.piet_placed)}</td>
                            <td>${formatMetric(p.pu_placed)}</td>
                            <td>${formatMetric(p.jiet_placed)}</td>
                        </tr>
                    `;
                });

                // Grand Total Row if multiple profiles
                if (profiles.length > 1) {
                    rowsHtml += `
                        <tr style="background: #f8fafc; font-weight: 800; border-top: 2px solid #e2e8f0;">
                            <td>Total (All Profiles)</td>
                            <td>${formatMetric(drive.pg_jiet_placed)}</td>
                            <td class="td-pce-highlight">${formatMetric(drive.pce_placed)}</td>
                            <td>${formatMetric(drive.piet_placed)}</td>
                            <td>${formatMetric(drive.pu_placed)}</td>
                            <td>${formatMetric(drive.jiet_placed)}</td>
                        </tr>
                    `;
                }

                campusTableBody.innerHTML = rowsHtml;
            }
        }

        // Reset to Tab 1
        const tabOverview = document.getElementById("btnTabOverview");
        const tabStats = document.getElementById("btnTabStats");
        const panelOverview = document.getElementById("tabOverview");
        const panelStats = document.getElementById("tabStats");

        if (tabOverview) tabOverview.classList.add("active");
        if (tabStats) tabStats.classList.remove("active");
        if (panelOverview) panelOverview.classList.add("active");
        if (panelStats) panelStats.classList.remove("active");

        // Show Modal
        const modal = document.getElementById("driveDetailModal");
        if (modal) {
            modal.classList.add("show");
            modal.setAttribute("aria-hidden", "false");
            document.body.style.overflow = "hidden";
        }
    }

    // Close Modal
    function closeDriveDetail() {
        const modal = document.getElementById("driveDetailModal");
        if (modal) {
            modal.classList.remove("show");
            modal.setAttribute("aria-hidden", "true");
            document.body.style.overflow = "";
        }
        activeDrive = null;
    }

})();
