# UniDrop v1.0.0 — Campus Parcel Management

UniDrop provides student, hub staff, hostel runner and admin dashboards. It includes OCR-assisted registration, atomic parcel registration and status transitions with audit records, student tracking, timetable-aware simulated notifications and single-use OTP/QR hub pickup. Hostel operations support requests, batching, runner assignment, OTP handover and returns. Admins can review analytics and export aggregate CSVs.

Supabase Auth, server-side ownership and role checks, RLS and restricted RPC grants protect operations.

Previously verified: 224 backend tests, 9 frontend tests, 3/3 synthetic OCR checks, 4/4 role-based API checks, 6/6 final UI render checks, production build, isolated restore and 4/4 original post-migration schema checks. The main JavaScript bundle is 269.43 kB (90.22 kB gzip) after upgrading React Router to 7.18.7, about 67.18% smaller than the 820.97 kB pre-optimization baseline. The security update passed npm audit, nine frontend tests, ten mocked-auth Chromium routing checks and the production build.

Public hosting remains unverified. WhatsApp dispatch is simulated and notification workers remain disabled. OCR requires Tesseract and installed language data. Field OCR accuracy and courier waiting times are unmeasured.
