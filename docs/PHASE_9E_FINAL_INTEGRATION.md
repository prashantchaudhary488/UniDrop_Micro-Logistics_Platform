# Phase 9E — Final integration and security verification

Phase 9D and Phase 9E are closed. The operator confirmed integrated verification on the isolated testing database, authenticated browser route guards and successful fixture cleanup. The stable v1.0 release remains unchanged.

| Check | Result |
|---|---|
| Backend regression | 253 passed, exit 0. Compile, mock app initialization and pip dependency checks exited 0. |
| Frontend regression | 11 passed, exit 0. |
| Mocked Chromium | 10 routing checks and a scanner scenario passed, exit 0. The scanner check covers failed upload, editable review, invalid rows, cancellation, and explicit save confirmation. |
| npm audit and build | Both exited 0. Audit reported zero vulnerabilities. Vite transformed 2,303 modules. Main bundle 269.48 kB, 90.23 kB gzip. |
| Local PostgreSQL 17.12 | All 17 migrations applied in sequence to an empty application database in an isolated Supabase PostgreSQL container. |
| Restore rehearsal | Strict single-transaction restore succeeded, exit 0. The 1,056-entry archive passed readability and checksum checks. The snapshot preceded 9D, which was applied locally after restore. Phase 9A–D structural checks and Auth trigger dependency passed. Restored aggregate checks found 50 students, 150 schedule rows, four hostel blocks and zero Auth users. The disposable restore environment was removed. |
| Multi-session PostgreSQL | Seven local scenarios passed, exit 0. Covered duplicate expected-parcel receipt, concurrent COD payment and receipt, overlapping class creation, manual edits, manual edit versus import, and merge versus replace. The harness confirmed overlapping transactions and checked resulting state. Bounded lock rejection is distinct from a post-commit stale revision check. |

## Security and coverage

Review covered ownership, effective RPC grants and RLS, controlled timetable writes, audit rollback, upload limits and isolation of the PDF worker. Mocked browser coverage does not establish live role isolation, camera behavior, or mobile layout fidelity. The browser harness was updated to reflect current dashboard API contracts and assert that scanner drafts are submitted only after consent. No application code or migrations changed during this verification.

## Release checklist

- [x] Record operator-confirmed 9D commit, privilege checks and rollback-only verification.
- [x] Execute offline regression, local PostgreSQL races and actual restore rehearsal.
- [x] Complete integrated testing on the approved isolated project with fresh synthetic fixtures, including role isolation, notification timing, parcel pickup and hostel workflows.
- [x] Confirm authenticated browser navigation and scoped cleanup with an independent baseline comparison.
- [x] Record Phase 9E acceptance before Phase 9F.

The scanner requires local OCR and manual review for ambiguous layouts. Payment coordination does not process funds. WhatsApp stays mocked and workers remain disabled. No OCR accuracy percentage or public deployment is claimed. Private execution and backup details are kept outside published documentation.

### Isolated live structural preflight

The operator confirmed verified TLS and successful Phase 9A–9D structural, effective-grant and seed checks. The four SQL scripts ran in explicit read-only transactions and ended with rollback. The initial diagnostic reported the mode of its own implicit transaction. The launcher now probes within a fresh explicit read-only transaction. The operator subsequently completed provisioning, API and browser verification, and cleanup.

## Operator-confirmed live acceptance

Five synthetic accounts authenticated across the admin, hub staff, hostel runner and two distinct student identities. Integrated API checks passed for declaration ownership, normalization, validation, duplicate prevention, cancellation, confirmed receipt linkage and unmatched intake. COD ownership, separate pending inventory, concurrent confirmation and receipt passed. Student timetable ownership, image/PDF extraction, import consent and concurrent conflicts passed. Pickup readiness scheduling, history privacy, scoped mock dispatch, mixed OTP/QR redemption and replay rejection passed. Hostel request, assignment, dispatch, OTP delivery and replay rejection passed. Admin-only analytics and aggregate CSV privacy passed.

Live concurrent API requests validated expected outcomes for parcel receipt, COD, timetable import and mixed pickup redemption. The seven separate local PostgreSQL cases established actual lock overlap. Authenticated browser navigation and route denial passed for all four roles, and both loopback services stopped. Manual physical camera, full responsive layouts, all interactive paths and broader OCR layouts were outside the reported evidence and remain optional observations.

Cleanup preview ran in an enforced read-only transaction. Cleanup committed 52 explicit deletions, confirmed one pickup collection audit and credential invalidation, and independently matched the pre-fixture counts and row fingerprints. The private ledger retains the detailed counts and evidence. There are no remaining mandatory Phase 9E blockers. Production backup/rehearsal, migration approval and publication remain Phase 9F gates.

Three focused launcher tests, one mocked Edge check, local PostgreSQL cleanup, PowerShell syntax and the credential/exclusion scan of 164 publication paths passed.
