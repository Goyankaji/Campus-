/* =========================================================
   CAMPUS ADMIN — OFF-CAMPUS MANAGEMENT
   Admin is a monitor only.
   Approval sequence: HOD -> Higher Authority -> TPO.
========================================================= */

document.addEventListener("DOMContentLoaded", () => {
    const state = {
        requests: [],
        filtered: [],
        section: "requests",
        page: 1,
        perPage: 10
    };

    const $ = (id) => document.getElementById(id);

    const sectionMeta = {
        requests: {
            title: "Pending Off-Campus Requests",
            subtitle: "Requests waiting for Higher Authority or TPO approval."
        },
        completed: {
            title: "Completed / Imported Data",
            subtitle: "Off-campus records whose online approval workflow is completed. Imported Excel records are also shown here."
        },
        rejected: {
            title: "Rejected Requests",
            subtitle: "Requests rejected during the approval workflow."
        }
    };

    loadOffCampusData();

    document.querySelectorAll(".noc-section-tab").forEach((button) => {
        button.addEventListener("click", () => {
            state.section = button.dataset.section || "requests";
            state.page = 1;

            document.querySelectorAll(".noc-section-tab").forEach((item) => {
                item.classList.toggle("active", item === button);
            });

            applyFilters();
        });
    });

    $("searchInput")?.addEventListener("input", () => {
        state.page = 1;
        applyFilters();
    });

    $("stageFilter")?.addEventListener("change", () => {
        state.page = 1;
        applyFilters();
    });

    $("statusFilter")?.addEventListener("change", () => {
        state.page = 1;
        applyFilters();
    });

    $("refreshBtn")?.addEventListener("click", () => loadOffCampusData(true));
    $("exportBtn")?.addEventListener("click", exportOffCampus);

    $("prevPage")?.addEventListener("click", () => {
        if (state.page > 1) {
            state.page--;
            renderTable();
        }
    });

    $("nextPage")?.addEventListener("click", () => {
        const totalPages = Math.max(1, Math.ceil(state.filtered.length / state.perPage));
        if (state.page < totalPages) {
            state.page++;
            renderTable();
        }
    });

    $("closeDrawer")?.addEventListener("click", closeDrawer);
    $("drawerOverlay")?.addEventListener("click", closeDrawer);

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closeDrawer();
    });

    async function loadOffCampusData(showRefresh = false) {
        try {
            if (showRefresh && $("refreshBtn")) $("refreshBtn").disabled = true;
            showTableMessage("Loading off-campus requests...");

            const response = await fetch("/api/admin/off-campus", { credentials: "same-origin" });

            if (!response.ok) {
                throw new Error("Unable to load off-campus data.");
            }

            const payload = await response.json();
            if (payload.success === false) {
                throw new Error(payload.message || payload.error || "Unable to load off-campus requests.");
            }

            let rawList = payload.data;
            if (rawList && Array.isArray(rawList.requests)) rawList = rawList.requests;
            if (!Array.isArray(rawList)) rawList = [];

            state.requests = normalizeRequests(rawList);
            updateStats();
            applyFilters();
        } catch (error) {
            console.error("Off-Campus loading error:", error);
            state.requests = [];
            state.filtered = [];
            updateStats();
            showTableMessage(error.message || "Unable to load off-campus requests.");
        } finally {
            if (showRefresh && $("refreshBtn")) $("refreshBtn").disabled = false;
        }
    }

    function normalizeRequests(rows) {
        if (!Array.isArray(rows)) return [];

        return rows.map((row) => {
            const rawStatus = String(row.status || "PENDING").toUpperCase();
            const hod = normalizeDecision(
                row.hod_decision || row.hod_status || (rawStatus === "APPROVED" ? "APPROVED" : "APPROVED")
            );
            const authority = normalizeDecision(
                row.authority_approval || row.authority_decision || row.authority_status
            );
            const tpo = normalizeDecision(
                row.tpo_approval || row.tpo_decision || row.tpo_status
            );

            let finalStatus = "SUBMITTED";
            if (rawStatus === "REJECTED" || hod === "REJECTED" || authority === "REJECTED" || tpo === "REJECTED") {
                finalStatus = "REJECTED";
            } else if (rawStatus === "APPROVED" || (hod === "APPROVED" && authority === "APPROVED" && tpo === "APPROVED")) {
                finalStatus = "COMPLETED";
            }

            let currentStage = "HOD";
            if (finalStatus === "REJECTED") {
                currentStage = "REJECTED";
            } else if (finalStatus === "COMPLETED") {
                currentStage = "COMPLETED";
            } else if (hod !== "APPROVED") {
                currentStage = "HOD";
            } else if (authority !== "APPROVED") {
                currentStage = "HIGHER_AUTHORITY";
            } else if (tpo !== "APPROVED") {
                currentStage = "TPO";
            } else {
                currentStage = "COMPLETED";
            }

            return {
                request_id: row.request_id || row.id || "",
                student_id: row.student_id || "",
                student_name: row.student_name || "Unknown Student",
                registration_no: row.registration_no || "—",
                enrollment_no: row.enrollment_no || "—",
                branch_name: row.branch_name || row.branch || "—",
                campus_name: row.campus_name || "—",
                company_name: row.company_name || row.company || "—",
                job_role: row.job_role || "—",
                package_lpa: row.package_lpa,
                request_date: row.request_date || row.created_at,
                final_status: finalStatus,
                hod_decision: hod,
                authority_decision: authority,
                tpo_decision: tpo,
                workflow_stage: currentStage,
                comments: row.comments || "",
                rejection_reason: row.rejection_reason || row.tpo_rejection_reason || row.authority_rejection_reason || "",
                hod_approver: row.hod_approver || "Not assigned",
                authority_approver: row.authority_approver || "Not assigned",
                tpo_approver: row.tpo_approver || "Not assigned"
            };
        });
    }

    function normalizeDecision(value) {
        const v = String(value || "PENDING").toUpperCase();
        if (["APPROVED", "APPROVE", "YES", "CONFIRMED"].includes(v)) return "APPROVED";
        if (["REJECTED", "REJECT"].includes(v)) return "REJECTED";
        return "PENDING";
    }

    function updateStats() {
        const total = state.requests.length;
        const pending = state.requests.filter(r => r.final_status === "SUBMITTED").length;
        const approved = state.requests.filter(r => r.final_status === "COMPLETED").length;
        const rejected = state.requests.filter(r => r.final_status === "REJECTED").length;

        $("totalRequests").textContent = total;
        $("pendingRequests").textContent = pending;
        $("approvedRequests").textContent = approved;
        $("rejectedRequests").textContent = rejected;

        $("tabRequestsCount").textContent = pending;
        $("tabCompletedCount").textContent = approved;
        $("tabRejectedCount").textContent = rejected;
    }

    function applyFilters() {
        const search = ($("searchInput")?.value || "").trim().toLowerCase();
        const stage = $("stageFilter")?.value || "";
        const status = $("statusFilter")?.value || "";

        state.filtered = state.requests.filter((row) => {
            const searchable = [
                row.student_name,
                row.registration_no,
                row.enrollment_no,
                row.company_name,
                row.job_role,
                row.branch_name
            ].join(" ").toLowerCase();

            const searchMatch = !search || searchable.includes(search);
            const stageMatch = !stage || row.workflow_stage === stage;

            let sectionMatch = true;
            if (state.section === "requests") sectionMatch = row.final_status === "SUBMITTED";
            if (state.section === "completed") sectionMatch = row.final_status === "COMPLETED";
            if (state.section === "rejected") sectionMatch = row.final_status === "REJECTED";

            let statusMatch = true;
            if (status === "SUBMITTED") statusMatch = row.final_status === "SUBMITTED";
            if (status === "COMPLETED") statusMatch = row.final_status === "COMPLETED";
            if (status === "REJECTED") statusMatch = row.final_status === "REJECTED";

            return searchMatch && stageMatch && sectionMatch && statusMatch;
        });

        const meta = sectionMeta[state.section];
        $("sectionTitle").textContent = meta.title;
        $("sectionSubtitle").textContent = meta.subtitle;
        $("sectionCountLabel").textContent = `${state.filtered.length} record${state.filtered.length === 1 ? "" : "s"}`;

        renderTable();
    }

    function renderTable() {
        const tbody = $("nocTableBody");
        if (!tbody) return;

        const totalPages = Math.max(1, Math.ceil(state.filtered.length / state.perPage));
        if (state.page > totalPages) state.page = totalPages;

        const start = (state.page - 1) * state.perPage;
        const rows = state.filtered.slice(start, start + state.perPage);

        if (!rows.length) {
            showTableMessage(
                state.section === "requests"
                    ? "No pending Off-Campus requests found."
                    : state.section === "completed"
                        ? "No completed or imported Off-Campus records found."
                        : "No rejected Off-Campus requests found."
            );
            updatePagination(0, totalPages);
            return;
        }

        tbody.innerHTML = rows.map((row) => `
            <tr>
                <td>
                    <div class="student-name">${escapeHtml(row.student_name)}</div>
                    <span class="student-sub">${escapeHtml(row.branch_name)}</span>
                </td>
                <td>${escapeHtml(row.registration_no)}</td>
                <td><div class="company-name">${escapeHtml(row.company_name)}</div></td>
                <td>${escapeHtml(row.job_role)}</td>
                <td class="package">${formatPackage(row.package_lpa)}</td>
                <td>${statusBadge(row.hod_decision)}</td>
                <td>${statusBadge(row.authority_decision)}</td>
                <td>${statusBadge(row.tpo_decision)}</td>
                <td>${stageBadge(row.workflow_stage)}</td>
                <td>
                    <button class="view-btn" type="button" title="View details" data-id="${escapeHtml(row.request_id)}">
                        <i class="fa-solid fa-eye"></i>
                    </button>
                </td>
            </tr>
        `).join("");

        tbody.querySelectorAll(".view-btn").forEach((button) => {
            button.addEventListener("click", () => openDetails(button.dataset.id));
        });

        updatePagination(state.filtered.length, totalPages);
    }

    function showTableMessage(message) {
        const tbody = $("nocTableBody");
        if (!tbody) return;
        tbody.innerHTML = `<tr><td colspan="10" class="noc-empty">${escapeHtml(message)}</td></tr>`;
    }

    function updatePagination(count, totalPages) {
        const start = count === 0 ? 0 : ((state.page - 1) * state.perPage) + 1;
        const end = Math.min(state.page * state.perPage, count);

        $("resultCount").textContent = count === 0
            ? "Showing 0 results"
            : `Showing ${start}-${end} of ${count}`;
        $("pageInfo").textContent = `Page ${state.page} of ${totalPages}`;
        $("prevPage").disabled = state.page <= 1;
        $("nextPage").disabled = state.page >= totalPages;
    }

    async function openDetails(requestId) {
        if (!requestId) return;

        openDrawerLoading();

        try {
            const response = await fetch(
                `/api/admin/off-campus/${encodeURIComponent(requestId)}`,
                { credentials: "same-origin" }
            );

            const result = await response.json();
            if (!response.ok || result.success === false) {
                throw new Error(result.message || result.error || "Failed to load off-campus details.");
            }

            const data = result.data || result;
            const req = data.request || data;
            const approvals = Array.isArray(data.approvals) ? data.approvals : [];

            fillDrawer(req, approvals);
        } catch (error) {
            console.error("Off-Campus details error:", error);
            $("drawerTitle").textContent = "Unable to load";
            $("detailComments").textContent = error.message || "Unable to load details.";
        }
    }

    function openDrawerLoading() {
        $("drawerTitle").textContent = "Loading...";
        $("detailsDrawer").classList.add("active");
        $("detailsDrawer").setAttribute("aria-hidden", "false");
        $("drawerOverlay").classList.add("active");
    }

    function fillDrawer(req, approvals) {
        $("drawerTitle").textContent = req.company_name || "Off-Campus Request";
        $("detailStudentName").textContent = req.student_name || "—";
        $("detailRegistration").textContent = req.registration_no || "—";
        $("detailEnrollment").textContent = req.enrollment_no || "—";
        $("detailBranch").textContent = req.branch_name || "—";
        $("detailCompany").textContent = req.company_name || "—";
        $("detailJobRole").textContent = req.job_role || "—";
        $("detailPackage").textContent = formatPackage(req.package_lpa);
        $("detailRequestDate").textContent = formatDate(req.request_date || req.created_at);

        let tpoDecision = "PENDING";
        let authorityDecision = "PENDING";
        let tpoApprover = "Not assigned";
        let authorityApprover = "Not assigned";

        approvals.forEach((app) => {
            const role = String(app.approver_role || "").toUpperCase();
            const dec = normalizeDecision(app.decision);
            if (role === "TPO") {
                tpoDecision = dec;
                if (app.approver_name || app.username) tpoApprover = app.approver_name || app.username;
            } else if (role === "AUTHORITY" || role === "HIGHER_AUTHORITY") {
                authorityDecision = dec;
                if (app.approver_name || app.username) authorityApprover = app.approver_name || app.username;
            }
        });

        const rawStatus = String(req.status || "PENDING").toUpperCase();
        const hod = normalizeDecision(
            req.hod_decision || req.hod_status || (rawStatus === "APPROVED" ? "APPROVED" : "APPROVED")
        );
        const authority = authorityDecision !== "PENDING"
            ? authorityDecision
            : normalizeDecision(req.authority_approval || req.authority_decision);
        const tpo = tpoDecision !== "PENDING"
            ? tpoDecision
            : normalizeDecision(req.tpo_approval || req.tpo_decision);

        setStatus($("hodDecision"), hod);
        setStatus($("authorityDecision"), authority);
        setStatus($("tpoDecision"), tpo);

        $("hodApprover").textContent = req.hod_approver || "Approved (Department)";
        $("authorityApprover").textContent = authorityApprover !== "Not assigned" ? authorityApprover : (req.authority_approver || "Not assigned");
        $("tpoApprover").textContent = tpoApprover !== "Not assigned" ? tpoApprover : (req.tpo_approver || "Not assigned");

        const finalStatus =
            rawStatus === "REJECTED" || hod === "REJECTED" || authority === "REJECTED" || tpo === "REJECTED"
                ? "REJECTED"
                : rawStatus === "APPROVED" || (hod === "APPROVED" && authority === "APPROVED" && tpo === "APPROVED")
                    ? "COMPLETED"
                    : "PENDING";

        setStatus($("detailFinalStatus"), finalStatus);
        updateTimeline("timelineHod", hod, "HOD");
        updateTimeline("timelineAuthority", authority, "AUTHORITY");
        updateTimeline("timelineTpo", tpo, "TPO");
        updateTimeline("timelineCompleted", finalStatus, "COMPLETED");

        $("detailComments").textContent = req.comments || "No remarks available.";

        const rejection = $("detailRejection");
        const rejectionText = req.rejection_reason || "";
        rejection.textContent = rejectionText ? `Rejection reason: ${rejectionText}` : "";
        rejection.style.display = rejectionText ? "block" : "none";
    }

    function updateTimeline(id, decision, role) {
        const element = $(id);
        if (!element) return;
        element.classList.remove("approved", "rejected", "current", "completed");

        if (decision === "APPROVED") {
            element.classList.add(role === "COMPLETED" ? "completed" : "approved");
        } else if (decision === "REJECTED") {
            element.classList.add("rejected");
        } else if (role !== "COMPLETED") {
            element.classList.add("current");
        }
    }

    function setStatus(element, status) {
        if (!element) return;
        const value = String(status || "PENDING").toUpperCase();
        element.className = `status-badge ${statusClass(value)}`;
        element.textContent = value.replaceAll("_", " ");
    }

    function statusBadge(status) {
        const value = normalizeDecision(status);
        return `<span class="status-badge ${statusClass(value)}">${escapeHtml(value.replaceAll("_", " "))}</span>`;
    }

    function stageBadge(stage) {
        const value = String(stage || "HOD").toUpperCase();
        const label = value === "HIGHER_AUTHORITY" ? "HIGHER AUTHORITY" : value.replaceAll("_", " ");
        const cls = value === "REJECTED" ? "rejected" : value === "COMPLETED" ? "completed" : "";
        return `<span class="stage-badge ${cls}">${escapeHtml(label)}</span>`;
    }

    function statusClass(value) {
        if (value === "APPROVED") return "approved";
        if (value === "REJECTED") return "rejected";
        if (value === "COMPLETED") return "completed";
        if (value === "WAITING") return "waiting";
        return "pending";
    }

    function formatPackage(value) {
        if (value === null || value === undefined || value === "") return "—";
        const number = Number(value);
        return Number.isFinite(number) ? `₹${number.toFixed(2)} LPA` : escapeHtml(String(value));
    }

    function formatDate(value) {
        if (!value) return "—";
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return escapeHtml(String(value));
        return date.toLocaleDateString("en-IN", {
            day: "2-digit",
            month: "short",
            year: "numeric"
        });
    }

    function escapeHtml(value) {
        return String(value ?? "")
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    }

    function closeDrawer() {
        $("detailsDrawer").classList.remove("active");
        $("detailsDrawer").setAttribute("aria-hidden", "true");
        $("drawerOverlay").classList.remove("active");
    }

    async function exportOffCampus() {
        try {
            const response = await fetch("/api/admin/off-campus/export", {
                credentials: "same-origin"
            });
            if (!response.ok) throw new Error("Export failed.");

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = "off_campus_requests.csv";
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
        } catch (error) {
            console.error("Off-Campus export error:", error);
            alert("Unable to export off-campus data.");
        }
    }
});
