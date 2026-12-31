# Phase 14 — controlled private EIB batch intake

Owner reported successful live Phase 13 owner verification after uploading the additive page; previously verified live file hash matched the tested source.

## Implemented
- Migration eib_phase14_private_batch_intake applied from frozen CI-tested commit 0a19183bc8edb85ce67800583373806446beb178. New RLS-private provenance table plus owner-only batch RPC. Input bounded to 20 drafts and 256 KiB per atomic batch.
- Preview checks canonical active master ST, CIRE possibility ID and difficulty, exact catalog revision, owner-supplied mapping evidence, source approval from the protected database, answer/option consistency, structural integrity and duplicate IDs/text. Exact existing bank comparison runs only for otherwise eligible rows (no unnecessary bank scans). Semantic, originality and independent academic review remain separate.
- Import revalidates every row; aborts entire batch on blockers, locks relevant catalog/source rows for the short import transaction, logs private-only provenance, and supports idempotent retries. No review or release creation.
- EIB-only revision helper uses existing source_sha when present, otherwise exact JSONB SHA-256 fingerprint. Existing private EIB current_catalog_path updated to recheck this too. No change to CIRE data, catalog generation, or native exam functions.
- New eib-owner-batch Edge endpoint ACTIVE v1, JWT verification enabled, Auth-verified identity and private owner allowlist rechecked in SQL. Unauthenticated HTTP call returned 401.
- GitHub isolated SQL, browser, JS and previous regression tests passed at run https://github.com/vinothkumarar/QuestionFactory/actions/runs/52939178019.

## Live preview / safety
The actual three existing original pilot drafts were checked through management SQL read-only preview using the verified owner identity derived internally. No authentication token or account ID disclosed. The answer text of draft 002 was aligned to the existing correct option after checking its calculation; all three passed deterministic answer and structure review. This is not independent formal academic approval.
- 001: catalog unavailable; source and mapping evidence pending.
- 002: active catalog; derived fingerprint; two same-difficulty path hints; exact mapping, source and evidence pending.
- 003: active catalog; derived fingerprint; four same-difficulty path hints; exact mapping, source and evidence pending.
- 0 ready, 3 blocked, 0 imported; zero source approvals/candidates/provenance/releases.
- 12 private EIB tables RLS enabled with no anon/auth privileges, all 9 public EIB RPCs deny direct anonymous/authenticated execution, all 5 Premium student RPCs remain revoked. Delivery gate false; all 11 baseline native function fingerprints unchanged.
- No paid API generation or new resources.

## Admin page and next
eib/admin/eib-batch-admin.html is an additive page ready for manual upload to public_html/admin-test/; existing owner pilot and Unified Admin Portal remain untouched. Library ZIP contains standalone page and corrected private pilot JSON. Upload only HTML, keep JSON local, choose it in the authenticated batch UI, run live verification. The UI is tested in isolated browser, but real signed-in new endpoint/browser test is pending upload. No private draft published or imported.

Next stage: source clearance record and exact mapping evidence workflow plus independent academic/originality review identity; source approval cannot be asserted just from official archive availability. Do not fabricate a permission or bypass blocked rows. Premium delivery/AIR-X activation remain out of scope.

## Owner-reported live browser confirmation
The owner reported the authenticated batch page returned 3 rows, 0 ready, 3 blocked, 0 previously imported, 0 newly imported, student delivery disabled. This matches the live management preview and confirms end-to-end owner batch preview from the deployed portal. No import or permission approval has been made. NTA JEE Main official copyright policy reviewed (https://jeemain.nta.nic.in/copyright-policy/): reproduction permissions have conditions and exclude explicitly NTA- or third-party-owned material. Continue abstract pattern-only analysis; do not infer reproduction permission from archive availability or mark the source cleared solely from public access. Exact mapping and independent academic review remain prerequisites.
