# Excel source alignment — Phase 2

The PCE workbook remains the read-only source of truth for the Admin reporting pages.

Updated GET endpoints:
- `/api/admin/companies`
- `/api/admin/placement-drives`
- `/api/admin/placed-students`

These endpoints now read company, drive and placed-student lists from
`excelSheet/Placement_Tracker_Batch_2027_PCE_Only.xlsx` through
`services/pce_excel_source.py`. MySQL records are not updated or deleted.

Important source limitations:
- The Placed Students Details sheet does not contain individual package or
  joining-date columns. Those fields are returned as blank rather than inferred.
- The tracker contains textual drive date/package values and profile rows.
  Numbered tracker rows are treated as drive/company entries; profiles remain
  nested under their numbered entry.
- Active/inactive company and ongoing/completed/upcoming drive statuses are not
  provided as authoritative status fields by the workbook, so they are not
  inferred from MySQL.

This phase changes reporting GET responses only. Transactional POST/PUT/DELETE
routes remain database-backed and should not be used to edit workbook-backed
reporting data.
