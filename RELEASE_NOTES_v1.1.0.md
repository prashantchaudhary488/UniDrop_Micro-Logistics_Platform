# UniDrop v1.1.0 — Operational enhancements

- Submit and manage expected parcels separately from received inventory. Hub intake can match an eligible declaration after confirmation.
- Track COD confirmations and receipt without charging customers, transferring funds or keeping a balance.
- Create and edit personal timetables. Local OCR and PDF extraction produce an editable preview for explicit merge or replacement. Ownership, overlap checks and stale revision detection protect writes.
- Reuse updated class schedules for pickup notification timing. WhatsApp remains simulated, and recurring workers remain disabled.

Phase 9E passed isolated live API and four-role browser verification, scoped cleanup and independent baseline comparison. Local validation included 253 backend tests, 11 frontend tests, 11 mocked Chromium scenarios and seven database race scenarios. The v1.1.0 candidate build produced a 269.78 kB main bundle (90.34 kB gzip). npm audit reported zero vulnerabilities at validation time.

OCR quality varies with document layout. Review extracted entries before saving. Physical camera, broader manual UI coverage and field accuracy were outside Phase 9E acceptance. The original database migration is complete. Hosted deployment and official publication remain pending. See [verification and limitations](docs/PHASE_9E_FINAL_INTEGRATION.md).

Sign-in now uses a 30-second client timeout and a 24-second server deadline for live login, with separate messages for invalid credentials, connectivity, timeout and service outages. Duplicate submissions are blocked and demo controls require explicit server confirmation. Focused verification passed 33 backend tests, 17 frontend tests and 12 mocked Chromium scenarios. The operator reported 23/23 live smoke checks passed on the corrected application. These covered health, login page, hidden demo controls and password hint, the v1.1 badge, all four role logins, role navigation, admin analytics, hub inventory, expected arrivals and COD, student parcels and timetable, runner batches, logout and unauthorized-route denial. The scanner interface opened. OCR import was covered by earlier Phase 9E testing. The original intermittent authentication cause remains unconfirmed.
