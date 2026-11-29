# Deployment and setup

Follow the [README](../README.md) for local dependencies and environment templates. Keep all database service credentials on the backend. Set the production frontend API origin and restrict backend CORS to the intended site origin. Use TLS at the reverse proxy and database boundary. Build the Vite frontend with the checked-in lockfile. Start FastAPI with the reviewed production settings, local Tesseract and English language data, and the PDF renderer declared in backend requirements. Keep recurring pickup dispatch disabled.

## v1.1.0 migration order

These migrations are already applied to the original and isolated testing databases. For a fresh installation, apply the entire migration chain in order. The five v1.1.0 additions are listed below.

1. 20261127000001_expected_parcels.sql
2. 20261127000002_cod_coordination.sql
3. 20261127000003_student_timetable.sql
4. 20261127000004_student_timetable_write_grants.sql
5. 20261127000005_timetable_import.sql

## Post-migration verification

- Build the frontend, start application services and verify backend health and live Supabase connectivity.
- Use existing authorized accounts to confirm login and navigation. Inspect existing expected parcels, COD states, schedules, notification history, pickup and hostel views, and admin analytics/CSV without recording personal details.
- Confirm scanner extraction preview using a synthetic document. Save/import, payment-state changes, pickup redemption and hostel handover require separate approval and a scoped cleanup plan if tested on production.
- Confirm notification dispatch workers remain disabled and external payments and messaging are unused.

Original-database migration and post-migration database checks passed. The final post-migration backup passed archive readability and independent checksum checks. The operator confirmed 23/23 original application smoke checks passed. Hosted deployment and public release remain open.
