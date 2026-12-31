-- DRAFT: install only after phase7 delivery migration. No changes to existing
-- functions, ordinary question bank, AIR-X tables or existing schema columns.
begin;
create table eib_private.practice_responses (
 manifest_id uuid not null,
 candidate_id uuid not null,
 selected_option text check(selected_option in ('A','B','C','D')),
 time_spent_seconds integer not null check(time_spent_seconds between 0 and 3600),
 primary key(manifest_id,candidate_id),
 foreign key(manifest_id,candidate_id) references eib_private.delivery_items(manifest_id,candidate_id)
);
create table eib_private.practice_results (
 manifest_id uuid primary key references eib_private.delivery_manifests(id),
 submitted_at timestamptz not null,
 summary jsonb not null
);
alter table eib_private.practice_responses enable row level security;
alter table eib_private.practice_results enable row level security;
revoke all on eib_private.practice_responses,eib_private.practice_results from public,anon,authenticated,service_role;

-- Shared private authorization, ownership, expiry and paper-revocation check.
-- Called only inside the narrowly scoped SECURITY DEFINER student RPCs.
create function eib_private.practice_context(p_session_id uuid,p_mode text)
returns uuid language plpgsql security invoker set search_path='' as $$
declare u uuid:=auth.uid(); m jsonb; d jsonb; mid uuid; cid uuid; t public.test_sessions%rowtype;
begin
 if u is null or not exists(select 1 from public.profiles where id=u and lower(role)='student' and is_active is true)
    or p_mode not in ('submit','result') then raise exception 'not authorized' using errcode='42501'; end if;
 perform 1 from eib_private.delivery_control where singleton and premium_delivery_enabled for share;
 if not found then raise exception 'delivery disabled' using errcode='42501'; end if;
 select * into t from public.test_sessions where id=p_session_id and user_id=u and session_type='eib_pyq' for update;
 if not found then raise exception 'session unavailable' using errcode='42501'; end if;
 if p_mode='submit' and (t.submitted_at is not null or t.started_at>clock_timestamp() or t.expires_at is null or clock_timestamp()>t.expires_at+interval '30 seconds')
   or p_mode='result' and t.submitted_at is null then
   raise exception 'session unavailable' using errcode='42501';
 end if;
 select id into mid from eib_private.delivery_manifests where channel='premium' and scope_id=p_session_id for share;
 if not found then raise exception 'paper unavailable' using errcode='42501'; end if;
 for cid in select candidate_id from eib_private.delivery_items where manifest_id=mid order by candidate_id loop
   if not eib_private.lock_delivery_candidate(cid,'premium') then raise exception 'paper unavailable' using errcode='42501'; end if;
 end loop;
 -- Check current authoritative membership and paid device session after waiting
 -- for locks. Do not cache or reuse an earlier eligibility response.
 m:=public.examhub_subscription_status();
 d:=public.examhub_student_session_status();
 if m->>'plan' is distinct from 'premium' or m->'can_pyq' is distinct from 'true'::jsonb
   or m->'legacy_pending_review' is distinct from 'false'::jsonb
   or coalesce((m->>'expires_at')::timestamptz<=clock_timestamp(),true)
   or d->'allowed' is distinct from 'true'::jsonb or d->'paid' is distinct from 'true'::jsonb or d->>'code' is distinct from 'OK'
   then raise exception 'current Premium session required' using errcode='42501'; end if;
 if p_mode='submit' and clock_timestamp()>t.expires_at+interval '30 seconds' then raise exception 'session unavailable' using errcode='42501'; end if;
 return mid;
end $$;
revoke all on function eib_private.practice_context(uuid,text) from public,anon,authenticated,service_role;

