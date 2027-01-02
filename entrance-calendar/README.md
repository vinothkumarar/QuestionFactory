# Entrance Exam Calendar
Independent deterministic worker, no OpenAI key needed. Scheduled 01:30/13:30 UTC (07:00/19:00 IST), with manual workflow_dispatch. Existing Supabase secrets are reused. The database migration is applied separately once. Students retain their existing published-record view.
 
Automatic updates are intentionally conservative: exact labelled dates, explicit year in page title, approved HTTPS domains, no ambiguous/tentative/session-specific notices, no overwriting confirmed values. PDF/JS-only pages and conflicts require manual review. No inferred dates. Source fetch failures retain existing dates and log an error. A notice fetch may fall back to the official homepage.
 
Admin controls: upload the separate admin HTML to /admin/entrance-calendar.html. Use the existing exam-management administrator session. Check now opens the GitHub workflow, then choose Run workflow. Pause controls the database setting. Manual verified edits update the student calendar immediately. The worker is capped at 100 published exams; extending the list beyond that requires pagination. New domains require allow-list review in worker.py. 
