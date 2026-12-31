# Phase 6 — isolated integration and verification
No new Supabase project was created; only the production project is connected. The EIB GitHub PR contains a disposable PostgreSQL 17 CI harness with synthetic accounts only. It does not connect to Supabase, write to the existing Question Bank or run the Question Factory generation workflow.

## Authenticated dashboard connection
The existing offline report dashboard stays unchanged. Its authenticated companion is `eib/admin/release-client.mjs`. Mount in a **staging** admin portal with its authenticated staging Supabase JS client:
```js
import { mountReleasePanel } from './release-client.mjs';
mountReleasePanel(document.getElementById('eib-release-panel'), stagingSupabase);
```
The host must supply the authentic client (never a service-role key); the module refreshes authorization on every call and invokes only the fixed `eib-admin-staging` function. Review/approve/revoke are explicit private decisions; server-side gates remain authoritative. CORS matches the configured HTTPS staging origin, never wildcard. The module is not currently mounted in the deployed portal. Actual browser/Edge runtime integration requires staging.

## Eligibility
The live schema was inspected read-only. Existing RPCs are authoritative:
- `examhub_subscription_status`: effective plan, current live-paid expiry, can_pyq/can_airx, legacy review.
- `examhub_student_session_status`: device/current session, registration and active student.
- `airx_student_list`: exam can_start, start/end, submission state. No call to mutating airx_student_open.
The eligibility handler uses the student's JWT, the publishable key, verified identity and these RPCs only. No service-role key, no question text, no answer, no session creation or AIR-X attempt; it returns eligibility only. Current valid Premium expiry and a current paid session are required. Legacy Premium without an explicit current expiry (including pending review) is conservatively denied pending approved policy. All failures are closed. AIR-X additionally requires exactly one eligible announced exam, within its current window and not submitted. Each later actual content request must repeat authoritative checks within the delivery transaction (eligibility is not a transferable authorization). Existing subscription and exam rules are not modified.

## Deployment gates
Run CI; then isolated Supabase staging, with two distinct trusted admin identities (source clearance and academic review evidence are not automated). Copy entrypoints and dependencies to separate staging Edge functions, explicitly set EIB_STAGING_PORTAL_ORIGIN, and test real Auth, PostgREST, CORS and portal mounting. The eligibility entry point is separate and must not expose questions. Source clearance and original-question review remain mandatory. Student delivery and session/question mapping still require a separately approved isolated integration, including atomic revocation checks, answer hiding until permitted and explicit release. No migration or Edge deployment in production until approval.
