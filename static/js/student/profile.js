/* STUDENT PROFILE & RESUME JS */
document.addEventListener("DOMContentLoaded", function () {
    setupResumeUpload();
    setupProfileForm();
});

function setupResumeUpload() {
    var dropzone = document.getElementById("resumeDropzone");
    var fileInput = document.getElementById("resumeFileInput");

    if (!dropzone || !fileInput) return;

    dropzone.addEventListener("click", function () {
        fileInput.click();
    });

    dropzone.addEventListener("dragover", function (e) {
        e.preventDefault();
        dropzone.classList.add("dragover");
    });

    dropzone.addEventListener("dragleave", function () {
        dropzone.classList.remove("dragover");
    });

    dropzone.addEventListener("drop", function (e) {
        e.preventDefault();
        dropzone.classList.remove("dragover");
        if (e.dataTransfer.files.length > 0) {
            handleFileUpload(e.dataTransfer.files[0]);
        }
    });

    fileInput.addEventListener("change", function () {
        if (fileInput.files.length > 0) {
            handleFileUpload(fileInput.files[0]);
        }
    });
}

function handleFileUpload(file) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
        window.showStudentToast("Only PDF documents (.pdf) are allowed.", "error");
        return;
    }

    if (file.size > 5 * 1024 * 1024) {
        window.showStudentToast("File size exceeds 5MB limit.", "error");
        return;
    }

    var formData = new FormData();
    formData.append("resume_file", file);

    var dropzone = document.getElementById("resumeDropzone");
    if (dropzone) dropzone.innerHTML = '<i class="fa-solid fa-spinner fa-spin" style="font-size: 28px; color: var(--primary);"></i><div style="margin-top: 10px; font-weight: 600;">Uploading resume...</div>';

    fetch("/api/student/resume/upload", {
        method: "POST",
        body: formData
    })
    .then(function (res) { return res.json(); })
    .then(function (res) {
        if (res.success) {
            window.showStudentToast(res.message, "success");
            setTimeout(function () { window.location.reload(); }, 1000);
        } else {
            window.showStudentToast(res.message, "error");
            if (dropzone) dropzone.innerHTML = '<i class="fa-solid fa-cloud-arrow-up" style="font-size: 32px; color: var(--primary); margin-bottom: 10px;"></i><div><strong>Click to upload</strong> or drag and drop</div><div style="font-size: 12px; color: var(--text-dim); margin-top: 4px;">PDF only (Max 5MB)</div>';
        }
    })
    .catch(function (err) {
        window.showStudentToast("Network error while uploading resume.", "error");
    });
}

function setupProfileForm() {
    var form = document.getElementById("editProfileForm");
    if (!form) return;

    form.addEventListener("submit", function (e) {
        e.preventDefault();
        var data = {
            phone: document.getElementById("inputMobile").value.trim(),
            father_mobile: document.getElementById("inputAltMobile").value.trim(),
            address: document.getElementById("inputCurrentAddress").value.trim()
        };

        var submitBtn = form.querySelector("button[type='submit']");
        if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = "Saving..."; }

        fetch("/api/student/profile/update", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data)
        })
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = "Save Changes"; }
            if (res.success) {
                window.showStudentToast(res.message, "success");
                setTimeout(function () { window.location.href = "/student/profile"; }, 1000);
            } else {
                window.showStudentToast(res.message, "error");
            }
        })
        .catch(function (err) {
            if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = "Save Changes"; }
            window.showStudentToast("Error saving profile changes.", "error");
        });
    });
}
