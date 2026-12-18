# TASK 5.2 — PLACEMENT ANALYTICS: EXCEL SOURCE AUDIT & METRIC VERIFICATION REPORT

**Project:** Campus Placement Management System (Poornima College of Engineering - PCE)  
**Author:** Senior Full-Stack Python/Flask Developer & Data Analyst  
**Date:** November 21, 2026  
**Scope:** Comprehensive Audit of the Placement Analytics Module (`/admin/placement-analytics` & `/admin/analytics/placement`)  
**Baseline Version:** `CampusPlacementManager2_Task5_1_1_Verified.zip`  
**Authoritative Workbook:** `excelSheet/Placement Tracker Batch 2027.xlsx` and `excelSheet/Placement_Tracker_Batch_2027_PCE_Only.xlsx`  
**Execution Mode:** STRICT AUDIT ONLY — Zero code, template, service, database, or workbook modifications performed.

---

## 1. Executive Summary

A comprehensive forensic audit of the **Placement Analytics** module was conducted across backend routes, API controllers, database interactions, Excel workbooks, frontend templates, JavaScript logic, CSS stylesheets, and live browser rendering.

### Key Audit Findings:
1. **Complete Backend Disconnection from Excel Source of Truth:**
   While the Companies, Placement Drives, Placed Students, and Admin Dashboard modules have been successfully audited and migrated to the authoritative Excel workbook (`services/pce_excel_source.py`), **Placement Analytics is still 100% connected to outdated MySQL tables** (`placement_drives`, `placement_applications`, `placements`, `companies`, `branches`). It contains zero Excel integration.
2. **Gross Discrepancies with Audited Ground Truth:**
   - **Total Drives:** UI displays **301** (with "286 completed drives") from MySQL, whereas the authoritative Excel sheet has **162** total drive entries (**105** held drives, **57** listed/pending drives).
   - **Total Applications:** UI displays **208** from MySQL. The Excel workbook has **0** PCE application tracking records.
   - **Selection Rate:** UI displays **93.3%** based on $\frac{194 \text{ selected}}{208 \text{ applications}} \times 100$. This is mathematically artificial and severely misleading. The true PCE placement rate is **29.01%** (On-Campus) or **29.94%** (Overall) out of 648 students.
   - **Average Package:** UI displays **5.1 LPA** (MySQL 5.06 LPA) vs audited Excel average package of **5.42 LPA** (unique student average) or **6.23 LPA** (overall selections).
   - **Highest Package:** UI displays **10.0 LPA** vs Excel package range reaching up to **21.0 LPA** (Celebal Technologies).
3. **Broken and Unsupported Visualizations:**
   - **Round-wise Conversion Funnel:** Displays "No recruitment round data available." Columns 12–14 in `Placement Tracker 2027` (1st Round Cleared, 2nd Round Cleared, PI/HR Round) are **100% empty** across all rows in the workbook.
   - **Year-wise Placement Trend:** Displays a single bar for 2026. The dropdown offers "Last 6 Years", "Last 5 Years", and "Last 10 Years", but the workbook covers exclusively **Batch 2027** (a single academic season).
   - **Selection vs Rejection Donut:** Displays "Selected: 194 (93.3%), Rejected: 0 (0%), In Process: 14 (6.7%)". This is entirely synthetic data from MySQL seeded rows.
4. **Route Discrepancy (404 on Target Route):**
   - The user request states the target page is `/admin/placement-analytics`.
   - Navigating to `/admin/placement-analytics` returns **404 NOT FOUND**.
   - The Flask route is registered exclusively at `/admin/analytics/placement` (with API at `/api/admin/placement-analytics`). A missing route alias breaks direct access.
5. **Filter Integrity Issues:**
   - Academic Session filter returns duplicate options (`2024-25`, `2023-27`, `2024-25`, `2024-25`) from un-normalized MySQL records.
   - Filters only affect MySQL queries and do not slice Excel data.

---

## 2. Existing Analytics Page Structure & Route Mapping

### 2.1 Route & Template Architecture

