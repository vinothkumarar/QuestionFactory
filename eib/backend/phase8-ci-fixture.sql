-- Disposable CI schema only, extends phase7 synthetic test_sessions.
alter table public.test_sessions add column duration_seconds integer,
 add column total_questions bigint, add column score bigint;
