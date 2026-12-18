/**
 * Campus Admin Portal — Placed Students
 * Poornima College of Engineering
 * Complete Enterprise UI/UX Redesign (Task 4)
 */

(function () {
    "use strict";

    // Application State
    let allStudents = [];
    let filteredStudents = [];
    let currentPage = 1;
    let pageSize = 10;
    let searchQuery = "";
    let typeFilter = "on-campus";
    let branchFilter = "";
    let sectionFilter = "";
    let companyFilter = "";
    let globalStats = {};

    // Helper: format blank cells as em dash
    function formatCell(val) {
        if (val === null || val === undefined || String(val).trim() === "" || String(val).trim() === "None") {
            return "—";
        }
        return String(val);
    }

    // Helper: extract initials from student name
    function getInitials(name) {
        if (!name) return "ST";
        const parts = String(name).trim().split(/\s+/);
        if (parts.length === 1) {
            return parts[0].substring(0, 2).toUpperCase();
        }
        return (parts[0].charAt(0) + parts[parts.length - 1].charAt(0)).toUpperCase();
    }

    // Escape HTML to prevent XSS
    function escapeHtml(str) {
        if (str === null || str === undefined) return "";
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    // Initialize on DOM load
    document.addEventListener("DOMContentLoaded", function () {
        initEventListeners();
        if (typeof window.initExcelSyncButton === "function") {
            window.initExcelSyncButton("openExcelSyncBtn", async function () {
                await fetchPlacedStudents();
            });
        }
        fetchPlacedStudents();
    });

    function initEventListeners() {
        // Search Input
        const searchInput = document.getElementById("studentSearch");
        const clearBtn = document.getElementById("clearStudentSearch");

        if (searchInput) {
            searchInput.addEventListener("input", function (e) {
                searchQuery = (e.target.value || "").trim().toLowerCase();
                if (clearBtn) {
                    clearBtn.style.display = searchQuery ? "inline-flex" : "none";
                }
                currentPage = 1;
                applyFilters();
            });

            searchInput.addEventListener("keydown", function (e) {
                if (e.key === "Escape") {
                    searchInput.value = "";
                    searchQuery = "";
                    if (clearBtn) clearBtn.style.display = "none";
                    currentPage = 1;
                    applyFilters();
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
                applyFilters();
            });
        }

        // Placement Type Filter
        const typeSelect = document.getElementById("studentTypeFilter");
        if (typeSelect) {
            typeSelect.addEventListener("change", function (e) {
                typeFilter = e.target.value;
                currentPage = 1;
                applyFilters();
            });
        }

        // Branch Filter
        const branchSelect = document.getElementById("studentBranchFilter");
        if (branchSelect) {
            branchSelect.addEventListener("change", function (e) {
                branchFilter = e.target.value;
                currentPage = 1;
                applyFilters();
            });
        }

        // Section Filter
        const sectionSelect = document.getElementById("studentSectionFilter");
        if (sectionSelect) {
            sectionSelect.addEventListener("change", function (e) {
                sectionFilter = e.target.value;
                currentPage = 1;
                applyFilters();
            });
        }

        // Company Filter
        const companySelect = document.getElementById("studentCompanyFilter");
        if (companySelect) {
            companySelect.addEventListener("change", function (e) {
                companyFilter = e.target.value;
                currentPage = 1;
                applyFilters();
            });
        }

        // Reset Filters Button
        const resetBtn = document.getElementById("resetFiltersBtn");
        if (resetBtn) {
            resetBtn.addEventListener("click", resetAllFilters);
        }

        const resetEmptyBtn = document.getElementById("btnResetFromEmpty");
        if (resetEmptyBtn) {
            resetEmptyBtn.addEventListener("click", resetAllFilters);
        }

        // Refresh Button
        const refreshBtn = document.getElementById("refreshStudentsBtn");
        if (refreshBtn) {
            refreshBtn.addEventListener("click", function () {
                fetchPlacedStudents();
            });
        }

        // Page Size Select
        const pageSizeSelect = document.getElementById("pageSizeSelect");
        if (pageSizeSelect) {
            pageSizeSelect.addEventListener("change", function (e) {
                pageSize = parseInt(e.target.value, 10);
                currentPage = 1;
                renderTable();
            });
        }

        // Prev & Next Buttons
        const prevBtn = document.getElementById("prevPageBtn");
        if (prevBtn) {
            prevBtn.addEventListener("click", function () {
                if (currentPage > 1) {
                    currentPage--;
                    renderTable();
                }
            });
        }

        const nextBtn = document.getElementById("nextPageBtn");
        if (nextBtn) {
            nextBtn.addEventListener("click", function () {
                const totalPages = pageSize > 0 ? Math.ceil(filteredStudents.length / pageSize) : 1;
                if (currentPage < totalPages) {
                    currentPage++;
                    renderTable();
                }
            });
        }

        // Modal Close Buttons
        const closeModalBtn = document.getElementById("closeModalBtn");
        const btnModalCloseAction = document.getElementById("btnModalCloseAction");
        const modalBackdrop = document.getElementById("studentDetailModal");

        if (closeModalBtn) {
            closeModalBtn.addEventListener("click", closeModal);
        }
        if (btnModalCloseAction) {
            btnModalCloseAction.addEventListener("click", closeModal);
        }
        if (modalBackdrop) {
            modalBackdrop.addEventListener("click", function (e) {
                if (e.target === modalBackdrop) {
                    closeModal();
                }
            });
        }

        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape") {
                closeModal();
            }
        });
    }

    function resetAllFilters() {
        const searchInput = document.getElementById("studentSearch");
        if (searchInput) searchInput.value = "";
        const clearBtn = document.getElementById("clearStudentSearch");
        if (clearBtn) clearBtn.style.display = "none";

        const typeSelect = document.getElementById("studentTypeFilter");
        if (typeSelect) typeSelect.value = "on-campus";

        const branchSelect = document.getElementById("studentBranchFilter");
        if (branchSelect) branchSelect.value = "";

        const sectionSelect = document.getElementById("studentSectionFilter");
        if (sectionSelect) sectionSelect.value = "";

        const companySelect = document.getElementById("studentCompanyFilter");
        if (companySelect) companySelect.value = "";

        searchQuery = "";
        typeFilter = "on-campus";
        branchFilter = "";
        sectionFilter = "";
        companyFilter = "";
        currentPage = 1;

        applyFilters();
    }

    async function fetchPlacedStudents() {
        const loadingState = document.getElementById("tableLoadingState");
        const emptyState = document.getElementById("tableEmptyState");
        const tableBody = document.getElementById("studentsTableBody");

        if (loadingState) loadingState.style.display = "flex";
        if (emptyState) emptyState.style.display = "none";
        if (tableBody) tableBody.innerHTML = "";

        try {
            // Fetch all students and statistics
            const response = await fetch("/api/admin/placed-students?type=all&page_size=-1");
            if (!response.ok) {
                throw new Error("HTTP error " + response.status);
            }
            const resData = await response.json();
            if (!resData.success) {
                throw new Error(resData.message || "Failed to load placed students data");
            }

            allStudents = resData.students || [];
            globalStats = resData.stats || {};
            const filters = resData.filters || {};

            renderSummaryStats(globalStats);
            populateDropdownFilters(filters);
            applyFilters();

        } catch (err) {
            console.error("Error fetching placed students:", err);
            renderSummaryStats(null);
            if (loadingState) loadingState.style.display = "none";
            if (emptyState) {
                emptyState.style.display = "flex";
                const h3 = emptyState.querySelector("h3");
                if (h3) h3.textContent = "Error Loading Placed Students";
                const p = emptyState.querySelector("p");
                if (p) p.textContent = err.message || "Please check network or backend connection.";
            }
        } finally {
            if (loadingState) loadingState.style.display = "none";
        }
    }

    function renderSummaryStats(stats) {
        const uniqueOnCampusEl = document.getElementById("uniqueOnCampusStudents");
        const onCampusSelectionsEl = document.getElementById("onCampusSelections");
        const dualPlacementsEl = document.getElementById("dualPlacementsCount");
        const offCampusEl = document.getElementById("offCampusCount");
        const highestPackageEl = document.getElementById("highestPackageValue");

        if (uniqueOnCampusEl) {
            uniqueOnCampusEl.textContent = (stats && stats.unique_on_campus_students !== undefined && stats.unique_on_campus_students !== null)
                ? String(stats.unique_on_campus_students)
                : "—";
        }
        if (onCampusSelectionsEl) {
            onCampusSelectionsEl.textContent = (stats && stats.on_campus_selection_records !== undefined && stats.on_campus_selection_records !== null)
                ? String(stats.on_campus_selection_records)
                : "—";
        }
        if (dualPlacementsEl) {
            dualPlacementsEl.textContent = (stats && stats.dual_placement_students !== undefined && stats.dual_placement_students !== null)
                ? String(stats.dual_placement_students)
                : "—";
        }
        if (offCampusEl) {
            offCampusEl.textContent = (stats && stats.off_campus_students !== undefined && stats.off_campus_students !== null)
                ? String(stats.off_campus_students)
                : "—";
        }
        if (highestPackageEl) {
            highestPackageEl.textContent = (stats && stats.highest_package)
                ? String(stats.highest_package)
                : "—";
        }
    }

    function populateDropdownFilters(filters) {
        // Update Placement Type Filter with API-provided labels and counts
        const typeSelect = document.getElementById("studentTypeFilter");
        if (typeSelect && filters && filters.types && Array.isArray(filters.types)) {
            const currentVal = typeSelect.value || "on-campus";
            typeSelect.innerHTML = "";
            filters.types.forEach(function (t) {
                const opt = document.createElement("option");
                opt.value = t.value;
                opt.textContent = t.label;
                if (t.value === currentVal) opt.selected = true;
                typeSelect.appendChild(opt);
            });
        }

        // Populate Branch
        const branchSelect = document.getElementById("studentBranchFilter");
        if (branchSelect && filters.branches) {
            const currentVal = branchSelect.value;
            branchSelect.innerHTML = '<option value="">All Branches</option>';
            filters.branches.forEach(function (b) {
                const opt = document.createElement("option");
                opt.value = b;
                opt.textContent = b;
                if (b === currentVal) opt.selected = true;
                branchSelect.appendChild(opt);
            });
        }

        // Populate Section
        const sectionSelect = document.getElementById("studentSectionFilter");
        if (sectionSelect && filters.sections) {
            const currentVal = sectionSelect.value;
            sectionSelect.innerHTML = '<option value="">All Sections</option>';
            filters.sections.forEach(function (sec) {
                const opt = document.createElement("option");
                opt.value = sec;
                opt.textContent = sec;
                if (sec === currentVal) opt.selected = true;
                sectionSelect.appendChild(opt);
            });
        }

        // Populate Company
        const companySelect = document.getElementById("studentCompanyFilter");
        if (companySelect && filters.companies) {
            const currentVal = companySelect.value;
            companySelect.innerHTML = '<option value="">All Companies</option>';
            filters.companies.forEach(function (c) {
                const opt = document.createElement("option");
                opt.value = c;
                opt.textContent = c;
                if (c === currentVal) opt.selected = true;
                companySelect.appendChild(opt);
            });
        }
    }

    function applyFilters() {
        filteredStudents = allStudents.filter(function (student) {
            // 1. Placement Type Filter
            if (typeFilter === "on-campus") {
                if (student.is_off_campus) return false;
            } else if (typeFilter === "off-campus") {
                if (!student.is_off_campus) return false;
            } else if (typeFilter === "dual") {
                if (!student.is_dual) return false;
            }
            // typeFilter === "all" includes everything

            // 2. Branch Filter
            if (branchFilter) {
                if (!student.branch || student.branch.toLowerCase() !== branchFilter.toLowerCase()) {
                    return false;
                }
            }

            // 3. Section Filter
            if (sectionFilter) {
                if (!student.section || student.section.toLowerCase() !== sectionFilter.toLowerCase()) {
                    return false;
                }
            }

            // 4. Company Filter
            if (companyFilter) {
                const cf = companyFilter.toLowerCase();
                const matchFirst = student.first_company && student.first_company.toLowerCase().includes(cf);
                const matchSecond = student.second_company && student.second_company.toLowerCase().includes(cf);
                const matchRaw1 = student.first_company_raw && student.first_company_raw.toLowerCase().includes(cf);
                const matchRaw2 = student.second_company_raw && student.second_company_raw.toLowerCase().includes(cf);
                if (!matchFirst && !matchSecond && !matchRaw1 && !matchRaw2) {
                    return false;
                }
            }

            // 5. Search Query
            if (searchQuery) {
                const target = [
                    student.student_name,
                    student.registration_number,
                    student.branch,
                    student.section,
                    student.first_company,
                    student.second_company,
                    student.first_package,
                    student.second_package,
                    student.email,
                    student.mobile,
                ].filter(Boolean).join(" ").toLowerCase();

                if (!target.includes(searchQuery)) {
                    return false;
                }
            }

            return true;
        });

        // Update active filter indicator
        const isFilterActive = searchQuery || typeFilter !== "on-campus" || branchFilter || sectionFilter || companyFilter;
        const filterIndicator = document.getElementById("filterIndicator");
        if (filterIndicator) {
            filterIndicator.style.display = isFilterActive ? "inline-flex" : "none";
        }

        updateExportLink();
        renderTable();
    }

    function updateExportLink() {
        const exportBtn = document.getElementById("exportStudentsBtn");
        if (!exportBtn) return;
        const params = new URLSearchParams();
        if (typeFilter) params.set("type", typeFilter);
        if (branchFilter) params.set("branch", branchFilter);
        if (sectionFilter) params.set("section", sectionFilter);
        if (companyFilter) params.set("company", companyFilter);
        if (searchQuery) params.set("search", searchQuery);
        exportBtn.href = `/api/admin/placed-students/export?${params.toString()}`;
    }

    function renderTable() {
        const tableBody = document.getElementById("studentsTableBody");
        const emptyState = document.getElementById("tableEmptyState");
        const countBadge = document.getElementById("tableCountBadge");
        const showingText = document.getElementById("tableShowingText");

        if (!tableBody) return;

        const total = filteredStudents.length;
        if (countBadge) {
            countBadge.textContent = total + " Students";
        }

        if (total === 0) {
            tableBody.innerHTML = "";
            if (emptyState) emptyState.style.display = "flex";
            if (showingText) showingText.textContent = "Showing 0 students";
            renderPaginationControls(0);
            return;
        }

        if (emptyState) emptyState.style.display = "none";

        // Pagination slice
        let startIdx = 0;
        let endIdx = total;
        if (pageSize > 0) {
            startIdx = (currentPage - 1) * pageSize;
            endIdx = Math.min(startIdx + pageSize, total);
        }

        if (showingText) {
            const startDisplay = startIdx + 1;
            const endDisplay = endIdx;
            const typeLabel = typeFilter === "dual" ? "dual-placement" : (typeFilter === "off-campus" ? "off-campus" : (typeFilter === "all" ? "total" : "on-campus"));
            showingText.textContent = `Showing ${startDisplay}–${endDisplay} of ${total} ${typeLabel} students`;
        }

        const pageStudents = pageSize > 0 ? filteredStudents.slice(startIdx, endIdx) : filteredStudents;

        let rowsHtml = "";
        pageStudents.forEach(function (student, idx) {
            const serialNo = student.sno !== null && student.sno !== undefined ? student.sno : (startIdx + idx + 1);
            const initials = getInitials(student.student_name);
            const regNo = formatCell(student.registration_number);
            const sName = escapeHtml(student.student_name);
            const sEmail = escapeHtml(student.email || "");
            const branch = formatCell(student.branch);
            const section = formatCell(student.section);
            const co1 = escapeHtml(student.first_company || student.first_company_raw || "—");
            const pkg1 = student.first_package ? `<span class="pkg-pill pkg-primary">${escapeHtml(student.first_package)}</span>` : '<span class="pkg-none">—</span>';
            const co2 = student.second_company ? escapeHtml(student.second_company) : "—";
            const pkg2 = student.second_package ? `<span class="pkg-pill pkg-secondary">${escapeHtml(student.second_package)}</span>` : '<span class="pkg-none">—</span>';

            let typeBadgeHtml = '<span class="type-badge on-campus"><i class="fa-solid fa-graduation-cap"></i> On-Campus</span>';
            if (student.is_off_campus) {
                typeBadgeHtml = '<span class="type-badge off-campus"><i class="fa-solid fa-building-user"></i> Off-Campus</span>';
            } else if (student.is_dual) {
                typeBadgeHtml = '<span class="type-badge dual"><i class="fa-solid fa-tags"></i> Dual Offer</span>';
            }

            rowsHtml += `
                <tr data-reg="${escapeHtml(student.registration_number || "")}">
                    <td class="col-sno cell-sno">${serialNo}</td>
                    <td class="col-student">
                        <div class="student-info-cell">
                            <div class="student-avatar-badge">${initials}</div>
                            <div class="student-names-group">
                                <span class="student-full-name">${sName}</span>
                                <span class="student-email-sub">${sEmail}</span>
                            </div>
                        </div>
                    </td>
                    <td class="col-regno"><span class="reg-no-code">${regNo}</span></td>
                    <td class="col-branch">${branch}</td>
                    <td class="col-sec cell-sec"><span class="section-pill">${section}</span></td>
                    <td class="col-co1">${co1}</td>
                    <td class="col-pkg1">${pkg1}</td>
                    <td class="col-co2">${co2}</td>
                    <td class="col-pkg2">${pkg2}</td>
                    <td class="col-type">${typeBadgeHtml}</td>
                    <td class="col-action">
                        <button type="button" class="btn-view-student" data-reg="${escapeHtml(student.registration_number || "")}" title="View Details">
                            <i class="fa-solid fa-eye"></i> View
                        </button>
                    </td>
                </tr>
            `;
        });

        tableBody.innerHTML = rowsHtml;

        // Bind View buttons
        tableBody.querySelectorAll(".btn-view-student").forEach(function (btn) {
            btn.addEventListener("click", function (e) {
                const reg = e.currentTarget.getAttribute("data-reg");
                if (reg) {
                    openStudentModal(reg);
                }
            });
        });

        renderPaginationControls(total);
    }

    function renderPaginationControls(total) {
        const paginationContainer = document.getElementById("studentsPagination");
        const pageNumbersContainer = document.getElementById("pageNumbers");
        const prevBtn = document.getElementById("prevPageBtn");
        const nextBtn = document.getElementById("nextPageBtn");

        if (!paginationContainer || !pageNumbersContainer) return;

        if (total === 0 || pageSize <= 0) {
            paginationContainer.style.display = total === 0 ? "none" : "flex";
            if (pageNumbersContainer) pageNumbersContainer.innerHTML = "";
            if (prevBtn) prevBtn.disabled = true;
            if (nextBtn) nextBtn.disabled = true;
            return;
        }

        paginationContainer.style.display = "flex";
        const totalPages = Math.ceil(total / pageSize);

        if (prevBtn) prevBtn.disabled = (currentPage <= 1);
        if (nextBtn) nextBtn.disabled = (currentPage >= totalPages);

        // Generate pagination buttons with smart ellipsis
        let pages = [];
        if (totalPages <= 7) {
            for (let i = 1; i <= totalPages; i++) pages.push(i);
        } else {
            pages.push(1);
            if (currentPage > 3) pages.push("...");
            const start = Math.max(2, currentPage - 1);
            const end = Math.min(totalPages - 1, currentPage + 1);
            for (let i = start; i <= end; i++) pages.push(i);
            if (currentPage < totalPages - 2) pages.push("...");
            pages.push(totalPages);
        }

        let buttonsHtml = "";
        pages.forEach(function (p) {
            if (p === "...") {
                buttonsHtml += '<span class="page-btn ellipsis">…</span>';
            } else {
                const isActive = (p === currentPage);
                buttonsHtml += `<button type="button" class="page-btn ${isActive ? 'active' : ''}" data-page="${p}">${p}</button>`;
            }
        });

        pageNumbersContainer.innerHTML = buttonsHtml;

        pageNumbersContainer.querySelectorAll("button.page-btn").forEach(function (btn) {
            btn.addEventListener("click", function (e) {
                const p = parseInt(e.currentTarget.getAttribute("data-page"), 10);
                if (p && p !== currentPage) {
                    currentPage = p;
                    renderTable();
                }
            });
        });
    }

    function openStudentModal(regNo) {
        const student = allStudents.find(function (s) {
            return String(s.registration_number || "").trim().toLowerCase() === String(regNo).trim().toLowerCase();
        });

        if (!student) {
            console.warn("Student record not found for regNo:", regNo);
            return;
        }

        const modal = document.getElementById("studentDetailModal");
        if (!modal) return;

        // Set Header
        const nameEl = document.getElementById("modalStudentName");
        const regBadge = document.getElementById("modalRegNoBadge");
        const typeBadge = document.getElementById("modalTypeBadge");

        if (nameEl) nameEl.textContent = student.student_name || "—";
        if (regBadge) regBadge.textContent = student.registration_number || "—";

        if (typeBadge) {
            if (student.is_off_campus) {
                typeBadge.textContent = "Off-Campus Placement";
                typeBadge.className = "placement-type-badge off-campus";
            } else if (student.is_dual) {
                typeBadge.textContent = "Dual Placement (2 Offers)";
                typeBadge.className = "placement-type-badge dual";
            } else {
                typeBadge.textContent = "On-Campus Placement";
                typeBadge.className = "placement-type-badge on-campus";
            }
        }

        // Academic details
        setText("modalCourse", student.course);
        setText("modalBranch", student.branch);
        setText("modalSection", student.section);
        setText("modalGender", student.gender);
        setText("modalEmail", student.email);
        setText("modalMobile", student.mobile);

        // First Offer
        setText("modalFirstCompany", student.first_company || student.first_company_raw);
        setText("modalFirstPackage", student.first_package);
        setText("modalFirstChannel", student.is_off_campus ? "Off-Campus Drive / Direct" : "Campus Recruitment Drive");

        // Dual Offer Section
        const dualSection = document.getElementById("modalDualOfferSection");
        if (dualSection) {
            if (student.is_dual && student.second_company) {
                dualSection.style.display = "block";
                setText("modalSecondCompany", student.second_company || student.second_company_raw);
                setText("modalSecondPackage", student.second_package);
            } else {
                dualSection.style.display = "none";
            }
        }

        // Provenance metadata
        const provEl = document.getElementById("modalProvenanceText");
        if (provEl) {
            const sheet = student.sheet_name || "Placed Students Details";
            const row = student.excel_row || "—";
            provEl.textContent = `Sheet: ${sheet} | Row: ${row} | File: Placement_Tracker_Batch_2027_PCE_Only.xlsx`;
        }

        modal.style.display = "flex";
        modal.setAttribute("aria-hidden", "false");
        document.body.style.overflow = "hidden";
    }

    function closeModal() {
        const modal = document.getElementById("studentDetailModal");
        if (modal) {
            modal.style.display = "none";
            modal.setAttribute("aria-hidden", "true");
        }
        document.body.style.overflow = "";
    }

    function setText(id, value) {
        const el = document.getElementById(id);
        if (el) {
            el.textContent = formatCell(value);
        }
    }

})();
