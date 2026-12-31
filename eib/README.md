# Exam Intelligence Bank — phase 1 reference and coverage planner

This additive offline tool is aligned to the live CIRE export shape: subtopic_code, catalog._cire_review.status, concepts[].patterns[].possibilities[], givens, unknown, reasoning_steps, difficulty and question_codes. It does not import networking or invoke the live loader. No existing production file is modified.

## Run
From the repository root:
`python3 -m unittest eib.test_planner -v`

For a reviewed private input export:
`python3 -m eib.planner --input /private/eib-input.json --output /private/new-report.json`

The output must be a new file. JSON input keys: references, patterns, catalog_rows. Each reference requires reference_id, source_id, exam, year, document_url, document_id, locator, reviewer_id, permission_evidence, verification_status=verified and permission_status=approved_for_internal_pattern_analysis. See synthetic tests for input shape. Keep actual documents, reference approvals, account details and private exports outside this public repo. Registry entries are discovery leads only; no document approval is implied.

Pattern fields are restricted to pattern_id, reference_id, subtopic_code, concept_id, qp_id, givens, unknown, reasoning_steps and difficulty. Do not enter original question wording, diagrams, answer choices or solutions in any field. Only abstract, independently expressed reasoning descriptors are allowed. The strict field list cannot detect copied expression inside a permitted descriptor; reviewers must verify abstraction and rights.

## Decisions and next stages
- Exact normalized match with question_codes: existing catalog evidence, NOT verified current question-bank coverage. Reconcile with persisted QF coverage before generation.
- Exact normalized match without codes: existing path; check actual coverage and current eligibility.
- No exact match: review potential gap; it is NOT proof of novelty. Compare conceptual equivalence across all QPs and require academic review before registration.
- Unknown concept/QP, blocked catalog, uncertain permission: hold, do not generate.
- Deterministic checkpoint key can deduplicate planned work; an authenticated durable job store is still required.
- Actual paper analysis: obtain lawful individual-document access and analysis clearance, verify source/edition and map abstract reasoning against the current Master Syllabus. No historic claims based only on this registry.
- Generation: after review and existing QF coverage reconciliation, use catalog_generator catalog guidance, existing bounded session coordinator and independent validators. Existing QF metadata already includes pyq_inspired, pyq_exam, pyq_year, pyq_topic and source_type. Confirm production schema and entitlement filters before reusing these; do not publish into regular L1–L3 by accident. Use a separate gated EIB release and verified provenance. No integration is enabled by this planner.
- Admin, Premium, AIR-X: authenticated server-side controls, separate release gates, no service secrets in frontend. Test permissions, cost caps, resumability, independent academic review, exam difficulty, duplicate checks and regression before production approval.

No real exam documents were ingested and no empirical gaps established. Test cases are entirely synthetic. Permission declarations are not authenticated by this offline CLI; it is a review aid, not an authorization service. No paid API, Supabase writes, original PYQ publication or generation workflow is triggered.
