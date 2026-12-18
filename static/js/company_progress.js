(() => {
  const cfg = window.COMPANY_PROGRESS;
  const api = `/api/company-progress/${encodeURIComponent(cfg.role)}/${encodeURIComponent(cfg.companyId)}`;
  let data = null;
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
  const show = v => v === null || v === undefined || v === "" ? "Not Available" : v;
  const money = v => v === null || v === undefined ? "Not Recorded" : `${Number(v).toFixed(2)} LPA`;

  function fillSelect(id, values, valueKey, labelKey) {
    const el = document.getElementById(id);
    for (const item of values) {
      const value = valueKey ? item[valueKey] : item;
      const label = labelKey ? item[labelKey] : item;
      if (value === null || value === undefined || value === "") continue;
      el.insertAdjacentHTML("beforeend", `<option value="${esc(value)}">${esc(label)}</option>`);
    }
  }

  function render() {
    const s = data.summary;
    document.getElementById("companyName").textContent = data.company.company_name;
    document.getElementById("companyMeta").textContent = [data.company.company_code, data.company.industry, data.company.location, data.company.contact_person, data.company.contact_email, data.company.website].filter(Boolean).join(" · ") || "Company details";
    document.getElementById("companyDescription").textContent = "Company description: Not Available (no description field is stored).";
    document.getElementById("groupNote").textContent = s.group_note;
    document.getElementById("selectionNote").textContent = s.selection_round_note;

    const cards = [
      ["PCE placement drives", s.drive_count],
      ["PCE eligible students", show(s.eligible_students)],
      ["PCE unique applicants", s.unique_applicants],
      ["PCE application records", s.application_count],
      ["PCE unique finally selected", s.unique_selected],
      ["PCE rejected applicants", s.rejected_students],
      ["PCE pending applicants", s.pending_students],
      ["PCE students nominated", show(s.nominated)],
      ["PCE students participated", show(s.participated)],
      ["PCE selection % of unique applicants", s.selection_percent == null ? "Not Available" : `${s.selection_percent}%`],
    ];
    document.getElementById("cards").innerHTML = cards.map(([k, v]) => `<div class="card"><span>${esc(k)}</span><strong>${esc(v)}</strong></div>`).join("");

    fillSelect("driveFilter", data.drives, "drive_id", "drive_name");
    fillSelect("campusFilter", data.campuses, "campus_id", "campus_name");
    fillSelect("driveStatusFilter", [...new Set(data.drives.map(d => d.drive_status).filter(Boolean))]);
    fillSelect("branchFilter", data.branches, "branch_id", "branch_name");
    fillSelect("courseFilter", data.courses, "course_id", "course_name");
    fillSelect("batchFilter", data.batches);
    fillSelect("sessionFilter", data.academic_sessions);
    renderProgressTables();
    renderSelected();
  }

  function filteredDrives() {
    const drive = document.getElementById("driveFilter").value;
    const campus = document.getElementById("campusFilter").value;
    const status = document.getElementById("driveStatusFilter").value;
    return data.drives.filter(d => (!drive || d.drive_id === drive) && (!campus || d.campus_id === campus) && (!status || d.drive_status === status));
  }

  function renderProgressTables() {
    const drives = filteredDrives();
    document.getElementById("drivesBody").innerHTML = drives.length ? drives.map(d => `<tr>
      <td>${esc(d.drive_name || "—")}</td><td>${esc(d.job_role || "—")}</td><td>${esc(money(d.package_lpa))}</td>
      <td>${esc(d.drive_date || "Not Recorded")}</td><td>${esc(d.application_deadline || "Not Recorded")}</td>
      <td>${esc(d.campus_name || "Not Available")}</td><td><span class="badge">${esc(d.drive_status || "Not Recorded")}</span></td>
      <td class="criteria">${esc(d.eligibility_criteria_text || "Not Recorded")}</td><td class="criteria">${esc(d.recorded_drive_description || "Not Available")}</td>
      <td>${esc(show(d.eligible_students_pg))}</td><td>${esc(show(d.nominated_pg))}</td><td>${esc(show(d.participated_pg))}</td>
      <td>${esc(show(d.first_round_cleared_pg))}</td><td>${esc(show(d.second_round_cleared_pg))}</td><td>${esc(show(d.pi_hr_appeared_pg))}</td>
      <td>${d.application_count} (${d.unique_applicants} unique)</td><td>${d.selected}</td><td>${d.rejected}</td><td>${d.pending}</td>
      <td>${d.selection_percent == null ? "Not Available" : `${d.selection_percent}%`}</td></tr>`).join("") : `<tr><td colspan="20">No drives match these filters in your authorized scope.</td></tr>`;

    const visibleDriveIds = new Set(drives.map(d => d.drive_id));
    const rounds = data.rounds.filter(r => visibleDriveIds.has(r.drive_id));
    document.getElementById("roundNote").textContent = rounds.length
      ? "Passed, rejected and pending values use recorded result statuses. Appearance counts are unavailable because no attendance field is stored."
      : "Not Available: no placement round or round-result records are recorded for these drives.";
    document.getElementById("roundsBody").innerHTML = rounds.length ? rounds.map(r => `<tr>
      <td>${esc(data.drives.find(d => d.drive_id === r.drive_id)?.drive_name || "—")}</td>
      <td>${esc(r.round_number)} · ${esc(r.round_name || "")}</td><td>${esc(show(r.appearing))}</td>
      <td>${esc(show(r.passed))}</td><td>${esc(show(r.rejected))}</td><td>${esc(show(r.pending))}</td>
      <td>${r.pass_percent == null ? "Not Available" : `${r.pass_percent}%`}</td></tr>`).join("") : `<tr><td colspan="7">Not Available</td></tr>`;
  }

  function renderSelected() {
    const q = document.getElementById("search").value.toLowerCase().trim();
    const drive = document.getElementById("driveFilter").value;
    const campus = document.getElementById("campusFilter").value;
    const branch = document.getElementById("branchFilter").value;
    const course = document.getElementById("courseFilter").value;
    const batch = document.getElementById("batchFilter").value;
    const sessionName = document.getElementById("sessionFilter").value;
    const status = document.getElementById("statusFilter").value;
    const driveStatus = document.getElementById("driveStatusFilter").value;
    const rows = data.selected_students.filter(p =>
      (!drive || p.drive_id === drive) && (!campus || p.campus_id === campus) &&
      (!driveStatus || p.drive_status === driveStatus) &&
      (!branch || p.branch_id === branch) && (!course || p.course_id === course) &&
      (!batch || p.student_batch_session === batch) && (!sessionName || p.session_name === sessionName) &&
      (!status || p.placement_status === status) &&
      [p.student_name, p.registration_no, p.branch_code, p.course_name].some(x => String(x || "").toLowerCase().includes(q))
    );
    document.getElementById("selectedBody").innerHTML = rows.length ? rows.map(p => {
      const student = cfg.role === "tutor"
        ? `<a href="/tutor/students/${encodeURIComponent(p.student_id)}">${esc(p.student_name)}</a>`
        : esc(p.student_name);
      const campusGroup = `${p.campus_name || "Not Available"} · Group: ${show(p.group_name)}`;
      return `<tr><td>${student}</td><td>${esc(p.registration_no || p.enrollment_no || "—")}</td>
        <td>${esc(p.course_name || "—")}</td><td>${esc(p.branch_code || p.branch_name || "—")}</td>
        <td>${esc(campusGroup)}</td><td>${esc(show(p.student_batch_session))}</td><td>${esc(show(p.session_name))}</td>
        <td>${esc(data.company.company_name)}</td><td>${esc(p.drive_name || "Direct selection")}</td><td>${esc(p.job_role || "—")}</td>
        <td>${esc(money(p.package_lpa))}</td><td><span class="badge">${esc(p.placement_status)}</span></td>
        <td>${esc(show(p.round_verification))}</td><td>${esc(show(p.selection_date))}</td></tr>`;
    }).join("") : `<tr><td colspan="14">No selected students match these filters.</td></tr>`;
  }

  ["search", "driveFilter", "campusFilter", "driveStatusFilter", "branchFilter", "courseFilter", "batchFilter", "sessionFilter", "statusFilter"].forEach(id => {
    document.getElementById(id).addEventListener(id === "search" ? "input" : "change", () => {
      if (!data) return;
      if (["driveFilter", "campusFilter", "driveStatusFilter"].includes(id)) renderProgressTables();
      renderSelected();
    });
  });

  fetch(api, { headers: { "Accept": "application/json" } })
    .then(r => r.json().then(j => ({ ok: r.ok, j })))
    .then(({ ok, j }) => {
      if (!ok || !j.success) throw new Error(j.message || "Unable to load placement progress");
      data = j;
      render();
    })
    .catch(e => {
      const el = document.getElementById("error");
      el.textContent = e.message;
      el.classList.remove("hidden");
      document.getElementById("companyName").textContent = "Company details unavailable";
    });
})();
