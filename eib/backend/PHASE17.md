# Phase 17 — native Question Factory handoff preview

This phase connects Phase 16's verified snapshot routes to the actual
`catalog_generator.catalog_selection.build_catalog_guidance` and
`select_targets` functions already in QuestionFactory. Both the current default
branch and the EIB pilot branch had selector blob
`120a1ae82db28d0b57af6a36804d6bf8eb39c6c3` at validation time. No native
selector, workflow, queue, catalog or question-bank change was made.

Private read-only workflow:

```sh
node eib/backend/qf-handoff-snapshot.mjs PRIVATE-DRAFT.json > handoff-snapshot.sql
# Authorized operator executes the single SELECT and saves JSON row array privately.
python -m eib.qf_handoff PRIVATE-DRAFT.json SNAPSHOT.json > handoff-report.json
python -m unittest eib.test_qf_handoff eib.test_qf_selection_adapter eib.test_generation_preflight
node --test eib/backend/test_coverage_gap.mjs
```

The Python CLI recomputes Phase 16 from the original drafts and single current
snapshot. It checks source clearance, master/canonical catalog revision,
exact target, active work, complete sibling progress, native pending reviews and
legacy reconciliation. The real selector receives only one scoped uncovered
target; no outbound calls (network patched off), cost or persistence.
For covered paths, it returns only candidate IDs for further eligibility review
with active status, explicit verification and passing native semantic provenance
matching the actual concept/QP/archetype/possibility; the generation selector
is not called for reuse. No candidate is automatically premium eligible or
published. All reports prohibit generation, dispatch, publication and student
access. Independent semantic, academic, originality, exam fit, coverage freshness
and cost approval remain necessary before any future execution. No public client
credentials, question text, protected source text or student data are exported.

Live snapshot 31 Dec 2026: all three pilot handoffs blocked.
- Dimensions (P1_CH1_ST3): 270 existing DRAFT questions, no catalog, 270
  unreconciled under native provenance/reconciliation criteria; do not regenerate,
  delete or change those drafts. Existing CIRE/legacy reconciliation needed.
- Errors and Measurements (P1_CH1_ST6): 6 questions, 6 covered paths; no exact
  target, semantic comparison outstanding, zero explicitly verified active.
- Torque and Angular Momentum (P5_CH2_ST2): 11 questions, 11 covered paths,
  related pending review, no exact target, zero explicitly verified active.
- Across the latter two STs, 17 marked active and native provenance verdict pass,
  but is_verified=false. Flag for separate eligibility review; do not alter
  native active status. No verified reuse candidates. Source clearance still
  pending, delivery disabled. No job invoked or new question generated.
- 12 new native selector preview tests, 15 existing Python adapter/preflight
  regression tests and 16 Phase 16 Node tests = 43 passed. Query executed against
  actual production schema in read-only mode. Synthetic qualified target proves
  native selection path; no real production target is currently eligible.
  Private operator CLI implemented, not a deployed admin integration.

Next: automated quality/uniqueness evidence and premium eligibility auditing
without treating unverified or generic coverage as exam-specific readiness.
