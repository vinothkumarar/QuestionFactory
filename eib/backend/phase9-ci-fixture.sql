-- Disposable CI only. Model the confirmed production schema and native RPC
-- interfaces; no production data, secrets, or actual live function deployment.
alter table public.test_sessions add column exam_name text;
create table public.subtopics(id uuid primary key,code text unique not null,is_master_active boolean not null);
create table public.question_cire_catalog(subtopic_code text primary key,subtopic_id uuid,source_sha text,catalog jsonb);
alter table public.airx_exams add column enabled boolean not null default false,
 add column pattern_code text not null default 'CUSTOM',add column starts_at timestamptz not null default now()+interval '1 hour',
 add column ends_at timestamptz not null default now()+interval '2 hours',add column results_at timestamptz not null default now()+interval '3 hours';
create table public.questions(id uuid primary key);
create table public.airx_questions(
 id uuid primary key,exam_id uuid not null references public.airx_exams(id),source_question_id uuid not null references public.questions(id),
 position int not null,question_text text not null,option_a text not null,option_b text not null,option_c text not null,option_d text not null,
 correct_option text not null check(correct_option in ('A','B','C','D')),explanation text,marks numeric not null,negative_marks numeric not null,
 question_image_url text,latex_required boolean not null default false,unique(exam_id,position),unique(exam_id,source_question_id),unique(exam_id,id)
);
create table public.airx_question_usage(exam_id uuid references public.airx_exams(id),question_id uuid references public.questions(id),selection_method text,primary key(exam_id,question_id));
create table public.airx_attempts(exam_id uuid,user_id uuid,submitted_at timestamptz,primary key(exam_id,user_id));
create table public.airx_responses(exam_id uuid,user_id uuid,exam_question_id uuid,selected_option text,primary key(exam_id,user_id,exam_question_id));
alter table public.airx_questions enable row level security;
create function public.airx_note_question_selection() returns trigger language plpgsql security definer set search_path='' as $$
begin insert into public.airx_question_usage(exam_id,question_id,selection_method) values(new.exam_id,new.source_question_id,'manual') on conflict do nothing;return new;end $$;
create trigger airx_record_question_usage after insert on public.airx_questions for each row execute function public.airx_note_question_selection();

-- Synthetic native RPCs model the existing question snapshot, save, submit,
-- and scheduled result contract. Their simple fixture payloads make it
-- possible to prove that wrappers delegate and do not reimplement rankings.
create function public.airx_student_open(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
declare qs jsonb;
begin
 if not exists(select 1 from public.airx_exams where id=p_exam_id and state='announced' and enabled and starts_at<=now() and ends_at>now())
 then raise exception 'native exam not open' using errcode='42501';end if;
 insert into public.airx_attempts values(p_exam_id,auth.uid(),null) on conflict do nothing;
 if exists(select 1 from public.airx_attempts where exam_id=p_exam_id and user_id=auth.uid() and submitted_at is not null)
 then raise exception 'native already submitted';end if;
 select jsonb_agg(jsonb_build_object('id',id,'question_text',question_text,'option_a',option_a,'option_b',option_b,'option_c',option_c,'option_d',option_d) order by position)
 into qs from public.airx_questions where exam_id=p_exam_id;
 return jsonb_build_object('exam_id',p_exam_id,'questions',qs,'engine','native-fixture');
end $$;
create function public.airx_save_answer(p_exam_id uuid,p_question_id uuid,p_option text) returns jsonb language plpgsql security definer set search_path='' as $$
begin
 if not exists(select 1 from public.airx_attempts where exam_id=p_exam_id and user_id=auth.uid() and submitted_at is null) or
 not exists(select 1 from public.airx_questions where id=p_question_id and exam_id=p_exam_id)
 then raise exception 'native invalid attempt' using errcode='42501';end if;
 insert into public.airx_responses values(p_exam_id,auth.uid(),p_question_id,p_option)
 on conflict(exam_id,user_id,exam_question_id) do update set selected_option=excluded.selected_option;
 return jsonb_build_object('saved',true,'engine','native-fixture');
end $$;
create function public.airx_submit(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
begin update public.airx_attempts set submitted_at=now() where exam_id=p_exam_id and user_id=auth.uid() and submitted_at is null;
 if not found then raise exception 'native invalid attempt' using errcode='42501';end if;
 return jsonb_build_object('accepted',true,'engine','native-fixture');end $$;
create function public.airx_student_result(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
declare result jsonb;
begin
 if not exists(select 1 from public.airx_exams where id=p_exam_id and state='announced' and ends_at<=now() and results_at<=now())
 then raise exception 'native results locked' using errcode='42501';end if;
 with evaluated as (
  select a.user_id,coalesce(sum(case when r.selected_option is null then 0 when r.selected_option=q.correct_option then q.marks else -q.negative_marks end),0) score
  from public.airx_attempts a join public.airx_questions q on q.exam_id=a.exam_id
  left join public.airx_responses r on r.exam_id=a.exam_id and r.user_id=a.user_id and r.exam_question_id=q.id
  where a.exam_id=p_exam_id group by a.user_id
 ), ranked as (
  select e.*,rank() over(order by score desc) rank_no,(select count(*) from evaluated z where z.score<=e.score) at_or_below,count(*) over() participants from evaluated e
 ) select jsonb_build_object('score',score,'rank',rank_no,'percentile',round(100.0*at_or_below/nullif(participants,0),2),'engine','native-fixture') into result from ranked where user_id=auth.uid();
 if result is null then raise exception 'native no result' using errcode='42501';end if;return result;
end $$;
create function public.airx_admin_readiness(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
begin
 if not exists(select 1 from public.profiles where id=auth.uid() and role='admin') then raise exception 'admin required' using errcode='42501';end if;
 return jsonb_build_object('ready',exists(select 1 from public.airx_questions where exam_id=p_exam_id),'engine','native-fixture');
end $$;
revoke all on function public.airx_student_open(uuid),public.airx_save_answer(uuid,uuid,text),public.airx_submit(uuid),public.airx_student_result(uuid),public.airx_admin_readiness(uuid) from public,anon;
grant execute on function public.airx_student_open(uuid),public.airx_save_answer(uuid,uuid,text),public.airx_submit(uuid),public.airx_student_result(uuid),public.airx_admin_readiness(uuid) to authenticated,service_role;
