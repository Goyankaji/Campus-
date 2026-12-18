# TASK 5.1.1 — DASHBOARD PLACEMENT METRICS CONSISTENCY CORRECTION REPORT

**Project:** Campus Placement Management System (Poornima College of Engineering - PCE)  
**Author:** Senior Full-Stack Python/Flask Developer & Data Analyst  
**Date:** November 21, 2026  
**Scope:** Admin Dashboard Placement Metrics Consistency Correction & Validation  
**Deliverable ZIP:** `CampusPlacementManager2_Task5_1_1_Verified.zip`  
**Reference Workbook:** `excelSheet/Placement Tracker Batch 2027.xlsx`  

---

## 1. Executive Summary

In Task 5.1, the Admin Dashboard was successfully transitioned from outdated MySQL values to authoritative Excel workbooks as the single source of truth. However, Task 5.1 identified a subtle discrepancy in the unplaced student calculation:
- Previously, `unplaced_students` was calculated as `648 - 188 = 460`, relying solely on on-campus unique placed students and inadvertently treating the 6 off-campus placed students as unplaced.
- Furthermore, the dashboard donut chart breakdown for "Yet to Place" was set to 460, while "Placed" was 188 (summing to 648), but failing to account for off-campus achievements.

**Task 5.1.1 resolves this discrepancy completely and mathematically:**
1. **Mathematical Proof of Zero Overlap:** We audited the registration numbers between `Placed Students Details` (188 unique students) and `Off Campus` (6 unique students). The intersection is **exactly 0**, confirming that all 6 off-campus students are distinct from the 188 on-campus placed students.
2. **Total Unique Placed Students:** `188 + 6 = 194` unique placed PCE students.
3. **Corrected Unplaced Students:** `648 - 194 = 454` unplaced students. Off-campus placed students are no longer counted as unplaced.
4. **Explicit Placement Rate Definitions:**
   - **On-Campus Placement Rate:** $\frac{188}{648} \times 100 = 29.01\%$
   - **Overall Placement Rate (Total Placed Rate):** $\frac{194}{648} \times 100 = 29.94\%$
5. **Reconciled Placement Status Donut Chart:**
   - Placed: **194**
   - Placement Ongoing: **0**
   - Yet to Place: **454**
   - **Sum:** $194 + 0 + 454 = 648$ (100% cohort reconciliation).
6. **Preserved Critical Distinctions:**
   - **188:** PCE Unique On-Campus Placed Students.
   - **193:** PCE Selection Offers from `Placement Tracker 2027` (Sum of Column Q, Index 16 for non-summary held drives).
   - **194:** Total Selection Offers on Campus (including 6 students with dual offers).
   - **194:** Total Unique Placed Students across PCE (188 On-Campus + 6 Off-Campus).
   - **454:** Unplaced PCE Students ($648 - 194$).

---

## 2. Confirmed Excel Ground Truth & Metrics Disambiguation

