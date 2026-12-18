/* =========================================================
   CAMPUS ADMIN
   SETTINGS
========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    function () {

        initializeSettings();

    }
);


/* =========================================================
   INITIALIZE
========================================================= */

function initializeSettings() {

    initializeSettingsNavigation();

    initializeSessionSync();

    initializeLogoUpload();

    initializeSaveButton();

    initializeResetButton();

    initializeAlert();

    initializeChangeTracker();

    loadSettings();

}

let hasUnsavedChanges = false;

function initializeChangeTracker() {
    const layout = document.getElementById("settingsLayout");
    if (!layout) return;

    layout.addEventListener("input", function () {
        setUnsavedChanges(true);
    });

    layout.addEventListener("change", function () {
        setUnsavedChanges(true);
    });

    window.addEventListener("beforeunload", function (event) {
        if (hasUnsavedChanges) {
            event.preventDefault();
            event.returnValue = "You have unsaved changes. Please click 'Save Changes' before leaving.";
            return event.returnValue;
        }
    });
}

function setUnsavedChanges(state) {
    hasUnsavedChanges = state;
    const saveButton = document.getElementById("saveSettingsBtn");
    if (!saveButton) return;

    if (state) {
        saveButton.style.boxShadow = "0 0 0 3px rgba(37, 99, 235, 0.45)";
        saveButton.style.transform = "scale(1.02)";
    } else {
        saveButton.style.boxShadow = "";
        saveButton.style.transform = "";
    }
}


function initializeSessionSync() {

    const defSession =
        document.getElementById("defaultSession");

    const acadSession =
        document.getElementById("academicDefaultSession");

    if (defSession && acadSession) {

        defSession.addEventListener("change", function () {
            acadSession.value = this.value;
        });

        acadSession.addEventListener("change", function () {
            defSession.value = this.value;
        });

    }

}



/* =========================================================
   NAVIGATION
========================================================= */

function initializeSettingsNavigation() {

    const navItems =
        document.querySelectorAll(
            ".settings-nav-item"
        );


    const sections =
        document.querySelectorAll(
            ".settings-section"
        );


    navItems.forEach(
        function (item) {

            item.addEventListener(
                "click",
                function () {

                    const sectionName =
                        this.dataset.section;


                    navItems.forEach(
                        function (nav) {

                            nav.classList.remove(
                                "active"
                            );

                        }
                    );


                    sections.forEach(
                        function (section) {

                            section.classList.remove(
                                "active"
                            );

                        }
                    );


                    this.classList.add(
                        "active"
                    );


                    const target =
                        document.getElementById(
                            "section-" +
                            sectionName
                        );


                    if (target) {

                        target.classList.add(
                            "active"
                        );

                    }


                    history.replaceState(
                        null,
                        "",
                        "#" + sectionName
                    );

                }
            );

        }
    );


    const hash =
        window.location.hash
            .replace("#", "");


    if (hash) {

        const targetNav =
            document.querySelector(
                `[data-section="${hash}"]`
            );


        if (targetNav) {

            targetNav.click();

        }

    }

}


/* =========================================================
   ALERT
========================================================= */

function initializeAlert() {

    const closeButton =
        document.getElementById(
            "settingsAlertClose"
        );


    if (closeButton) {

        closeButton.addEventListener(
            "click",
            hideAlert
        );

    }

}


function showAlert(
    message,
    type = "success"
) {

    if (
        message === "success" ||
        message === "error" ||
        message === "warning"
    ) {
        const temp = message;
        message = type;
        type = temp;
    }

    const alert =
        document.getElementById(
            "settingsAlert"
        );


    const messageElement =
        document.getElementById(
            "settingsAlertMessage"
        );


    if (!alert || !messageElement) {
        return;
    }


    messageElement.textContent =
        message || "";


    alert.classList.remove(
        "success",
        "error"
    );


    alert.classList.add(
        type,
        "show"
    );


    window.clearTimeout(
        window.settingsAlertTimer
    );


    window.settingsAlertTimer =
        window.setTimeout(
            hideAlert,
            4500
        );

}