| Component | Path / Route | Status | Notes |
| :--- | :--- | :---: | :--- |
| **Target Route** | `GET /admin/placement-analytics` | **404 NOT FOUND** | Route missing from `routes/admin.py`. |
| **Actual Page Route** | `GET /admin/analytics/placement` | **200 OK** (302 if unauth) | Renders `templates/admin/placement_analytics.html`. |
| **API Endpoint** | `GET /api/admin/placement-analytics` | **200 OK** | Line 2911 in `routes/admin.py`, queries MySQL only. |
| **HTML Template** | `templates/admin/placement_analytics.html` | Intact | 536 lines, uses Chart.js v4. |
| **JavaScript Controller**| `static/js/admin/placement_analytics.js` | Intact | 1,430 lines, manages Chart.js instances, DOM updates, filters. |
| **Stylesheet** | `static/css/admin/placement_analytics.css` | Intact | 989 lines, responsive grids, dark/light mode tokens. |
| **Sidebar Link** | `templates/admin/components/sidebar.html` | Linked | Links to `/admin/analytics/placement`. |

### 2.2 Frontend DOM Structure
- **Filter Bar (`.analytics-filters`):**
  - Academic Session (`#sessionFilter`)
  - Branch (`#branchFilter`)
  - Company (`#companyFilter`)
  - Year (`#yearFilter`)
  - Apply Filters (`#applyFiltersBtn`) & Reset (`#resetFiltersBtn`)
- **KPI Grid (`.analytics-kpi-grid`):** 6 stat cards:
  1. Total Drives (`#totalDrives`, `#drivesChange`)
  2. Total Applications (`#totalApplications`)
  3. Total Selected (`#totalSelected`)
  4. Selection Rate (`#selectionRate`)
  5. Average Package (`#averagePackage`)
  6. Highest Package (`#highestPackage`)
- **Grid Row 1 (`.row-one`):**
  - Placement Trend Chart (`#placementTrendChart`, `<select id="trendYearRange">`)
  - Branch-wise Placements (`#branchAnalytics`)
  - Company-wise Selections (`#companyAnalytics`, `<select id="companyLimit">`)
- **Grid Row 2 (`.row-two`):**
  - Package Distribution Donut (`#packageChart`, `#packageStudents`, `#packageLegend`)
  - Selection vs Rejection Donut (`#selectionChart`, `#selectionApplications`, `#selectionLegend`)
  - Round-wise Conversion Funnel (`#roundFunnel`, `<select id="funnelDrive">`)
- **Table Card:**
  - Drive-wise Performance Table (`#drivePerformanceBody`, table with 9 columns)

---

## 3. Reconciliation Against Authoritative Excel Checkpoints

All metrics were audited against `excelSheet/Placement Tracker Batch 2027.xlsx` and `excelSheet/Placement_Tracker_Batch_2027_PCE_Only.xlsx`:

| Audit Metric | Authoritative Excel Value | Current Analytics Display | Discrepancy | Root Cause in Current Implementation |
| :--- | :---: | :---: | :---: | :--- |
| **Total PCE Students** | **648** | Not displayed | Missing | Omitted from Analytics KPI grid. |
| **Unique On-Campus Placed**| **188** | Not separated | Conflated | Conflated into 194 total selections. |
| **On-Campus Selection Offers** | **194** | **194** | Misattributed | Displayed as "Total Selected" from MySQL `placements`. |
| **Dual-Placement Students** | **6** | Not displayed | Missing | Dual placement breakdown omitted. |
| **PCE Off-Campus Placed** | **6** | Not displayed | Missing | Off-campus sheet completely ignored. |
| **Total Unique Placed** | **194** | 194 (accidental) | Misattributed | Coincidentally 194 due to 6 duals vs 6 off-campus cancellation. |
| **Unplaced Students** | **454** | Not displayed | Missing | Missing unplaced cohort counter. |
| **Placement Tracker Selections**| **193** | Not displayed | Missing | Column Q (Index 16) sum across 105 held drives omitted. |
| **Total Drive Entries** | **162** | **301** | **+139 (86% error)** | Sourced from un-scoped/duplicate MySQL `placement_drives`. |
| **Held Placement Drives** | **105** | **286** (completed) | **+181 (172% error)** | Sourced from MySQL `drive_status='COMPLETED'`. |
| **Pending / Listed Drives** | **57** | Not separated | Missing | Blanks and pending drives not categorized. |
| **Total Companies Visited** | **137** | Not displayed | Missing | Sourced from MySQL `companies` table. |
| **Distinct Listed Companies** | **87** | Not displayed | Missing | Filter lists un-normalized duplicate companies. |
| **Selection Rate** | **29.01% / 29.94%** | **93.3%** | **+63.36% (Invalid)** | Derived as $\frac{194}{208} \times 100$ using artificial application count. |
| **Average Package** | **5.42 LPA / 6.23 LPA** | **5.1 LPA** | **-0.32 LPA to -1.13 LPA** | Computed from MySQL `AVG(p.package_lpa)` (5.06 LPA). |
| **Highest Package** | **10.0 LPA / 21.0 LPA**| **10.0 LPA** | Inconsistent | MySQL capped at 10.0 LPA; Excel Celebal offer reaches 21.0 LPA. |

