"use strict";

/* =========================================================
   CAMPUS ADMIN PORTAL — COMPANIES MANAGEMENT
   POORNIMA COLLEGE OF ENGINEERING
   COMPLETE ENTERPRISE UI/UX REDESIGN (TASK 2)
========================================================= */

let allCompanies = [];
let filteredCompanies = [];
let currentPage = 1;
let rowsPerPage = 25;
let currentOpenCompanyName = null;

/* =========================================================
   INITIALIZATION
========================================================= */
document.addEventListener("DOMContentLoaded", function () {
    initCompaniesPage();
});

function initCompaniesPage() {
    bindEvents();
    if (typeof window.initExcelSyncButton === "function") {
        window.initExcelSyncButton("openExcelSyncBtn", async function () {
            await loadCompanies();
        });
    }
    loadCompanies();
}

/* =========================================================
   EVENT BINDINGS
========================================================= */
function bindEvents() {
    // Search input (live filtering)
    const searchInput = document.getElementById("companySearch");
    const clearSearchBtn = document.getElementById("clearSearchBtn");

    if (searchInput) {
        searchInput.addEventListener("input", function () {
            const query = this.value.trim();
            if (clearSearchBtn) {
                clearSearchBtn.style.display = query ? "flex" : "none";
            }
            applySearchFilter(query);
        });

        searchInput.addEventListener("keydown", function (e) {
            if (e.key === "Escape") {
                this.value = "";
                if (clearSearchBtn) clearSearchBtn.style.display = "none";
                applySearchFilter("");
            }
        });
    }

    // Clear search button
    if (clearSearchBtn) {
        clearSearchBtn.addEventListener("click", function () {
            if (searchInput) {
                searchInput.value = "";
                searchInput.focus();
            }
            this.style.display = "none";
            applySearchFilter("");
        });
    }

    // Reset filters button
    const clearFiltersBtn = document.getElementById("clearFiltersBtn");
    if (clearFiltersBtn) {
        clearFiltersBtn.addEventListener("click", resetAllFilters);
    }

    const emptyResetBtn = document.getElementById("emptyResetBtn");
    if (emptyResetBtn) {
        emptyResetBtn.addEventListener("click", resetAllFilters);
    }

    // Rows per page selector
    const rowsPerPageSelect = document.getElementById("rowsPerPageSelect");
    if (rowsPerPageSelect) {
        rowsPerPageSelect.addEventListener("change", function () {
            rowsPerPage = parseInt(this.value, 10) || 25;
            currentPage = 1;
            renderCompanies();
        });
    }

    // Modal Close Buttons and Backdrop
    document.querySelectorAll("[data-close-detail]").forEach(function (btn) {
        btn.addEventListener("click", function (e) {
            e.preventDefault();
            closeCompanyDetail();
        });
    });

    // Close on Escape key
    document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") {
            const modal = document.getElementById("companyDetailModal");
            if (modal && modal.classList.contains("show")) {
                closeCompanyDetail();
            }
        }
    });

    // Modal Tabs Switching
    const tabBtns = document.querySelectorAll(".modal-tab-btn");
    tabBtns.forEach(function (btn) {
        btn.addEventListener("click", function () {
            const targetTabId = this.dataset.tab;
            switchModalTab(targetTabId);
        });
    });
}

function resetAllFilters() {
    const searchInput = document.getElementById("companySearch");
    const clearSearchBtn = document.getElementById("clearSearchBtn");
    const rowsPerPageSelect = document.getElementById("rowsPerPageSelect");

    if (searchInput) searchInput.value = "";
    if (clearSearchBtn) clearSearchBtn.style.display = "none";
    if (rowsPerPageSelect) {
        rowsPerPageSelect.value = "25";
        rowsPerPage = 25;
    }

    filteredCompanies = [...allCompanies];
    currentPage = 1;
    renderCompanies();
}