function showSettingsAlert(
    type,
    message
) {
    showAlert(message, type);
}



function hideAlert() {

    const alert =
        document.getElementById(
            "settingsAlert"
        );


    if (alert) {

        alert.classList.remove(
            "show"
        );

    }

}


/* =========================================================
   LOAD SETTINGS
========================================================= */

async function loadSettings() {

    showLoading(true);


    try {

        await loadSettingsOptions();

        await loadSavedSettings();


        showLoading(false);


    } catch (error) {

        console.error(
            "Settings load error:",
            error
        );


        showLoading(false);


        showAlert(
            error.message ||
            "Unable to load settings.",
            "error"
        );

    }

}


/* =========================================================
   LOAD OPTIONS
========================================================= */

async function loadSettingsOptions() {

    const response =
        await fetch(
            "/api/admin/settings/options?_t=" + Date.now(),
            {
                method: "GET",
                cache: "no-store",
                headers: {
                    "Accept":
                        "application/json",
                    "Cache-Control": "no-cache"
                }
            }
        );


    const data =
        await parseJsonResponse(
            response
        );


    if (
        !response.ok ||
        !data.success
    ) {

        throw new Error(
            data.message ||
            "Unable to load campus and session options."
        );

    }


    fillCampusSelect(
        "defaultCampus",
        data.campuses || []
    );


    fillSessionSelect(
        "defaultSession",
        data.sessions || []
    );


    fillSessionSelect(
        "academicDefaultSession",
        data.sessions || []
    );

}


/* =========================================================
   LOAD SAVED SETTINGS
========================================================= */

async function loadSavedSettings() {

    const response =
        await fetch(
            "/api/admin/settings?_t=" + Date.now(),
            {
                method: "GET",
                cache: "no-store",
                headers: {
                    "Accept":
                        "application/json",
                    "Cache-Control": "no-cache"
                }
            }
        );


    const data =
        await parseJsonResponse(
            response
        );


    if (
        !response.ok ||
        !data.success
    ) {

        throw new Error(
            data.message ||
            "Unable to load saved settings."
        );

    }


    applySettings(
        data.settings || {}
    );

}


/* =========================================================
   APPLY SETTINGS
========================================================= */

