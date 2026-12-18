# Confidential Placement Workbook Import — Final

This build imports the supplied master workbook through the existing Admin Excel Import flow.

## Supported sheets
- Students Details
- Placement Tracker 2027
- Off Campus
- NOC Issued
- Pre-Placed
- Students Startup
- Students Count

## Permanent import behavior
- Course/branch matching is course-aware.
- JDAT is treated as JIET, not as a new campus.
- Missing Section defaults to `General`.
- Missing historical students referenced by Off Campus, NOC, or Startup sheets are provisioned from the complete row before the module record is inserted.
- B.Tech CS (GT) resolves to the existing GT / Gaming Technology branch.
- BCA (MA&FSD) is preserved as a distinct branch label when the master does not already contain it.
- NOC import does not require a pre-existing placement record; the workbook's dedicated NOC company remains authoritative.
- Students Count skips the visual spacer column and imports the actual 10 snapshot fields.
- Existing records are skipped idempotently where supported.
- The uploaded workbook is not copied into the application package by the importer.

## Import order
Use **Import All**. The UI runs:
1. Students Details
2. Placement Tracker
3. Placed Students (only if that sheet exists)
4. Pre-Placed
5. NOC Issued
6. Off Campus
7. Students Startup
8. Students Count Snapshot

The supplied workbook does not contain a `Placed Students` sheet, so that module is not imported from this workbook.