---

## 4. KPI-by-KPI Verification Table

| KPI Element | Current UI Label & Selector | Current API Field | Current Source | Excel Source & Availability | Validity | Audit Verdict & Recommended Action |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| **KPI 1** | `Total Drives`<br>`#totalDrives` | `kpis.total_drives` | MySQL `COUNT(*) FROM placement_drives` | `Placement Tracker 2027`: 162 total entries (105 held, 57 pending) | **Invalid** | **Correct:** Replace 301 with 162 (Total Drives) or 105 (Held Drives). Update subtitle `#drivesChange` to show `105 Held · 57 Pending` instead of "286 completed drives". |
| **KPI 2** | `Total Applications`<br>`#totalApplications` | `kpis.total_applications` | MySQL `COUNT(*) FROM placement_applications` | **Unavailable in Excel.** Workbook has no individual student application data. | **Unsupported** | **Remove / Replace:** Remove application count. Replace with `Total Eligible Students: 648` ($N=648$) or `Total Selections: 194`. |
| **KPI 3** | `Total Selected`<br>`#totalSelected` | `kpis.total_selected` | MySQL `COUNT(DISTINCT student_id)` | `Placed Students Details`: 188 unique students, 194 selections.<br>`Off Campus`: 6 students. | **Ambiguous** | **Correct & Clarify:** Disambiguate whether this represents Unique Placed Students (194 total: 188 On-Campus + 6 Off-Campus) or Selection Offers (194 On-Campus selections). |
| **KPI 4** | `Selection Rate`<br>`#selectionRate` | `kpis.selection_rate` | $\frac{\text{selected}}{\text{applications}} \times 100$ | Derived from total cohort: $\frac{188}{648} = 29.01\%$ (On-Campus) or $\frac{194}{648} = 29.94\%$ (Overall). | **Mathematically Misleading** | **Correct:** Replace fabricated 93.3% with official placement rate: `29.01%` (On-Campus) and/or `29.94%` (Overall PCE Placed), with subtitle `194 / 648 Students`. |
| **KPI 5** | `Average Package`<br>`#averagePackage` | `kpis.average_package` | MySQL `AVG(package_lpa)` | `Placed Students Details`: Average of distinct student offers = **5.42 LPA**; Average across 194 offers = **5.11 LPA** / **6.23 LPA**. | **Inaccurate** | **Correct:** Sourced directly from Excel package helper (`average_package_lpa`), formatted consistently with Dashboard (`5.42 LPA` or `₹5.42 LPA`). |
| **KPI 6** | `Highest Package`<br>`#highestPackage` | `kpis.highest_package` | MySQL `MAX(package_lpa)` | `Placed Students Details` & `Placement Tracker 2027`: Student-level cap is **10.0 LPA**, Tracker drive peak is **21.0 LPA**. | **Inconsistent** | **Align:** Align with Dashboard package definition (`₹21.0 LPA` or `₹10.0 LPA`) with explicit subtitle clarifying offer type. |

---

## 5. Chart-by-Chart Verification Table