function applySettings(settings) {


    /* -----------------------------------------------------
       GENERAL
    ----------------------------------------------------- */

    setValue(
        "systemName",
        settings.system_name,
        "CPM"
    );


    setValue(
        "organizationName",
        settings.organization_name,
        "Poornima University"
    );


    setValue(
        "adminPortalTitle",
        settings.admin_portal_title,
        "Campus Placement Admin Portal"
    );


    setValue(
        "contactEmail",
        settings.contact_email,
        "placement@poornima.edu.in"
    );


    setValue(
        "contactPhone",
        settings.contact_phone,
        ""
    );


    setValue(
        "defaultCampus",
        settings.default_campus,
        ""
    );


    setValue(
        "defaultSession",
        settings.default_session,
        ""
    );


    setValue(
        "dateFormat",
        settings.date_format,
        "DD-MM-YYYY"
    );


    setValue(
        "timezone",
        settings.timezone,
        "Asia/Kolkata"
    );


    setValue(
        "currency",
        settings.currency,
        "INR"
    );


    /* -----------------------------------------------------
       ACADEMIC
    ----------------------------------------------------- */

    setChecked(
        "multipleSections",
        settings.multiple_sections,
        true
    );


    setChecked(
        "academicStructure",
        settings.academic_structure,
        true
    );


    /*
     * Academic default session is intentionally
     * kept synchronized with the General default session.
     *
     * There is only one DB key:
     * default_session
     */

    setValue(
        "academicDefaultSession",
        settings.default_session,
        ""
    );


    /* -----------------------------------------------------
       PLACEMENT
    ----------------------------------------------------- */

    setChecked(
        "multiplePlacementAttempts",
        settings.multiple_attempts,
        true
    );


    setChecked(
        "deadlineEnforcement",
        settings.deadline_enforcement,
        true
    );


    setChecked(
        "joiningDateRequired",
        settings.joining_date_required,
        true
    );


    setValue(
        "minimumCgpa",
        settings.minimum_cgpa,
        0
    );


    setValue(
        "maximumBacklogs",
        settings.maximum_backlogs,
        0
    );


    /* -----------------------------------------------------
       APPROVALS
    ----------------------------------------------------- */

    setChecked(
        "tpoApprovalRequired",
        settings.tpo_required,
        true
    );


    setChecked(
        "authorityApprovalRequired",
        settings.authority_required,
        true
    );


    setChecked(
        "eitherRejects",
        settings.either_rejects,
        true
    );


    /* -----------------------------------------------------
       NOTIFICATIONS
    ----------------------------------------------------- */

    setChecked(
        "inAppNotifications",
        settings.in_app,
        true
    );


    setChecked(
        "placementNotifications",
        settings.placement,
        true
    );


    setChecked(
        "approvalNotifications",
        settings.approval,
        true
    );


    setChecked(
        "announcementNotifications",
        settings.announcement,
        true
    );


    /* -----------------------------------------------------
       ANNOUNCEMENTS
    ----------------------------------------------------- */

    setChecked(
        "scheduledAnnouncements",
        settings.scheduled,
        true
    );


    setChecked(
        "autoArchiveAnnouncements",
        settings.auto_archive,
        true
    );


    setChecked(
        "roleTargeting",
        settings.role_targeting,
        true
    );


    setChecked(
        "academicTargeting",
        settings.academic_targeting,
        true
    );


    /* -----------------------------------------------------
       SECURITY
    ----------------------------------------------------- */

    setValue(
        "passwordLength",
        settings.password_length,
        8
    );


    setValue(
        "loginAttemptLimit",
        settings.login_attempt_limit,
        5
    );


    setValue(
        "sessionTimeout",
        settings.session_timeout,
        30
    );


    setChecked(
        "auditLogging",
        settings.audit_logging,
        true
    );


    setChecked(
        "passwordChange",
        settings.password_change,
        false
    );


    /* -----------------------------------------------------
       DATA
    ----------------------------------------------------- */

    setChecked(
        "studentImportValidation",
        settings.student_import_validation,
        true
    );


    setChecked(
        "duplicateRegistration",
        settings.duplicate_registration,
        true
    );


    setChecked(
        "duplicateEnrollment",
        settings.duplicate_enrollment,
        true
    );

    setUnsavedChanges(false);

}


/* =========================================================
   SAVE BUTTON
========================================================= */

function initializeSaveButton() {

    const button =
        document.getElementById(
            "saveSettingsBtn"
        );


    if (!button) {
        return;
    }


    button.addEventListener(
        "click",
        async function () {

            await saveSettings();

        }
    );

}


// =========================================================
// SAVE SETTINGS
// =========================================================

