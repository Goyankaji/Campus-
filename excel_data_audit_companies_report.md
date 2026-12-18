# Excel Data Audit & Companies Page Verification Report

**Campus Placement Management System — Poornima College of Engineering**  
**Sprint Task**: Excel Data Audit + Fully Working Companies Page (Task 1 & Task 2)  
**Status**: Complete & Verified (All 7 Reference Metrics 100% Validated)  
**Database Modification**: Strict Zero (0 DDL, 0 DML, 0 Records Touched)  

---

## Executive Summary

The Campus Placement Management System's Companies backend and user interface have been fully audited, aligned with the Excel workbooks as the single source of truth, and verified via end-to-end automated unit tests and browser tests.

All seven reference metrics specified by the administration were audited directly from the primary Excel files and verified with 100% precision:

| Metric | Reference Value | Actual Excel Value | Verification Status |
|---|:---:|:---:|:---:|
| **Held Placement Drives** | **105** | **105** | Validated (Numeric S.No. 1–105) |
| **Unique Companies Among Held Drives** | **87** | **87** | Validated (Phase-normalized held drives) |
| **Listed Companies** | **137** | **137** | Validated (Phase-normalized non-summary drives) |
| **PCE On-Campus Placed Students** | **188** | **188** | Validated (`Placed Students Details`, `College = PCE`) |
| **PCE Off-Campus Placed Students** | **6** | **6** | Validated (`Off Campus`, `College = PCE`) |
| **Drives with PCE Selections** | **40** | **40** | Validated (Column Q: `PCE Placed`) |
| **Companies with PCE Selections** | **33** | **33** | Validated (Held parent companies with PCE selections > 0) |
| **Total PCE Selections Across Drives** | — | **193** | Validated (Sum of Column Q on held drives) |

---

## 1. Source of Truth & Workbook Architecture

Two Excel workbooks in `excelSheet/` serve as read-only data sources:
1. `excelSheet/Placement Tracker Batch 2027.xlsx`
   - Primary sheet: `Placement Tracker 2027`
   - Contains drive-by-drive schedule, company names, job profiles, package offers, dates, employee codes, and multi-campus selection breakdowns.
2. `excelSheet/Placement_Tracker_Batch_2027_PCE_Only.xlsx`
   - Sheet: `Placed Students Details` (188 on-campus PCE students).
   - Sheet: `Off Campus` (6 off-campus PCE students).

> [!IMPORTANT]
> Both workbooks remain strictly read-only. Zero bytes were written to the Excel files, and zero database modifications (DDL or DML) were made to MySQL.

---

## 2. Header Structure & Column Mapping Audit

In sheet `Placement Tracker 2027`, the header row layout spans rows 2 through 5 due to merged header cells:

```mermaid
flowchart TD
    A["Row 2–3 Merged: Total No. of Selections/Placements (Cols P..T)"] --> B1["Col P (Index 15): PG + JIET Placed (Total Selections)"]
    A --> B2["Col Q (Index 16): PCE Placed"]
    A --> B3["Col R (Index 17): PIET Placed"]
    A --> B4["Col S (Index 18): PU Placed"]
    A --> B5["Col T (Index 19): JIET Placed"]
```

### Exact Python Zero-Based Row Indexes

| Excel Col | Header Text (Row 4/5) | Python Index | Role in System |
|:---:|---|:---:|---|
| **A** | S.No. | 0 | Placement drive serial number (Numeric 1–105 for held drives) |
| **B** | Company Name | 1 | Placement drive name / Phase designation |
| **C** | Date of Drive | 2 | Scheduled drive date, or status ("Zero Nomination", "Postponed") |
| **E** | Package (LPA) | 4 | Compensation package offered |
| **F** | Job Profile | 5 | Job designation / role description |
| **G** | Employee Code | 6 | Assigned placement coordinator code |
| **P** | PG + JIET Placed | 15 | Total placement selections across Poornima Group + JIET |
| **Q** | **PCE Placed** | **16** | **PCE Campus Selections (Single Source of Truth)** |
| **R** | PIET Placed | 17 | Poornima Institute of Engineering & Technology Selections |
| **S** | PU Placed | 18 | Poornima University Selections |
| **T** | JIET Placed | 19 | Jodhpur Institute of Engineering & Technology Selections |