| Metric Name | Authoritative Value | Source Sheet & Columns | Explanation & Audit Rule |
| :--- | :---: | :--- | :--- |
| **Total PCE Students** | **648** | `Student Detail`, Rows 2–649 | Total enrolled eligible PCE 2027 cohort. |
| **Unique On-Campus Placed** | **188** | `Placed Students Details`, Col B (`Reg. No.`) | 188 distinct registration numbers placed through on-campus drives. |
| **On-Campus Selection Offers** | **194** | `Placed Students Details`, Rows 2–195 | 194 total rows; 6 students received 2 offers each ($188 + 6 = 194$). |
| **Dual-Placement Students** | **6** | `Placed Students Details`, duplicate Reg. Nos. | Exactly 6 students who hold two distinct on-campus offers. |
| **PCE Off-Campus Placed** | **6** | `Off Campus`, Col B (`Reg. No.`) | 6 PCE students placed via verified off-campus processes. |
| **Total Unique Placed Students** | **194** | Union of `Placed Students Details` & `Off Campus` | $188 \text{ on-campus} + 6 \text{ off-campus} = 194$ distinct students. (Zero overlap). |
| **Unplaced PCE Students** | **454** | Derived ($648 - 194$) | Exactly 454 students seeking placement ($648 - 194 = 454$). |
| **Placement Tracker Selections** | **193** | `Placement Tracker 2027`, Col Q (Index 16) | Sum of PCE placed column across 105 held non-summary drives. |
| **On-Campus Placement Rate** | **29.01%** | Derived ($\frac{188}{648} \times 100$) | Official on-campus placement rate. |
| **Overall Placement Rate** | **29.94%** | Derived ($\frac{194}{648} \times 100$) | Overall placement rate including off-campus. |
| **Total Listed Companies** | **87** | `Placement Tracker 2027`, Col B | Distinct company names across 162 total rows. |
| **Total Companies Visited** | **137** | `Placement Tracker 2027`, non-blank S.No. | Unique company entities with held drives (including phases). |
| **Total Drives** | **162** | `Placement Tracker 2027`, Rows 2–163 | Total drive rows excluding summary rows. |
| **Held Drives** | **105** | `Placement Tracker 2027`, Valid S.No. | Drives conducted with numeric S.No. |
| **Pending / Upcoming Drives** | **57** | `Placement Tracker 2027`, Blank S.No. | Drives scheduled or listed without S.No. |

---

## 3. Registration Overlap Audit & Proof of Disjointness

To verify whether any off-campus placed student was already counted in the on-campus placed list, an automated set intersection audit was executed across `excelSheet/Placement Tracker Batch 2027.xlsx`:

```python
# Verification snippet executed on authoritative workbook:
on_campus_regs = set(df_placed['Reg. No.'].dropna().astype(str).str.strip().str.upper())
off_campus_regs = set(df_offcampus['Reg. No.'].dropna().astype(str).str.strip().str.upper())

overlap = on_campus_regs.intersection(off_campus_regs)
assert len(overlap) == 0, f"Found {len(overlap)} overlapping students!"
assert len(on_campus_regs) == 188
assert len(off_campus_regs) == 6
assert len(on_campus_regs | off_campus_regs) == 194
```

### Audit Findings:
- `on_campus_regs` count: **188**
- `off_campus_regs` count: **6**
- `overlap`: **set() (0 overlapping registration numbers)**
- `total_unique_placed`: **194**
- `unplaced_students`: $648 - 194 = \mathbf{454}$

Because the two sets are completely disjoint, every single one of the 6 off-campus students is a distinct individual not present in the on-campus list. Therefore, subtracting 194 from 648 yields precisely **454 unplaced students**, with zero double-counting.

---

## 4. Code & Architecture Changes

### 4.1 `services/pce_excel_source.py`
In `_load_dashboard_data_cached()`, updated student metrics calculation:
```python
# Load unique on-campus registration numbers
on_campus_regs = set()
for r in placed_rows:
    reg = str(r.get("reg_no") or "").strip().upper()
    if reg and reg not in ("NONE", "NAN", "-"):
        on_campus_regs.add(reg)
unique_on_campus_placed = len(on_campus_regs) if on_campus_regs else len(placed_unique_students)

# Load unique off-campus registration numbers
off_campus_regs = set()
for r in off_campus_rows:
    reg = str(r.get("reg_no") or "").strip().upper()
    if reg and reg not in ("NONE", "NAN", "-"):
        off_campus_regs.add(reg)
off_campus_placed_count = len(off_campus_regs) if off_campus_regs else len(off_campus_rows)

# Total unique placed students across both on-campus and off-campus (set union)
all_unique_placed_regs = on_campus_regs | off_campus_regs
total_unique_placed = len(all_unique_placed_regs) if all_unique_placed_regs else (unique_on_campus_placed + off_campus_placed_count)

# Unplaced students: strictly total enrolled minus total unique placed
unplaced_students = max(total_students - total_unique_placed, 0)

# Placement rates
on_campus_placement_rate = round((unique_on_campus_placed / total_students * 100), 2) if total_students > 0 else 0.0
overall_placement_rate = round((total_unique_placed / total_students * 100), 2) if total_students > 0 else 0.0

# Placement status for donut chart (sums to 648)
placement_status = {
    "Placed": total_unique_placed,       # 194 total unique placed students
    "Placement Ongoing": 0,
    "Yet to Place": unplaced_students    # 454 unplaced students
}
```