/* =========================================================
   LOAD COMPANIES FROM API
========================================================= */
async function loadCompanies() {
    const tbody = document.getElementById("companiesTableBody");
    if (tbody) {
        tbody.innerHTML = `
            <tr>
                <td colspan="5" class="companies-table-loading">
                    <i class="fa-solid fa-circle-notch fa-spin"></i>
                    <span>Loading company records from Excel tracker...</span>
                </td>
            </tr>
        `;
    }

    try {
        const response = await fetch("/api/admin/companies", {
            method: "GET",
            headers: {
                "Accept": "application/json"
            },
            credentials: "same-origin"
        });

        if (!response.ok) {
            throw new Error(`HTTP error ${response.status}`);
        }

        const resData = await response.json();
        if (!resData.success) {
            throw new Error(resData.message || "Failed to load company records.");
        }

        const data = resData.data || {};
        allCompanies = Array.isArray(data.companies) ? data.companies : [];
        filteredCompanies = [...allCompanies];

        // Populate summary cards
        updateSummaryCards(data.stats || {});

        // Render table
        currentPage = 1;
        renderCompanies();

    } catch (error) {
        console.error("COMPANIES LOAD ERROR:", error);
        if (tbody) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="5" class="companies-table-loading" style="color: #ef4444;">
                        <i class="fa-solid fa-triangle-exclamation" style="color: #ef4444;"></i>
                        <span>Failed to load companies: ${escapeHtml(error.message)}</span>
                    </td>
                </tr>
            `;
        }
    }
}

/* =========================================================
   UPDATE SUMMARY CARDS (4 CARDS)
========================================================= */
function updateSummaryCards(stats) {
    const heldCompaniesEl = document.getElementById("heldCompanies");
    const listedCompaniesEl = document.getElementById("listedCompanies");
    const heldDrivesEl = document.getElementById("heldDrives");
    const totalPceSelectionsEl = document.getElementById("totalPceSelections");

    if (heldCompaniesEl) {
        heldCompaniesEl.textContent = formatMetricValue(stats.held_companies ?? null);
    }

    if (listedCompaniesEl) {
        listedCompaniesEl.textContent = formatMetricValue(stats.listed_companies ?? stats.total_companies ?? allCompanies.length);
    }

    if (heldDrivesEl) {
        heldDrivesEl.textContent = formatMetricValue(stats.held_drives ?? null);
    }

    if (totalPceSelectionsEl) {
        totalPceSelectionsEl.textContent = formatMetricValue(stats.total_pce_selections ?? null);
    }
}

function formatMetricValue(val) {
    if (val === null || val === undefined || val === "") return "—";
    return Number(val).toLocaleString("en-IN");
}

/* =========================================================
   SEARCH FILTERING
========================================================= */
function applySearchFilter(query) {
    const cleanQuery = (query || "").trim().toLowerCase();

    if (!cleanQuery) {
        filteredCompanies = [...allCompanies];
    } else {
        filteredCompanies = allCompanies.filter(function (comp) {
            // Search in parent company name
            const compName = String(comp.company_name || "").toLowerCase();
            if (compName.includes(cleanQuery)) return true;

            // Search in child drives (phase names, job profiles)
            if (Array.isArray(comp.drive_entries)) {
                return comp.drive_entries.some(function (drive) {
                    const phaseName = String(drive.company_name || "").toLowerCase();
                    if (phaseName.includes(cleanQuery)) return true;

                    if (Array.isArray(drive.job_profiles)) {
                        return drive.job_profiles.some(function (p) {
                            return String(p.job_profile || "").toLowerCase().includes(cleanQuery);
                        });
                    }
                    return false;
                });
            }
            return false;
        });
    }

    currentPage = 1;
    renderCompanies();
}

/* =========================================================
   RENDER COMPANIES TABLE (5 COLUMNS)
========================================================= */
function renderCompanies() {
    const tbody = document.getElementById("companiesTableBody");
    const emptyState = document.getElementById("companiesEmptyState");
    const tableWrapper = document.querySelector(".companies-table-wrapper");
    const tableCountPill = document.getElementById("tableCountPill");

    if (!tbody) return;

    if (!filteredCompanies.length) {
        tbody.innerHTML = "";
        if (emptyState) emptyState.style.display = "flex";
        if (tableWrapper) tableWrapper.style.display = "none";
        if (tableCountPill) tableCountPill.textContent = "0 companies found";
        renderPagination();
        updateCountText();
        return;
    }

    if (emptyState) emptyState.style.display = "none";
    if (tableWrapper) tableWrapper.style.display = "block";

    if (tableCountPill) {
        const total = filteredCompanies.length;
        tableCountPill.textContent = `${total} ${total === 1 ? "Company" : "Companies"}`;
    }

    const startIndex = (currentPage - 1) * rowsPerPage;
    const endIndex = startIndex + rowsPerPage;
    const pageRows = filteredCompanies.slice(startIndex, endIndex);

    tbody.innerHTML = pageRows.map(function (comp, idx) {
        const serialNumber = startIndex + idx + 1;
        const compName = comp.company_name || "—";
        const initial = getCompanyMonogram(compName);
        const driveCount = Number(comp.drive_count || 1);
        const pceSelections = comp.selected_students;

        // Selections pill markup
        let selectionsHtml = `<span class="selections-pill blank">—</span>`;
        if (pceSelections !== null && pceSelections !== undefined && pceSelections !== "") {
            const num = Number(pceSelections);
            if (num > 0) {
                selectionsHtml = `<span class="selections-pill has-selections"><i class="fa-solid fa-award"></i> ${num}</span>`;
            } else {
                selectionsHtml = `<span class="selections-pill zero">0</span>`;
            }
        }

        // Drives pill markup
        const heldDriveCount = Number(comp.held_drive_count || 0);
        let drivesPillClass = "drives-pill";
        let drivesPillText = "";
        if (heldDriveCount > 0) {
            drivesPillClass = driveCount > 1 ? "drives-pill multi" : "drives-pill";
            drivesPillText = driveCount === 1 ? "1 Held Drive" : `${driveCount} Drives (${heldDriveCount} Held)`;
        } else {
            drivesPillClass = "drives-pill pending";
            drivesPillText = driveCount === 1 ? "1 Listed Drive" : `${driveCount} Listed Drives`;
        }

        return `
            <tr class="company-table-row" data-company-name="${escapeHtml(compName)}">
                <td class="td-sno">${serialNumber}</td>
                <td class="td-name">
                    <div class="company-name-cell">
                        <div class="company-monogram">${initial}</div>
                        <a href="javascript:void(0)" class="company-name-link" data-action="view" data-company="${escapeHtml(compName)}">
                            ${escapeHtml(compName)}
                        </a>
                    </div>
                </td>
                <td class="td-drives">
                    <span class="${drivesPillClass}">${drivesPillText}</span>
                </td>
                <td class="td-selections">
                    ${selectionsHtml}
                </td>
                <td class="td-action">
                    <button type="button" class="company-view-btn" data-action="view" data-company="${escapeHtml(compName)}">
                        <i class="fa-solid fa-arrow-up-right-from-square"></i> View Details
                    </button>
                </td>
            </tr>
        `;
    }).join("");

    // Bind click events on rows and buttons
    tbody.querySelectorAll("[data-action='view']").forEach(function (el) {
        el.addEventListener("click", function (e) {
            e.preventDefault();
            const name = this.dataset.company;
            if (name) openCompanyDetail(name);
        });
    });

    renderPagination();
    updateCountText();
}

function getCompanyMonogram(name) {
    const clean = String(name || "C").trim();
    if (!clean) return "C";
    // Return first alphanumeric character
    const match = clean.match(/[A-Za-z0-9]/);
    return match ? match[0].toUpperCase() : clean.charAt(0).toUpperCase();
}

/* =========================================================
   PAGINATION
========================================================= */
function renderPagination() {
    const container = document.getElementById("pagination");
    if (!container) return;

    const totalPages = Math.ceil(filteredCompanies.length / rowsPerPage);
    container.innerHTML = "";

    if (totalPages <= 1) return;

    // Previous Button
    const prevBtn = document.createElement("button");
    prevBtn.type = "button";
    prevBtn.innerHTML = `<i class="fa-solid fa-chevron-left"></i>`;
    prevBtn.disabled = currentPage === 1;
    prevBtn.title = "Previous page";
    prevBtn.addEventListener("click", function () {
        if (currentPage > 1) {
            currentPage--;
            renderCompanies();
            window.scrollTo({ top: 200, behavior: "smooth" });
        }
    });
    container.appendChild(prevBtn);

    // Page Numbers with smart ellipsis
    const paginationItems = getPaginationWindow(currentPage, totalPages);
    paginationItems.forEach(function (item) {
        if (item === "...") {
            const dots = document.createElement("span");
            dots.className = "page-dots";
            dots.textContent = "…";
            container.appendChild(dots);
        } else {
            const pageBtn = document.createElement("button");
            pageBtn.type = "button";
            pageBtn.textContent = item;
            if (item === currentPage) {
                pageBtn.className = "active";
            }
            pageBtn.addEventListener("click", function () {
                if (currentPage !== item) {
                    currentPage = item;
                    renderCompanies();
                    window.scrollTo({ top: 200, behavior: "smooth" });
                }
            });
            container.appendChild(pageBtn);
        }
    });

    // Next Button
    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.innerHTML = `<i class="fa-solid fa-chevron-right"></i>`;
    nextBtn.disabled = currentPage === totalPages;
    nextBtn.title = "Next page";
    nextBtn.addEventListener("click", function () {
        if (currentPage < totalPages) {
            currentPage++;
            renderCompanies();
            window.scrollTo({ top: 200, behavior: "smooth" });
        }
    });
    container.appendChild(nextBtn);
}

function getPaginationWindow(current, total) {
    if (total <= 7) {
        return Array.from({ length: total }, (_, i) => i + 1);
    }
    if (current <= 4) {
        return [1, 2, 3, 4, 5, "...", total];
    }
    if (current >= total - 3) {
        return [1, "...", total - 4, total - 3, total - 2, total - 1, total];
    }
    return [1, "...", current - 1, current, current + 1, "...", total];
}

function updateCountText() {
    const countEl = document.getElementById("companyCount");
    if (!countEl) return;

    const total = filteredCompanies.length;
    if (total === 0) {
        countEl.textContent = "Showing 0 companies";
        return;
    }

    const start = (currentPage - 1) * rowsPerPage + 1;
    const end = Math.min(currentPage * rowsPerPage, total);
    countEl.textContent = `Showing ${start} to ${end} of ${total} parent companies`;
}

/* =========================================================
   COMPANY DETAIL MODAL
========================================================= */
async function openCompanyDetail(companyName) {
    if (!companyName) return;

    currentOpenCompanyName = companyName;

    const modal = document.getElementById("companyDetailModal");
    if (!modal) return;

    // Show modal
    modal.classList.add("show");
    document.body.style.overflow = "hidden";

    // Set initial loading state
    setText("detailCompanyName", companyName);
    setText("detailDriveCountBadge", "...");
    setText("detailPceSelectionsBadge", "...");
    setText("detailPceStudentsBadge", "...");
    setText("tabDrivesCount", "0");
    setText("tabStudentsCount", "0");
    setText("modalUniqueStudentsCount", "0");
    setText("modalTotalSelectionRecords", "0");

    // Reset tabs to Drives
    switchModalTab("tabDrives");

    const drivesContainer = document.getElementById("modalDrivesContainer");
    if (drivesContainer) {
        drivesContainer.innerHTML = `
            <div class="modal-loading-indicator">
                <i class="fa-solid fa-circle-notch fa-spin"></i>
                <span>Loading placement drives from Excel tracker...</span>
            </div>
        `;
    }

    const studentsTbody = document.getElementById("modalStudentsTableBody");
    if (studentsTbody) {
        studentsTbody.innerHTML = `
            <tr>
                <td colspan="7" class="empty-table-cell">
                    <i class="fa-solid fa-circle-notch fa-spin"></i>
                    <span>Loading matched PCE student records...</span>
                </td>
            </tr>
        `;
    }

    try {
        const response = await fetch(`/api/admin/companies/${encodeURIComponent(companyName)}`, {
            method: "GET",
            headers: {
                "Accept": "application/json"
            },
            credentials: "same-origin"
        });

        if (!response.ok) {
            throw new Error(`HTTP error ${response.status}`);
        }

        const resData = await response.json();
        if (!resData.success) {
            throw new Error(resData.message || "Failed to load company details.");
        }

        // Stale request check
        if (currentOpenCompanyName !== companyName) return;

        renderModalData(resData.data || {});

    } catch (error) {
        console.error("DETAIL MODAL LOAD ERROR:", error);
        if (currentOpenCompanyName !== companyName) return;

        setText("detailCompanyName", `${companyName} (Error Loading)`);
        if (drivesContainer) {
            drivesContainer.innerHTML = `
                <div style="padding: 30px; text-align: center; color: #ef4444;">
                    <i class="fa-solid fa-triangle-exclamation" style="font-size: 24px; margin-bottom: 8px;"></i>
                    <p>Failed to load placement drives: ${escapeHtml(error.message)}</p>
                </div>
            `;
        }
    }
}

function renderModalData(data) {
    const company = data.company || {};
    const drives = Array.isArray(data.drives) ? data.drives : (company.drive_entries || []);
    const students = Array.isArray(data.students) ? data.students : (company.students || []);

    // 1. Header Information
    setText("detailCompanyName", company.company_name || currentOpenCompanyName || "Company Details");
    setText("detailDriveCountBadge", drives.length);

    // PCE Selections
    const pceVal = company.selected_students !== null && company.selected_students !== undefined
        ? company.selected_students
        : (data.stats?.selected_students !== null && data.stats?.selected_students !== undefined ? data.stats.selected_students : "—");
    setText("detailPceSelectionsBadge", pceVal);

    // Unique Placed Students
    const uniqueStudentsSet = new Set(students.map(s => s.registration_number).filter(Boolean));
    const uniqueStudentsCount = uniqueStudentsSet.size;
    setText("detailPceStudentsBadge", uniqueStudentsCount);

    // Tab counts
    setText("tabDrivesCount", drives.length);
    setText("tabStudentsCount", students.length);
    setText("modalUniqueStudentsCount", uniqueStudentsCount);
    setText("modalTotalSelectionRecords", students.length);

    // 2. Render Drives Tab
    renderDrivesTab(drives);

    // 3. Render Students Tab
    renderStudentsTab(students);
}

function renderDrivesTab(drives) {
    const container = document.getElementById("modalDrivesContainer");
    if (!container) return;

    if (!drives.length) {
        container.innerHTML = `
            <div style="padding: 40px; text-align: center; color: var(--companies-muted);">
                <i class="fa-solid fa-briefcase" style="font-size: 28px; opacity: 0.5; margin-bottom: 10px;"></i>
                <p>No placement drive entries found for this company.</p>
            </div>
        `;
        return;
    }

    container.innerHTML = drives.map(function (drive, index) {
        const phaseName = drive.company_name || `Placement Drive ${index + 1}`;
        const serialNoDisplay = (drive.serial_no !== null && drive.serial_no !== undefined && drive.serial_no !== "")
            ? `Excel S.No: ${drive.serial_no}`
            : `S.No: —`;
        const empCodeDisplay = (drive.employee_code !== null && drive.employee_code !== undefined && drive.employee_code !== "")
            ? `Emp Code: ${drive.employee_code}${drive.employee_name ? ' · ' + drive.employee_name : ''}`
            : `Emp Code: —`;

        const driveDate = drive.placement_drive_date || "—";
        const formDeadline = drive.google_form_deadline || "—";
        const packageOffered = drive.package_offered || "—";
        const eligibleBranches = drive.eligible_course_branches || "—";
        const eligibilityCriteria = drive.eligibility_criteria || "";

        // Check if job profiles array exists
        const profiles = Array.isArray(drive.job_profiles) && drive.job_profiles.length > 0
            ? drive.job_profiles
            : null;

        // Build campus stats table rows
        let campusTableRows = "";

        if (profiles && profiles.length > 1) {
            // Multiple profiles: Render each profile row + Drive Total Row
            const profileRows = profiles.map(function (p) {
                return `
                    <tr>
                        <td class="profile-name-cell">${escapeHtml(p.job_profile || "—")}</td>
                        <td class="profile-pkg-cell">${escapeHtml(p.package_offered || "—")}</td>
                        <td>${formatCampusStat(p.total_selections_placements)}</td>
                        <td>${formatCampusStat(p.pg_jiet_placed)}</td>
                        <td class="td-pce">${formatCampusStat(p.pce_placed)}</td>
                        <td>${formatCampusStat(p.piet_placed)}</td>
                        <td>${formatCampusStat(p.pu_placed)}</td>
                        <td>${formatCampusStat(p.jiet_placed)}</td>
                    </tr>
                `;
            }).join("");

            // Overall Total Row
            const totalRow = `
                <tr class="total-row">
                    <td class="profile-name-cell"><strong>Total Across Profiles</strong></td>
                    <td class="profile-pkg-cell"><strong>${escapeHtml(packageOffered)}</strong></td>
                    <td><strong>${formatCampusStat(drive.total_selections_placements)}</strong></td>
                    <td><strong>${formatCampusStat(drive.pg_jiet_placed)}</strong></td>
                    <td class="td-pce"><strong>${formatCampusStat(drive.pce_placed)}</strong></td>
                    <td><strong>${formatCampusStat(drive.piet_placed)}</strong></td>
                    <td><strong>${formatCampusStat(drive.pu_placed)}</strong></td>
                    <td><strong>${formatCampusStat(drive.jiet_placed)}</strong></td>
                </tr>
            `;

            campusTableRows = profileRows + totalRow;
        } else {
            // Single profile or no profile list: Show single row with drive stats
            const singleProfileName = profiles && profiles.length === 1 && profiles[0].job_profile ? profiles[0].job_profile : "—";
            const singlePkg = profiles && profiles.length === 1 && profiles[0].package_offered ? profiles[0].package_offered : packageOffered;

            campusTableRows = `
                <tr>
                    <td class="profile-name-cell">${escapeHtml(singleProfileName)}</td>
                    <td class="profile-pkg-cell">${escapeHtml(singlePkg)}</td>
                    <td>${formatCampusStat(drive.total_selections_placements)}</td>
                    <td>${formatCampusStat(drive.pg_jiet_placed)}</td>
                    <td class="td-pce">${formatCampusStat(drive.pce_placed)}</td>
                    <td>${formatCampusStat(drive.piet_placed)}</td>
                    <td>${formatCampusStat(drive.pu_placed)}</td>
                    <td>${formatCampusStat(drive.jiet_placed)}</td>
                </tr>
            `;
        }

        // Eligibility criteria block
        let criteriaBlock = "";
        if (eligibilityCriteria) {
            criteriaBlock = `
                <div class="drive-criteria-bar">
                    <div><strong>Eligibility Criteria:</strong> ${escapeHtml(eligibilityCriteria).replace(/\n/g, "<br>")}</div>
                </div>
            `;
        }

        return `
            <div class="drive-card">
                <div class="drive-card-header">
                    <div class="drive-card-title-group">
                        <span class="drive-phase-name">${escapeHtml(phaseName)}</span>
                        <span class="drive-sno-tag">${escapeHtml(serialNoDisplay)}</span>
                    </div>
                    <span class="drive-emp-tag">${escapeHtml(empCodeDisplay)}</span>
                </div>

                <div class="drive-meta-grid">
                    <div class="meta-box">
                        <span class="meta-label"><i class="fa-regular fa-calendar"></i> Drive Date</span>
                        <span class="meta-value">${escapeHtml(driveDate)}</span>
                    </div>
                    <div class="meta-box">
                        <span class="meta-label"><i class="fa-regular fa-clock"></i> Form Deadline</span>
                        <span class="meta-value">${escapeHtml(formDeadline)}</span>
                    </div>
                    <div class="meta-box">
                        <span class="meta-label"><i class="fa-solid fa-indian-rupee-sign"></i> Package Offered</span>
                        <span class="meta-value highlight-package">${escapeHtml(packageOffered)}</span>
                    </div>
                    <div class="meta-box">
                        <span class="meta-label"><i class="fa-solid fa-graduation-cap"></i> Eligible Branches</span>
                        <span class="meta-value">${escapeHtml(eligibleBranches)}</span>
                    </div>
                </div>

                <div class="drive-campus-section">
                    <div class="section-subheading">
                        <h4><i class="fa-solid fa-chart-column"></i> Campus-Wise Placement Statistics</h4>
                        <span>Exact Excel Values (Columns P to U)</span>
                    </div>

                    <div class="campus-stats-table-wrapper">
                        <table class="campus-stats-table">
                            <thead>
                                <tr>
                                    <th style="text-align: left;">Job Profile</th>
                                    <th style="text-align: left;">Package</th>
                                    <th>Total Placed</th>
                                    <th>PG + JIET</th>
                                    <th class="th-pce"><i class="fa-solid fa-star"></i> PCE Placed</th>
                                    <th>PIET</th>
                                    <th>PU</th>
                                    <th>JIET</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${campusTableRows}
                            </tbody>
                        </table>
                    </div>
                </div>

                ${criteriaBlock}
            </div>
        `;
    }).join("");
}

function formatCampusStat(val) {
    if (val === null || val === undefined || val === "" || String(val).trim() === "") {
        return "—";
    }
    return Number(val);
}

function renderStudentsTab(students) {
    const tbody = document.getElementById("modalStudentsTableBody");
    if (!tbody) return;

    if (!students || !students.length) {
        tbody.innerHTML = `
            <tr>
                <td colspan="7" class="empty-table-cell">
                    <i class="fa-solid fa-user-xmark" style="font-size: 22px; opacity: 0.5; margin-bottom: 8px; display: block;"></i>
                    No matched PCE selected students found in Placed Students Details for this parent company.
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = students.map(function (st, idx) {
        const sNo = idx + 1;
        const studentName = st.student_name || "—";
        const regNo = st.registration_number || "—";
        const course = st.course || "";
        const branch = st.branch || "";
        const courseBranch = [course, branch].filter(Boolean).join(" · ") || "—";
        const section = st.section || "—";
        const phaseValue = st.excel_company_value || st.company_phase || "—";
        const selectionType = st.company_phase ? `<small style="color:var(--companies-primary); font-weight:700;">${escapeHtml(st.company_phase)}</small><br>` : "";

        return `
            <tr>
                <td style="text-align:center; color:var(--companies-muted); font-weight:600;">${sNo}</td>
                <td><strong>${escapeHtml(studentName)}</strong></td>
                <td><span class="student-reg-pill">${escapeHtml(regNo)}</span></td>
                <td>${escapeHtml(courseBranch)}</td>
                <td style="text-align:center;">${escapeHtml(section)}</td>
                <td>
                    ${selectionType}
                    <span style="font-size:12px; color:var(--companies-text-secondary);">${escapeHtml(phaseValue)}</span>
                </td>
                <td style="text-align:center;">
                    <span class="student-source-badge" title="Source: PCE Placed Students Details sheet">
                        <i class="fa-solid fa-circle-check"></i> PCE Sheet
                    </span>
                </td>
            </tr>
        `;
    }).join("");
}

/* =========================================================
   MODAL TAB SWITCHING
========================================================= */
function switchModalTab(targetTabId) {
    // Buttons
    document.querySelectorAll(".modal-tab-btn").forEach(function (btn) {
        if (btn.dataset.tab === targetTabId) {
            btn.classList.add("active");
        } else {
            btn.classList.remove("active");
        }
    });

    // Panels
    document.querySelectorAll(".modal-tab-panel").forEach(function (panel) {
        if (panel.id === targetTabId) {
            panel.classList.add("active");
        } else {
            panel.classList.remove("active");
        }
    });
}

function closeCompanyDetail() {
    const modal = document.getElementById("companyDetailModal");
    if (modal) {
        modal.classList.remove("show");
    }
    document.body.style.overflow = "";
    currentOpenCompanyName = null;
}

/* =========================================================
   GENERIC UTILITIES
========================================================= */
function setText(id, value) {
    const element = document.getElementById(id);
    if (element) {
        element.textContent = value ?? "—";
    }
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}
