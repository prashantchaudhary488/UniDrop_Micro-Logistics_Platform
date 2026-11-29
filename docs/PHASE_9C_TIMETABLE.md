# Phase 9C — Manual timetable management

Students manage their weekly classes in My Timetable. The dashboard shows a responsive weekday grid, class order, gaps between classes and the next class-free pickup window computed with the existing scheduling engine. The window shows the configured minimum free interval. Hub opening hours and pickup reservations are outside this feature.

## API and data

- GET /api/v1/students/me/schedule returns active classes, including IDs and optional faculty. Existing role-scoped schedule and availability reads remain available.
- POST /api/v1/students/me/schedule adds a class.
- PUT and DELETE /api/v1/students/me/schedule/{id} edit or remove an active class.
- GET /api/v1/students/me/schedule/pickup-window returns the first class-free interval, or null endpoints when the timetable provides no window.
- 20261127000003_student_timetable.sql reuses class_schedules, adds nullable faculty_name and a partial GiST exclusion constraint using btree_gist. Half-open time ranges reject duplicates and overlaps while allowing adjacent classes. The constraint covers simultaneous PostgreSQL writes without relying on a UI check.
- The service-only RPC derives the student row from the authenticated actor, scopes updates and deletes to the owner, and hides foreign IDs as 404. Existing RLS reads remain. Direct client and service-role DML are revoked for this table. Inactive rows remain outside normal editing. Concurrent edits to the same row serialize, with the last valid edit taking effect.

## Notifications and Phase 9D boundary

Pending pickup jobs read the current timetable when scheduled. Already scheduled jobs retain their due time until dispatch checks them again and defers them if needed. An edit may therefore delay dispatch but does not proactively pull forward a scheduled job. Completed jobs are untouched. COD requests remain immediate and independent. No workers were enabled. The class input validation and persistence RPC are reusable by later review workflows. Image and PDF extraction are outside 9C.

## Development and database closure

The operator confirmed both timetable migrations committed, and that the correction removed service_role TRUNCATE while preserving RLS, effective grants, seed counts and exact timetable values. The corrected deletion assertion passed the complete script on disposable PostgreSQL 17.12 and then on UniDrop-Testing. Live structural and functional checks both reported PASS followed by ROLLBACK. Phase 9C development and database verification are complete. Detailed browser coverage, two-session concurrency and backup restore rehearsal are deferred to Phase 9E.
