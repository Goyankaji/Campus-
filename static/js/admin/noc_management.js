/* =========================================================
   CAMPUS ADMIN — NOC MANAGEMENT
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
            title: "Pending NOC Requests",
            subtitle: "Requests waiting for HOD, Higher Authority or TPO approval."
        },
        completed: {
            title: "Completed / Imported Data",
            subtitle: "NOC records whose online approval workflow is completed. Imported Excel records are also shown here."
        },
        rejected: {
            title: "Rejected Requests",
            subtitle: "Requests rejected at HOD, Higher Authority or TPO stage."
        }
    };

    loadNOCData();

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

    $("refreshBtn")?.addEventListener("click", () => loadNOCData(true));
    $("exportBtn")?.addEventListener("click", exportNOC);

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

    async function loadNOCData(showRefresh = false) {
        try {
            if (showRefresh && $("refreshBtn")) $("refreshBtn").disabled = true;
            showTableMessage("Loading NOC requests...");

            const [statsResponse, requestsResponse] = await Promise.all([
                fetch("/api/admin/noc-management/stats", { credentials: "same-origin" }),
                fetch("/api/admin/noc-management", { credentials: "same-origin" })
            ]);

            if (!statsResponse.ok || !requestsResponse.ok) {
                throw new Error("Unable to load NOC data.");
            }

            const statsPayload = await statsResponse.json();
            const requestPayload = await requestsResponse.json();

            if (statsPayload.success === false) {
                throw new Error(statsPayload.error || "Unable to load NOC statistics.");
            }
            if (requestPayload.success === false) {
                throw new Error(requestPayload.error || "Unable to load NOC requests.");
            }

            updateStats(statsPayload.data || {});
            state.requests = normalizeRequests(requestPayload.data || []);
            applyFilters();
        } catch (error) {
            console.error("NOC loading error:", error);
            state.requests = [];
            state.filtered = [];
            updateStats({ total: 0, pending: 0, approved: 0, rejected: 0 });
            showTableMessage(error.message || "Unable to load NOC requests.");
        } finally {
            if (showRefresh && $("refreshBtn")) $("refreshBtn").disabled = false;
        }
    }

    function normalizeRequests(rows) {
        if (!Array.isArray(rows)) return [];

        return rows.map((row) => {
            const hod = normalizeDecision(row.hod_decision || row.hod_status);
            const authority = normalizeDecision(row.authority_decision || row.authority_status);
            const tpo = normalizeDecision(row.tpo_decision || row.tpo_status);

            let finalStatus = String(
                row.final_status || row.workflow_final_status || "SUBMITTED"
            ).toUpperCase();

            if (hod === "REJECTED" || authority === "REJECTED" || tpo === "REJECTED") {
                finalStatus = "REJECTED";
            } else if (hod === "APPROVED" && authority === "APPROVED" && tpo === "APPROVED") {
                finalStatus = "COMPLETED";
            }

            let currentStage = String(row.workflow_stage || "HOD").toUpperCase();
            if (finalStatus === "REJECTED") {
                currentStage = "REJECTED";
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
                noc_id: row.noc_id || row.id || row.request_id || "",
                student_id: row.student_id || "",
                student_name: row.student_name || "Unknown Student",
                registration_no: row.registration_no || "—",
                enrollment_no: row.enrollment_no || "—",
                branch_name: row.branch_name || row.branch || "—",
                company_name: row.company_name || "—",
                job_role: row.job_role || "—",
                package_lpa: row.package_lpa,
                submitted_at: row.submitted_at || row.created_at,
                final_status: finalStatus,
                hod_decision: hod,
                authority_decision: authority,
                tpo_decision: tpo,
                workflow_stage: currentStage,
                reason: row.reason || "",
                comments: row.comments || "",
                rejection_reason: row.rejection_reason || "",
                hod_approver: row.hod_approver || "Not assigned",
                authority_approver: row.authority_approver || "Not assigned",
                tpo_approver: row.tpo_approver || "Not assigned"
            };
        });
    }

    function normalizeDecision(value) {
        const v = String(value || "PENDING").toUpperCase();
        if (["APPROVED", "APPROVE", "YES"].includes(v)) return "APPROVED";
        if (["REJECTED", "REJECT"].includes(v)) return "REJECTED";
        return "PENDING";
    }

    function updateStats(stats) {
        const total = numberValue(stats.total ?? stats.total_requests);
        const pending = numberValue(stats.pending ?? stats.pending_requests);
        const approved = numberValue(stats.approved ?? stats.approved_requests);
        const rejected = numberValue(stats.rejected ?? stats.rejected_requests);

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
            if (state.section === "requests") sectionMatch = !["COMPLETED", "REJECTED"].includes(row.final_status);
            if (state.section === "completed") sectionMatch = row.final_status === "COMPLETED";
            if (state.section === "rejected") sectionMatch = row.final_status === "REJECTED";

            let statusMatch = true;
            if (status === "SUBMITTED") statusMatch = !["COMPLETED", "REJECTED"].includes(row.final_status);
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
                    ? "No pending NOC requests found."
                    : state.section === "completed"
                        ? "No completed or imported NOC records found."
                        : "No rejected NOC requests found."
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
                    <button class="view-btn" type="button" title="View details" data-id="${escapeHtml(row.noc_id)}">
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

    async function openDetails(nocId) {
        if (!nocId) return;

        openDrawerLoading();

        try {
            const response = await fetch(
                `/api/admin/noc-management/${encodeURIComponent(nocId)}`,
                { credentials: "same-origin" }
            );

            const result = await response.json();
            if (!response.ok || result.success === false) {
                throw new Error(result.error || "Failed to load NOC details.");
            }

            fillDrawer(result.data || result);
        } catch (error) {
            console.error("NOC details error:", error);
            $("drawerTitle").textContent = "Unable to load";
            $("detailComments").textContent = error.message || "Unable to load NOC details.";
        }
    }

    function openDrawerLoading() {
        $("drawerTitle").textContent = "Loading...";
        $("detailsDrawer").classList.add("active");
        $("detailsDrawer").setAttribute("aria-hidden", "false");
        $("drawerOverlay").classList.add("active");
    }

    function fillDrawer(data) {
        $("drawerTitle").textContent = data.company_name || "NOC Request";
        $("detailStudentName").textContent = data.student_name || "—";
        $("detailRegistration").textContent = data.registration_no || "—";
        $("detailEnrollment").textContent = data.enrollment_no || "—";
        $("detailBranch").textContent = data.branch_name || "—";
        $("detailCompany").textContent = data.company_name || "—";
        $("detailJobRole").textContent = data.job_role || "—";
        $("detailPackage").textContent = formatPackage(data.package_lpa);
        $("detailRequestDate").textContent = formatDate(data.submitted_at || data.request_date);

        const hod = normalizeDecision(data.hod_decision || data.hod_status);
        const authority = normalizeDecision(
            (data.authority_approval || {}).decision || data.authority_decision
        );
        const tpo = normalizeDecision(
            (data.tpo_approval || {}).decision || data.tpo_decision
        );

        setStatus($("hodDecision"), hod);
        setStatus($("authorityDecision"), authority);
        setStatus($("tpoDecision"), tpo);

        $("hodApprover").textContent = data.hod_approver || "Not assigned";
        $("authorityApprover").textContent =
            (data.authority_approval || {}).approver_name || data.authority_approver || "Not assigned";
        $("tpoApprover").textContent =
            (data.tpo_approval || {}).approver_name || data.tpo_approver || "Not assigned";

        const finalStatus =
            hod === "REJECTED" || authority === "REJECTED" || tpo === "REJECTED"
                ? "REJECTED"
                : hod === "APPROVED" && authority === "APPROVED" && tpo === "APPROVED"
                    ? "COMPLETED"
                    : "PENDING";

        setStatus($("detailFinalStatus"), finalStatus);
        updateTimeline("timelineHod", hod, "HOD");
        updateTimeline("timelineAuthority", authority, "AUTHORITY");
        updateTimeline("timelineTpo", tpo, "TPO");
        updateTimeline("timelineCompleted", finalStatus, "COMPLETED");

        $("detailComments").textContent = data.comments || data.reason || "No remarks available.";

        const rejection = $("detailRejection");
        const rejectionText = data.rejection_reason || "";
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

    function numberValue(value) {
        const n = Number(value);
        return Number.isFinite(n) ? n : 0;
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

    async function exportNOC() {
        try {
            const response = await fetch("/api/admin/noc-management/export", {
                credentials: "same-origin"
            });
            if (!response.ok) throw new Error("Export failed.");

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = "noc_management.csv";
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
        } catch (error) {
            console.error("NOC export error:", error);
            alert("Unable to export NOC data.");
        }
    }
});
