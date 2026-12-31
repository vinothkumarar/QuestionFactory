-- Read-only deployment prerequisite check. No student IDs or question text.
-- Run against intended target after confirming project identity, before any
-- approved installation. A clean dependency list is not a full dependency audit.
select current_database() as database_name,current_setting('server_version') as postgres_version,
 to_regnamespace('eib_private') is not null as eib_schema_present,
 to_regprocedure('public.examhub_subscription_status()') is not null as membership_rpc_present,
 to_regprocedure('public.examhub_student_session_status()') is not null as session_rpc_present,
 to_regclass('public.question_cire_catalog') is not null as catalog_present,
 to_regclass('public.examhub_exam_subject_scope') is not null as exam_scope_present;
select state,count(*) from public.airx_exams where ends_at>clock_timestamp() group by state order by state;
select has_table_privilege('anon','public.airx_questions','SELECT,INSERT,UPDATE,DELETE') as anonymous_native_access,
 has_table_privilege('authenticated','public.airx_questions','SELECT,INSERT,UPDATE,DELETE') as student_native_access;
select p.proname,pg_get_function_identity_arguments(p.oid) as args,
 has_function_privilege('anon',p.oid,'EXECUTE') as anonymous_execute,
 has_function_privilege('authenticated',p.oid,'EXECUTE') as authenticated_execute,
 md5(pg_get_functiondef(p.oid)) as definition_fingerprint
from pg_proc p join pg_namespace n on n.oid=p.pronamespace
where n.nspname='public' and p.proname in ('airx_student_open','airx_save_answer','airx_submit','airx_student_result','airx_admin_readiness','airx_note_question_selection')
order by p.proname,args;
