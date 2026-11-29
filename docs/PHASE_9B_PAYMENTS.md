# Phase 9B — Payment coordination

The additive migration 20261127000002_cod_coordination.sql adds an optional payment classification to actual parcels, a separate COD arrival table and an event log. Legacy parcels remain unclassified. COD money uses numeric(12,2) INR. The expected declaration amount is captured for review. Staff verify payment with the courier and explicitly confirm physical receipt as two separate actions.

## Workflow and API

- Staff use the existing scan flow or an exact roll-number lookup to resolve the recipient, tracking and actual payment type. Prepaid registration keeps existing atomic intake and optional expected matching. Staff must resolve unknown payment before completing the UI flow.
- GET /api/v1/payments/staff/recipient returns only the exact recipient match. POST /api/v1/payments/staff creates a separate pending arrival and an immediate in-app payment request. No actual parcel exists yet.
- GET /api/v1/payments/my lists owned requests and history. GET /api/v1/payments/staff lists operational requests. Both support tracking, status and pagination.
- POST /api/v1/payments/staff/{id} accepts confirm, fail, cancel, reattempt and receive. Pending can be confirmed, failed or cancelled. Failed can be reattempted or cancelled. Confirmed can be received or cancelled. Received and cancelled are terminal. Amount differences require staff review. Courier references are optional and API-only. Students cannot report payment in this cut.
- GET /api/v1/payments/metrics provides admin-only counts, confirmed COD value and average confirmation time. Value belongs to courier payments, never UniDrop revenue.

## Security and limitations

Database functions resolve roles and ownership, lock receipt rows and reuse the existing parcel registration and audit RPCs. Active tracking is unique and pending, failed or confirmed COD arrivals block ordinary intake. The same transaction records receipt, any expected linkage and audit events. Direct clients have no grants on the payment tables. Existing callers that omit payment type retain legacy eligibility, subject to the pending COD guard.

COD requests are visible in the student dashboard as soon as recorded and can be refreshed on demand. The request and reattempt events serve as the durable simulated notice history. The existing pickup notification schema requires an actual parcel, so COD requests remain separate and do not dispatch through that worker. No background polling, external messages, payment links, payment gateway or custody of money are implemented.

After approval, verify the testing project and apply only the additive migration. Test effective grants, concurrent confirmation and duplicate receipt using independent sessions, and confirm one actual parcel and one received event. Force COD audit failure in a rollback-only synthetic transaction and verify that both expected linkage and actual receipt roll back. Detailed browser coverage is deferred to Phase 9E.

## Development milestone closure

The operator confirmed the testing preflight, Phase 9A structure, Phase 9B absence and seed baseline, fresh backup and archive readability, and Phase 9B migration COMMIT. PostgreSQL reported PASS for COD effective grants, authorization, state transitions, custody, linkage, forced rollback and audits, followed by ROLLBACK for synthetic test data. Previously recorded checks were 36 backend tests, 9 frontend tests, production build and diff check. No persistent race fixtures were created. Multi-session concurrency and detailed browser checks remain release requirements for Phase 9E.