| Visualization | UI Selector & Type | Current API Field | Current Source | Excel Source & Column | Validity | Audit Verdict & Risk Analysis |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| **Placement Trend** | `#placementTrendChart`<br>Bar + Line | `year_wise` | MySQL `YEAR(joining_date)` | **Unavailable in Excel.** Workbook only contains Batch 2027 (single session). | **Broken UX / Unsupported** | **Misleading UX:** Dropdown offers "Last 6/5/10 Years" but displays a single bar for 2026. Cannot synthesize historical years from single-batch workbook.<br>**Recommendation:** Replace with **Month-wise Placement Trend** across the 2026–2027 placement calendar based on `Date of Placement Drive` (Col D in Tracker). |
| **Branch-wise Placements** | `#branchAnalytics`<br>Horizontal Bar List | `branch_wise` | MySQL `placements` + `branches` | `Placed Students Details`: Col F (`Branch`). 188 unique students across 10 B.Tech branches. | **Valid Concept, Wrong Source** | **Valid but Unconnected:** Currently queries MySQL. Sourcing from Excel yields exact counts: CS (72), AI&DS (23), AI (19), IT (18), CS-R (17), Cyber (15), EE (7), ME (7), Civil (5), ECE (5).<br>**Recommendation:** Source directly from `Placed Students Details` and add percentage against enrolled students per branch from `Student Detail`. |
| **Company-wise Selections** | `#companyAnalytics`<br>Horizontal Bar List | `company_wise` | MySQL `placements` + `companies` | `Placed Students Details`: Col I (`First Company`), Col J (`Second Company`). | **Valid Concept, Wrong Source** | **Fragmented Entities:** MySQL treats phases as separate companies (Infosys 7, Infosys Phase-II 24; Celebal Technology 4, Celebal Technologies 3).<br>**Recommendation:** Source directly from Excel, apply `normalize_parent_company()`, and provide top 8/10/15 grouping. |
| **Package Distribution** | `#packageChart`<br>Doughnut Chart + Legend | `package_distribution` | MySQL `CASE WHEN package_lpa...` | `Placed Students Details`: Package values extracted from `First Company` and `Second Company`. | **Corrupted Center Total** | **Center Total Mismatch:** Donut center `#packageStudents` displays **200**, exceeding both 188 unique students and 194 offers due to MySQL duplicates.<br>**Recommendation:** Recompute from Excel: `< 3 LPA`, `3 - 6 LPA`, `6 - 10 LPA`, `10 - 20 LPA`, `> 20 LPA`, ensuring sum strictly matches 188 students (or 194 offers). |
| **Selection vs Rejection** | `#selectionChart`<br>Doughnut Chart + Legend | `application_funnel` | MySQL `placement_applications` | **Unavailable in Excel.** Excel does not record rejected or in-process application statuses. | **Fabricated Data** | **High Integrity Risk:** Displays 194 Selected, 0 Rejected, 14 In Process. This is completely artificial.<br>**Recommendation:** Replace with **Placement Status Donut** (same as Dashboard): Placed (194), Placement Ongoing (0), Yet to Place (454), Total (648). |
| **Round Conversion Funnel** | `#roundFunnel`<br>Funnel Progress Bars | `round_funnel` | MySQL `placement_rounds` (0 rows) | `Placement Tracker 2027`: Cols 12–14 (1st Round, 2nd Round, PI/HR) are **100% empty**. | **Permanently Broken** | **Dead Visualization:** Shows "No recruitment round data available." Excel sheet has zero round entries.<br>**Recommendation:** Replace with **Drive Status Distribution** (Held: 105, Listed: 57, Zero Nomination: 4, Postponed: 1) or **Campus Benchmark Comparison** (PCE: 193 vs PIET: 288 vs PU: 281 vs JIET: 11). |
| **Drive-wise Performance** | `#drivePerformanceBody`<br>Data Table (9 cols) | `drive_wise` | MySQL `placement_drives` (20 rows) | `Placement Tracker 2027`: 162 rows (Cols A–H, Q, P–T). | **Duplicate / Fake Rates** | **Data Flaws:** Displays duplicate drive entries and fabricated selection rates.<br>**Recommendation:** Map directly to Excel `Placement Tracker 2027`: `#`, `S.No.`, `Company Name`, `Profile`, `Date`, `Package`, `PCE Placed` (Col Q), and `Status`. |

---

## 6. Filter Functionality Audit

