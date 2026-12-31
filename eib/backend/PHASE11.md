# Phase 11 — disabled Premium EIB installation

Deployment checkpoint: 2026-12-31. Installed into the existing Exam-Hub Supabase project, following owner approval. No new infrastructure or paid generation was used.

## Installed
The four SQL migration drafts from commit 041007f3a64a06811ba0f69e52d0fa2fb43eea99 (base, Phase 7 delivery, Phase 8 scoring and Phase 9 practice) were applied in a single transaction as `eib_premium_disabled_pilot_phase11`. A deployment-only guard revoked execute on all five Premium student RPCs from public, anon, authenticated and service_role. The default delivery control remains false. The transaction checked private schema/table grants and RLS before committing.

## Live verification
- Migration returned success.
- Ten private tables: RLS enabled; neither anonymous nor authenticated roles have direct table CRUD privileges.
- Eight public EIB RPCs: none executable by anonymous or authenticated roles. Three admin/preview RPCs remain service-role-only; five student RPCs remain unavailable.
- Nine content/activity tables empty; no source clearance, candidate import, release, practice response, delivery, or real question publication.
- All eleven baseline native exam-function signatures and body fingerprints match the pre-install snapshot. Native AIR-X question source constraint remains NOT NULL; no EIB source columns added.
- Phase 9 native AIR-X and Phase 10 exam-fit migrations were not installed. No website, CIRE, Question Factory or native exam workflow modifications were performed.
- Prior frozen-build CI passed 106 tests plus PostgreSQL 17 fixtures. Live authenticated end-to-end test not yet performed.

## Next prerequisite
Live profiles use an active super_admin role, with zero active profiles carrying the exact admin role required by the draft RPC/Edge guard. Do not change or promote existing account roles to work around this. Align the EIB-only authorization adapter with the existing trusted admin model and verify identity allowlisting and restricted portal origin before deploying the admin Edge function. No secrets or account identifiers should be committed. Keep the student gate and grants disabled while testing the private admin pilot. Source permission, current CIRE mapping and academic review still precede any real candidate release. A separately approved activation must intentionally restore the five student grants only after end-to-end validation; native AIR-X changes remain separate.
