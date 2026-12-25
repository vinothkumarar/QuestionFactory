# Question Factory release and generation safety

- Keep generation, reconciliation, and production database writes out of software validation. Never use an existing production batch as a software test.
- Make generator, Engine, and workflow changes on a separate staging branch. Run the `ExamHub Generator Offline Validation` workflow there (push or manual dispatch) and inspect its actual successful run for the exact candidate commit before merging/releasing. Do not promote a failed, untested, or still-running candidate.
- For changes to runner configuration, reproduce production Python version, workflow environment, and GitHub step-summary behavior. Keep the offline test workflow credential-free. Tests must use mocks, not live OpenAI/Supabase calls.
- Run existing offline tests and add regression coverage for the defect being corrected. Preserve academic validation, uniqueness, question integrity, authorization, and persistence safeguards.
- Use a small authorized pilot after any material generation behavior change and confirm its database outcome before resuming bulk work. Report the run IDs and actual results.
- On a possibility-level rejection, allow at most three generation attempts, defer that possibility with its reason, and continue unattempted eligible possibilities and then the next subtopic. Preserve completed saves and avoid reprocessing completed work.
- Pause only when manual pause, critical configuration/system failure, or uncertain persistence/dispatch requires it. Never blindly retry a potentially committed write. A failed software preflight is not a failed academic possibility and must be corrected before resuming.
- Resume only from verified checkpoints, preserving audit evidence, with approval for any required production database write. No new bulk AI expenditure without authorization.

The offline validation workflow is a pre-release requirement. A GitHub required status check on the protected release branch is recommended to enforce this policy at repository level.
