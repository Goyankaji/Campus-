# CAMPUS - 4 Request Types: Sequential Approval Update

Updated workflow:
Student submits -> HOD -> Higher Authority (Vice Principal) -> TPO -> Completed.

Applies to:
- NOC
- OFF_CAMPUS
- PRE_PLACEMENT
- STARTUP

Rules:
- HOD is the first approver for every request.
- Higher Authority cannot act until HOD approves.
- TPO cannot act until HOD and Higher Authority approve.
- Any rejection finalizes the request as REJECTED.
- TPO approval finalizes the request as APPROVED.
- Existing Student Import and Placement Tracker importer code was not intentionally changed.

Files updated:
- routes/requests_workflow.py
- routes/hod.py

Important:
This archive updates the canonical student_requests approval workflow. Existing database records are not automatically rewritten.