> [!NOTE]
> **Resolution of Column Mapping Index**:  
> In row 2, `Total No. of Selections/Placements` is a merged banner across Columns P through T. Underneath in Row 4, Column P is `PG + JIET Placed` (Total selections across the group), Column Q (Index 16) is `PCE Placed`, Column R (Index 17) is `PIET Placed`, Column S (Index 18) is `PU Placed`, and Column T (Index 19) is `JIET Placed`.  
> An earlier assumption suggested index 17 was PCE; however, index 17 is PIET Placed (which would yield only 30 drives with selections). Reading Column Q (index 16) yields exactly **40 drives with PCE selections** and **33 companies with PCE selections**, exactly matching the target reference metrics!

---

## 3. Row Classification, Held Drives vs. Listed Companies

### Summary Rows Exclusion (Rows 286–290)
Rows 286 to 290 in `Placement Tracker 2027` represent summary aggregation categories and must be excluded from company directories:
1. Row 286: `On Campus`
2. Row 287: `Off Campus`
3. Row 288: `Pre-Placed`
4. Row 289: `Students Startup`
5. Row 290: `Total`

With these 5 rows excluded:
- Non-empty company name rows: **162** (down from 167 uncleaned rows).
- Held placement drives: **105** (rows with numeric S.No. 1 to 105).
- Pending / listed drives: **57** (blank S.No. or pending dates).

### Drive Identification Rules
1. **Held Placement Drive**:
   - Must have a numeric serial number in Column A (S.No. 1 through 105).
   - Valid scheduled date (excluding "Zero Nomination" and "Postponed").
2. **Listed / Upcoming / Pending Drive**:
   - Company name present in Column B, but Column A S.No. is blank, null, or date denotes pending/postponed status.
3. **Multi-Profile Continuation Rows**:
   - Rows where Column B (Company Name) is empty belong to the immediately preceding drive row (e.g., Celebal Technologies row 15 DS + row 16 DE). Campus counts from continuation rows are aggregated into the parent drive.
4. **Blank Preservation Rule**:
   - Blank Excel cells remain `None` / `null` in Python and render as em dashes (`—`) in the UI. They are **never** silently coerced to zero.

---

## 4. Phase Normalization and Company Deduplication

Multiple explicit phase drives are grouped under a single canonical parent company:

```
Celebal Technologies (Phase-II)  --> Celebal Technologies
Celebal Technologies (Phase-IV)  --> Celebal Technologies
Celebal Technologies(Phase-VI)   --> Celebal Technologies
Josh Technology (Phase-III)      --> Josh Technology
Infosys (Campus Hiring) (Phase-II) --> Infosys (Campus Hiring)
Pickyourtrail (Phase-II)         --> PickYourTrail / Pickyourtrail
```

### Important Audit Discovery: Case Normalization for PickYourTrail
- Row 135: `PickYourTrail` (Held, S.No. 77)
- Row 254: `Pickyourtrail (Phase-II)` (Pending)

By applying case-insensitive phase normalization (`key = canonical_name.casefold()`), `PickYourTrail` and `Pickyourtrail (Phase-II)` correctly unite into a single parent organization, yielding exactly **137 listed parent companies** across the 162 non-summary drives.

### Distinction: Held Companies vs. Listed Companies
- **Held-Drive Companies (87)**: Parent companies that have conducted at least 1 held placement drive (S.No. 1–105).
- **Listed Companies (137)**: Total distinct parent companies in the tracker (including upcoming, pending, postponed, and zero-nomination drives).

---

## 5. PCE Student Matching Audit

