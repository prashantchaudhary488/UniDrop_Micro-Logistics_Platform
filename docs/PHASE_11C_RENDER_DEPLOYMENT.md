# Phase 11C — Secure Render backend deployment

The deployment is live on feature/phase-11-cloud-deployment. See the Phase 11G closure below for final evidence and PHASE_11B_DEPLOYMENT_CONFIGURATION.md for local Docker evidence.

## OCR and wake-up behavior

Parcel upload allows 60 seconds for upload, the default 30-second Tesseract deadline, processing and directory lookup. Timetable upload allows 135 seconds for upload, the 15-second PDF worker and up to three 30-second Tesseract runs. Server limits, admission control, the 10-second normal API budget and the 30-second login budget are unchanged. No automatic retries. A mandatory preflight would add a round trip to warm requests. After idle, open /api/health directly and wait for healthy JSON before retrying login or OCR. Health only verifies the process.

## Testing project gate

After explicit read-only authorization, confirm the isolated project's dashboard identity and verified CA. Run the ignored phase11c_demo_baseline.ps1 with PGSSLROOTCERT set to that CA. It compares read-only fingerprints for 16 application and four Auth relations with the Phase 9E cleanup snapshot over the pinned testing pooler. A match establishes continuity. Independently confirm synthetic provenance and absence of real information, including Auth and storage. Check active consumers, integrations, webhooks and scheduled jobs in the dashboard. Reconcile the 17 migration files with prior execution records and effective schema, RLS and grant evidence. The earlier Phase 9E preflight checks the Phase 9 additions. Manual SQL runs may lack a migration ledger. Confirm ES256/JWKS or the supported legacy HS256 signing path. Pause on unidentified rows or consumers. Obtain separate approval before attaching Render or changing signup settings.

## Render operator setup after approval

Approve the reviewed diff before commit/push. Keep main and release tags unchanged. In Render select New Web Service from the existing GitHub repository, branch feature/phase-11-cloud-deployment. Name it unidrop-api or an available equivalent. Choose Docker, root backend, Dockerfile ./Dockerfile, context ., Free and Singapore if offered and suitable. Set /api/health, auto-deploy off, and leave Docker and pre-deploy commands blank. Confirm actual dashboard selections before submission. The image starts one worker on the injected PORT. Stop if Free is unavailable.

Set APP_ENV=production, DEBUG=false, AUTH_MODE=live, APP_VERSION=1.1.0, PICKUP_DISPATCH_ENABLED=false, OCR_SHARED_CONCURRENCY=1, and CORS_ORIGINS=https://frontend-not-configured.invalid. Keep LOCAL_JWT_SECRET unset. Enter only the approved demo SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY and SUPABASE_SECRET_KEY privately. SUPABASE_JWT_SECRET is for the legacy signing path only. Generate a stable OTP_PEPPER without printing it. For example, PowerShell 7 can pipe [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)) to Set-Clipboard. Paste directly into the private field, save in an approved private secret store and clear the clipboard.

## Hosted verification and rollback

Record actual HTTPS URL, commit, time from wake to healthy JSON, sanitized logs and available RAM/CPU. Check version 1.1.0, live database connectivity, missing/invalid JWT returning 401, demo login returning 403, role restrictions, dispatch disabled and the approved demo target. Use approved synthetic accounts for OCR and record scanned-PDF timing. Keep raw API responses and credentials private. Suspend on an identity/privacy failure. Roll back to the previous verified deploy when available; otherwise suspend. Leave the database untouched.

After separate Vercel approval, choose frontend root, Node 22, npm ci, npm run build and dist. Set VITE_API_BASE_URL to the verified Render origin plus /api, set exact Vercel CORS origin in Render and test protected deep links and role navigation.

