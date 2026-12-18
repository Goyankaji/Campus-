/**
 * CAMPUS ADMIN — EXCEL IMPORT MODULE
 * Grounded in NOC Management design patterns.
 * Handles workbook upload, analysis, multi-module importing,
 * row-by-row validation diagnostics, and logging.
 */

document.addEventListener("DOMContentLoaded", () => {
    // DOM Elements
    const uploadForm = document.getElementById("uploadForm");
    const fileInput = document.getElementById("excelFile");
    const fileDropzone = document.getElementById("fileDropzone");
    const fileMetaBox = document.getElementById("fileMetaBox");
    const fileNameEl = document.getElementById("fileName");
    const fileSizeEl = document.getElementById("fileSize");
    const removeFileBtn = document.getElementById("removeFileBtn");
    const analyzeBtn = document.getElementById("analyzeBtn");
    const workbookStatusBadge = document.getElementById("workbookStatusBadge");

    const alertBox = document.getElementById("alertBox");
    const alertMessage = document.getElementById("alertMessage");
    const alertCloseBtn = document.getElementById("alertCloseBtn");

    const moduleCardsGrid = document.getElementById("moduleCardsGrid");
    const importAllBtn = document.getElementById("importAllBtn");
    const togglePreviewBtn = document.getElementById("togglePreviewBtn");
    const previewToggleText = document.getElementById("previewToggleText");
    const workbookPreviewSection = document.getElementById("workbookPreviewSection");
    const workbookNameEl = document.getElementById("workbookName");
    const sheetCountEl = document.getElementById("sheetCount");
    const sheetGridEl = document.getElementById("sheetGrid");
    const templateLinksEl = document.getElementById("templateLinks");
    const resetWorkbookBtn = document.getElementById("resetWorkbookBtn");

    // Stats & Logs Elements
    const statImportedEl = document.getElementById("statImported");
    const statSkippedEl = document.getElementById("statSkipped");
    const statErrorsEl = document.getElementById("statErrors");
    const statModulesEl = document.getElementById("statModules");

    const clearLogsBtn = document.getElementById("clearLogsBtn");
    const copyLogsBtn = document.getElementById("copyLogsBtn");
    const logCountIndicator = document.getElementById("logCountIndicator");
    const logFilterChips = document.querySelectorAll(".log-filter-chip");
    const logEmptyState = document.getElementById("logEmptyState");
    const logList = document.getElementById("logList");

    // Module Configuration
    const MODULES = [
        {
            key: "companies",
            label: "Company Master (Approved PCE Batch)",
            shortLabel: "Companies",
            icon: "fa-building",
            description: "Creates only the separately approved new company names from the PCE tracker; existing names are skipped.",
            sheets: ["placement tracker 2027", "placement tracker"],
            template: null
        },
        {
            key: "students",
            label: "Student Details (Master)",
            shortLabel: "Student Details",
            icon: "fa-user-graduate",
            description: "Creates core student profiles and student login accounts (password = Mobile No.). Must be imported first.",
            sheets: ["students details", "student details", "student data", "students", "student detail", "stduent detail"],
            template: "students",
            isMaster: true
        },
        {
            key: "tracker",
            label: "Placement Tracker",
            shortLabel: "Placement Tracker",
            icon: "fa-building-circle-check",
            description: "Imports company drive schedules, job roles, eligibility criteria, CTC packages, and interview stages.",
            sheets: ["placement tracker 2027", "placement tracker", "tracker"],
            template: "tracker"
        },
        {
            key: "noc",
            label: "NOC Issued",
            shortLabel: "NOC Issued",
            icon: "fa-file-signature",
            description: "Imports approved NOC records and internship clearance authorizations mapped by student Registration No.",
            sheets: ["noc issued", "noc", "noc issued students"],
            template: "noc"
        },
        {
            key: "startup",
            label: "Student Startup",
            shortLabel: "Student Startup",
            icon: "fa-lightbulb",
            description: "Imports student entrepreneurial ventures, startup venture names, incubation status, and founder details.",
            sheets: ["students startup", "student startup", "startup students", "startup"],
            template: "startup"
        },
        {
            key: "pre_placed",
            label: "Pre-Placed Students",
            shortLabel: "Pre-Placed",
            icon: "fa-award",
            description: "Imports students with pre-placement offers (PPOs) and early corporate selections prior to campus drives.",
            sheets: ["pre-placed", "pre placed", "pre_placed"],
            template: "pre_placed"
        },
        {
            key: "off_campus",
            label: "Off-Campus Placement",
            shortLabel: "Off-Campus",
            icon: "fa-globe",
            description: "Imports verified off-campus job selections, company names, designations, and offered packages.",
            sheets: ["off campus", "off-campus", "offcampus"],
            template: "off_campus"
        },
        {
            key: "placed",
            label: "Placed Students",
            shortLabel: "Placed Students",
            icon: "fa-user-check",
            description: "Imports on-campus placement selections, first and second company offers, and package compensation.",
            sheets: ["placed students details", "placed students", "placed student", "placed student details", "placed"],
            template: "placed"
        },
        {
            key: "students_count",
            label: "Students Count Snapshot",
            shortLabel: "Students Count",
            icon: "fa-chart-column",
            description: "Imports batch and department-level student registration benchmarks and placement statistics.",
            sheets: ["students count"],
            template: null
        }
    ];

    // State Variables
    let currentWorkbookData = null;
    let detectedModuleMap = new Map(); // module.key -> sheetObj
    let logs = [];
    let currentFilter = "all";
    let stats = {
        imported: 0,
        skipped: 0,
        errors: 0,
        modules: new Set()
    };

    // Initialize UI
    initTemplates();
    renderModuleCards();

    // =========================================================
    // EVENT LISTENERS: FILE SELECTION & DRAG-DROP
    // =========================================================
    fileInput?.addEventListener("change", handleFileSelected);

    if (fileDropzone) {
        ["dragenter", "dragover"].forEach(eventName => {
            fileDropzone.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                fileDropzone.classList.add("dragover");
            }, false);
        });

        ["dragleave", "drop"].forEach(eventName => {
            fileDropzone.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                fileDropzone.classList.remove("dragover");
            }, false);
        });

        fileDropzone.addEventListener("drop", (e) => {
            const dt = e.dataTransfer;
            const files = dt.files;
            if (files && files.length) {
                fileInput.files = files;
                handleFileSelected();
            }
        });
    }

    removeFileBtn?.addEventListener("click", (e) => {
        e.preventDefault();
        resetFileSelection();
    });

    resetWorkbookBtn?.addEventListener("click", () => {
        resetFileSelection();
        showAlert("Workbook state reset. You can select another Excel file.", "info");
    });

    analyzeBtn?.addEventListener("click", analyzeWorkbook);
    importAllBtn?.addEventListener("click", importAllModules);

    togglePreviewBtn?.addEventListener("click", () => {
        const isHidden = workbookPreviewSection.hidden;
        workbookPreviewSection.hidden = !isHidden;
        previewToggleText.textContent = isHidden ? "Hide Sheet Previews" : "View Sheet Previews";
    });

    alertCloseBtn?.addEventListener("click", () => {
        alertBox.hidden = true;
    });

    clearLogsBtn?.addEventListener("click", () => {
        if (!logs.length && stats.imported === 0 && stats.skipped === 0 && stats.errors === 0) return;
        if (window.confirm("Clear all activity logs and reset summary counters?")) {
            clearLogs();
        }
    });

    copyLogsBtn?.addEventListener("click", copyLogsToClipboard);

    logFilterChips.forEach(chip => {
        chip.addEventListener("click", () => {
            logFilterChips.forEach(c => c.classList.remove("active"));
            chip.classList.add("active");
            currentFilter = chip.dataset.filter || "all";
            renderLogs();
        });
    });

    // =========================================================
    // FILE SELECTION HANDLERS
    // =========================================================
    function handleFileSelected() {
        const file = fileInput?.files?.[0];
        if (!file) return;

        const nameLower = file.name.toLowerCase();
        if (!nameLower.endsWith(".xlsx") && !nameLower.endsWith(".xlsm")) {
            showAlert("Unsupported file format. Please upload an Excel workbook (.xlsx or .xlsm).", "error");
            resetFileSelection();
            return;
        }

        if (file.size > 15 * 1024 * 1024) {
            showAlert("File is too large. Maximum supported size is 15 MB.", "error");
            resetFileSelection();
            return;
        }

        fileNameEl.textContent = file.name;
        fileSizeEl.textContent = formatBytes(file.size);
        fileMetaBox.hidden = false;
        analyzeBtn.disabled = false;
        workbookStatusBadge.className = "status-badge waiting";
        workbookStatusBadge.innerHTML = '<i class="fa-solid fa-clock"></i> Ready to analyze';

        // Reset previous analysis
        currentWorkbookData = null;
        detectedModuleMap.clear();
        renderModuleCards();
        importAllBtn.disabled = true;
        togglePreviewBtn.disabled = true;
        workbookPreviewSection.hidden = true;
        previewToggleText.textContent = "View Sheet Previews";
        alertBox.hidden = true;
    }

    function resetFileSelection() {
        if (fileInput) fileInput.value = "";
        fileMetaBox.hidden = true;
        analyzeBtn.disabled = true;
        importAllBtn.disabled = true;
        togglePreviewBtn.disabled = true;
        workbookPreviewSection.hidden = true;
        currentWorkbookData = null;
        detectedModuleMap.clear();
        renderModuleCards();
    }

    // =========================================================
    // WORKBOOK ANALYSIS
    // =========================================================
    async function analyzeWorkbook() {
        const file = fileInput?.files?.[0];
        if (!file) {
            showAlert("Please select an Excel workbook file first.", "warning");
            return;
        }

        const fd = new FormData();
        fd.append("file", file);

        setBusy(analyzeBtn, true, "Analyzing Workbook...");

        try {
            const response = await fetch("/api/admin/excel-import/preview", {
                method: "POST",
                body: fd,
                credentials: "same-origin"
            });
            const data = await parseJson(response);

            if (!response.ok || !data.success) {
                throw new Error(data.message || "Failed to analyze workbook.");
            }

            currentWorkbookData = data;
            workbookStatusBadge.className = "status-badge ready";
            workbookStatusBadge.innerHTML = `<i class="fa-solid fa-circle-check"></i> Analyzed (${data.sheets.length} sheets)`;

            // Match sheets to modules
            detectedModuleMap.clear();
            const lowerSheets = data.sheets.map(s => ({
                raw: s,
                name: String(s.name || "").toLowerCase().trim()
            }));
            const companyBatchAvailable = Boolean(data.pce_import_report?.modules?.companies);

            MODULES.forEach(mod => {
                // Placement Tracker is also the source for the separately
                // approved company batch. Do not expose a Companies import
                // for an ordinary workbook that only happens to use that
                // shared sheet name.
                if (mod.key === "companies" && !companyBatchAvailable) return;
                const match = lowerSheets.find(s => mod.sheets.includes(s.name));
                if (match) {
                    detectedModuleMap.set(mod.key, match.raw);
                }
            });

            // Update UI
            renderModuleCards();
            renderSheetPreviews(data);

            const detectedCount = detectedModuleMap.size;
            const pceReport = data.pce_import_report;
            const directImportMode = Boolean(data.pce_direct_import);
            const pceUnresolved = (!directImportMode && pceReport)
                ? Object.values(pceReport.modules || {}).reduce((sum, item) => sum + Number(item.unresolved_records || 0), 0)
                : 0;
            const pceImportable = (!directImportMode && pceReport)
                ? Object.entries(pceReport.modules || {}).filter(([key]) => key !== "companies")
                    .reduce((sum, [, item]) => sum + Number(item.importable_records || 0), 0)
                : 0;
            importAllBtn.disabled = detectedCount === 0 || (!directImportMode && Boolean(pceReport && pceImportable === 0));
            togglePreviewBtn.disabled = false;

            addLog({
                module: "Workbook",
                type: "info",
                message: `Workbook "${escapeHtml(data.filename)}" analyzed successfully. Found ${data.sheets.length} worksheets, detected ${detectedCount} valid placement modules.`
            });

            if (!directImportMode && pceReport) {
                addPceDryRunLogs(pceReport);
                showAlert(
                    `Read-only PCE dry run complete. ${pceImportable} records are safely importable; ${pceUnresolved} rows need review. No database changes were made.`,
                    pceUnresolved > 0 ? "warning" : "success"
                );
            } else showAlert(
                data.pce_validation
                    ? `PCE preflight complete: ${data.pce_validation.valid_count} to apply (${data.pce_validation.inserted_count || 0} new, ${data.pce_validation.updated_count || 0} updates), ${data.pce_validation.skipped_count || 0} unchanged, ${data.pce_validation.invalid_count} invalid of ${data.pce_validation.total_rows} rows.`
                    : `Workbook analyzed successfully. Found ${data.sheets.length} worksheets (${detectedCount} matched to modules). Review modules below to start importing.`,
                "success"
            );
            if (data.pce_validation) {
                (data.pce_validation.invalid_rows || []).forEach(item => {
                    addLog({ module: "PCE Student Preflight", type: "error", message: `Row ${item.row}: ${(item.errors || []).join("; ")}` });
                });
            }
        } catch (e) {
            console.error("Workbook analysis error:", e);
            workbookStatusBadge.className = "status-badge error";
            workbookStatusBadge.innerHTML = '<i class="fa-solid fa-triangle-exclamation"></i> Analysis failed';
            showAlert(e.message || "Unable to analyze workbook. Please verify the file structure.", "error");

            addLog({
                module: "Workbook",
                type: "error",
                message: `Analysis failed: ${e.message}`
            });
        } finally {
            setBusy(analyzeBtn, false, '<i class="fa-solid fa-magnifying-glass"></i> Analyze Workbook');
        }
    }

    // =========================================================
    // RENDER MODULE CARDS
    // =========================================================
    function renderModuleCards() {
        if (!moduleCardsGrid) return;
        moduleCardsGrid.innerHTML = "";

        MODULES.forEach(mod => {
            const detectedSheet = detectedModuleMap.get(mod.key);
            const isDetected = Boolean(detectedSheet);
            const pceReport = currentWorkbookData?.pce_direct_import ? null : currentWorkbookData?.pce_import_report;
            const moduleReport = pceReport?.modules?.[mod.key];
            const excluded = Boolean(mod.key === "students_count" || (pceReport && mod.key === "students"));
            const moduleBlocked = Boolean(moduleReport && Number(moduleReport.importable_records || 0) === 0);
            const canImport = isDetected && !excluded && !moduleBlocked;

            const card = document.createElement("div");
            card.className = `module-card ${isDetected ? "ready" : ""} ${excluded || moduleBlocked ? "needs-review" : ""}`;
            card.id = `moduleCard_${mod.key}`;

            const badgeHtml = excluded
                ? `<span class="status-badge error" id="statusBadge_${mod.key}">Excluded by PCE scope</span>`
                : moduleBlocked
                    ? `<span class="status-badge error" id="statusBadge_${mod.key}">${Number(moduleReport?.unresolved_records || 0) ? `${Number(moduleReport.unresolved_records).toLocaleString()} need review` : "Already present"}</span>`
                    : Number(moduleReport?.unresolved_records || 0) > 0
                        ? `<span class="status-badge pending" id="statusBadge_${mod.key}">${Number(moduleReport.importable_records).toLocaleString()} safe; ${Number(moduleReport.unresolved_records).toLocaleString()} unresolved</span>`
                    : isDetected
                ? `<span class="status-badge ready" id="statusBadge_${mod.key}"><i class="fa-solid fa-circle-check"></i> Ready</span>`
                : `<span class="status-badge waiting" id="statusBadge_${mod.key}">Not in file</span>`;

            const sheetNameHtml = isDetected
                ? `<span class="sheet-found">"${escapeHtml(detectedSheet.name)}"</span>`
                : `<span class="sheet-not-found">Not found in workbook</span>`;

            const rowCountHtml = isDetected
                ? `<strong>${Number(detectedSheet.rows).toLocaleString()} rows</strong>`
                : `<span>--</span>`;

            const templateLinkHtml = mod.template
                ? `<a href="/api/admin/excel-import/template/${mod.template}" class="module-template-link" title="Download clean Excel template">
                     <i class="fa-solid fa-file-arrow-down"></i> Template
                   </a>`
                : "";

            card.innerHTML = `
                <div class="module-card-header">
                    <div class="module-card-title-group">
                        <div class="module-card-icon">
                            <i class="fa-solid ${mod.icon}"></i>
                        </div>
                        <div>
                            <h3>${escapeHtml(mod.label)}</h3>
                        </div>
                    </div>
                    ${badgeHtml}
                </div>

                <p class="module-card-desc">${escapeHtml(mod.description)}</p>

                <div class="module-card-meta">
                    <div class="meta-item">
                        <i class="fa-regular fa-file-lines"></i>
                        <span>Sheet: ${sheetNameHtml}</span>
                    </div>
                    <div class="meta-item">
                        <i class="fa-solid fa-list-ol"></i>
                        <span>Rows: ${rowCountHtml}</span>
                    </div>
                </div>

                <div class="module-card-footer">
                    <button class="noc-btn primary module-import-btn" 
                            id="importBtn_${mod.key}" 
                            data-module="${mod.key}" 
                            ${canImport ? "" : "disabled"} 
                            type="button">
                        <i class="fa-solid fa-file-import"></i>
                        <span>Import ${escapeHtml(mod.shortLabel)}</span>
                    </button>
                    ${templateLinkHtml}
                </div>
            `;

            const btn = card.querySelector(`#importBtn_${mod.key}`);
            btn?.addEventListener("click", () => handleSingleModuleImport(mod.key));

            moduleCardsGrid.appendChild(card);
        });
    }

    // =========================================================
    // SHEET PREVIEWS RENDERER
    // =========================================================
    function renderSheetPreviews(data) {
        if (!sheetGridEl) return;
        workbookNameEl.textContent = data.filename || "Workbook";
        sheetCountEl.textContent = `${data.sheets.length} sheet${data.sheets.length === 1 ? "" : "s"}`;
        sheetGridEl.innerHTML = "";

        data.sheets.forEach(sheet => {
            const card = document.createElement("div");
            card.className = "sheet-preview-card";

            let tableHtml = `<div class="sheet-preview-empty"><small>No preview rows available</small></div>`;
            if (sheet.preview && sheet.preview.length > 0) {
                const headers = Object.keys(sheet.preview[0]);
                tableHtml = `
                    <div class="sheet-table-scroll">
                        <table class="sheet-preview-table">
                            <thead>
                                <tr>${headers.map(h => `<th>${escapeHtml(h)}</th>`).join("")}</tr>
                            </thead>
                            <tbody>
                                ${sheet.preview.map(row => `
                                    <tr>${headers.map(h => `<td>${escapeHtml(row[h])}</td>`).join("")}</tr>
                                `).join("")}
                            </tbody>
                        </table>
                    </div>
                `;
            }

            card.innerHTML = `
                <div class="sheet-preview-top">
                    <h4>${escapeHtml(sheet.name)}</h4>
                    <span class="count-pill">${sheet.rows} rows</span>
                </div>
                <div class="sheet-preview-meta">
                    <span>${sheet.columns} columns detected</span>
                </div>
                ${tableHtml}
            `;
            sheetGridEl.appendChild(card);
        });
    }

    // =========================================================
    // SINGLE MODULE IMPORT
    // =========================================================
    async function handleSingleModuleImport(moduleKey) {
        const file = fileInput?.files?.[0];
        if (!file) return;

        const mod = MODULES.find(m => m.key === moduleKey);
        if (!mod) return;

        const activePceReport = currentWorkbookData?.pce_direct_import ? null : currentWorkbookData?.pce_import_report;
        const moduleReport = activePceReport?.modules?.[moduleKey];
        if (activePceReport && (!moduleReport || Number(moduleReport.importable_records || 0) === 0)) {
            showAlert("This module has no new records approved for import by the read-only PCE dry run.", "warning");
            return;
        }

        const confirmMsg = activePceReport
            ? `Import ${Number(moduleReport.importable_records || 0)} preflight-approved ${mod.label} record(s) in one transaction? Existing records will be preserved. ${Number(moduleReport.unresolved_records || 0)} unresolved row(s) will be left unchanged.`
            : `Import "${mod.label}" from this workbook?\n\nExisting matching registration records will be synced or skipped safely without duplicates.`;
        if (!window.confirm(confirmMsg)) return;

        await executeModuleImport(moduleKey);
    }

    async function executeModuleImport(moduleKey, options = {}) {
        const file = fileInput?.files?.[0];
        if (!file) return;

        const mod = MODULES.find(m => m.key === moduleKey);
        if (!mod) return;

        const btn = document.getElementById(`importBtn_${moduleKey}`);
        const badge = document.getElementById(`statusBadge_${moduleKey}`);
        const card = document.getElementById(`moduleCard_${moduleKey}`);

        const activePceReport = currentWorkbookData?.pce_direct_import ? null : currentWorkbookData?.pce_import_report;
        const pceValidation = moduleKey === "students" ? currentWorkbookData?.pce_validation : null;
        if (pceValidation) {
            if (pceValidation.blocking_errors?.length) {
                showAlert(`PCE student import is blocked. ${pceValidation.blocking_errors?.join("; ")}`, "error");
                return { success: false, error: new Error("PCE preflight blocked") };
            }
            if (!pceValidation.valid_count && !pceValidation.skipped_count) {
                showAlert("There are no valid student rows to import.", "error");
                return { success: false, error: new Error("PCE preflight blocked") };
            }
            if (!options.pceApproved) {
                const errors = (pceValidation.invalid_rows || []).slice(0, 20)
                    .map(item => `Row ${item.row}: ${(item.errors || []).join("; ")}`).join("\n");
                const more = pceValidation.invalid_count > 20 ? `\n...and ${pceValidation.invalid_count - 20} more rejected rows.` : "";
                const message = `PCE preflight: ${pceValidation.valid_count} to apply (${pceValidation.inserted_count || 0} new, ${pceValidation.updated_count || 0} updates), ${pceValidation.skipped_count || 0} unchanged, ${pceValidation.invalid_count} invalid.\n\n${errors}${more}\n\nContinue?`;
                if (!window.confirm(message)) return { success: false, cancelled: true };
            }
        }

        setBusy(btn, true, `Importing ${mod.shortLabel}...`);
        if (badge) {
            badge.className = "status-badge pending";
            badge.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Processing...';
        }

        const fd = new FormData();
        fd.append("module", moduleKey);
        fd.append("file", file);
        if (activePceReport) fd.append("confirm_pce_bundle_import", "yes");
        if (pceValidation) fd.append("confirm_pce_import", "yes");

        try {
            const response = await fetch("/api/admin/excel-import/import-module", {
                method: "POST",
                body: fd,
                credentials: "same-origin"
            });
            const data = await parseJson(response);

            if (!response.ok || !data.success) {
                throw new Error(data.message || `Failed to import ${mod.shortLabel}.`);
            }

            const inserted = Number(data.inserted || 0);
            const skipped = Number(data.skipped || 0);
            const errors = Number(data.errors || 0);

            // Update stats
            stats.imported += inserted;
            stats.skipped += skipped;
            stats.errors += errors;
            stats.modules.add(moduleKey);
            updateStatsUI();

            // Update module card badge
            if (badge) {
                if (errors > 0) {
                    badge.className = "status-badge error";
                    badge.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> ${inserted} in, ${errors} err`;
                } else {
                    badge.className = "status-badge completed";
                    badge.innerHTML = `<i class="fa-solid fa-check"></i> ${inserted} Imported`;
                }
            }
            if (card) card.classList.add("imported");

            // Add summary log
            addLog({
                module: mod.shortLabel,
                type: errors > 0 ? "warning" : "success",
                message: `Import finished: ${inserted} records inserted, ${skipped} duplicates skipped, ${errors} errors.`
            });

            // Add detailed row validation messages
            if (Array.isArray(data.messages) && data.messages.length > 0) {
                data.messages.forEach(msg => {
                    const lowerMsg = String(msg).toLowerCase();
                    let msgType = "info";
                    if (lowerMsg.includes("error") || lowerMsg.includes("fail") || lowerMsg.includes("missing")) {
                        msgType = "error";
                    } else if (lowerMsg.includes("skip") || lowerMsg.includes("exist") || lowerMsg.includes("duplicate")) {
                        msgType = "warning";
                    }
                    addLog({
                        module: mod.shortLabel,
                        type: msgType,
                        message: msg
                    });
                });
            }

            showAlert(
                `${mod.label}: ${data.message || `${inserted} imported, ${skipped} skipped, ${errors} errors.`}`,
                errors > 0 ? "warning" : "success"
            );

            return { success: true, data };
        } catch (e) {
            console.error(`Import failed for ${moduleKey}:`, e);
            stats.errors += 1;
            updateStatsUI();

            if (badge) {
                badge.className = "status-badge error";
                badge.innerHTML = '<i class="fa-solid fa-xmark"></i> Failed';
            }

            addLog({
                module: mod.shortLabel,
                type: "error",
                message: `Import failed: ${e.message}`
            });

            showAlert(`Import failed for ${mod.label}: ${e.message}`, "error");
            return { success: false, error: e };
        } finally {
            setBusy(btn, false, `<i class="fa-solid fa-file-import"></i> Import ${escapeHtml(mod.shortLabel)}`);
        }
    }

    // =========================================================
    // IMPORT ALL MODULES (SEQUENTIAL BATCH)
    // =========================================================
    async function importAllModules() {
        const file = fileInput?.files?.[0];
        if (!file) return;

        if (!currentWorkbookData?.pce_direct_import && currentWorkbookData?.pce_import_report) {
            const reports = Object.values(currentWorkbookData.pce_import_report.modules || {});
            const unresolved = reports.reduce((sum, item) => sum + Number(item.unresolved_records || 0), 0);
            const importable = reports.reduce((sum, item) => sum + Number(item.importable_records || 0), 0);
            if (importable === 0) {
                showAlert(`PCE batch import is blocked by the dry run: ${unresolved} unresolved rows and ${importable} safe new records. No data was written.`, "warning");
                return;
            }
            const confirmMsg = `Import ${importable} preflight-approved PCE records from the non-student sheets in one database transaction?\n\n${unresolved} unresolved row(s) will be left unchanged. Student Detail and Students Count are excluded. Any failure will roll back the entire safe batch.`;
            if (!window.confirm(confirmMsg)) return;
            await executePceBundleImport(file);
            return;
        }

        // Sequence: Master student details must run first!
        const sequence = ["students", "tracker", "placed", "pre_placed", "noc", "off_campus", "startup"];
        const toRun = sequence.filter(k => detectedModuleMap.has(k));

        if (!toRun.length) {
            showAlert("No supported module sheets detected in this workbook.", "warning");
            return;
        }

        const pceValidation = currentWorkbookData?.pce_validation;
        if (pceValidation && pceValidation.blocking_errors?.length) {
            showAlert(`PCE student import is blocked. ${pceValidation.blocking_errors.join("; ")}`, "error");
            return;
        }
        const pceSummary = pceValidation
            ? `\n\nPCE Student Detail preflight: ${pceValidation.valid_count} to apply (${pceValidation.inserted_count || 0} new, ${pceValidation.updated_count || 0} updates), ${pceValidation.skipped_count || 0} unchanged, ${pceValidation.invalid_count} invalid.`
            : "";
        const confirmMsg = `Import all ${toRun.length} detected modules in sequence?${pceSummary}\n\nSequence:\n1. Student Details (Master Records + Login Accounts)\n2. Remaining modules linked via Registration No.`;
        if (!window.confirm(confirmMsg)) return;

        setBusy(importAllBtn, true, "Importing All Modules...");
        showAlert("Batch import in progress. Please keep this tab open...", "info");

        let hasErrors = false;
        let completedCount = 0;

        for (const moduleKey of toRun) {
            const res = await executeModuleImport(moduleKey, { pceApproved: moduleKey === "students" && Boolean(pceValidation) });
            if (!res.success || (res.data && res.data.errors > 0)) {
                hasErrors = true;
            }
            completedCount++;
        }

        setBusy(importAllBtn, false, '<i class="fa-solid fa-layer-group"></i> Import All Detected Sheets');

        showAlert(
            `Batch import completed: ${completedCount} of ${toRun.length} modules processed. Check summary counters and activity log below.`,
            hasErrors ? "warning" : "success"
        );
    }

    async function executePceBundleImport(file) {
        setBusy(importAllBtn, true, "Importing PCE Batch...");
        const fd = new FormData();
        fd.append("module", "all");
        fd.append("confirm_pce_bundle_import", "yes");
        fd.append("file", file);
        try {
            const response = await fetch("/api/admin/excel-import/import-module", {
                method: "POST", body: fd, credentials: "same-origin"
            });
            const data = await parseJson(response);
            if (!response.ok || !data.success) throw new Error(data.message || "PCE batch import failed.");
            stats.imported += Number(data.inserted || 0);
            stats.skipped += Number(data.skipped || 0);
            stats.errors += Number(data.errors || 0);
            stats.modules.add("pce_bundle");
            updateStatsUI();
            addLog({module: "PCE Workbook", type: "success", message: data.message || "PCE batch import completed."});
            showAlert(data.message || "PCE batch import completed.", "success");
        } catch (e) {
            console.error("PCE workbook import failed:", e);
            addLog({module: "PCE Workbook", type: "error", message: e.message});
            showAlert(e.message || "PCE batch import failed.", "error");
        } finally {
            setBusy(importAllBtn, false, '<i class="fa-solid fa-layer-group"></i> Import All Detected Sheets');
        }
    }

    function addPceDryRunLogs(report) {
        Object.entries(report.modules || {}).forEach(([module, item]) => {
            addLog({
                module: `PCE Dry Run: ${module}`,
                type: Number(item.unresolved_records || 0) ? "warning" : "info",
                message: `Source rows ${item.source_rows || 0}; exact matches ${item.exact_matches || 0}; new valid ${item.new_valid_records || 0}; duplicates ${item.duplicate_records || 0}; unresolved ${item.unresolved_records || 0}; importable ${item.importable_records || 0}.`
            });
            Object.entries(item.categories || {}).forEach(([category, entries]) => {
                if (!Array.isArray(entries) || !entries.length) return;
                const references = entries.map(entry => entry.slot ? `${entry.row}:${entry.slot}` : String(entry.row)).join(", ");
                const sample = entries.slice(0, 4).map(entry => entry.company ? `${entry.company}${entry.role ? ` / ${entry.role}` : ""}` : entry.reason || "").filter(Boolean).join("; ");
                addLog({
                    module: `PCE Dry Run: ${module}`,
                    type: "warning",
                    message: `${category}: Excel rows ${references}${sample ? ` (${sample})` : ""}`
                });
            });
        });
        (report.excluded_sheets || []).forEach(item => addLog({
            module: "PCE Dry Run: excluded sheet", type: "info",
            message: `${item.name}: ${item.rows} rows — ${item.reason}`
        }));
    }

    // =========================================================
    // STATS & LOGGING SYSTEM
    // =========================================================
    function updateStatsUI() {
        if (statImportedEl) statImportedEl.textContent = stats.imported.toLocaleString();
        if (statSkippedEl) statSkippedEl.textContent = stats.skipped.toLocaleString();
        if (statErrorsEl) statErrorsEl.textContent = stats.errors.toLocaleString();
        if (statModulesEl) statModulesEl.textContent = stats.modules.size.toLocaleString();
    }

    function addLog({ module, type, message }) {
        const now = new Date();
        const timeStr = now.toTimeString().split(" ")[0]; // HH:MM:SS

        const logEntry = {
            id: Date.now() + Math.random(),
            timestamp: timeStr,
            module: module || "General",
            type: type || "info", // info, success, warning, error
            message: message || ""
        };

        logs.unshift(logEntry); // Most recent first
        renderLogs();
    }

    function renderLogs() {
        if (!logList || !logEmptyState) return;

        const filtered = logs.filter(item => {
            if (currentFilter === "all") return true;
            return item.type === currentFilter;
        });

        if (logCountIndicator) {
            logCountIndicator.textContent = `${logs.length} log ${logs.length === 1 ? "entry" : "entries"}`;
        }

        if (filtered.length === 0) {
            logList.hidden = true;
            logEmptyState.hidden = false;
            if (logs.length > 0) {
                logEmptyState.querySelector("h4").textContent = `No ${currentFilter} logs found`;
                logEmptyState.querySelector("p").textContent = "Try switching the filter to 'All' to view other log entries.";
            } else {
                logEmptyState.querySelector("h4").textContent = "No import operations executed yet";
                logEmptyState.querySelector("p").textContent = "Upload your workbook and import a module above to view real-time row-by-row validation logs.";
            }
            return;
        }

        logEmptyState.hidden = true;
        logList.hidden = false;

        logList.innerHTML = filtered.map(item => `
            <div class="log-item ${item.type}">
                <span class="log-time">${item.timestamp}</span>
                <span class="log-module-badge">${escapeHtml(item.module)}</span>
                <span class="log-message">${escapeHtml(item.message)}</span>
            </div>
        `).join("");
    }

    function clearLogs() {
        logs = [];
        stats.imported = 0;
        stats.skipped = 0;
        stats.errors = 0;
        stats.modules.clear();
        updateStatsUI();
        renderLogs();
        showAlert("Activity logs and summary counters have been reset.", "info");
    }

    function copyLogsToClipboard() {
        if (!logs.length) {
            showAlert("No logs to copy.", "info");
            return;
        }

        const plainText = logs.map(l => `[${l.timestamp}] [${l.module}] [${l.type.toUpperCase()}] ${l.message}`).join("\n");
        navigator.clipboard.writeText(plainText).then(() => {
            const originalHtml = copyLogsBtn.innerHTML;
            copyLogsBtn.innerHTML = '<i class="fa-solid fa-check"></i> Copied!';
            setTimeout(() => {
                copyLogsBtn.innerHTML = originalHtml;
            }, 2000);
        }).catch(() => {
            showAlert("Unable to copy logs to clipboard.", "error");
        });
    }

    // =========================================================
    // TEMPLATES INITIALIZATION
    // =========================================================
    function initTemplates() {
        if (!templateLinksEl) return;
        const availableTemplates = MODULES.filter(m => m.template);

        templateLinksEl.innerHTML = `
            <a class="template-badge-btn" href="/api/admin/excel-import/template/master">
                <i class="fa-solid fa-file-excel"></i>
                <span>Complete Master Workbook (All Sheets)</span>
            </a>
        ` + availableTemplates.map(m => `
            <a class="template-badge-btn" href="/api/admin/excel-import/template/${m.template}">
                <i class="fa-solid fa-file-arrow-down"></i>
                <span>${escapeHtml(m.shortLabel)} Template</span>
            </a>
        `).join("");
    }

    // =========================================================
    // UTILITY HELPERS
    // =========================================================
    function showAlert(msg, type = "info") {
        if (!alertBox || !alertMessage) return;
        alertMessage.textContent = msg;
        alertBox.className = `excel-alert ${type}`;
        alertBox.hidden = false;

        const iconEl = alertBox.querySelector(".alert-icon i");
        if (iconEl) {
            iconEl.className = type === "error" ? "fa-solid fa-circle-exclamation"
                : type === "warning" ? "fa-solid fa-triangle-exclamation"
                : type === "success" ? "fa-solid fa-circle-check"
                : "fa-solid fa-circle-info";
        }
    }

    function setBusy(btn, busy, labelHtml) {
        if (!btn) return;
        btn.disabled = busy;
        if (busy) {
            btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> ${labelHtml || "Working..."}`;
        } else if (labelHtml) {
            btn.innerHTML = labelHtml;
        }
    }

    function formatBytes(bytes, decimals = 1) {
        if (!bytes || bytes === 0) return "0 Bytes";
        const k = 1024;
        const dm = decimals < 0 ? 0 : decimals;
        const sizes = ["Bytes", "KB", "MB", "GB"];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + " " + sizes[i];
    }

    async function parseJson(response) {
        const text = await response.text();
        try {
            return JSON.parse(text);
        } catch {
            throw new Error(`Server returned an unexpected response (${response.status}).`);
        }
    }

    function escapeHtml(val) {
        return String(val ?? "")
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    }
});
