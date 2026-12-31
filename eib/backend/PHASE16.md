# Phase 16 — read-only CIRE coverage reconciliation

This stage reuses the native master syllabus, CIRE catalog, possibility progress,
chapter batch queues, generation sessions, factory jobs, CIRE quality jobs and
existing missing candidates. It never creates a second queue, generates content,
modifies catalog entries or releases questions. Do not run with client-side credentials.

Run privately from the existing repository:
```sh
node eib/backend/coverage-gap-cli.mjs query PRIVATE-DRAFTS.json > coverage-snapshot.sql
# Authorized operator executes the resulting one SELECT via Supabase management SQL.
# Export its resulting JSON row array as SNAPSHOT.json, without modifying the values.
node eib/backend/coverage-gap-cli.mjs report PRIVATE-DRAFTS.json SNAPSHOT.json > coverage-report.json
node --test eib/backend/test_coverage_gap.mjs
```

Use original drafts only. The verifier derives a bounded exact normalized ordered
reasoning signature; related paths are not semantic matches. Compare across
difficulties to prevent duplicating the same reasoning at another level.
Incomplete data, unsupported templates, active work, existing missing candidates,
pending review and ambiguous mappings fail closed. A report never permits
dispatch, even if source clearance is present. Refresh live state before any
future action. No source clearance is inferred from an official archive.

## Verified pilot — 31 Dec 2026 15:54 IST
One protected live snapshot (three master-active topics), no mutations:
- P1_CH1_ST3 Dimensions: catalog missing, no matching ST/chapter work or missing
  candidate found in snapshot; route the independent syllabus gap through normal
  CIRE catalog workflow. No new job submitted.
- P1_CH1_ST6 Errors and Measurements: 6 existing covered possibilities, 2 at S2,
  zero exact signature matches. Semantic review needed (general propagation vs
  comparison of propagated errors); do not duplicate or generate yet.
- P5_CH2_ST2 Torque and Angular Momentum: 11 existing covered possibilities, 4 at
  S3, zero exact matches, one of the related possibilities has pending review.
  Resolve existing review and compare semantics before suggesting a new possibility.
- Total: 17 covered catalog possibilities (not a count of unique student-ready
  questions); 3 supported answer checks, all 3 source-clearance blocked. No exact
  matches. Source and premium delivery remain pending/disabled. No paid AI calls,
  task dispatch, catalog changes, new imports or releases.

16 resolver tests plus 13 existing Phase 15 client/verifier/handler tests passed
locally. Live query executed against actual schema; no production migration or
separate GitHub workflow run needed. This is a private operator CLI and report,
not a new deployed dashboard. Independent semantic/academic review, source
clearance and actual catalog remediation remain outstanding. Phase 17 must
reuse the existing QF selector and only generate reviewed uncovered targets
with fresh checks and explicit cost control.