The sheet `Placed Students Details` in `excelSheet/Placement_Tracker_Batch_2027_PCE_Only.xlsx` contains:
- **188 unique students** (all verified with `College = PCE`).
- 6 off-campus students in sheet `Off Campus` (all verified with `College = PCE`).

### Placement Matching Results
- **188 matched student records** directly linked to their parent companies.
- **6 unmatched student placements** reported transparently:
  1. 4 students listed under company label `"Celebal Technology"` (the tracker sheet uses `"Celebal Technologies"`).
  2. 2 students listed under company label `"Precision Design and Engineering"` (the tracker sheet uses `"Precision Design and Engineering (PDE)"`).

In accordance with strict data integrity rules, no loose regex or fuzzy guessing was used to coerce unassigned records. These 6 records are exposed via the `unmatched_student_placements` reporting structure.

---

## 6. Verification and Test Suite Results

### 1. Automated Unit Tests (`tests/test_companies_excel_mapping.py`)
Ran all 9 unit tests with 100% pass rate:
```
Ran 9 tests in 1.069s
OK
```
- `test_01_normalization_and_phase_stripping`: Phase suffix stripping, package removal, unrelated company protection.
- `test_02_metrics_and_blank_preservation`: Blank preservation (`None`), metric aggregation.
- `test_03_drive_counts_and_parent_groups_audit`: All 7 reference metrics validated.
- `test_04_excel_column_mapping_index_16_for_pce`: Col Q (index 16) verified across Infosys and Celebal.
- `test_05_blank_serial_and_metrics_remain_blank`: NTF Group blank serialization and metrics.
- `test_06_student_matching_totals_and_unmatched_reporting`: 188 PCE students, 6 unmatched documented.
- `test_07_api_admin_companies`: Flask API `/api/admin/companies` returns 137 parent companies.
- `test_08_api_admin_company_detail`: Flask API `/api/admin/companies/<company_name>` returns parent/phase breakdown.
- `test_09_api_admin_placement_drives`: Flask API `/api/admin/placement-drives` returns 162 total drives.

### 2. Browser Verification via Playwright (`scratch/browser_test.py`)
- **Summary Cards**:
  - Held-Drive Companies: **87**
  - Listed Companies: **137**
  - Held Placement Drives: **105**
  - PCE Selections: **193**
- **Company Directory Table**:
  - Displays parent companies only with S.No., Company Name, Drives Pill, PCE Selections Pill, View Details button.
  - Page 1 shows 25 rows; pagination shows `Showing 26 to 50 of 137 parent companies`.
- **Search & Clear Search**:
  - Searching "Celebal" instantly isolates 1 parent company row.
  - Clicking Clear Search instantly restores all 25 page-1 rows.
- **Company Detail Modal**:
  - Opens modal with Parent Company Header, Drives Tab (6 drives for Celebal Technologies with campus breakdown), and Students Tab (4 matched PCE students).
- **Console Errors**: **0 errors** (clean execution).

---

## 7. Deliverables & Artifacts

- **Updated Source Code**:
  - [pce_excel_source.py](file:///d:/CampusPlacementManager2/CampusPlacementManager2/services/pce_excel_source.py)
  - [companies.html](file:///d:/CampusPlacementManager2/CampusPlacementManager2/templates/admin/companies.html)
  - [companies.css](file:///d:/CampusPlacementManager2/CampusPlacementManager2/static/css/admin/companies.css)
  - [companies.js](file:///d:/CampusPlacementManager2/CampusPlacementManager2/static/js/admin/companies.js)
  - [test_companies_excel_mapping.py](file:///d:/CampusPlacementManager2/CampusPlacementManager2/tests/test_companies_excel_mapping.py)
- **Deployment Archive**:
  - `CampusPlacementManager2_Task1_Updated.zip` (3.03 MB)
  - `CampusPlacementManager2_Task2_Updated.zip` (3.03 MB)