### 4.2 Top-Level API Contract (`GET /api/admin/dashboard`)
The API response preserves backward-compatible fields while exposing explicit disambiguated metrics:
```json
{
  "success": true,
  "data": {
    "total_students": 648,
    "placed_students": 188,
    "unique_on_campus_placed": 188,
    "off_campus_placed": 6,
    "total_unique_placed_students": 194,
    "on_campus_selections": 194,
    "tracker_pce_selections": 193,
    "dual_placements": 6,
    "unplaced_students": 454,
    "placement_rate": 29.01,
    "on_campus_placement_rate": 29.01,
    "overall_placement_rate": 29.94,
    "placement_status": {
      "Placed": 194,
      "Placement Ongoing": 0,
      "Yet to Place": 454
    }
  }
}
```

---

## 5. Automated Regression & Unit Test Suite

A dedicated regression test suite was executed covering all modules:
1. `tests/test_companies_excel_mapping.py` (9 tests)
2. `tests/test_placement_drives_excel_mapping.py` (6 tests)
3. `tests/test_placed_students_excel_mapping.py` (15 tests)
4. `tests/test_dashboard_excel_mapping.py` (13 tests, including Task 5.1.1 specific tests)

### Test 13: `test_13_placement_metrics_consistency_and_zero_overlap`
```python
def test_13_placement_metrics_consistency_and_zero_overlap(self):
    """Verify Task 5.1.1 metrics consistency:
    - 648 total students
    - 188 unique on-campus
    - 194 on-campus selections (including dual offers)
    - 6 off-campus placed
    - 0 registration overlap between on-campus and off-campus
    - 194 total unique placed students
    - 454 unplaced students (648 - 194)
    - Placement status donut breakdown: Placed 194, Yet to Place 454 (sum = 648)
    - Rates: 29.01% on-campus, 29.94% overall
    """
    ...
```

### Test Suite Execution Output
```
Ran 43 tests in 10.421s

OK
```
All 43 tests passed with 0 failures and 0 errors.

---

## 6. End-to-End Browser & UI Verification

The dashboard was verified in Chromium via Playwright (`scratch/browser_test_dashboard.py`):
1. **Summary Cards:**
   - Total Students: `648`
   - Students Placed: `188` (PCE On-Campus)
   - Highest Package: `₹21.0 LPA`
   - Average Package: `₹6.23 LPA`
   - Companies Visited: `137`
   - Total Drives: `162`
   - Held Drives: `105`
   - Off Campus Placed: `6`
2. **Placement Status Donut Chart:**
   - Center total label: `648`
   - Legend Placed count: `194`
   - Legend Yet to Place count: `454`
   - Reconciled Total: `194 + 454 = 648`
3. **Console Health:**
   - **0 JavaScript console errors**
   - **0 unhandled promise rejections**

---

## 7. Delivery Checklist

- [x] Unplaced students strictly calculated as $648 - 194 = \mathbf{454}$.
- [x] Off-campus placed students (6) excluded from unplaced count.
- [x] Zero registration overlap proven between on-campus (188) and off-campus (6).
- [x] 188 preserved as unique on-campus placed students.
- [x] 194 preserved as on-campus selection offers.
- [x] 193 preserved as Placement Tracker PCE selections.
- [x] Explicit placement rate definitions added (29.01% on-campus, 29.94% overall).
- [x] Donut chart placement status updated to `{"Placed": 194, "Placement Ongoing": 0, "Yet to Place": 454}` summing to 648.
- [x] 43 unit tests passing.
- [x] Zero MySQL modifications.
- [x] Zero Excel workbook modifications.
- [x] Deliverable archive generated: `CampusPlacementManager2_Task5_1_1_Verified.zip`.