async function saveSettings() {

    const saveButton = document.getElementById("saveSettingsBtn");

    const payload = {};

    // -----------------------------------------------------
    // GENERAL
    // -----------------------------------------------------

    payload.system_name =
        document.getElementById("systemName")?.value?.trim() || "";

    payload.organization_name =
        document.getElementById("organizationName")?.value?.trim() || "";

    payload.admin_portal_title =
        document.getElementById("adminPortalTitle")?.value?.trim() || "";

    payload.contact_email =
        document.getElementById("contactEmail")?.value?.trim() || "";

    payload.contact_phone =
        document.getElementById("contactPhone")?.value?.trim() || "";

    payload.default_campus =
        document.getElementById("defaultCampus")?.value || "";

    payload.default_session =
        document.getElementById("defaultSession")?.value ||
        document.getElementById("academicDefaultSession")?.value || "";

    payload.date_format =
        document.getElementById("dateFormat")?.value || "DD-MM-YYYY";

    payload.timezone =
        document.getElementById("timezone")?.value || "Asia/Kolkata";

    payload.currency =
        document.getElementById("currency")?.value || "INR";


    // -----------------------------------------------------
    // ACADEMIC
    // -----------------------------------------------------

    payload.multiple_sections =
        getCheckboxValue("multipleSections");

    payload.academic_structure =
        getCheckboxValue("academicStructure");


    // -----------------------------------------------------
    // PLACEMENT
    // -----------------------------------------------------

    payload.multiple_attempts =
        getCheckboxValue("multiplePlacementAttempts");

    payload.deadline_enforcement =
        getCheckboxValue("deadlineEnforcement");

    payload.joining_date_required =
        getCheckboxValue("joiningDateRequired");

    payload.minimum_cgpa =
        parseFloat(document.getElementById("minimumCgpa")?.value) || 0;

    payload.maximum_backlogs =
        parseInt(document.getElementById("maximumBacklogs")?.value, 10) || 0;


    // -----------------------------------------------------
    // APPROVALS
    // -----------------------------------------------------

    payload.tpo_required =
        getCheckboxValue("tpoApprovalRequired");

    payload.authority_required =
        getCheckboxValue("authorityApprovalRequired");

    payload.either_rejects =
        getCheckboxValue("eitherRejects");


    // -----------------------------------------------------
    // NOTIFICATIONS
    // -----------------------------------------------------

    payload.in_app =
        getCheckboxValue("inAppNotifications");

    payload.placement =
        getCheckboxValue("placementNotifications");

    payload.approval =
        getCheckboxValue("approvalNotifications");

    payload.announcement =
        getCheckboxValue("announcementNotifications");


    // -----------------------------------------------------
    // ANNOUNCEMENTS
    // -----------------------------------------------------

    payload.scheduled =
        getCheckboxValue("scheduledAnnouncements");

    payload.auto_archive =
        getCheckboxValue("autoArchiveAnnouncements");

    payload.role_targeting =
        getCheckboxValue("roleTargeting");

    payload.academic_targeting =
        getCheckboxValue("academicTargeting");


    // -----------------------------------------------------
    // SECURITY
    // -----------------------------------------------------

    payload.password_length =
        parseInt(document.getElementById("passwordLength")?.value, 10) || 8;

    payload.login_attempt_limit =
        parseInt(document.getElementById("loginAttemptLimit")?.value, 10) || 5;

    payload.session_timeout =
        parseInt(document.getElementById("sessionTimeout")?.value, 10) || 30;

    payload.audit_logging =
        getCheckboxValue("auditLogging");

    payload.password_change =
        getCheckboxValue("passwordChange");


    // -----------------------------------------------------
    // DATA MANAGEMENT
    // -----------------------------------------------------

    payload.student_import_validation =
        getCheckboxValue("studentImportValidation");

    payload.duplicate_registration =
        getCheckboxValue("duplicateRegistration");

    payload.duplicate_enrollment =
        getCheckboxValue("duplicateEnrollment");


    console.log("=================================");
    console.log("SETTINGS SAVE PAYLOAD");
    console.log(payload);
    console.log("=================================");


    // -----------------------------------------------------
    // BUTTON STATE
    // -----------------------------------------------------

    if (saveButton) {
        saveButton.disabled = true;
        saveButton.innerHTML = "Saving...";
    }


    try {

        const response = await fetch("/api/admin/settings", {

            method: "PUT",

            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json"
            },

            credentials: "same-origin",

            body: JSON.stringify(payload)

        });


        const data = await response.json();

        console.log("SETTINGS SAVE RESPONSE:", data);


        if (!response.ok || !data.success) {

            throw new Error(
                data.message ||
                `Save failed (${response.status})`
            );
        }


        setUnsavedChanges(false);

        showSettingsAlert(
            "success",
            "Settings saved successfully in database."
        );

        if (saveButton) {
            saveButton.innerHTML = `<span>✓</span> Saved!`;
            saveButton.style.backgroundColor = "#10b981";
            setTimeout(() => {
                if (saveButton && !hasUnsavedChanges) {
                    saveButton.innerHTML = `<span>✓</span> Save Changes`;
                    saveButton.style.backgroundColor = "";
                }
            }, 2500);
        }

        // Silently reload fresh values without flashing the whole page
        await loadSavedSettings();

    } catch (error) {

        console.error("SETTINGS SAVE ERROR:", error);

        showSettingsAlert(
            "error",
            error.message || "Unable to save settings."
        );

    } finally {

        if (saveButton && saveButton.innerHTML === "Saving...") {

            saveButton.disabled = false;

            saveButton.innerHTML = `
                <span>✓</span>
                Save Changes
            `;
        } else if (saveButton) {
            saveButton.disabled = false;
        }
    }
}


