# Phase 9D — Timetable scanning and import

Install the backend dependencies from requirements.txt and keep Tesseract and its language data available. The new pypdfium2 dependency reads selectable text and renders scanned PDFs locally. Users upload JPEG, PNG or PDF through My Timetable, review the extracted rows and explicitly confirm merge or replace.

## API

All endpoints require the authenticated, linked student.

- POST /api/v1/students/me/schedule/scan accepts a multipart file and returns editable entries, review status and field warnings. It never persists a schedule.
- GET /api/v1/students/me/schedule/import returns the current active class count and an opaque revision for review.
- POST /api/v1/students/me/schedule/import accepts mode, revision, confirmed=true and one to 100 classes matching the manual class input fields. It returns added, skipped and replaced counts. Merge skips exact duplicates and rejects other overlaps. Replace affects active classes only. Stale revisions and overlaps return 409.

Migration 20261127000005_timetable_import.sql installs a service-only RPC using the same ownership and validation used by manual entry. A bounded table lock serializes a bulk write against manual edits and competing imports. The existing exclusion constraint rejects overlaps; half-open intervals allow adjacency. Failed replacements restore the prior timetable. Pending pickup jobs use the updated timetable, and already scheduled pickup jobs are rechecked at dispatch. COD requests are independent.

## Limits and OCR review

Upload limit is 5 MiB. Images must be static with at most four million pixels. PDFs allow three pages, bounded page dimensions and rendered sizes, a 15-second PDF worker deadline, and per-image Tesseract timeouts. Two scans can process per backend process. The PDF worker receives input over stdin and runs without app settings or credentials. Tesseract uses temporary input that is cleaned up. No uploaded files are retained or sent to external services.

Common supported layouts include ruled grids in both orientations, delimiter-separated grids and weekday lists with explicit times. Semicolon-separated classroom and faculty metadata is optional. Merged, borderless, rotated or ambiguous timetables may require manual additions or corrections. No accuracy percentage is claimed. See [PDFium API](https://pypdfium2.readthedocs.io/en/stable/python_api.html).

Phase 9D is closed. On the isolated testing database, the migration committed and structural, effective-grant, and rollback-only functional checks passed. The repeated functional run exercised the same scenarios. See [Phase 9E](PHASE_9E_FINAL_INTEGRATION.md) for the restore rehearsal and remaining integrated live and browser checks.
