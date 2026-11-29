# Phase 9F — UniDrop v1.1.0 release preparation

Phase 9E is accepted. The [integration report](PHASE_9E_FINAL_INTEGRATION.md) documents live API and browser evidence, verification limits and cleanup. The v1.0.0 release remains stable. v1.1.0 is a release candidate; the original database migration is complete. The final database archive passed integrity and independent checksum checks. Publication remains open.

## Release gates

1. Pause production writers for the maintenance window. Confirm the original target from its dashboard, then capture a read-only baseline and a new full custom archive. Store the archive, checksums and evidence outside the checkout.
2. Independently restore that archive to disposable Supabase PostgreSQL and rehearse only pending Phase 9 migrations in order. Check baseline data fingerprints, constraints, RLS and RPC grants. The Phase 9E testing restore does not satisfy this original-database gate.
3. With separate approval, apply verified pending migrations on the original target. Stop on errors, record committed identifiers and reconcile partial execution from a read-only check before resuming.
4. Verify the original application using the [deployment checklist](DEPLOYMENT_AND_SETUP.md) and capture a separately named verified v1.1.0 database archive. Keep workers disabled and keep payment handling outside UniDrop.
5. Obtain separate GitHub publication approval. Review the release diff and secret scan, stage explicit reviewed paths, and commit with chore: prepare UniDrop v1.1.0 release. Push the feature branch through the normal review process, merge into main, then create an annotated v1.1.0 tag on the verified merge commit. Publish a release using RELEASE_NOTES_v1.1.0.md with no private assets. Create a clean source ZIP using git archive on that verified tag and inspect its names before distribution.

Private deployment commands are held in the Git-ignored operations guide. For any interrupted migration, preserve the original backup, inspect actual database state and obtain a recovery decision. Restoration onto the existing production database requires separate approval.

## Candidate validation

The production frontend build exited 0 with a 269.48 kB main bundle and 90.24 kB gzip. The original-target classifier rejected an unexpected host and a partial schema. Disposable PostgreSQL validated the new release launcher's preflight, post-migration assertions and preservation of baseline row fingerprints. That local work used synthetic data.

The verified original archive subsequently restored successfully into disposable Supabase PostgreSQL 17.12. All five Phase 9 migrations committed locally, post-migration permissions and structure passed, and existing data fingerprints matched. The archive was preserved and the disposable environment removed. The operator subsequently confirmed all five original migrations committed, the structural and effective permission checks passed, and existing data fingerprints still matched.

The operator reported successful login after intermittent failures. The corrected release checkout passed 33 focused backend tests, 17 frontend tests, and 12 mocked Chromium scenarios, including live/demo login rendering and duplicate submission prevention. The fresh production build exited 0 with a 269.78 kB main bundle (90.34 kB gzip). The original intermittent failure cause remains unconfirmed. The operator reported 23/23 live smoke checks passed on the corrected application. These covered health, login page, hidden demo controls and password hint, the v1.1 badge, all four role logins, role navigation, admin analytics, hub inventory, expected arrivals and COD, student parcels and timetable, runner batches, logout and unauthorized-route denial. The scanner interface opened. OCR import was covered by earlier Phase 9E testing. The original intermittent authentication cause remains unconfirmed.
