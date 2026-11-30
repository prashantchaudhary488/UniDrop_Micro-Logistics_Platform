# UniDrop

**Campus parcel management and micro-logistics for GLA University, Mathura**

![Release](https://img.shields.io/badge/release-v1.0.0-1464a0)
![Frontend](https://img.shields.io/badge/frontend-React%20%2B%20Vite-087ea4)
![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python-087f75)
![Database](https://img.shields.io/badge/database-Supabase%20PostgreSQL-18794e)

GLA University Mini Project · Team 116 · December 2026

## Overview

Campus parcel intake requires staff to match labels to students, track custody and verify who collects each parcel. UniDrop centralizes intake at the hub and gives students a single place to track parcels and request eligible hostel delivery.

- Review Tesseract OCR results and confirm the student match before parcel registration.
- Track parcel status and shelf assignment, with atomic lifecycle changes and audit records.
- Schedule pickup alerts around class timetables. WhatsApp dispatch is simulated.
- Verify hub pickup with short-lived, single-use OTP or opaque QR credentials.
- Group hostel requests into batches, assign runners and verify handover with a separate OTP.
- Review admin analytics, aggregate CSV exports and directory records.

The v1.1.0 candidate adds student expected-parcel declarations, COD coordination without money custody, and manual or image/PDF-assisted timetables. Students review extraction and confirm atomic merge or replacement. Stale edits and overlaps are rejected, and pickup scheduling uses the updated timetable. See the [release notes](RELEASE_NOTES_v1.1.0.md), [verification](docs/PHASE_9E_FINAL_INTEGRATION.md) and [deployment guide](docs/DEPLOYMENT_AND_SETUP.md).

## Architecture

```mermaid
flowchart LR
    Browser["React / Vite / Tailwind"] -->|HTTPS JSON and label uploads| API["FastAPI"]
    API -->|JWT and account lookup| Auth["Supabase Auth"]
    API --> OCR["Tesseract + OpenCV"]
    API -->|REST and transactional RPCs| DB["Supabase PostgreSQL + RLS"]
    DB --> Jobs["Durable notification jobs"]
    Jobs -.-> Mock["Mock dispatch worker · disabled"]
```

### Parcel workflow

```mermaid
flowchart LR
    Intake["OCR review or manual intake"] --> Verified["Verified parcel"]
    Verified --> Ready["Ready for pickup"]
    Ready -->|Hub OTP or QR| Collected["Collected"]
    Ready -->|Student request, batch and dispatch| Hostel["Hostel dispatch"]
    Hostel -->|Runner verifies OTP| Delivered["Delivered"]
    Hostel -->|Failed delivery| Exception["Exception"]
    Exception -->|Hub confirms return| Ready
```

### Roles

| Role | Main tasks |
| --- | --- |
| Student | Track owned parcels, request or cancel hostel delivery, and obtain eligible pickup credentials. |
| Hub staff | Register parcels, manage shelves, verify pickup, and prepare or dispatch hostel batches. |
| Hostel runner | View assigned deliveries, verify handover and record failed delivery. |
| Admin | Manage parcel operations, review analytics and CSV reports, and maintain supported directory fields. |

### Stack and layout

| Layer | Technology |
| --- | --- |
| UI | React, Vite, Tailwind CSS, React Router, Recharts |
| API and OCR | Python 3.13.7, FastAPI, Uvicorn, OpenCV, Tesseract |
| Database and identity | Supabase PostgreSQL, Supabase Auth, row-level security |

```text
backend/            FastAPI app, tests and synthetic development fixtures
frontend/           React app and frontend tests
supabase/migrations/ Ordered PostgreSQL migrations
docs/               Project documentation and screenshot capture guide
deployment/         Nginx and systemd examples
```

## Live cloud demo

[Open UniDrop](https://unidropcampus.vercel.app) ? [Backend health](https://unidrop-api.onrender.com/api/health)

Vercel Hobby serves the React/Vite frontend. The browser calls the FastAPI Docker service on Render Free over HTTPS. The backend uses an isolated synthetic-only Supabase project for PostgreSQL and Auth. Approved demo accounts are distributed privately. The deployed application is v1.1.0, built from commit e6f032f348ff4c568043633703cef8cebf8de265 on the deployment branch.

For hosting settings, credentials handling, verification and rollback, see [Phase 11 deployment](docs/PHASE_11C_RENDER_DEPLOYMENT.md#phase-11g-deployment-closure) and the [Docker and Vercel setup](docs/PHASE_11B_DEPLOYMENT_CONFIGURATION.md). Render Free sleeps after inactivity and its first response can take about a minute. Open the health endpoint and wait for healthy before retrying sign-in or OCR. Supabase Free can pause after low activity. Hosting depends on provider free-tier eligibility and quotas.

## Windows setup

Install Python 3.13.7, Node.js 22 with npm, and Tesseract with English language data. Add Tesseract to PATH or configure TESSERACT_CMD. Install additional language data before changing OCR_LANGUAGE.

From the project root:

```powershell
Set-Location .\backend
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env -ErrorAction Stop }
```

Create a separate development Supabase project and confirm its identity before applying [migrations](supabase/migrations/) in filename order to the empty development database. The seed migration supplies synthetic directory and timetable data. Create private synthetic Auth accounts in that project, assign their roles in user_profiles, and link the student profile through students.user_id. Keep demonstration credentials private.

In backend/.env set AUTH_MODE=live, the development SUPABASE_URL and matching publishable and secret keys, a private OTP_PEPPER of at least 32 characters, and PICKUP_DISPATCH_ENABLED=false. Allow the local frontend origin in CORS_ORIGINS. Keep server keys out of frontend variables. Start from backend:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal from the project root:

```powershell
Set-Location .\frontend
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env -ErrorAction Stop }
npm.cmd ci
npm.cmd run dev
```

Keep VITE_API_BASE_URL=/api for the Vite proxy. Open [UniDrop](http://localhost:5173), [Swagger](http://127.0.0.1:8000/docs), [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) or [API health](http://127.0.0.1:8000/api/health). Create either .env only if absent.

## Verification

From backend run the first two commands. From frontend run the last two.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\python.exe .\verify_ocr_pipeline.py
npm.cmd test
npm.cmd run build
```

| Previously documented v1.0.0 verification | Result |
| --- | --- |
| Backend tests | 224 passed |
| Frontend tests | 9 passed |
| Synthetic OCR checks | 3/3 passed |
| Role-based API checks | 4/4 passed |
| Final UI render checks | 6/6 passed |
| Production build | Passed |
| Isolated database restore rehearsal | Passed |
| Original Phase 8 post-migration schema checks | 4/4 passed |

For v1.0.0, the main JavaScript bundle was 269.43 kB (90.22 kB gzip) after upgrading React Router to 7.18.7, about 67.18% smaller than the 820.97 kB pre-optimization baseline.

The v1.1.0 release candidate build passed at 269.48 kB (90.24 kB gzip). Phase 9E verified 253 backend and 11 frontend tests, isolated live workflows and cleanup. See [Phase 9E evidence](docs/PHASE_9E_FINAL_INTEGRATION.md).

The Router security update passed a fresh npm ci, npm audit (zero reported vulnerabilities), all nine frontend tests, ten mocked-auth Chromium routing checks and the production build. The table above records earlier release evidence.

To repeat the routing checks, build the frontend, set BROWSER_BIN to a Chromium executable, then run node scripts/test-routing.mjs from frontend. The test serves the build and mocked APIs on loopback without a Supabase connection.

## Screenshots

Screenshots are pending. Use the [synthetic-data capture checklist](docs/screenshots/README.md).

## Security and limitations

Supabase Auth, server-side role and ownership checks, RLS and restricted RPC grants protect parcel operations. Pickup credentials expire and are invalidated on collection. See [Security](SECURITY.md).

The local release and hosted synthetic demo were verified at the coverage documented above. WhatsApp dispatch is simulated and workers remain disabled. OCR requires Tesseract and language packs. Field OCR accuracy and courier waiting times remain unmeasured. Future work includes hosted deployment verification, real notification integration, stronger browser session storage and field measurement.

## Documentation and credits

- [v1.1.0 candidate release notes](RELEASE_NOTES_v1.1.0.md)
- [v1.0.0 stable release notes](RELEASE_NOTES_v1.0.0.md)
- [User guide](docs/USER_GUIDE.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

Team 116: Prashant Chaudhary, Raju Singh and Rahul Kumar Rai. Student mentor: Samarth Verma.