// =========================================================
// CHECKBOX HELPER
// =========================================================

function getCheckboxValue(id) {

    const element = document.getElementById(id);

    if (!element) {
        console.warn("Checkbox not found:", id);
        return false;
    }

    return element.checked;
}


// =========================================================
// SAVE BUTTON INITIALIZATION
// =========================================================

function initializeSettingsSave() {

    const saveButton =
        document.getElementById("saveSettingsBtn");

    if (!saveButton) {

        console.error(
            "Save Settings button not found."
        );

        return;
    }


    // Prevent duplicate listeners
    saveButton.onclick = function (event) {

        event.preventDefault();

        saveSettings();

    };

}


/* =========================================================
   RESET BUTTON
========================================================= */

function initializeResetButton() {

    const button =
        document.getElementById(
            "resetSettingsBtn"
        );


    if (!button) {
        return;
    }


    button.addEventListener(
        "click",
        async function () {

            await resetSettingsToDefault();

        }
    );

}


async function resetSettingsToDefault() {

    const confirmed =
        window.confirm(
            "Are you sure you want to reset all settings to their default values?"
        );


    if (!confirmed) {
        return;
    }


    const button =
        document.getElementById(
            "resetSettingsBtn"
        );


    if (button) {

        button.disabled = true;

        button.innerHTML =
            "Resetting...";

    }


    try {

        const response =
            await fetch(
                "/api/admin/settings/reset",
                {

                    method: "POST",

                    headers: {

                        "Accept":
                            "application/json"

                    }

                }
            );


        const data =
            await parseJsonResponse(
                response
            );


        if (
            !response.ok ||
            !data.success
        ) {

            throw new Error(
                data.message ||
                "Unable to reset settings."
            );

        }


        await loadSettings();


        showAlert(
            data.message ||
            "Settings restored to default.",
            "success"
        );


    } catch (error) {

        console.error(
            "Settings reset error:",
            error
        );


        showAlert(
            error.message ||
            "Unable to reset settings.",
            "error"
        );

    } finally {

        if (button) {

            button.disabled = false;

            button.innerHTML =
                "↻ Reset to Default";

        }

    }

}


/* =========================================================
   LOGO UPLOAD
========================================================= */

function initializeLogoUpload() {

    const button =
        document.getElementById(
            "changeLogoBtn"
        );


    const input =
        document.getElementById(
            "logoInput"
        );


    const preview =
        document.getElementById(
            "logoPreview"
        );


    if (
        !button ||
        !input ||
        !preview
    ) {

        return;

    }


    button.addEventListener(
        "click",
        function () {

            input.click();

        }
    );


    input.addEventListener(
        "change",
        function () {

            const file =
                this.files &&
                this.files[0];


            if (!file) {
                return;
            }


            if (
                !file.type.startsWith(
                    "image/"
                )
            ) {

                showAlert(
                    "Please select a valid image file.",
                    "error"
                );

                input.value = "";

                return;

            }


            if (
                file.size >
                2 * 1024 * 1024
            ) {

                showAlert(
                    "Logo image must be smaller than 2 MB.",
                    "error"
                );

                input.value = "";

                return;

            }


            const reader =
                new FileReader();


            reader.onload =
                function (event) {

                    preview.innerHTML = `

                        <img
                            src="${event.target.result}"
                            alt="System Logo"
                        >

                    `;

                };


            reader.readAsDataURL(
                file
            );

        }
    );

}


/* =========================================================
   CAMPUS SELECT
========================================================= */

