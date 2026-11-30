# Phase 11C — Secure Render backend deployment

Branch feature/phase-11-cloud-deployment. Commit, push, target approval, hosted URL and hosted results are pending. See PHASE_11B_DEPLOYMENT_CONFIGURATION.md for local Docker evidence.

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