-- Matches the existing submit_exam client contract, using private EIB candidate
-- IDs instead of normal bank IDs. Existing session stores the score/time;
-- responses remain private because normal attempts reference normal questions.
-- Fixed +4/-1 matches current chapter-practice default, not AIR-X marks.
create function public.eib_submit_premium(p_session_id uuid,p_answers jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare mid uuid; n int; c int; w int; z int; pts bigint; stamp timestamptz; deadline timestamptz; dur int; result jsonb;
begin
 if jsonb_typeof(p_answers) is distinct from 'array' or jsonb_array_length(p_answers)>20 then
   raise exception 'invalid answers' using errcode='22023';
 end if;
 mid:=eib_private.practice_context(p_session_id,'submit');
 select count(*) into n from eib_private.delivery_items where manifest_id=mid;
 if n<1 or n>20 or jsonb_array_length(p_answers)>n then raise exception 'invalid answer count' using errcode='22023'; end if;
 if exists(select 1 from jsonb_array_elements(p_answers) a(x) where jsonb_typeof(x) is distinct from 'object') then
   raise exception 'invalid answer object' using errcode='22023';
 end if;
 if exists(select 1 from jsonb_array_elements(p_answers) a(x)
     where not x ? 'question_id'
       or jsonb_typeof(x->'question_id') is distinct from 'string'
       or exists(select 1 from jsonb_object_keys(x) k where k not in ('question_id','selected_option','time_spent_seconds'))
       or (x ? 'selected_option' and jsonb_typeof(x->'selected_option') not in ('string','null'))
       or (x ? 'time_spent_seconds' and jsonb_typeof(x->'time_spent_seconds') not in ('number','null'))
       or (jsonb_typeof(x->'time_spent_seconds')='number' and (x->>'time_spent_seconds') !~ '^[0-9]+$')
   ) then raise exception 'invalid answer fields' using errcode='22023'; end if;
 if exists(select 1 from jsonb_to_recordset(p_answers) a(question_id uuid,selected_option text,time_spent_seconds int)
     where a.question_id is null or (a.selected_option is not null and upper(btrim(a.selected_option)) not in ('A','B','C','D'))
       or coalesce(a.time_spent_seconds,0) not between 0 and 3600
       or not exists(select 1 from eib_private.delivery_items i where i.manifest_id=mid and i.candidate_id=a.question_id))
   or (select count(distinct a.question_id) from jsonb_to_recordset(p_answers) a(question_id uuid))<>jsonb_array_length(p_answers)
   then raise exception 'invalid or duplicate answer' using errcode='22023'; end if;
 select expires_at,duration_seconds into deadline,dur from public.test_sessions where id=p_session_id;
 if coalesce((select sum(coalesce(time_spent_seconds,0)) from jsonb_to_recordset(p_answers) a(time_spent_seconds int)),0)>greatest(3600,coalesce(dur,3600))
   then raise exception 'reported time exceeds duration' using errcode='22023'; end if;
 insert into eib_private.practice_responses(manifest_id,candidate_id,selected_option,time_spent_seconds)
 select mid,i.candidate_id,upper(btrim(a.selected_option)),coalesce(a.time_spent_seconds,0)
 from eib_private.delivery_items i
 left join jsonb_to_recordset(p_answers) a(question_id uuid,selected_option text,time_spent_seconds int) on a.question_id=i.candidate_id
 where i.manifest_id=mid;
 select count(*) filter(where a.selected_option=substr('ABCD',q.correct_index+1,1)),
   count(*) filter(where a.selected_option is not null and a.selected_option<>substr('ABCD',q.correct_index+1,1)),
   count(*) filter(where a.selected_option is null)
 into c,w,z from eib_private.practice_responses a join eib_private.candidates q on q.id=a.candidate_id where a.manifest_id=mid;
 pts:=4*c-w; stamp:=clock_timestamp();
 if stamp>deadline+interval '30 seconds' then raise exception 'submission grace period expired' using errcode='42501'; end if;
 result:=jsonb_build_object('session_id',p_session_id,'total_questions',n,'correct_count',c,'wrong_count',w,'unanswered_count',z,
   'score',pts,'maximum_marks',4*n,'percentage',round(c::numeric*100/n,2),'auto_submitted',stamp>deadline,'submitted_at',stamp);
 insert into eib_private.practice_results(manifest_id,submitted_at,summary) values(mid,stamp,result);
 update public.test_sessions set total_questions=n,score=pts,submitted_at=stamp where id=p_session_id and user_id=auth.uid() and session_type='eib_pyq' and submitted_at is null;
 if not found then raise exception 'session unavailable' using errcode='42501'; end if;
 return result;
end $$;
revoke all on function public.eib_submit_premium(uuid,jsonb) from public,anon,authenticated;
grant execute on function public.eib_submit_premium(uuid,jsonb) to authenticated;

create function public.eib_premium_result(p_session_id uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare mid uuid; summary jsonb; breakdown jsonb;
begin
 mid:=eib_private.practice_context(p_session_id,'result');
 select r.summary into summary from eib_private.practice_results r where manifest_id=mid;
 if not found then raise exception 'result unavailable' using errcode='42501'; end if;
 select jsonb_agg(jsonb_build_object('question_id',q.id,'position',i.position,'question_text',q.question,'options',q.options,
  'selected_option',a.selected_option,
  'correct_option',case when a.selected_option is not null then substr('ABCD',q.correct_index+1,1) end,
  'explanation',case when a.selected_option is not null then q.explanation end,
  'awarded',case when a.selected_option is null then 0 when a.selected_option=substr('ABCD',q.correct_index+1,1) then 4 else -1 end) order by i.position)
 into breakdown from eib_private.delivery_items i join eib_private.candidates q on q.id=i.candidate_id
 join eib_private.practice_responses a on a.manifest_id=i.manifest_id and a.candidate_id=i.candidate_id where i.manifest_id=mid;
 return summary||jsonb_build_object('answers',breakdown);
end $$;
revoke all on function public.eib_premium_result(uuid) from public,anon,authenticated;
grant execute on function public.eib_premium_result(uuid) to authenticated;
commit;