See [Render Docker](https://render.com/docs/docker), [monorepo paths](https://render.com/docs/monorepo-support), [compute plans](https://render.com/docs/compute-plans) and [regions](https://render.com/docs/regions).

## Hosted checkpoint

The operator confirmed Render service unidrop-api is Live on commit e6f032f348ff4c568043633703cef8cebf8de265, Free in Singapore, one worker on port 10000, and deployment duration 75 seconds. Public HTTPS health independently returned 200, healthy, v1.1.0 and production. Initial response was 357 ms. Three warm responses were 218, 120 and 120 ms. The initial sample did not establish a cold start.

Independent checks passed for missing and invalid JWT (401), demo sign-in (403), configured temporary CORS origin (200 with matching allow-origin), and unapproved origin (400 with no allow-origin). The authenticated REST gateway probe reported live connectivity to UniDrop-Testing. User-level Auth and role checks require approved synthetic credentials.

From the review checkout, run the Git-ignored helper with existing approved accounts. It prompts privately, never stores tokens, uploads synthetic OCR inputs and excludes persist operations. Normal Supabase sign-in creates Auth session records.

    & .\backend\.venv\Scripts\python.exe .\docs\private-verification\phase11c_hosted_smoke.py

The helper reports statuses and durations only. After 16 minutes without traffic, use the separate cold observation and corroborate wake-up in Render Events:

    & .\backend\.venv\Scripts\python.exe .\docs\private-verification\phase11c_hosted_smoke.py --after-idle

Pending: approved account role and OCR tests, natural cold-start evidence, and Render dashboard confirmation of disabled dispatch, sanitized logs and available CPU/RAM metrics. Phase 11D remains pending.

## Phase 11F verification checkpoint

Operator-confirmed deployment: Vercel Hobby at https://unidropcampus.vercel.app (Node 22.x), Render Free at https://unidrop-api.onrender.com, deployment branch feature/phase-11-cloud-deployment and source commit e6f032f348ff4c568043633703cef8cebf8de265. Render redeployed in 20.5 seconds. The operator confirmed the production startup log lists the exact Vercel origin. Existing target isolation and prior local verification evidence were reused.

Independent results: Render health returned HTTP 200, healthy, version 1.1.0, production, with the exact Vercel CORS origin. The browser rendered the frontend but its health button did not confirm connectivity. The served JS bundle lacked the intended Render API URL. Vercel returned HTTP 200 for direct requests to /login, /admin/analytics and /hostel/dropoff. Interactive route guards and refresh still need confirmation.

Fix the Vercel Production build variable VITE_API_BASE_URL to https://unidrop-api.onrender.com/api and redeploy the verified feature-branch commit. Check the active production alias and deployment source. No source change is needed. Once the browser health button passes, run the existing private hosted smoke helper once with approved synthetic accounts for role guards, OCR and overlap. Verify the four actual browser dashboards with those accounts, and confirm PICKUP_DISPATCH_ENABLED=false plus sanitized logs and available CPU/RAM in Render. Record only non-sensitive summaries. Cold-start measurement was deferred rather than forcing inactivity. Render Free can sleep after idle and the first request can take about a minute. Phase 11F and Phase 11G closure remain pending.

### Vercel API configuration resolved

After the operator redeployed commit e6f032f348ff4c568043633703cef8cebf8de265 with the corrected production variable, the served bundle index-ByO6U03e.js contained https://unidrop-api.onrender.com/api. A real Edge browser on the production frontend origin fetched Render health with HTTP 200 and version 1.1.0. Direct browser navigation to admin analytics and hostel dropoff redirected unauthenticated users to login. Direct login navigation and reload passed. The automated landing-page health button probe could not locate the expected selector on the redeployed frontend; browser transport was verified directly from the production origin.

Remaining gates are authenticated browser dashboards, the existing hosted role/OCR/concurrency helper, and private dashboard confirmation of disabled dispatch and available metrics/logs. Phase 11G follows those results.

### Confirmed hosted role mismatch and one-run recovery

The operator confirmed that the existing test login returned the same ID from sign-in and /auth/me, and that both responses and the database identified its authoritative role as student. Keep that account and its role unchanged.

From a fresh PowerShell window in the review checkout, set PGSSLROOTCERT to the verified testing CA and BROWSER_BIN to the full Edge or Chromium executable path. Then run:

    & .\docs\private-verification\phase11f_verify.ps1

Use the testing PostgreSQL password only at psql prompts and the testing service key only at the hidden provisioning prompt. Confirm the exact testing project reference and the helper's fixture creation phrase. The launcher reuses the previously verified five-account fixture set: four roles and a second distinct student mapping. It passes the DPAPI-protected credentials in memory, runs hosted API and four-role browser checks, exercises five synthetic OCR formats and shared contention, then cleans up only the fresh fixture manifest. Cleanup commits only if the pre-fixture fingerprints match within its transaction, and a separate read confirms baseline recovery. Auth provider operational logs are outside the application cleanup scope.

If the command stops, retain the ignored phase11f-active evidence and reconcile before retrying. No redeployment is needed. Phase 11G remains pending actual hosted results and cleanup.


## Phase 11G deployment closure

The live synthetic demo passed the Phase 11F essential checks. Phase 11G records the completed deployment and remaining operational observations. Stable v1.0.0 and v1.1.0 release tags remain unchanged.

| Component | Deployed configuration |
|---|---|
| Frontend | [UniDrop](https://unidropcampus.vercel.app), Vercel Hobby, Node 22.x, root frontend, Vite, npm ci, npm run build, output dist |
| Backend | [Render health](https://unidrop-api.onrender.com/api/health), Render Free, Docker, Singapore, root backend, Dockerfile ./Dockerfile, context ., one worker, injected PORT 10000, auto-deploy off |
| Source | feature/phase-11-cloud-deployment, e6f032f348ff4c568043633703cef8cebf8de265, application v1.1.0 |
| Database and Auth | Isolated UniDrop-Testing with synthetic records and approved consumers. The original database stays outside the demo. |
| Browser API | VITE_API_BASE_URL=https://unidrop-api.onrender.com/api. Render CORS_ORIGINS=https://unidropcampus.vercel.app. |
| Runtime | APP_ENV=production, APP_VERSION=1.1.0, DEBUG=false, AUTH_MODE=live, OCR_SHARED_CONCURRENCY=1, PICKUP_DISPATCH_ENABLED=false as the intended setting |
| Backend secrets | SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY and OTP_PEPPER are configured privately on Render, alongside the testing SUPABASE_URL. LOCAL_JWT_SECRET stays unset. |

### Verification evidence

Independent checks in this project verified the production bundle's Render API URL, browser cross-origin health HTTP 200, unauthenticated redirects from nested admin and runner routes, and direct login navigation and reload. Render returned healthy v1.1.0 with the exact Vercel CORS origin. Earlier hosted checks returned 401 for missing/invalid JWTs, 403 for demo login and live REST connectivity to the testing project. Earlier warm responses were 120?218 ms. The operator reported a 75-second initial deploy and 20.5-second redeploy. Neither duration measures wake-up after idle.

The operator ran the consolidated hosted launcher and confirmed all four roles signed in with HTTP 200, all authoritative identities and roles matched, unauthorized admin access returned 403, and the four hosted browser dashboards and role guards passed.

| Operator-verified hosted sample | HTTP | Elapsed |
|---|---|---|
| Parcel JPEG OCR | 200 | 3.80 s |
| Parcel PNG OCR | 200 | 2.61 s |
| Timetable PNG OCR | 200 | 1.97 s |
| Selectable PDF extraction | 200 | 3.68 s |
| Scanned PDF extraction | 200 | 5.22 s |

Concurrent parcel and timetable requests produced HTTP 429 during contention. Subsequent OCR succeeded, confirming slot reuse. Scoped cleanup committed and an independent comparison matched pre-fixture counts and fingerprints. Final launcher output was PASS: hosted verification and fixture cleanup.

The authenticated dashboard checks supersede the earlier role-mapping blocker. The landing-page health button itself was not independently verified. Natural cold-start timing was deferred. Render's current dispatch flag, sanitized logs and CPU/RAM measurements remain dashboard-only confirmations without new evidence. The worker was not started by the deployment command. Notifications remain simulated. Scanned timetables can require correction, and COD does not process funds.

### Redeployment and rollback

Use Vercel Deployments to redeploy the verified source commit with the production API URL. Confirm the production alias points to that deployment. Use Render Manual Deploy to redeploy the verified backend commit with its existing testing-only runtime variables. When the frontend domain changes, update Render to the new exact HTTPS origin and apply the configuration. Check the browser health request after a deployment. Leave unrelated Git refs and migrations untouched.

To roll back, select a previous verified Vercel deployment and Render deployment, then confirm the production alias, API URL and matching CORS origin. If neither provider has a verified deployment to restore, suspend Render and remove public access to the demo while investigating. Preserve the database and credentials. Free-tier cold starts, quotas and possible pauses make this suitable for a low-traffic demo.

### Publish documentation after approval

Stage only README.md and this runbook. Review the staged file list, run git diff --cached --check and repeat the private publication inventory scan before committing. Use the message docs: close Phase 11 cloud deployment. Push only feature/phase-11-cloud-deployment and verify its remote hash. Open a pull request into main titled Phase 11 cloud deployment and link this evidence. Treat merging and redeploying as separate actions. Keep private verification scripts, manifests, actual environment files, credentials and backups out of the pull request.
