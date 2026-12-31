# Phase 13 — isolated admin pilot and offline draft preflight (2026-12-31)

## Implemented and validated
- Existing Unified Admin Portal confirmed at https://exam-hub.in/admin-test/index.html. /admin/ is not the active route. Do not replace the unified index.
- New standalone eib/admin/eib-owner-pilot.html is intended for public_html/admin-test/eib-owner-pilot.html. Uses same origin and existing Supabase session, pinned Supabase browser client with SRI, restrictive CSP, no new login form or privileged browser key. Owner must pass the existing JWT/allowlist-protected read-only Edge endpoint before preflight is shown.
- Local draft preflight checks structure, ST code, difficulty, distinct option texts, correct option and answer text, explanation, duplicate IDs and question texts. All results unverified for source, CIRE, academic and cross-bank review; no write, dispatch or release path. Input JSON stays in browser memory.
- Eight isolated JS tests passed, including existing owner panel tests; browser smoke and full prior regression suite passed in GitHub Actions run https://github.com/vinothkumarar/QuestionFactory/actions/runs/52930027194 (commit 2fd7ba73302bec6880ca00d3dbf5aaa0ef5b542c).
- Three existing original pilot drafts structure-pass; one answer text/selected option wording discrepancy flagged. No candidate import or publication.

## Live CIRE recheck (read-only)
P1_CH1_ST3: active master, catalog missing, zero possibilities.
P1_CH1_ST6: active master/catalog, six possibilities, source_sha absent; uncertainty-propagation path is related, not approved exact mapping.
P5_CH2_ST2: active master/catalog, eleven possibilities, source_sha absent; torque/angular momentum paths related but not exact accepted mapping.
All three still blocked from import/release; source permission and independent review remain pending. Do not change the running CIRE generation workflow to manufacture a revision identifier.

## Hosting checkpoint
The Hostinger hosting file-management connector is unavailable; cloud hPanel redirected to login. The static page is ready for one-file additive upload only, with no overwrite of existing website files, and is saved as a private Library delivery copy. Live authenticated owner browser test remains pending until deployment and sign-in. No production site or database change was made in Phase 13. Student delivery remains disabled, no paid API generation or new infrastructure.

After upload, verify HTTPS page returns expected content; existing admin signs in through the normal Unified Admin Portal, clicks Verify owner access on the pilot page, and should see an empty list and local-preflight panel. A student or unauthenticated session must not be able to retrieve candidates. Keep owner endpoint read-only until the approved source and independent-review workflow is implemented.
