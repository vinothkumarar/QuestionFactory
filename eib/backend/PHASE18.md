# Phase 18 — deterministic quality, uniqueness and difficulty audit

Private, read-only management audit, not a production feature or an approval
pipeline. Checks align with native QF R01 (structure), R02 (answer-option
consistency) rules observed in default branch blobs 7a198882... and f6656869...;
the native engines are not edited or replaced. The existing Phase 15
verifyDraft is reused unchanged for three explicit supported question rules.
Structure consistency and a deterministic option answer are not general academic
verification, independent explanation review or originality clearance.

```sh
node eib/backend/quality-snapshot.mjs PRIVATE-DRAFT.json > audit.sql
# Authorized operator executes one read-only SELECT, exports its row array privately.
node eib/backend/quality-audit-cli.mjs PRIVATE-DRAFT.json SNAPSHOT.json > audit-report.json
node --test eib/backend/test_quality_audit.mjs eib/backend/test_quality_rules.mjs eib/backend/test_coverage_gap.mjs eib/admin/test_batch_client.mjs
```

- At most 20 draft targets, 256 KiB, parameter values encoded before SQL.
- Single read-only snapshot covering native structural issues, category/difficulty
  labels, current catalog path/difficulty comparison with native semantic provenance,
  legacy reconciliation, exact normalized stems and digit-masked variant groups.
- Stored stems/answers are never exported; only exception IDs, aggregate counts and
  an input payload fingerprint bind the draft review to the actual submitted content.
- Native letter-only answers are distinguished from answer-text mismatch. Exact
  duplicate groups are review tasks, not deletion/archival instructions.
- Digit-masked matches and repeated deterministic reasoning signatures are
  similarity hints, not definitive duplicates. No matches is NOT semantic
  originality evidence. Scope: native same-ST, private EIB exact global /
  digit-masked same-ST, exact whole batch / digit-masked same-ST.
- Unique exact reasoning signature and matching catalog difficulty are evidence
  only, not empirical difficulty calibration. Missing/inactive catalogs, ambiguous
  matches, level conflicts, source clearance and independent academic/originality/
  exam-fit reviews remain separate blocking gates.
- Never authorize generation, dispatch, publication or student delivery; recheck
  all gates on a fresh protected snapshot.

## Live validation 31 Dec 2026 16:09 IST

All 3 pilot drafts passed structure and supported deterministic answer checks;
0 exact-text/variant matches in screened scopes, 0 exact catalog reasoning matches,
3 source-clearance blocked, premium delivery false. Actual academic correctness
beyond those template checks and semantic originality remain unproven.

Native 287 questions (read-only):
- Dimensions: 270 DRAFT, 268 structural pass; 2 short/missing explanation
  exceptions. All 270 store the selected letter rather than answer text,
  and all 270 need catalog reconciliation. 10 exact normalized-stem
  duplicate groups involve 28 rows (18 excess stem occurrences; retain all
  for review, no deletion). No digit-masked variant group found.
- Errors and Measurements: 6 active, all structural pass and current
  native catalog difficulty match; 0 explicitly verified active.
- Torque and Angular Momentum: 11 active, all structural pass and current
  native catalog difficulty match; 0 explicitly verified active.
- Total 285/287 structural pass, 17/17 existing active catalog difficulty
  match, zero verified active. No general academic approval or automatic
  premium eligibility from these counts. No native data, queue or delivery
  control modified, zero paid AI calls or new question generation.

15 new tests and 25 existing coverage/client/verifier tests passed locally (40).
Production management SELECT was verified against actual schema. No new
production migration or dispatch; existing isolated EIB CI will include the
new deterministic tests on future approved runs. No real student-facing module
is enabled. Next: private exam-wise and chapter-wise premium collection planning
that is blocked unless independent evidence and source gates are satisfied.