| Filter Name | HTML Element | Current API Param | Source in Database | Excel Support & Reality | Issues Identified |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Academic Session** | `<select id="sessionFilter">` | `session_id` | `SELECT session_id, session_name FROM academic_sessions` | **Unsupported.** Workbook contains only Batch 2027. | Returns duplicate options: `2024-25`, `2023-27`, `2024-25`, `2024-25`. Confuses user. |
| **Branch** | `<select id="branchFilter">` | `branch_id` | `SELECT branch_id, branch_name FROM branches` | **Supported.** 10 branches in `Placed Students Details` and `Student Detail`. | Valid filter, but currently filters MySQL only. Needs mapping to Excel branch strings. |
| **Company** | `<select id="companyFilter">` | `company_id` | `SELECT company_id, company_name FROM companies` | **Supported.** 87 held companies, 137 listed parent companies in Excel. | Contains un-normalized duplicate company names from MySQL. Needs normalized Excel company list. |
| **Year** | `<select id="yearFilter">` | `year` | `SELECT DISTINCT YEAR(drive_date) FROM placement_drives` | **Redundant.** Only 2026/2027 exists in Batch 2027 workbook. | Returns only `2026`. Offers no analytical value for a single batch. |
| **Drive (Funnel)** | `<select id="funnelDrive">` | `drive_id` | `SELECT drive_id, drive_name FROM placement_drives` | **Supported for drives, but no rounds.** | Sourced from MySQL. Selecting a drive still produces an empty funnel because no round data exists. |
| **Apply / Reset** | `#applyFiltersBtn`, `#resetFiltersBtn` | N/A | Triggers fetch with query params | Works cleanly in JavaScript, but backend handler queries MySQL. |

---

## 7. Missing Data and Technical Limitations

1. **No Student Application Counts:**
   The Excel workbook is a placement tracker, not an applicant tracking system (ATS). It records final outcomes, not individual student applications per drive. Columns J and K contain "PG Only" nominations across all Poornima Group campuses. Therefore, any metric formatted as `Selected / Applications` cannot be derived from Excel for PCE.
2. **No Recruitment Round Progress Data:**
   Columns 12–14 in `Placement Tracker 2027` are completely blank across all 162 rows. Round progression funnels cannot be populated from the workbook without fabricating data.
3. **No Multi-Year Historical Cohorts:**
   The workbook is strictly for Batch 2027. Multi-year trend analyses (e.g. comparing 2023, 2024, 2025, 2026) are impossible without inventing non-existent historical cohorts.
4. **Missing Route Definition for `/admin/placement-analytics`:**
   The route in `routes/admin.py` is `@admin_bp.route("/admin/analytics/placement")`. Navigating to `/admin/placement-analytics` returns 404. A route alias `@admin_bp.route("/admin/placement-analytics")` is required.

---

## 8. Recommended Corrected KPI Definitions for Task 5.2.1

To maintain strict mathematical integrity and consistency with the approved Companies, Placement Drives, Placed Students, and Dashboard modules:

1. **Total Drives:**
   - **Value:** **162** Total Drive Entries (or **105** Held Drives).
   - **Formula:** Count of non-summary rows in `Placement Tracker 2027`.
   - **Subtitle:** `105 Held · 57 Pending`.
2. **Total Eligible Students (Replacing Total Applications):**
   - **Value:** **648**.
   - **Source:** `Student Detail` sheet (Rows 2–649).
   - **Subtitle:** `Enrolled Batch 2027 cohort`.
3. **Students Placed (Total Unique Placed):**
   - **Value:** **194** (or **188** On-Campus).
   - **Formula:** $| \text{On-Campus Regs} \cup \text{Off-Campus Regs} | = 188 + 6 = \mathbf{194}$.
   - **Subtitle:** `188 On-Campus · 6 Off-Campus`.
4. **Placement Rate (Replacing Artificial Selection Rate):**
   - **Value:** **29.01%** (On-Campus) and **29.94%** (Overall).
   - **Formula:** $\frac{188}{648} \times 100 = 29.01\%$; $\frac{194}{648} \times 100 = 29.94\%$.
   - **Subtitle:** `194 placed out of 648 students`.
5. **Average Package:**
   - **Value:** **5.42 LPA** (or **₹5.42 LPA**).
   - **Source:** Authoritative package calculation from `services/pce_excel_source.py`.
   - **Subtitle:** `Placed student packages`.
6. **Highest Package:**
   - **Value:** **₹21.0 LPA** (Peak drive offer) or **₹10.0 LPA** (Student offer cap).
   - **Subtitle:** Explicit label indicating drive or student level offer.

---

## 9. Recommended Chart Structure for Task 5.2.1

