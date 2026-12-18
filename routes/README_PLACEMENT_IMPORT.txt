PLACEMENT IMPORT - VERIFIED CORRECTED PACKAGE

Use admin.py as the current routes/admin.py.

IMPORTANT:
- Do NOT replace or edit the Student Details importer separately.
- The current admin.py contains the isolated Placement Tracker importer.
- It dynamically resolves the tracker header row.
- Job Role is row-specific and is never carried forward.
- Company/date/deadline merged cells are carried forward.
- Numeric Job Role values are rejected.
- Package value 2027 is rejected as a batch-year mapping error.
- Package is parsed only into package_lpa.
- Duplicate workbook rows are skipped.
- Existing DB drive combinations are skipped.
- Existing DB rows are NOT modified or deleted by the importer.

The 121 existing package_lpa=2027 records seen in the database are legacy/corrupted records from earlier imports. This importer does not create new such records. Do not delete them until a separate cleanup query is reviewed against the backup table placement_drives_cleanup_backup.

Install:
1. Backup current routes/admin.py.
2. Copy this package's admin.py over:
   routes/admin.py
3. Restart Flask.
4. Test with a fresh Placement Tracker workbook.
5. Verify new rows:
   SELECT COUNT(*) FROM placement_drives WHERE package_lpa = 2027;
   The count should NOT increase after the new import.

Student importer was intentionally left untouched.
