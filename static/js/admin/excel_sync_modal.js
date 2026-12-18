"use strict";

/* =========================================================
   CAMPUS ADMIN — UPDATE AUTHORITATIVE EXCEL WORKBOOK MODAL
   Allows updating Companies, Placement Drives, Placed
   Students, Dashboard, and Analytics directly via Excel.
========================================================= */

(function () {
    let onSyncedCallback = null;

    function ensureModalMarkup() {
        if (document.getElementById("excelSyncModal")) return;

        const style = document.createElement("style");
        style.textContent = `
            .excel-sync-btn {
                display: inline-flex;
                align-items: center;
                gap: 7px;
                padding: 8px 15px;
                border-radius: 8px;
                border: 1px solid #6d4aff;
                background: #6d4aff;
                color: #ffffff;
                font-size: 13px;
                font-weight: 600;
                cursor: pointer;
                transition: background 0.15s ease, transform 0.12s ease;
            }
            .excel-sync-btn:hover { background: #5938e5; }
            .excel-sync-modal {
                position: fixed;
                inset: 0;
                z-index: 2200;
                display: none;
                align-items: center;
                justify-content: center;
                padding: 20px;
                background: rgba(15, 23, 42, 0.55);
                backdrop-filter: blur(3px);
            }
            .excel-sync-modal.show { display: flex; }
            .excel-sync-dialog {
                width: 100%;
                max-width: 520px;
                background: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 14px;
                box-shadow: 0 20px 44px rgba(15, 23, 42, 0.22);
                overflow: hidden;
                color: #1e293b;
            }
            .excel-sync-header {
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 18px 22px;
                border-bottom: 1px solid #f1f5f9;
                background: #faf9ff;
            }
            .excel-sync-header h3 {
                margin: 0;
                font-size: 17px;
                font-weight: 700;
                color: #1e293b;
                display: flex;
                align-items: center;
                gap: 9px;
            }
            .excel-sync-header h3 i { color: #16a34a; }
            .excel-sync-close {
                background: transparent;
                border: 0;
                font-size: 20px;
                color: #64748b;
                cursor: pointer;
                line-height: 1;
            }
            .excel-sync-body {
                padding: 20px 22px;
                font-size: 13px;
                line-height: 1.5;
            }
            .excel-sync-drop {
                border: 2px dashed #cbd5e1;
                border-radius: 10px;
                padding: 22px 16px;
                text-align: center;
                background: #f8fafc;
                cursor: pointer;
                margin-bottom: 14px;
                transition: border-color 0.15s ease, background 0.15s ease;
            }
            .excel-sync-drop:hover { border-color: #6d4aff; background: #f5f3ff; }
            .excel-sync-drop input[type="file"] { display: none; }
            .excel-sync-status {
                display: none;
                padding: 11px 13px;
                border-radius: 8px;
                font-size: 12.5px;
                margin-top: 12px;
            }
            .excel-sync-status.error {
                display: block;
                background: #fff1f2;
                border: 1px solid #fecdd3;
                color: #be123c;
            }
            .excel-sync-status.success {
                display: block;
                background: #ecfdf5;
                border: 1px solid #a7f3d0;
                color: #047857;
            }
            .excel-sync-footer {
                display: flex;
                align-items: center;
                justify-content: flex-end;
                gap: 10px;
                padding: 14px 22px;
                border-top: 1px solid #f1f5f9;
                background: #f8fafc;
            }
            .excel-sync-cancel {
                padding: 8px 15px;
                border-radius: 8px;
                border: 1px solid #cbd5e1;
                background: #ffffff;
                color: #334155;
                font-size: 13px;
                font-weight: 600;
                cursor: pointer;
            }
            .excel-sync-submit {
                padding: 8px 16px;
                border-radius: 8px;
                border: 0;
                background: #6d4aff;
                color: #ffffff;
                font-size: 13px;
                font-weight: 600;
                cursor: pointer;
            }
            .excel-sync-submit:disabled { opacity: 0.6; cursor: not-allowed; }
        `;
        document.head.appendChild(style);

        const wrapper = document.createElement("div");
        wrapper.innerHTML = `
            <div class="excel-sync-modal" id="excelSyncModal" role="dialog" aria-modal="true" aria-labelledby="excelSyncTitle">
                <div class="excel-sync-dialog">
                    <div class="excel-sync-header">
                        <h3 id="excelSyncTitle"><i class="fa-solid fa-file-excel"></i> Update Portal Data via Excel</h3>
                        <button type="button" class="excel-sync-close" id="excelSyncCloseBtn" aria-label="Close">&times;</button>
                    </div>
                    <form id="excelSyncForm">
                        <div class="excel-sync-body">
                            <p style="margin: 0 0 12px; color: #475569;">
                                Upload an updated <strong>Placement Tracker Batch 2027 (.xlsx)</strong> or
                                <strong>Placement_Tracker_Batch_2027_PCE_Only (.xlsx)</strong> workbook.
                                A timestamped backup is created automatically before refreshing Companies, Placement Drives, Placed Students, Dashboard, and Analytics.
                            </p>
                            <label class="excel-sync-drop" for="excelSyncFileInput" id="excelSyncDropLabel">
                                <input type="file" id="excelSyncFileInput" accept=".xlsx,.xlsm" required>
                                <div style="font-size: 24px; color: #6d4aff; margin-bottom: 6px;">
                                    <i class="fa-solid fa-cloud-arrow-up"></i>
                                </div>
                                <strong id="excelSyncFileName" style="display: block; color: #1e293b;">Choose an .xlsx workbook to upload</strong>
                                <span style="font-size: 12px; color: #64748b;">Expected sheets: Placement Tracker 2027, Placed Students Details, Off Campus</span>
                            </label>
                            <div id="excelSyncStatusBox" class="excel-sync-status"></div>
                        </div>
                        <div class="excel-sync-footer">
                            <button type="button" class="excel-sync-cancel" id="excelSyncCancelBtn">Cancel</button>
                            <button type="submit" class="excel-sync-submit" id="excelSyncSubmitBtn">
                                <i class="fa-solid fa-upload"></i> Sync Excel Data
                            </button>
                        </div>
                    </form>
                </div>
            </div>
        `;
        document.body.appendChild(wrapper.firstElementChild);

        const modal = document.getElementById("excelSyncModal");
        const closeBtn = document.getElementById("excelSyncCloseBtn");
        const cancelBtn = document.getElementById("excelSyncCancelBtn");
        const fileInput = document.getElementById("excelSyncFileInput");
        const fileNameEl = document.getElementById("excelSyncFileName");
        const statusBox = document.getElementById("excelSyncStatusBox");
        const form = document.getElementById("excelSyncForm");
        const submitBtn = document.getElementById("excelSyncSubmitBtn");

        function closeSyncModal() {
            modal.classList.remove("show");
        }

        closeBtn.addEventListener("click", closeSyncModal);
        cancelBtn.addEventListener("click", closeSyncModal);
        modal.addEventListener("click", function (e) {
            if (e.target === modal) closeSyncModal();
        });
        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape" && modal.classList.contains("show")) closeSyncModal();
        });

        fileInput.addEventListener("change", function () {
            const f = fileInput.files && fileInput.files[0];
            fileNameEl.textContent = f ? `${f.name} (${(f.size / 1024).toFixed(1)} KB)` : "Choose an .xlsx workbook to upload";
            statusBox.className = "excel-sync-status";
            statusBox.textContent = "";
        });

        form.addEventListener("submit", async function (e) {
            e.preventDefault();
            const f = fileInput.files && fileInput.files[0];
            if (!f) {
                statusBox.className = "excel-sync-status error";
                statusBox.textContent = "Please choose an .xlsx Excel file first.";
                return;
            }
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Syncing...';
            statusBox.className = "excel-sync-status";
            statusBox.textContent = "";

            try {
                const fd = new FormData();
                fd.append("file", f);
                const res = await fetch("/api/admin/excel-sync/upload", {
                    method: "POST",
                    body: fd,
                });
                const body = await res.json();
                if (!res.ok || !body.success) {
                    throw new Error(body.message || "Excel sync failed.");
                }
                const st = body.stats || {};
                statusBox.className = "excel-sync-status success";
                statusBox.innerHTML = `<strong>Synced successfully!</strong> Companies: ${st.listed_companies ?? "—"} (${st.held_companies ?? "—"} held) · Drives: ${st.total_drives ?? "—"} (${st.held_drives ?? "—"} held) · Placed: ${st.unique_on_campus_students ?? "—"} on-campus.`;

                if (typeof onSyncedCallback === "function") {
                    await onSyncedCallback(body);
                }
                if (typeof window.refreshSidebarBadges === "function") {
                    window.refreshSidebarBadges();
                }
                setTimeout(closeSyncModal, 1200);
            } catch (err) {
                statusBox.className = "excel-sync-status error";
                statusBox.textContent = err.message || "Unable to sync Excel file.";
            } finally {
                submitBtn.disabled = false;
                submitBtn.innerHTML = '<i class="fa-solid fa-upload"></i> Sync Excel Data';
            }
        });
    }

    window.initExcelSyncButton = function (buttonId, onSynced) {
        ensureModalMarkup();
        onSyncedCallback = onSynced;
        const btn = document.getElementById(buttonId);
        if (!btn) return;
        btn.addEventListener("click", function () {
            const modal = document.getElementById("excelSyncModal");
            const statusBox = document.getElementById("excelSyncStatusBox");
            if (statusBox) {
                statusBox.className = "excel-sync-status";
                statusBox.textContent = "";
            }
            if (modal) modal.classList.add("show");
        });
    };
})();
