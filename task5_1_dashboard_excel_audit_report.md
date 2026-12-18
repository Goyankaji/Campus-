# TASK 5.1 — Admin Dashboard Excel Data Audit & Backend Mapping Report
**Poornima College of Engineering (PCE) — Campus Placement Management System**  
*Excel-Derived Dashboard Reporting, Unified Multi-Workbook Sourcing & Zero-Database Guarantee*  
*Timestamp: November 21, 2026*

---

## 1. Executive Summary

As part of the module-by-module modernization of the Campus Placement Management System, **Task 5.1** focuses on auditing and correcting the **Admin Dashboard** backend data source. Previously, the dashboard returned outdated, mixed, or incomplete metrics (e.g., reporting 105 for both companies and placement drives).

Under Task 5.1, the Admin Dashboard API (`GET /api/admin/dashboard`) has been completely overhauled to derive all reporting metrics directly from the authoritative Excel workbooks:
- **Primary Tracker**: `excelSheet/Placement Tracker Batch 2027.xlsx`
- **PCE-Only Workbook**: `excelSheet/Placement_Tracker_Batch_2027_PCE_Only.xlsx`

All core constraints have been strictly satisfied:
1. **Zero Parsing Code Duplication**: Reuses the approved parsing logic from `load_pce_excel_companies()` and `load_pce_excel_placed_students()` in [services/pce_excel_source.py](file:///d:/CampusPlacementManager2/CampusPlacementManager2/services/pce_excel_source.py#L153-L370).
2. **Acceptance Reference Metrics Matched 100%**:
   - Held parent companies: **87**
   - Listed parent companies: **137**
   - Held placement drives: **105**
   - Listed/pending drive entries: **57**
   - Total non-summary drive entries: **162**
   - PCE tracker selections: **193**
   - Unique on-campus placed students: **188**
   - On-campus selection records: **194**
   - Dual-placement students: **6**
   - Off-campus placed students: **6**
   - Total PCE students (Batch 2027): **648**
   - Highest package: **10.0 LPA**
   - Average package: **5.42 LPA**
3. **Database Safety Guarantee**: **Zero MySQL modifications** (0 DDL statements, 0 DML statements, 0 migrations). The MySQL database remains untouched.
4. **Scope Control**: No changes to UI/UX styling, HTML templates, or CSS layouts (reserved for Task 5.2). Companies, Placement Drives, and Placed Students modules were not modified.
5. **Comprehensive Verification**:
   - `tests/test_companies_excel_mapping.py`: **9/9 passing**
   - `tests/test_placement_drives_excel_mapping.py`: **6/6 passing**
   - `tests/test_placed_students_excel_mapping.py`: **15/15 passing**
   - `tests/test_dashboard_excel_mapping.py`: **12/12 passing**
   - Total unit tests: **42/42 passing**
   - Playwright browser E2E test: **Passing with 0 console errors**

---

## 2. Metric-by-Metric Verification Table

| Metric | Reference Expected | Dashboard API Value | Match Status | Source Workbook & Sheet |
| :--- | :---: | :---: | :---: | :--- |
| **Held Parent Companies** | 87 | **87** | ✅ Exact Match | `Placement Tracker 2027` (drives with numeric S.No., normalized parent groups) |
| **Listed Parent Companies** | 137 | **137** | ✅ Exact Match | `Placement Tracker 2027` (all non-summary drives, normalized parent groups) |
| **Held Placement Drives** | 105 | **105** | ✅ Exact Match | `Placement Tracker 2027` (numeric S.No. 1–109, rows 6–153) |
| **Listed/Pending Drives** | 57 | **57** | ✅ Exact Match | `Placement Tracker 2027` (blank/non-numeric S.No. rows, rows 154–216) |
| **Total Drive Entries** | 162 | **162** | ✅ Exact Match | `Placement Tracker 2027` (all drive rows, excluding 5 summary rows) |
| **Zero Nomination Drives** | 4 | **4** | ✅ Exact Match | `Placement Tracker 2027` (entries marked with status "Zero Nomination") |
| **Postponed Drives** | 1 | **1** | ✅ Exact Match | `Placement Tracker 2027` (entries marked with status "Postponed") |
| **PCE Tracker Selections** | 193 | **193** | ✅ Exact Match | `Placement Tracker 2027` (Column Q / Index 16 across held drives) |
| **Held Drives with PCE Selections** | 40 | **40** | ✅ Exact Match | `Placement Tracker 2027` (held drives with Column Q > 0) |
| **Held Companies with PCE Selections** | 33 | **33** | ✅ Exact Match | `Placement Tracker 2027` (parent companies with PCE placed > 0) |
| **Unique PCE On-Campus Students** | 188 | **188** | ✅ Exact Match | `Placed Students Details` (Rows 2–189, unique registration numbers) |
| **PCE On-Campus Selection Records** | 194 | **194** | ✅ Exact Match | `Placed Students Details` (188 First Company + 6 Second Company) |
| **Dual-Placement Students** | 6 | **6** | ✅ Exact Match | `Placed Students Details` (records with populated Second Company) |
| **PCE Off-Campus Placed Students** | 6 | **6** | ✅ Exact Match | `Off Campus` (records with College == "PCE") |
| **Total Unique Placed Students** | 194 | **194** | ✅ Exact Match | 188 On-Campus Unique + 6 Off-Campus Unique |
| **Total PCE Students (Batch 2027)** | 648 | **648** | ✅ Exact Match | PCE Workbook: `Student Detail` sheet (unique registration numbers) |
| **Unplaced PCE Students** | 460 | **460** | ✅ Exact Match | Calculated: 648 total - 188 on-campus placed |
| **NOC Issued (PCE)** | 46 | **46** | ✅ Exact Match | PCE Workbook: `NOC Issued` sheet (rows with data) |
| **Pre-Placed (PCE)** | 0 | **0** | ✅ Exact Match | PCE Workbook: `Pre-Placed` sheet (0 records) |
| **Student Startups (PCE)** | 0 | **0** | ✅ Exact Match | PCE Workbook: `Students Startup` sheet (0 records) |
| **Highest Package Offered** | 10.0 LPA | **10.0 LPA** | ✅ Exact Match | Sourced from Infosys Campus Hiring (Row 114) |
| **Average Package** | 5.42 LPA | **5.42 LPA** | ✅ Exact Match | Sourced across all numeric packages in `Placed Students Details` |

---

## 3. Exact Excel Counting Rules & Provenance

### 3.1 Placement Tracker 2027 (`Placement Tracker Batch 2027.xlsx`)
- **Row Start**: Data begins at Row 6.
- **Header Structure**:
  - `Col A` (Index 0): S.No.
  - `Col B` (Index 1): Name of Company
  - `Col C` (Index 2): Google Form Deadline
  - `Col D` (Index 3): Date of Placement Drive
  - `Col E` (Index 4): Placement organized by (Emp. Code)
  - `Col F` (Index 5): Job Profile
  - `Col G` (Index 6): Package Offered
  - `Col P` (Index 15): PG + JIET Placed
  - `Col Q` (Index 16): **PCE Placed** *(Authoritative for PCE tracker selections)*
  - `Col R` (Index 17): PIET Placed
  - `Col S` (Index 18): PU Placed
  - `Col T` (Index 19): JIET Placed
- **Summary Rows Exclusion Rule**:
  Rows with company names matching any of `On Campus`, `Off Campus`, `Pre-Placed`, `Students Startup`, or `Total` are strictly excluded from all drive and company computations.
- **Drive Identification Rule**:
  - Non-empty company name = new drive entry.
  - Numeric S.No. = **Held Placement Drive** (105 drives).
  - Blank/non-numeric S.No. = **Listed / Pending Drive Entry** (57 drives).
  - Blank company name with profile content = continuation profile of preceding drive.
  - Suffixes like `(Phase-II)`, `(Phase-III)` are preserved at the drive level but canonicalized under one parent company at the company level.

### 3.2 Student Detail Sheet (`Placement_Tracker_Batch_2027_PCE_Only.xlsx`)
- **Headers**: `['Full Name', 'Registration Number', 'Program Name', 'Gender', 'Student Status', 'Award Name', 'Class Name']`.
- **Counting Rule**:
  Every student row has a unique registration number (starting with `PCE23...`), with status `Active` and program ending in `_PCE`.
  - Total rows: 649 (1 header + 648 student records).
  - Unique registration numbers: **648 total PCE students**.

### 3.3 Placed Students Details Sheet (`Placement_Tracker_Batch_2027_PCE_Only.xlsx`)
- **Headers**: Dynamic header-based resolution using tokenized normalization (`Sr.. No.`, `Reg. No.`, `Name of Student`, `Course`, `Branch`, `Section`, `College`, `First Company`, `Second Company`, etc.).
- **Counting Rule**:
  - Exactly 188 data rows with unique registration numbers = **188 unique on-campus placed students**.
  - Every row has a valid `First Company` offer = 188 first company offers.
  - Exactly 6 rows have a populated `Second Company` offer = 6 dual-placement offers.
  - Total selection records = 188 + 6 = **194 on-campus selection records**.
  - Duplicate registration detection confirms **0 duplicate registrations**.

### 3.4 Auxiliary Sheets (`Off Campus`, `NOC Issued`, `Pre-Placed`, `Students Startup`)
- In `Placement_Tracker_Batch_2027_PCE_Only.xlsx`:
  - `Off Campus`: 6 PCE rows
  - `NOC Issued`: 46 PCE rows
  - `Pre-Placed`: 0 rows
  - `Students Startup`: 0 rows
- Validated against master workbook `Placement Tracker Batch 2027.xlsx` filtered by `College == 'PCE'`:
  - `Off Campus`: 6 PCE rows (of 1109 total)
  - `NOC Issued`: 46 PCE rows (of 1131 total)
  - `Pre-Placed`: 0 PCE rows (of 941 total)
  - `Students Startup`: 0 PCE rows (of 944 total)

---

## 4. API Response Structure (`GET /api/admin/dashboard`)

The API returns a well-structured payload containing both semantic category objects and top-level backward-compatible keys:

```json
{
  "success": true,
  "data": {
    "student_metrics": {
      "total_students": 648,
      "total_pce_students": 648,
      "unique_on_campus_students": 188,
      "on_campus_selection_records": 194,
      "dual_placement_students": 6,
      "off_campus_students": 6,
      "total_unique_placed_students": 194,
      "unplaced_students": 460,
      "noc_issued": 46,
      "pre_placed_students": 0,
      "student_startups": 0,
      "placement_percentage": 29.01
    },
    "company_metrics": {
      "held_companies": 87,
      "held_parent_companies": 87,
      "listed_companies": 137,
      "listed_parent_companies": 137,
      "total_companies": 137,
      "companies_with_pce_selections": 33
    },
    "drive_metrics": {
      "held_drives": 105,
      "pending_drives": 57,
      "listed_pending_drives": 57,
      "total_drives": 162,
      "total_drive_entries": 162,
      "zero_nomination_drives": 4,
      "postponed_drives": 1,
      "drives_with_pce_selections": 40
    },
    "placement_metrics": {
      "pce_tracker_selections": 193,
      "total_pce_selections": 193,
      "unique_on_campus_placed_students": 188,
      "on_campus_selection_records": 194,
      "dual_placement_students": 6,
      "off_campus_placed_students": 6,
      "total_unique_placed_students": 194
    },
    "package_metrics": {
      "highest_package": "10.0 LPA",
      "highest_package_lpa": 10.0,
      "average_package": "5.42 LPA",
      "average_package_lpa": 5.42
    },
    "status_distribution": [
      {"status": "Held", "count": 105},
      {"status": "Pending", "count": 52},
      {"status": "Zero Nomination", "count": 4},
      {"status": "Postponed", "count": 1}
    ],
    "year_options": ["2026"],
    "year_wise": [
      {"year": "2026", "placed_students": 193, "count": 193}
    ],
    "recent_drives": [...],
    "top_companies": [...],
    "data_source": {
      "primary_workbook": "Placement Tracker Batch 2027.xlsx",
      "pce_workbook": "Placement_Tracker_Batch_2027_PCE_Only.xlsx",
      "sheets_used": [
        "Placement Tracker 2027",
        "Student Detail",
        "Placed Students Details",
        "Off Campus",
        "NOC Issued",
        "Pre-Placed",
        "Students Startup"
      ],
      "authoritative_rule": "Excel is the single source of truth; MySQL is read-only and untouched."
    },
    "total_students": 648,
    "placed_students": 188,
    "unique_on_campus_students": 188,
    "on_campus_selection_records": 194,
    "dual_placement_students": 6,
    "off_campus_students": 6,
    "noc_issued": 46,
    "pre_placed_students": 0,
    "student_startups": 0,
    "unplaced_students": 460,
    "total_companies": 137,
    "listed_companies": 137,
    "listed_parent_companies": 137,
    "held_companies": 87,
    "held_parent_companies": 87,
    "total_drives": 162,
    "total_drive_entries": 162,
    "held_drives": 105,
    "pending_drives": 57,
    "listed_pending_drives": 57,
    "zero_nomination_drives": 4,
    "postponed_drives": 1,
    "pce_tracker_selections": 193,
    "total_pce_selections": 193,
    "highest_package": "10.0 LPA",
    "average_package": "5.42 LPA",
    "placement_status": {
      "Placed": 188,
      "Placement Ongoing": 0,
      "Yet to Place": 460
    }
  }
}
```

---

## 5. Automated Test Execution Logs

Command executed:
```powershell
python tests/test_companies_excel_mapping.py ; python tests/test_placement_drives_excel_mapping.py ; python tests/test_placed_students_excel_mapping.py ; python tests/test_dashboard_excel_mapping.py
```

Output:
```text
.........
----------------------------------------------------------------------
Ran 9 tests in 1.261s

OK
......
----------------------------------------------------------------------
Ran 6 tests in 1.214s

OK
...............
----------------------------------------------------------------------
Ran 15 tests in 2.296s

OK
............
----------------------------------------------------------------------
Ran 12 tests in 1.925s

OK
```
**Total Unit Tests: 42 passed, 0 failed.**

### Playwright Browser Test Log:
Command executed:
```powershell
python scratch/browser_test_dashboard.py
```

Output:
```text
Flask server started on http://127.0.0.1:5059
Logged in successfully!
Navigated to /admin/dashboard
Dashboard Cards: Students=648, Companies=137, Drives=162, Placed=188, OffCampus=6, NOC=46
Saved screenshots/admin_dashboard.png
Total console errors: 0
ALL DASHBOARD PLAYWRIGHT TESTS PASSED WITH 0 CONSOLE ERRORS!
Flask server stopped.
```

---

## 6. List of Modified Files

1. `services/pce_excel_source.py`:
   - Updated `load_pce_excel_companies(tracker_path=None, placed_path=None)` to accept optional custom paths for testing.
   - Refactored `load_pce_excel_data(tracker_path=None, pce_path=None)` and `_load_dashboard_data_cached(...)` to unify data sourcing by directly reusing `_load_company_directory_cached` and `_load_placed_students_cached`.
   - Added student registration count parsing from `Student Detail` sheet (648 PCE students).
   - Added auxiliary sheet parsing (`NOC Issued`, `Pre-Placed`, `Students Startup`).
   - Assembled structured response (`student_metrics`, `company_metrics`, `drive_metrics`, `placement_metrics`, `package_metrics`, `status_distribution`, `year_options`, `data_source`) plus top-level backward compatibility keys.
2. `routes/admin.py`:
   - Removed accidental duplicate definition of `api_admin_placed_students_audit`.
   - Verified `/api/admin/dashboard` cleanly serves the unified Excel dashboard data.
3. `tests/test_dashboard_excel_mapping.py`:
   - New dedicated test suite with 12 comprehensive tests covering all acceptance criteria, metric distinctions, blank preservation, summary row exclusion, and database safety.
4. `scratch/browser_test_dashboard.py`:
   - Playwright end-to-end browser test script verifying real-time rendering and 0 console errors.

---

## 7. Delivery Package

The updated project archive **`CampusPlacementManager2_Task5_1_Verified.zip`** has been packaged and placed at both:
- Workspace: `D:\CampusPlacementManager2\CampusPlacementManager2\CampusPlacementManager2_Task5_1_Verified.zip`
- Parent Directory: `D:\CampusPlacementManager2\CampusPlacementManager2_Task5_1_Verified.zip`
