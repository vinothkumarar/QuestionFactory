# Exam-Hub Catalog Generator — Phase 1

This is a separate admin module. Existing Question Factory routes, workflows and student pages remain unchanged.

## Inputs
- Master subject/unit/chapter/subtopic selection
- Only ACTIVE rows from public.question_cire_catalog
- Difficulty S1–S4; requested question count; dry-run/live
- Balanced rotation of catalog concept, QP, archetype and possibility identifiers

## Execution contract
1. Read the catalog and require _cire_review.status = active.
2. Select underused possibilities from persisted coverage; do not recreate catalog.
3. Generate question candidates with provenance (subtopic_code, concept_id, qp_id, archetype_id, possibility_id).
4. Pass candidates through the existing Question Factory validation pipeline: syllabus mapping, structural checks, answer/solution checks, independent review, difficulty classification, reasoning uniqueness against batch and saved questions.
5. Retry rejected *slots* up to three times; preserve accepted candidates.
6. Validate-only is strictly read-only; live mode persists accepted candidates through the existing question-bank writer with existing review/publication policy.
7. Record run status, counts, rejected reasons and coverage. Never mark a question academically verified merely because the catalog is ACTIVE.

## Safety gates before enabling live
- Identify and import the exact existing validator and persistence entrypoints; do not duplicate validation logic.
- Verify question schema and RLS/authorization; admin-only trigger, no service key in HTML.
- Integration tests: dry-run writes zero rows; duplicate rejected without batch loss; retry cap; accepted question provenance.
- Add separate backend workflow; never edit existing production workflows.

## Proposed page
/admin/catalog-generator.html — separate static admin page linked from the existing admin dashboard only after integration testing.

## Current phase
Design and integration contract committed on a feature branch. No live generator or dashboard deployed yet.
