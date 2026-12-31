# EIB authenticated backend (staging candidate)
This adds only private EIB storage and a server-only administrative boundary. It does not change the live Question Factory, CIRE generation, questions, student tests, memberships or AIR-X.

## Run offline
- `node --test eib/backend/test_handler.mjs` (mocked Supabase Auth, profiles and RPC; no network).
- Existing EIB tests: `python3 -m unittest discover -s eib -p 'test_*.py'` with the existing Question Factory source available on PYTHONPATH.
- `node eib/admin/test_ui.cjs` for the existing offline dashboard.

## Staging integration (NOT deployed)
1. Use an isolated Supabase project with compatible profiles. Confirm admin role and active flag, plus two distinct verified staging admin identities. Never reuse production credentials.
2. Apply migration-draft.sql there only. The objects are explicitly private, RLS-enabled, service-role only; transactional RPC is invoker security, not callable by normal users. Run staging-test.sql using two admin IDs; synthetic test data rolls back. No database execution has been performed in this offline environment.
3. Deploy the supplied index.ts and handler.mjs together to a staging-only Edge function with SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY and server-side EIB_ADMIN_USER_IDS (comma-separated UUIDs). Browser users supply their own verified Auth access token; no client may supply actor ID. No browser integration or CORS is enabled yet.
4. Manually confirm source-specific clearance and evidence before creating candidate records. Official availability is not commercial permission. Candidate records have immutable text/answers/explanation; review must cite academic, originality/cross-bank, and current CIRE mapping evidence. The review is an authenticated attestation, not an automated fact-check. Rejected candidates must not be released. Exact duplicate texts are blocked; semantic and cross-bank checks remain reviewer responsibility. Existing drafts remain private and are not imported.
5. A different authorized admin reviews each candidate, then a non-reviewer admin may approve a private release. If only one owner exists, configure a separately trusted reviewer before approval; do not weaken this gate. Source revocation blocks fresh candidates/review/release and appears in status; release revocation is immutable. Replays are rejected by unique constraints; inspect status rather than blindly retrying.
6. Validate current source permissions, current CIRE mappings and independent review evidence. Before any production migration, validate SQL and authenticated requests in staging, verify existing authoritative entitlement/expiry and test session rules, plan rollout/rollback, and obtain production approval.

Release means private administrative approval only. No student endpoint, public question insertion, answer disclosure, generation dispatch, or premium access implementation exists. Student integration must re-check source and release revocation, current entitlement and session eligibility server-side. Future routing must preserve existing unanswered-answer policy. The current preview remains offline; it is not wired to this backend.

No actual question content, credentials, admin IDs, or private data belong in this repository.
