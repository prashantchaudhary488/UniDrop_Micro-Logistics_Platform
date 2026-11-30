# Phase 11B — Cloud deployment configuration

Vercel serves the Vite SPA. The browser calls Render FastAPI directly over HTTPS. Render calls an independently approved synthetic-only Supabase project. The existing v1.1.0 release remains the rollback baseline. No production database URL or backup belongs in this deployment.

## Render dashboard

Choose Web Service, Docker, Free, repository root directory backend, Dockerfile ./Dockerfile, Docker build context ., Docker command blank, and health check /api/health. Disable automatic deployment until reviewed. The image runs one non-root Uvicorn worker on 0.0.0.0 and honors PORT (default 10000). Leave pre-deploy commands empty. The process starts only the API, with no migrations or worker invocation.

Set these runtime variables in Render:

| Name | Value |
|---|---|
| APP_ENV, DEBUG, AUTH_MODE | production, false, live |
| PICKUP_DISPATCH_ENABLED | false |
| OCR_SHARED_CONCURRENCY | 1 |
| CORS_ORIGINS | Exact Vercel HTTPS origin with no trailing slash |
| SUPABASE_URL | https://<approved-demo-project>.supabase.co |
| SUPABASE_PUBLISHABLE_KEY | Approved demo publishable key |
| SUPABASE_SECRET_KEY | Approved demo server-only secret key |
| OTP_PEPPER | Stable random value of at least 32 characters |
| PORT | Render injects this |
| OCR_LANGUAGE, TESSERACT_CMD | eng, optional /usr/bin/tesseract |
| SUPABASE_JWT_SECRET | Only for a confirmed legacy HS256 project; prefer compatible ES256/JWKS |

Keep all keys and the pepper out of frontend configuration and Docker builds. Leave LOCAL_JWT_SECRET unset. Existing role and ownership checks, JWT validation and database RLS remain in place. Demo sign-in stays unavailable in live mode. Independently verify target identity and absence of real records, including imports and Auth accounts, before approval. Disable public signups and distribute restricted synthetic accounts privately. Never import the original backup into the demo.

## Vercel dashboard

Set root frontend, framework Vite, Node.js 22.x, npm ci, npm run build and output dist. Set VITE_API_BASE_URL to https://<render-service>.onrender.com/api at build time. This is the only frontend setting required. The SPA rewrite preserves protected and nested-route refreshes. Validate the rewrite in the Vercel preview before promotion. API requests go directly to Render.

## Local Docker validation from repository root

    docker build -t unidrop-phase11b-local backend
    $pepper = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $id = docker run -d --network none --memory 512m --memory-swap 512m --cpus 0.1 -e PORT=11081 -e APP_ENV=production -e DEBUG=false -e AUTH_MODE=live -e SUPABASE_URL=https://synthetic-demo.supabase.co -e SUPABASE_PUBLISHABLE_KEY=synthetic-offline -e SUPABASE_SECRET_KEY=synthetic-offline -e OTP_PEPPER=$pepper -e PICKUP_DISPATCH_ENABLED=false -e OCR_SHARED_CONCURRENCY=1 unidrop-phase11b-local
    try {
      docker exec $id python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:11081/api/health').status)"
      Get-Content backend/tests/deployment_smoke.py -Raw | docker exec -i $id python -
    } finally {
      docker rm -f $id
    }

Allow the API to finish starting before running the probe. The container has no network route to Supabase. The health endpoint verifies process readiness; check live Auth and directory connectivity separately after approval. For build failures inspect wheel availability and pip check. For language failures check tesseract --list-langs. For browser failures inspect the base URL, HTTPS and exact CORS origin. Do not loosen CORS to debug.

## Cold start and rollback

Render Free can sleep after 15 minutes. Wake it by opening /api/health and waiting for healthy before signing in. Shared Axios requests have a 10-second timeout, and login has a 30-second client timeout. Slow OCR may still exceed the browser budget. Observe measured timings before adjusting any deadline. No automatic retries or wake-up UI were added.

Cloud OCR permits one parcel or timetable scan at a time and returns 429 when busy. Separate local capacities remain four and two by default. Abandoned HTTP requests retain the slot until OCR actually exits. The bounded parcel file read limits memory used by the handler after multipart parsing.

For rollback, revert Vercel and Render to their preceding known-good deployments, or take down the demo if this is its first release. Keep the GitHub release and database untouched. Disconnect the demo from the public frontend before investigating an identity or privacy issue.

Provider references: [Render Docker](https://render.com/docs/docker), [Render Free](https://render.com/docs/free), [Vercel Vite](https://vercel.com/docs/frameworks/frontend/vite), [Supabase project limits](https://supabase.com/docs/guides/platform/billing-on-supabase).

## Observed local results

Docker build and pip check passed. A network-isolated container using 512 MiB RAM, no swap and 0.1 CPU returned HTTP 200 on PORT=11081. Start through successful health probe took approximately 57 seconds, including Docker and polling overhead. The non-root smoke process verified Tesseract English data and exercised OpenCV, Pillow and PDFium.

| Synthetic sample | Processing time |
|---|---:|
| Parcel JPEG | 3.81 s |
| Parcel PNG | 3.59 s |
| Timetable PNG | 2.60 s |
| Selectable PDF | 5.40 s |
| Scanned PDF | 9.69 s |

Peak cgroup memory was 141848576 bytes (about 135 MiB), including the API and separate smoke process. This is one serial sample run, with no real upstream calls. It does not establish hosted throughput. The scanned PDF left little margin against the 10-second browser timeout. Test the end-to-end hosted request budget before opening scanner demonstrations broadly.

Backend 261 passed, frontend 17 passed, mocked Chromium 12 scenarios passed, and production build passed with the synthetic absolute API URL. Targeted admission coverage confirmed overlapping work is rejected, cancellation retains the slot until processing stops, and a timeout releases it. Exact CORS preflight and production mock denial passed locally. Provider preview routing, real cold starts and live authentication are Phase 11C checks.
