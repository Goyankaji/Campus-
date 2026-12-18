(() => {
  const cfg = window.COMPANY_PROGRESS;
  const api = `/api/company-progress/${encodeURIComponent(cfg.role)}/${encodeURIComponent(cfg.companyId)}`;
  let data = null;
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
  const show = v => v === null || v === undefined || v === "" ? "Not Available" : v;
  const numOrDash = v => v === null || v === undefined || v === "" ? "—" : v;
  const money = v => v === null || v === undefined || v === "" ? "Not Recorded" : `${Number(v).toFixed(2)} LPA`;

  function fillSelect(id, values, valueKey, labelKey) {
    const el = document.getElementById(id);
    if (!el) return;
    for (const item of values) {
      const value = valueKey ? item[valueKey] : item;
      const label = labelKey ? item[labelKey] : item;
      if (value === null || value === undefined || value === "") continue;
      el.insertAdjacentHTML("beforeend", `<option value="${esc(value)}">${esc(label)}</option>`);
    }
  }

  function renderCompanyInfoGrid(company, excelComp) {
    const el = document.getElementById("companyInfoGrid");
    if (!el) return;
    const excelDrives = (excelComp && excelComp.drives) || [];
    const coordNames = [...new Set(
      excelDrives.map(d => [d.employee_name, d.employee_code ? `(${d.employee_code})` : ""].filter(Boolean).join(" ")).filter(Boolean)
    )];
    const criteriaList = [...new Set(excelDrives.map(d => d.eligibility_criteria).filter(Boolean))];
    const coursesList = [...new Set(excelDrives.map(d => d.eligible_course_branches).filter(Boolean))];

    const items = [
      ["Industry", company.industry || "Not Recorded"],
      ["Location / HQ", company.location || "Not Recorded"],
      ["HR / Contact Person", company.contact_person || "Not Recorded"],
      ["Contact Email", company.contact_email || "Not Recorded"],
      ["Company Code", company.company_code || "—"],
      ["Website", company.website ? `<a href="${esc(company.website)}" target="_blank" rel="noopener">${esc(company.website)}</a>` : "Not Recorded", true],
      ["Coordinator (Excel)", coordNames.length ? coordNames.join(", ") : "—"],
      ["Eligible Streams", coursesList.length ? coursesList.join(" | ") : "See drives below"],
      ["Eligibility Criteria", criteriaList.length ? criteriaList.join(" | ") : "See drives below"],
      ["Portal Status", company.status || "ACTIVE"],
    ];

    el.innerHTML = items.map(([label, val, raw]) => `
      <div class="cp-info-item">
        <span>${esc(label)}</span>
        <strong>${raw ? val : esc(val)}</strong>
      </div>
    `).join("");
  }

  function render() {
    const s = data.summary || {};
    const c = data.company || {};
    const excelComp = data.excel_company || null;

    document.getElementById("companyName").textContent = c.company_name || "Company Details";
    document.getElementById("companyMeta").textContent = [c.company_code, c.industry, c.location, c.contact_person, c.contact_email].filter(Boolean).join(" · ") || "Complete Company Details & Nomination Overview";
    renderCompanyInfoGrid(c, excelComp);

    document.getElementById("groupNote").textContent = s.group_note || "";
    document.getElementById("selectionNote").textContent = s.selection_round_note || "";

    const cards = [
      ["Placement drives", s.drive_count],
      ["Eligible students (PG Only)", show(s.eligible_students_pg)],
      ["Students nominated (PG Only)", show(s.nominated_pg)],
      ["PCE nominated / applied", s.pce_nominated_students != null ? s.pce_nominated_students : s.unique_applicants],
      ["PCE total applications", s.application_count],
      ["Students participated (PG Only)", show(s.participated_pg)],
      ["PCE finally selected (DB)", s.unique_selected],
      ["PCE placed (Excel Col Q)", show(s.pce_placed_excel)],
      ["PCE rejected applicants", s.rejected_students],
      ["PCE pending applicants", s.pending_students],
      ["PCE selection % of applicants", s.selection_percent == null ? "Not Available" : `${s.selection_percent}%`],
    ];
    document.getElementById("cards").innerHTML = cards.map(([k, v]) => `<div class="card"><span>${esc(k)}</span><strong>${esc(v)}</strong></div>`).join("");

    fillSelect("driveFilter", data.drives || [], "drive_id", "drive_name");
    fillSelect("campusFilter", data.campuses || [], "campus_id", "campus_name");
    fillSelect("driveStatusFilter", [...new Set((data.drives || []).map(d => d.drive_status).filter(Boolean))]);
    fillSelect("branchFilter", data.branches || [], "branch_id", "branch_name");
    fillSelect("courseFilter", data.courses || [], "course_id", "course_name");
    fillSelect("batchFilter", data.batches || []);
    fillSelect("sessionFilter", data.academic_sessions || []);

    renderNominatedStudents();
    renderExcelDetails(excelComp);
    renderProgressTables();
    renderSelected();
  }

  function renderNominatedStudents() {
    const list = data.nominated_students || [];
    const q = (document.getElementById("nomSearch")?.value || "").toLowerCase().trim();
    const stFilter = (document.getElementById("nomStatusFilter")?.value || "").toUpperCase().trim();
    const drive = document.getElementById("driveFilter")?.value || "";

    const filtered = list.filter(item => {
      if (drive && item.drive_id !== drive) return false;
      if (stFilter && String(item.application_status || "").toUpperCase() !== stFilter) return false;
      if (q) {
        const hay = [item.student_name, item.registration_no, item.enrollment_no, item.branch_code, item.branch_name, item.course_name, item.drive_name].map(x => String(x || "").toLowerCase());
        if (!hay.some(x => x.includes(q))) return false;
      }
      return true;
    });

    const badge = document.getElementById("nominatedBadge");
    if (badge) {
      const uniqueNomCount = new Set(filtered.map(x => x.student_id).filter(Boolean)).size || filtered.length;
      badge.textContent = `${uniqueNomCount} students (${filtered.length} records)`;
    }

    const subtitle = document.getElementById("nominatedSubtitle");
    if (subtitle) {
      const pgNom = data.summary && data.summary.nominated_pg;
      subtitle.textContent = pgNom != null
        ? `PG Nomination Received (Excel): ${pgNom} | PCE Student Applications in Portal: ${data.summary.unique_applicants || 0} unique students (${list.length} records).`
        : `PCE student nominations/applications recorded in the placement portal (${data.summary.unique_applicants || 0} unique students).`;
    }

    const tbody = document.getElementById("nominatedBody");
    if (!tbody) return;
    if (!filtered.length) {
      const pgNom = data.summary && data.summary.nominated_pg;
      const msg = pgNom != null
        ? `Excel tracker shows ${pgNom} PG nomination(s) received; no individual PCE application rows are stored in the portal table yet.`
        : "No nominated / applied PCE students recorded for this filter.";
      tbody.innerHTML = `<tr><td colspan="12">${esc(msg)}</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered.map((n, idx) => {
      const status = String(n.application_status || "APPLIED").toUpperCase();
      let stCls = "";
      if (status === "SHORTLISTED") stCls = "badge-success";
      else if (status === "REJECTED") stCls = "badge-danger";
      return `<tr>
        <td>${idx + 1}</td>
        <td><strong>${esc(n.student_name || "—")}</strong></td>
        <td>${esc(n.registration_no || n.enrollment_no || "—")}</td>
        <td>${esc(n.course_name || "—")}</td>
        <td>${esc(n.branch_code || n.branch_name || "—")}</td>
        <td>${n.cgpa != null ? esc(n.cgpa) : "—"}</td>
        <td>${esc(n.drive_name || "—")}</td>
        <td>${esc(n.job_role || "—")}</td>
        <td>${esc(money(n.package_lpa))}</td>
        <td><span class="badge ${stCls}">${esc(status)}</span></td>
        <td>${n.is_selected ? '<span class="badge badge-success">Selected</span>' : "—"}</td>
        <td>${esc(n.applied_at || "—")}</td>
      </tr>`;
    }).join("");
  }

  function renderExcelDetails(excelComp) {
    const sec = document.getElementById("excelSection");
    const tbody = document.getElementById("excelDrivesBody");
    const badge = document.getElementById("excelDrivesBadge");
    if (sec && tbody && excelComp && Array.isArray(excelComp.drives) && excelComp.drives.length) {
      sec.classList.remove("hidden");
      if (badge) badge.textContent = `${excelComp.drives.length} drive(s)`;
      tbody.innerHTML = excelComp.drives.map(d => {
        const rs = d.round_statistics || {};
        const profilesHtml = (d.job_profiles || []).map(p => {
          const prof = p.job_profile || "—";
          const pkg = p.package_offered ? ` (${p.package_offered})` : "";
          return `<div>${esc(prof)}${esc(pkg)}</div>`;
        }).join("") || esc(d.package_offered || "—");
        const coord = [d.employee_name, d.employee_code ? `[${d.employee_code}]` : ""].filter(Boolean).join(" ") || "—";
        const snoLabel = d.serial_no != null ? `${d.serial_no} (Row ${d.excel_row})` : `Listed (Row ${d.excel_row})`;
        return `<tr>
          <td>${esc(snoLabel)}</td>
          <td><strong>${esc(d.company_name || "—")}</strong></td>
          <td><span class="badge">${esc(d.status || "—")}</span></td>
          <td>${esc(coord)}</td>
          <td>${esc(d.google_form_deadline || "—")}</td>
          <td>${esc(d.placement_drive_date || "—")}</td>
          <td class="criteria">${profilesHtml}</td>
          <td class="criteria">${esc(d.eligible_course_branches || "—")}</td>
          <td class="criteria">${esc(d.eligibility_criteria || "—")}</td>
          <td>${esc(numOrDash(rs.eligible_students_pg_only))}</td>
          <td><strong>${esc(numOrDash(rs.students_nomination_received_pg_only))}</strong></td>
          <td>${esc(numOrDash(rs.students_participated_pg_only))}</td>
          <td>${esc(numOrDash(rs.first_round_cleared_pg_only))}</td>
          <td>${esc(numOrDash(rs.second_round_cleared_pg_only))}</td>
          <td>${esc(numOrDash(rs.students_appeared_pi_hr_pg_only))}</td>
          <td>${esc(numOrDash(d.pg_jiet_placed))}</td>
          <td><strong>${esc(numOrDash(d.pce_placed))}</strong></td>
          <td>${esc(numOrDash(d.piet_placed))}</td>
          <td>${esc(numOrDash(d.pu_placed))}</td>
          <td>${esc(numOrDash(d.jiet_placed))}</td>
        </tr>`;
      }).join("");
    }

    const stuSec = document.getElementById("excelStudentsSection");
    const stuBody = document.getElementById("excelStudentsBody");
    const stuBadge = document.getElementById("excelStudentsBadge");
    const matchedStudents = (excelComp && excelComp.matched_pce_students) || [];
    if (stuSec && stuBody && matchedStudents.length) {
      stuSec.classList.remove("hidden");
      if (stuBadge) stuBadge.textContent = matchedStudents.length;
      stuBody.innerHTML = matchedStudents.map((st, idx) => `<tr>
        <td>${idx + 1}</td>
        <td><strong>${esc(st.student_name || "—")}</strong></td>
        <td>${esc(st.registration_number || "—")}</td>
        <td>${esc(st.course || "—")}</td>
        <td>${esc(st.branch || "—")}</td>
        <td>${esc(st.section || "—")}</td>
        <td><span class="badge">${esc(st.company_phase || "—")}</span></td>
        <td>${esc(st.excel_company_value || "—")}</td>
        <td>${esc(st.matched_rule || "—")}</td>
      </tr>`).join("");
    }
  }

  function filteredDrives() {
    const drive = document.getElementById("driveFilter").value;
    const campus = document.getElementById("campusFilter").value;
    const status = document.getElementById("driveStatusFilter").value;
    return (data.drives || []).filter(d => (!drive || d.drive_id === drive) && (!campus || d.campus_id === campus) && (!status || d.drive_status === status));
  }

  function renderProgressTables() {
    const drives = filteredDrives();
    document.getElementById("drivesBody").innerHTML = drives.length ? drives.map(d => `<tr>
      <td>${esc(d.drive_name || "—")}</td><td>${esc(d.job_role || "—")}</td><td>${esc(money(d.package_lpa))}</td>
      <td>${esc(d.drive_date || "Not Recorded")}</td><td>${esc(d.application_deadline || "Not Recorded")}</td>
      <td>${esc(d.campus_name || "Not Available")}</td><td><span class="badge">${esc(d.drive_status || "Not Recorded")}</span></td>
      <td class="criteria">${esc(d.eligibility_criteria_text || "Not Recorded")}</td><td class="criteria">${esc(d.recorded_drive_description || "Not Available")}</td>
      <td>${esc(show(d.eligible_students_pg))}</td><td><strong>${esc(show(d.nominated_pg))}</strong></td><td>${esc(show(d.participated_pg))}</td>
      <td>${esc(show(d.first_round_cleared_pg))}</td><td>${esc(show(d.second_round_cleared_pg))}</td><td>${esc(show(d.pi_hr_appeared_pg))}</td>
      <td>${d.application_count} (${d.unique_applicants} unique)</td><td>${d.selected}</td><td>${d.rejected}</td><td>${d.pending}</td>
      <td>${d.selection_percent == null ? "Not Available" : `${d.selection_percent}%`}</td></tr>`).join("") : `<tr><td colspan="20">No drives match these filters in your authorized scope.</td></tr>`;

    const visibleDriveIds = new Set(drives.map(d => d.drive_id));
    const rounds = (data.rounds || []).filter(r => visibleDriveIds.has(r.drive_id));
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
    const rows = (data.selected_students || []).filter(p =>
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

  ["search", "nomSearch", "nomStatusFilter", "driveFilter", "campusFilter", "driveStatusFilter", "branchFilter", "courseFilter", "batchFilter", "sessionFilter", "statusFilter"].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener(id === "search" || id === "nomSearch" ? "input" : "change", () => {
      if (!data) return;
      if (["driveFilter", "campusFilter", "driveStatusFilter"].includes(id)) renderProgressTables();
      if (["nomSearch", "nomStatusFilter", "driveFilter"].includes(id)) renderNominatedStudents();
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
