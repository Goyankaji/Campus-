/* =========================================================
   CAMPUS ADMIN — STARTUP STUDENTS MANAGEMENT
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
            title: "Pending Startup Requests",
            subtitle: "Requests waiting for HOD, Higher Authority or TPO approval."
        },
        completed: {
            title: "Completed / Imported Data",
            subtitle: "Approved startup records. Imported Excel records are also shown here."
        },
        rejected: {
            title: "Rejected Requests",
            subtitle: "Startup requests rejected during the approval workflow."
        }
    };

    loadStartupData();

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

    $("refreshBtn")?.addEventListener("click", () => loadStartupData(true));
    $("exportBtn")?.addEventListener("click", exportStartup);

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

    async function loadStartupData(showRefresh = false) {
        try {
            if (showRefresh && $("refreshBtn")) $("refreshBtn").disabled = true;
            showTableMessage("Loading startup records...");

            const response = await fetch("/api/admin/startup-students", { credentials: "same-origin" });

            if (!response.ok) {
                throw new Error("Unable to load startup data.");
            }

            const payload = await response.json();
            if (payload.success === false) {
                throw new Error(payload.error || payload.message || "Unable to load startup records.");
            }

            let rawList = payload.data;
            if (!Array.isArray(rawList)) rawList = [];

            state.requests = normalizeRequests(rawList);
            updateStats();
            applyFilters();
        } catch (error) {
            console.error("Startup loading error:", error);
            state.requests = [];
            state.filtered = [];
            updateStats();
            showTableMessage(error.message || "Unable to load startup records.");
        } finally {
            if (showRefresh && $("refreshBtn")) $("refreshBtn").disabled = false;
        }
    }

    function normalizeRequests(rows) {
        if (!Array.isArray(rows)) return [];

        return rows.map((row) => {
            const rawStatus = String(row.status || "SUBMITTED").toUpperCase();
            const isApproved = ["APPROVED", "COMPLETED"].includes(rawStatus);
            const isRejected = ["REJECTED", "REJECT"].includes(rawStatus);

            const hod = normalizeDecision(row.hod_decision || (isApproved ? "APPROVED" : (isRejected ? "REJECTED" : "PENDING")));
            const authority = normalizeDecision(row.authority_decision || (isApproved ? "APPROVED" : (isRejected ? "REJECTED" : "PENDING")));
            const tpo = normalizeDecision(row.tpo_decision || (isApproved ? "APPROVED" : (isRejected ? "REJECTED" : "PENDING")));

            let finalStatus = "SUBMITTED";
            if (isRejected || hod === "REJECTED" || authority === "REJECTED" || tpo === "REJECTED") {
                finalStatus = "REJECTED";
            } else if (isApproved || (hod === "APPROVED" && authority === "APPROVED" && tpo === "APPROVED")) {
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
                startup_id: row.startup_id || row.id || "",
                student_id: row.student_id || "",
                student_name: row.student_name || "Unknown Student",
                registration_no: row.registration_no || "—",
                enrollment_no: row.enrollment_no || "—",
                branch_name: row.branch_name || row.branch || "—",
                startup_name: row.startup_name || "—",
                sector: row.sector || "—",
                stage: row.stage || "—",
                website: row.website || "",
                description: row.description || "",
                founder_info: row.founder_info || "",
                submission_date: row.submission_date || row.created_at,
                final_status: finalStatus,
                hod_decision: hod,
                authority_decision: authority,
                tpo_decision: tpo,
                workflow_stage: currentStage,
                rejection_reason: row.rejection_reason || "",
                hod_approver: row.hod_approver || "Not assigned",
                authority_approver: row.authority_approver || "Not assigned",
                tpo_approver: row.tpo_approver || "Not assigned"
            };
        });
    }

    function normalizeDecision(value) {
        const v = String(value || "PENDING").toUpperCase();
        if (["APPROVED", "APPROVE", "YES", "COMPLETED"].includes(v)) return "APPROVED";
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
                row.startup_name,
                row.sector,
                row.stage,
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
                    ? "No pending Startup requests found."
                    : state.section === "completed"
                        ? "No completed or imported Startup records found."
                        : "No rejected Startup requests found."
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
                <td><div class="company-name">${escapeHtml(row.startup_name)}</div></td>
                <td>${escapeHtml(row.sector)}</td>
                <td>${escapeHtml(row.stage)}</td>
                <td>${statusBadge(row.hod_decision)}</td>
                <td>${statusBadge(row.authority_decision)}</td>
                <td>${statusBadge(row.tpo_decision)}</td>
                <td>${stageBadge(row.workflow_stage)}</td>
                <td>
                    <button class="view-btn" type="button" title="View details" data-id="${escapeHtml(row.startup_id)}">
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

    async function openDetails(startupId) {
        if (!startupId) return;

        openDrawerLoading();

        try {
            const response = await fetch(
                `/api/admin/startup-students/${encodeURIComponent(startupId)}`,
                { credentials: "same-origin" }
            );

            const result = await response.json();
            if (!response.ok || result.success === false) {
                throw new Error(result.error || result.message || "Failed to load startup details.");
            }

            fillDrawer(result.data || result);
        } catch (error) {
            console.error("Startup details error:", error);
            $("drawerTitle").textContent = "Unable to load";
            $("detailDescription").textContent = error.message || "Unable to load details.";
        }
    }

    function openDrawerLoading() {
        $("drawerTitle").textContent = "Loading...";
        $("detailsDrawer").classList.add("active");
        $("detailsDrawer").setAttribute("aria-hidden", "false");
        $("drawerOverlay").classList.add("active");
    }

    function fillDrawer(data) {
        $("drawerTitle").textContent = data.startup_name || "Startup Submission";
        $("detailStudentName").textContent = data.student_name || "—";
        $("detailRegistration").textContent = data.registration_no || "—";
        $("detailEnrollment").textContent = data.enrollment_no || "—";
        $("detailBranch").textContent = data.branch_name || "—";
        $("detailStartupName").textContent = data.startup_name || "—";
        $("detailSector").textContent = data.sector || "—";
        $("detailStage").textContent = data.stage || "—";
        $("detailSubmissionDate").textContent = formatDate(data.submission_date);

        const websiteEl = $("detailWebsite");
        if (websiteEl) {
            if (data.website && data.website.trim() && data.website.trim() !== "—") {
                const url = data.website.startsWith("http") ? data.website : `https://${data.website}`;
                websiteEl.innerHTML = `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" class="detail-link"><i class="fa-solid fa-arrow-up-right-from-square"></i> ${escapeHtml(data.website)}</a>`;
            } else {
                websiteEl.textContent = "—";
            }
        }

        const rawStatus = String(data.status || "SUBMITTED").toUpperCase();
        const isApproved = ["APPROVED", "COMPLETED"].includes(rawStatus);
        const isRejected = ["REJECTED", "REJECT"].includes(rawStatus);

        const hod = normalizeDecision(data.hod_decision || (isApproved ? "APPROVED" : (isRejected ? "REJECTED" : "PENDING")));
        const authority = normalizeDecision(data.authority_decision || (isApproved ? "APPROVED" : (isRejected ? "REJECTED" : "PENDING")));
        const tpo = normalizeDecision(data.tpo_decision || (isApproved ? "APPROVED" : (isRejected ? "REJECTED" : "PENDING")));

        setStatus($("hodDecision"), hod);
        setStatus($("authorityDecision"), authority);
        setStatus($("tpoDecision"), tpo);

        $("hodApprover").textContent = data.hod_approver || (isApproved ? "Approved" : "Not assigned");
        $("authorityApprover").textContent = data.authority_approver || (isApproved ? "Approved" : "Not assigned");
        $("tpoApprover").textContent = data.tpo_approver || (isApproved ? "Approved" : "Not assigned");

        const finalStatus =
            isRejected || hod === "REJECTED" || authority === "REJECTED" || tpo === "REJECTED"
                ? "REJECTED"
                : isApproved || (hod === "APPROVED" && authority === "APPROVED" && tpo === "APPROVED")
                    ? "COMPLETED"
                    : "PENDING";

        setStatus($("detailFinalStatus"), finalStatus);
        updateTimeline("timelineHod", hod, "HOD");
        updateTimeline("timelineAuthority", authority, "AUTHORITY");
        updateTimeline("timelineTpo", tpo, "TPO");
        updateTimeline("timelineCompleted", finalStatus, "COMPLETED");

        $("detailDescription").textContent = data.description || "No description provided.";
        $("detailFounders").textContent = data.founder_info || "No founder/team info provided.";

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

    async function exportStartup() {
        try {
            const response = await fetch("/api/admin/startup-students/export", {
                credentials: "same-origin"
            });
            if (!response.ok) throw new Error("Export failed.");

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = "startup_students.csv";
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
        } catch (error) {
            console.error("Startup export error:", error);
            alert("Unable to export startup data.");
        }
    }
});
