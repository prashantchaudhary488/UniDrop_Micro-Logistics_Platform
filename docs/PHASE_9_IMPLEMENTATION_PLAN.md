# UniDrop Phase 9 implementation plan

Phase 9.0 establishes the local development environment on feature/phase-9-operational-enhancements, based on v1.0.0 commit a5e82f3da6ced354420c61940b2363156a3aa675. Phase 9A is closed. Phase 9B development is closed after operator-confirmed PostgreSQL checks. Phase 9C development and database verification are complete. Phase 9D is implemented locally. Phases 9E and 9F remain proposals. The application version remains unchanged.

The current FastAPI parcel services and Supabase RPCs control parcel custody and audit records. Timetable availability reads class_schedules, and the existing OCR pipeline processes parcel labels. React provides role-gated views. Extend these boundaries in independent migrations and endpoints after approval.

## Isolated development database checklist

- After approval, provision a separate Supabase development project. Confirm its project ref before connecting or running migrations. Use synthetic users, timetables and parcel fixtures.
- Keep backend/.env and frontend/.env local and ignored. Start from the templates. Use only the new project's keys, generate a separate OTP pepper and keep server keys off the frontend. Keep the frontend API base /api for the dev proxy.
- Keep PICKUP_DISPATCH_ENABLED=false and no recurring workers running. Use live auth only with the isolated development project. Use mocked APIs for offline browser tests.
- Apply baseline migrations in order only after approval. Review new migrations and test ownership, grants and rollback on the isolated target before release.

## 9A — Expected parcel registration

- **Database:** Propose a separate expected_parcels table keyed to the student, with shopping platform, normalized tracking ID, expected date, prepaid/COD declaration, expected status and an optional link to an actual parcel. Define a uniqueness rule for active expectations and retain actual parcel duplicate constraints.
- **API and UI:** Add student create/list/cancel views and a hub matching panel in intake. Match through the existing actual registration boundary with atomic reconciliation where required.
- **Security and dependencies:** Derive student identity from the authenticated profile and restrict cross-student reads and matches to authorized staff. Reuse intake normalization and custody RPCs.
- **Acceptance:** Students cannot access another student's expectations. Concurrent duplicate declarations do not create duplicate active records. An expectation never creates actual custody, pickup eligibility or a lifecycle audit.

## 9B — Smart parcel payment management

- **Database:** Propose separate payment type (prepaid, COD, unknown), currency and validated COD amount, plus auditable pending, confirmed, failed and reattempt events.
- **API and UI:** Show payment status to the owner and a staff confirmation action based on courier confirmation. Queue immediate simulated payment request notices for eligible COD parcels, with idempotent retries.
- **Security and dependencies:** Reuse authorized parcel identity, audit and durable scheduling. Payment is direct between student and courier. No gateway, wallet, personal bank accounts or collection of funds. Simulate all payment flows in tests.
- **Acceptance:** Duplicate requests produce one notice per attempt. Only authorized staff can confirm payment. Payment state never grants parcel custody or bypasses verification.

## 9C — Manual timetable management

- **Database:** Review class_schedules and extend only where needed to store day, subject, start, end and classroom. Enforce consistent overlap checks and appropriate ownership policies.
- **API and UI:** Add student timetable create, add, edit and delete controls to the existing timetable view. Keep Asia/Kolkata handling and integrate saved schedules with notification availability.
- **Security and dependencies:** Resolve ownership server-side and make concurrent updates safe. Reuse current lecture validation and scheduler inputs.
- **Acceptance:** Invalid ranges and overlapping entries are rejected, cross-student edits fail and new schedules affect availability deterministically.

## 9D — AI timetable scanner

- **Database:** Reuse 9C persistence after student confirmation. Keep extraction drafts transient unless retention is separately approved.
- **API and UI:** Accept timetable images or PDFs, parse days, subjects and times, and present an editable preview. Save only through the authenticated 9C validation path after explicit confirmation.
- **Security and dependencies:** Reuse OCR preprocessing where appropriate. Review PDF rendering, upload validation, page and pixel limits, timeouts and temporary file cleanup.
- **Acceptance:** Invalid or uncertain entries are flagged, cancellation saves nothing and confirmed entries follow the same ownership and overlap rules as manual edits.

## 9E — Integration and security testing

- **Database/API/UI:** Plan migration order and rollback, verify RLS and RPC grants, and test all new endpoints and components alongside existing parcel, notification, pickup, hostel and admin workflows.
- **Security and dependencies:** Requires 9A–D and an approved isolated target. Use synthetic fixtures, concurrent operations where relevant and scoped cleanup.
- **Acceptance:** Backend, frontend, authorization and regression evidence are recorded accurately, with docs updated and unresolved findings listed.

## 9F — UniDrop v1.1.0 release

- **Database/API/UI:** Verify approved migrations, rollback readiness and release artifacts. Update API and operating docs, project report and presentation.
- **Security and dependencies:** Requires 9E sign-off. Review generated artifacts, credentials, test evidence and release notes before any publication.
- **Acceptance:** Version and release changes occur only after explicit approval, with final verification, sanitized GitHub release preparation and documented remaining limitations.

Phase 9A is closed with detailed browser coverage deferred to Phase 9E. See [closure evidence](PHASE_9A_EXPECTED_PARCELS.md).

See [Phase 9B payment coordination](PHASE_9B_PAYMENTS.md).

See [Phase 9C timetable management](PHASE_9C_TIMETABLE.md). Phase 9B multi-session concurrency and detailed browser checks remain in Phase 9E.

See [Phase 9D timetable scanning and import](PHASE_9D_AI_TIMETABLE_SCANNER.md). Phase 9C browser, two-session concurrency and backup restore rehearsal remain in Phase 9E.

Phase 9D is closed. Phase 9E is accepted. Integration and cleanup evidence is recorded in [Phase 9E final integration](PHASE_9E_FINAL_INTEGRATION.md). UniDrop v1.1.0 release approval remains pending.
