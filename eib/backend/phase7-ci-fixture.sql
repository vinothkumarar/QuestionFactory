-- Disposable CI synthetic tables/functions only. Never deploy this file.
create schema auth;
create function auth.uid() returns uuid language sql stable as $$
 select nullif(current_setting('eib.ci_uid',true),'')::uuid
$$;
create function public.examhub_subscription_status() returns jsonb language sql stable as $$
 select coalesce(nullif(current_setting('eib.ci_membership',true),''),'{}')::jsonb
$$;
create function public.examhub_student_session_status() returns jsonb language sql stable as $$
 select coalesce(nullif(current_setting('eib.ci_session',true),''),'{}')::jsonb
$$;
create table public.test_sessions (
 id uuid primary key,user_id uuid,session_type text,started_at timestamptz,expires_at timestamptz,submitted_at timestamptz
);
create table public.airx_exams(id uuid primary key,state text not null);
grant select,update on public.test_sessions,public.airx_exams to service_role;
grant usage on schema auth to authenticated,service_role;
insert into public.profiles values ('44444444-4444-4444-8444-444444444444','student',true);