function fillCampusSelect(
    id,
    campuses
) {

    const select =
        document.getElementById(
            id
        );


    if (!select) {
        return;
    }


    const currentValue =
        select.value;


    select.innerHTML = "";


    const placeholder =
        document.createElement(
            "option"
        );


    placeholder.value = "";

    placeholder.textContent =
        "Select Campus";


    select.appendChild(
        placeholder
    );


    campuses.forEach(
        function (campus) {

            const option =
                document.createElement(
                    "option"
                );


            option.value =
                campus.campus_id;


            option.textContent =
                campus.campus_name;


            select.appendChild(
                option
            );

        }
    );


    if (currentValue) {

        select.value =
            currentValue;

    }

}


/* =========================================================
   SESSION SELECT
========================================================= */

function fillSessionSelect(
    id,
    sessions
) {

    const select =
        document.getElementById(
            id
        );


    if (!select) {
        return;
    }


    const currentValue =
        select.value;


    select.innerHTML = "";


    const placeholder =
        document.createElement(
            "option"
        );


    placeholder.value = "";

    placeholder.textContent =
        "Select Session";


    select.appendChild(
        placeholder
    );


    sessions.forEach(
        function (session) {

            const option =
                document.createElement(
                    "option"
                );


            option.value =
                session.session_id;


            let label =
                session.session_name ||
                "";


            /*
             * If campus is available,
             * show campus beside session.
             */

            if (
                session.campus_name
            ) {

                label +=
                    " — " +
                    session.campus_name;

            }


            option.textContent =
                label;


            select.appendChild(
                option
            );

        }
    );


    if (currentValue) {

        select.value =
            currentValue;

    }

}


/* =========================================================
   ACTIVATE SECTION
========================================================= */

function activateSection(
    sectionName
) {

    const nav =
        document.querySelector(
            `[data-section="${sectionName}"]`
        );


    if (nav) {

        nav.click();

    }

}


/* =========================================================
   SHOW / HIDE LOADING
========================================================= */

function showLoading(
    show
) {

    const loading =
        document.getElementById(
            "settingsLoading"
        );


    const layout =
        document.getElementById(
            "settingsLayout"
        );


    if (!loading || !layout) {
        return;
    }


    if (show) {

        loading.style.display =
            "flex";

        layout.style.display =
            "none";

    } else {

        loading.style.display =
            "none";

        layout.style.display =
            "grid";

    }

}


/* =========================================================
   VALUE HELPERS
========================================================= */

function getValue(id) {

    const element =
        document.getElementById(
            id
        );


    return element
        ? element.value
        : "";

}


function setValue(
    id,
    value,
    fallback = ""
) {

    const element =
        document.getElementById(
            id
        );


    if (!element) {
        return;
    }


    if (
        value === undefined ||
        value === null
    ) {

        element.value =
            fallback;

    } else {

        element.value =
            value;

    }

}


function getNumber(
    id,
    fallback = 0
) {

    const element =
        document.getElementById(
            id
        );


    if (!element) {
        return fallback;
    }


    const value =
        Number(
            element.value
        );


    return Number.isFinite(value)
        ? value
        : fallback;

}


function getChecked(id) {

    const element =
        document.getElementById(
            id
        );


    return element
        ? element.checked
        : false;

}


function setChecked(
    id,
    value,
    fallback = false
) {

    const element =
        document.getElementById(
            id
        );


    if (!element) {
        return;
    }


    if (
        value === undefined ||
        value === null
    ) {

        element.checked =
            fallback;

    } else {

        element.checked =
            Boolean(value);

    }

}


/* =========================================================
   JSON RESPONSE HELPER
========================================================= */

async function parseJsonResponse(
    response
) {

    const text =
        await response.text();


    if (!text) {

        return {
            success: false,
            message:
                "Empty server response."
        };

    }


    try {

        return JSON.parse(
            text
        );

    } catch (error) {

        console.error(
            "Invalid JSON response:",
            text
        );


        return {

            success: false,

            message:
                "Server returned an invalid response."

        };

    }

}