```
+---------------------------------------------------------------------------------------------------+
| TOP KPI CARDS (6 Cards):                                                                           |
| [ Total Drives: 162 ] [ Eligible Students: 648 ] [ Placed Students: 194 ]                         |
| [ Placement Rate: 29.9% ] [ Average Package: 5.42 LPA ] [ Highest Package: 21.0 LPA ]             |
+---------------------------------------------------------------------------------------------------+
| ROW 1 (3 Visualizations):                                                                         |
| 1. Monthly Placement Timeline: Placements and drives conducted by month (Jul 2026 - Present)      |
| 2. Branch-wise Placement & Coverage: Placed students and placement % per branch vs enrolled       |
| 3. Top Recruiting Companies: Normalized parent companies with selection offer counts               |
+---------------------------------------------------------------------------------------------------+
| ROW 2 (3 Visualizations):                                                                         |
| 1. Package Distribution Donut: LPA ranges (<3, 3-6, 6-10, 10-20, >20 LPA) summing to 194         |
| 2. Placement Status Donut: Placed (194) vs Yet to Place (454) summing to 648 cohort              |
| 3. Drive Status & Campus Benchmark: Held (105) vs Pending (57), or PCE (193) vs other campuses    |
+---------------------------------------------------------------------------------------------------+
| ROW 3: DRIVE PERFORMANCE TABLE (Audited Excel Data):                                              |
| # | S.No. | Company Name | Profile / Phase | Drive Date | Package | PCE Placed | Drive Status     |
+---------------------------------------------------------------------------------------------------+
```

---

## 10. Regression and Database Safety Assessment

- **Database Safety:** The current implementation performs read-only `SELECT` queries against MySQL. Moving to Excel integration in Task 5.2.1 will require **zero DDL, zero DML, and zero schema changes**.
- **Workbook Safety:** Excel parsing in `services/pce_excel_source.py` uses `openpyxl` with `read_only=True` or pandas read-only mode. No write operations will occur on the authoritative workbooks.
- **Module Isolation:** Modifying `api_admin_placement_analytics()` and its template/static files will have **zero impact** on:
  - Companies (`/admin/companies`)
  - Placement Drives (`/admin/placement-drives`)
  - Placed Students (`/admin/placed-students`)
  - Admin Dashboard (`/admin/dashboard`)
  All 43 automated regression tests covering these modules will remain 100% passing.

---

## 11. Prioritized Implementation Plan for Task 5.2.1

When approved to implement Task 5.2.1, the work should proceed in the following prioritized sequence:

1. **Phase 1: Route & Service Integration (Data Integrity Priority):**
   - Add route alias `@admin_bp.route("/admin/placement-analytics")` in `routes/admin.py` to eliminate the 404 error.
   - Refactor `api_admin_placement_analytics()` in `routes/admin.py` to consume audited data from `services/pce_excel_source.py` instead of executing raw MySQL queries.
   - Reuse existing caching mechanisms (`_load_dashboard_data_cached`, `_load_company_directory_cached`, `_load_placed_students_cached`).
2. **Phase 2: Correct KPI Payloads:**
   - Map `total_drives` to 162 (and 105 held drives).
   - Replace `total_applications` with `total_students: 648`.
   - Set `total_selected: 194` (with clear breakdown: 188 on-campus + 6 off-campus).
   - Set `selection_rate` to official `on_campus_placement_rate: 29.01` and `overall_placement_rate: 29.94`.
   - Set `average_package` to 5.42 and `highest_package` to 21.0 / 10.0.
3. **Phase 3: Chart Data Alignment:**
   - Map `branch_wise` to exact branch counts from `Placed Students Details`.
   - Map `company_wise` to top recruiting companies with normalized parent names.
   - Map `package_distribution` to verified package brackets summing to 194.
   - Replace the fake application selection donut with the verified Placement Status donut (Placed: 194, Yet to Place: 454, Total: 648).
   - Replace the empty round funnel with drive status breakdown or monthly timeline.
   - Populate `drive_wise` table from `Placement Tracker 2027` without fake application counts.
4. **Phase 4: Filter Sanitization:**
   - Sanitize Academic Session filter to display only the single authoritative session (`Batch 2027`).
   - Clean Branch and Company filter options.
   - Implement client/server filter handlers that filter Excel data consistently.
5. **Phase 5: Automated Testing & Verification:**
   - Add unit tests `tests/test_placement_analytics_excel_mapping.py` validating all KPI values, status distributions, branch sums, and package sums.
   - Execute Playwright E2E browser tests on `/admin/placement-analytics` and verify 0 console errors.
