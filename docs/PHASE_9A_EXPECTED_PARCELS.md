# Phase 9A — Expected parcels

Students can declare, search, edit or cancel their own upcoming deliveries without affecting actual parcel counts, custody, notifications or pickup eligibility. The separate Expected Parcels panel shows status and student-declared payment details. COD requires a positive INR amount with up to two decimal places. Neither prepaid nor COD declarations establish payment clearance.

Hub staff and admins can filter Expected Arrivals by tracking number, date, status and payment type. During OCR intake, staff first verify an actual recipient. The scanner then requests eligible declarations for that recipient and tracking number. Staff can select one or continue without linking. The server rechecks the match under a row lock. A stale or mismatched selection returns 409. Unmatched intake uses the existing registration path.

## Schema and access

20261127000001_expected_parcels.sql adds expected_parcels, expected_parcel_events, a read view, and two restricted RPCs. Tracking is normalized and active uniqueness is per student, so overlapping declarations do not disclose other students. A unique foreign key prevents two declarations linking to one actual parcel. Create, edit, cancel and receipt events are audited. Receipt composes existing parcel registration and its audit with the declaration update in one transaction. Matching and receipt occur together, so this flow writes received directly and does not persist an intermediate matched state.

RLS is enabled without direct client policies. Reads use the backend service role with owner scoping and response validation. Student writes resolve identity from the authenticated account in the RPC. Staff matching is role-checked in both API and RPC. Student notes are omitted from staff responses and runners have no access. Declarations expire after their delivery date in Asia/Kolkata. The read view reflects expiry immediately and an expired duplicate is retired when a student reuses its tracking number. No worker is needed.

## API

- GET and POST /api/v1/expected-parcels/my
- GET and PUT /api/v1/expected-parcels/my/{id}
- POST /api/v1/expected-parcels/my/{id}/cancel
- GET /api/v1/expected-parcels/staff (tracking, status, payment and delivery_date filters)
- GET /api/v1/expected-parcels/staff/matches (tracking and optional recipient)
- POST /api/v1/parcels/register accepts an optional expected_parcel_id with existing staff confirmation.

Lists use page and size where available and return items plus has_more. Exact normalized tracking search avoids exposing broad cross-student search to students.

## Isolated verification

The approved reuse candidate is the existing isolated testing project. Before any writes, verify its identity, review baseline effects and dependencies, and take a private backup. If the baseline is intact and Phase 9A is absent, apply only 20261127000001_expected_parcels.sql after separate approval. The private Phase 9A.1 runbook records the target and procedures. Keep dispatch disabled. Create or use only synthetic identities. Run PHASE_9A_SYNTHETIC_CHECK.sql in a session configured to stop and roll back on errors. Validate effective client grants, ownership and concurrent matching in separate isolated sessions, then exercise student and scanner UI against synthetic records. The rollback script checks duplicate declarations, recipient mismatch, forced audit rollback and successful linkage.

## Local results and limits

Mocked backend tests passed 27/27, frontend tests passed 9/9, and the production build exited 0. Expected parcel persistence and matching require the database RPCs, including when trying the feature from the demo UI. No SQL migration or database verification fixture has been executed. Payment processing and timetable enhancements remain outside Phase 9A.

## Closure

Operator verified the testing backup, migration, five-account access, live API, SQL permissions, audits and rollback. Browser student login, dashboard rendering and prepaid declaration UUID reconciliation passed. Detailed browser scenarios are deferred to Phase 9E. Scoped cleanup removed 24 fixture records and committed (exit 0). An independent dry run found zero across all ten scoped entities (exit 0). Both services were stopped before cleanup. Private evidence remains outside Git.
