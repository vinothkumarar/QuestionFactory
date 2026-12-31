-- DRAFT ONLY. Changes existing AIR-X schema/function entry points, so this
-- requires separate production approval and real Auth/portal regression.
-- CUSTOM, all-EIB draft papers only; fixed-pattern JEE/ mixed papers excluded.
begin;
-- Do not install the bridge if ordinary users can directly read/write the
-- native answer-bearing table. Existing Exam-Hub ACL was verified read-only.
do $$
begin
 if has_table_privilege('anon','public.airx_questions','SELECT,INSERT,UPDATE,DELETE')
 or has_table_privilege('authenticated','public.airx_questions','SELECT,INSERT,UPDATE,DELETE')
 then raise exception 'native snapshot ACL unsafe';end if;
end $$;
alter table eib_private.delivery_control
 add column airx_draft_bridge_enabled boolean not null default false,
 add column airx_student_delivery_enabled boolean not null default false;
alter table public.airx_questions alter column source_question_id drop not null,
 add column eib_candidate_id uuid references eib_private.candidates(id),
 add constraint airx_exactly_one_provenance check(num_nonnulls(source_question_id,eib_candidate_id)=1);
create unique index airx_eib_candidate_per_exam on public.airx_questions(exam_id,eib_candidate_id) where eib_candidate_id is not null;
create table eib_private.airx_native_usage (
 candidate_id uuid primary key references eib_private.candidates(id),
 native_question_id uuid not null unique, exam_id uuid not null,
 manifest_id uuid not null, position int not null, marks numeric not null check(marks>0 and marks<=1000),
 negative_marks numeric not null check(negative_marks>=0 and negative_marks<=1000), attached_by uuid not null,
 attached_at timestamptz not null default now(),
 foreign key(manifest_id,candidate_id) references eib_private.delivery_items(manifest_id,candidate_id),
 unique(exam_id,position)
);
create index eib_airx_native_exam on eib_private.airx_native_usage(exam_id);
alter table eib_private.airx_native_usage enable row level security;
revoke all on eib_private.airx_native_usage from public,anon,authenticated;
grant select,insert on eib_private.airx_native_usage to service_role;

-- Preserve existing normal-bank trigger exactly for normal questions; EIB
-- usage is recorded separately, never by inserting a fabricated normal ID.
create or replace function public.airx_note_question_selection()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.eib_candidate_id is not null then return new;end if;
 insert into public.airx_question_usage(exam_id,question_id,selection_method)
 values(new.exam_id,new.source_question_id,case when current_setting('airx.selection_mode',true)='auto' then 'auto' else 'manual' end)
 on conflict do nothing;
 return new;
end $$;

create function eib_private.airx_native_guard()
returns trigger language plpgsql security definer set search_path='' as $$
declare u eib_private.airx_native_usage%rowtype; c eib_private.candidates%rowtype;
begin
 if tg_op in ('UPDATE','DELETE') then
   if old.eib_candidate_id is not null then raise exception 'EIB snapshot is immutable; cancel the draft instead' using errcode='42501';end if;
   if tg_op='DELETE' then return old;end if;
 end if;
 if new.eib_candidate_id is null then
   if exists(select 1 from eib_private.airx_native_usage where exam_id=new.exam_id) then
     raise exception 'Mixed EIB and normal-bank paper is not enabled' using errcode='42501';end if;
   return new;
 end if;
 if tg_op<>'INSERT' then raise exception 'EIB provenance cannot be assigned to an existing normal question' using errcode='42501';end if;
 perform 1 from eib_private.delivery_control where singleton and airx_draft_bridge_enabled for share;
 if not found then raise exception 'EIB draft bridge disabled' using errcode='42501';end if;
 perform 1 from public.airx_exams where id=new.exam_id and state='draft' and not enabled and pattern_code='CUSTOM' for share;
 if not found then raise exception 'CUSTOM draft required' using errcode='42501';end if;
 select * into u from eib_private.airx_native_usage where candidate_id=new.eib_candidate_id and native_question_id=new.id and exam_id=new.exam_id;
 if not found or not eib_private.lock_delivery_candidate(new.eib_candidate_id,'airx') or not eib_private.current_catalog_path(new.eib_candidate_id)
 then raise exception 'unapproved EIB provenance' using errcode='42501';end if;
 select * into c from eib_private.candidates where id=new.eib_candidate_id;
 if new.source_question_id is not null or new.position<>u.position or new.marks<>u.marks or new.negative_marks<>u.negative_marks
 or new.question_text is distinct from c.question or new.option_a is distinct from c.options->>0
 or new.option_b is distinct from c.options->>1 or new.option_c is distinct from c.options->>2 or new.option_d is distinct from c.options->>3
 or new.correct_option is distinct from substr('ABCD',c.correct_index+1,1) or new.explanation is distinct from c.explanation
 or new.question_image_url is not null or new.latex_required is distinct from false
 then raise exception 'EIB snapshot mismatch' using errcode='42501';end if;
 return new;
end $$;
revoke all on function eib_private.airx_native_guard() from public,anon,authenticated;
create trigger eib_airx_native_guard before insert or update or delete on public.airx_questions
for each row execute function eib_private.airx_native_guard();

-- This RPC is only reachable through verified admin Edge routing.
-- Atomically attaches an immutable, fully EIB paper to an EMPTY CUSTOM draft.
-- Non-reuse is enforced globally on the candidate ID even after cancellation.
create function public.eib_attach_airx_native(p_actor uuid,p_exam_id uuid,p_marks numeric default 4,p_negative_marks numeric default 1)
returns jsonb language plpgsql security definer set search_path='' as $$
declare mid uuid; cid uuid; native_id uuid; rec record; n int;
begin
 if p_actor is null or not exists(select 1 from public.profiles where id=p_actor and role='admin' and is_active is true)
 then raise exception 'not authorized' using errcode='42501';end if;
 if p_marks is null or p_marks<=0 or p_marks>1000 or p_negative_marks is null or p_negative_marks<0 or p_negative_marks>1000
 then raise exception 'invalid marks' using errcode='22023';end if;
 perform 1 from eib_private.delivery_control where singleton and airx_draft_bridge_enabled for share;
 if not found then raise exception 'EIB draft bridge disabled' using errcode='42501';end if;
 perform 1 from public.airx_exams where id=p_exam_id and state='draft' and not enabled and pattern_code='CUSTOM'
  and starts_at>clock_timestamp() and ends_at>starts_at and results_at>=ends_at for update;
 if not found then raise exception 'future CUSTOM draft required' using errcode='42501';end if;
 if exists(select 1 from public.airx_questions where exam_id=p_exam_id) or exists(select 1 from eib_private.airx_native_usage where exam_id=p_exam_id)
 then raise exception 'draft must be empty' using errcode='42501';end if;
 select id into mid from eib_private.delivery_manifests where channel='airx' and scope_id=p_exam_id for share;
 if not found then raise exception 'manifest unavailable' using errcode='42501';end if;
 select count(*) into n from eib_private.delivery_items where manifest_id=mid;
 if n<1 or n>200 then raise exception 'invalid paper size' using errcode='22023';end if;
 for cid in select candidate_id from eib_private.delivery_items where manifest_id=mid order by candidate_id loop
   if not eib_private.lock_delivery_candidate(cid,'airx') or not eib_private.current_catalog_path(cid)
   or exists(select 1 from eib_private.airx_native_usage where candidate_id=cid)
   then raise exception 'candidate unavailable or reused' using errcode='42501';end if;
 end loop;
 for rec in select i.position,c.* from eib_private.delivery_items i join eib_private.candidates c on c.id=i.candidate_id
  where i.manifest_id=mid order by i.position loop
   native_id:=gen_random_uuid();
   insert into eib_private.airx_native_usage(candidate_id,native_question_id,exam_id,manifest_id,position,marks,negative_marks,attached_by)
   values(rec.id,native_id,p_exam_id,mid,rec.position,p_marks,p_negative_marks,p_actor);
   insert into public.airx_questions(id,exam_id,source_question_id,eib_candidate_id,position,question_text,option_a,option_b,option_c,option_d,
      correct_option,explanation,marks,negative_marks,question_image_url,latex_required)
   values(native_id,p_exam_id,null,rec.id,rec.position,rec.question,rec.options->>0,rec.options->>1,rec.options->>2,rec.options->>3,
     substr('ABCD',rec.correct_index+1,1),rec.explanation,p_marks,p_negative_marks,null,false);
 end loop;
 insert into eib_private.audit(actor,action,target) values(p_actor,'attach_airx_native',p_exam_id::text);
 return jsonb_build_object('exam_id',p_exam_id,'question_count',n,'state','draft','student_visible',false,'provenance','eib');
end $$;
revoke all on function public.eib_attach_airx_native(uuid,uuid,numeric,numeric) from public,anon,authenticated;
grant execute on function public.eib_attach_airx_native(uuid,uuid,numeric,numeric) to service_role;

-- Scope guard checks immutable provenance, whole-paper completeness, release
-- revocation and global student gate. Ordinary exams return immediately.
create function eib_private.assert_native_airx(p_exam_id uuid,p_catalog_current boolean default false)
returns boolean language plpgsql security invoker set search_path='' as $$
declare mid uuid; n int; cid uuid;
begin
 -- Serialize against draft attachment/announcement even if scope was ordinary.
 perform 1 from public.airx_exams where id=p_exam_id for share;
 if not found then return false;end if;
 if not exists(select 1 from eib_private.airx_native_usage where exam_id=p_exam_id)
   and not exists(select 1 from public.airx_questions where exam_id=p_exam_id and eib_candidate_id is not null) then return false;end if;
 perform 1 from eib_private.delivery_control where singleton and airx_student_delivery_enabled for share;
 if not found then raise exception 'EIB AIR-X delivery disabled' using errcode='42501';end if;
 perform 1 from public.airx_exams where id=p_exam_id and pattern_code='CUSTOM' for share;
 if not found then raise exception 'EIB AIR-X unavailable' using errcode='42501';end if;
 select id into mid from eib_private.delivery_manifests where channel='airx' and scope_id=p_exam_id for share;
 if not found then raise exception 'EIB AIR-X unavailable' using errcode='42501';end if;
 select count(*) into n from eib_private.delivery_items where manifest_id=mid;
 if n<1 or n<>(select count(*) from public.airx_questions where exam_id=p_exam_id) or
 n<>(select count(*) from eib_private.airx_native_usage u join public.airx_questions q on q.id=u.native_question_id
     and q.exam_id=u.exam_id and q.eib_candidate_id=u.candidate_id and q.position=u.position
     and q.marks=u.marks and q.negative_marks=u.negative_marks
     join eib_private.delivery_items i on i.manifest_id=u.manifest_id and i.candidate_id=u.candidate_id and i.position=u.position
     where u.exam_id=p_exam_id and u.manifest_id=mid)
 then raise exception 'EIB AIR-X manifest mismatch' using errcode='42501';end if;
 for cid in select candidate_id from eib_private.delivery_items where manifest_id=mid order by candidate_id loop
   if not eib_private.lock_delivery_candidate(cid,'airx') or (p_catalog_current and not eib_private.current_catalog_path(cid))
   then raise exception 'EIB AIR-X unavailable' using errcode='42501';end if;
 end loop;
 return true;
end $$;
revoke all on function eib_private.assert_native_airx(uuid,boolean) from public,anon,authenticated,service_role;

create function eib_private.guard_airx_announcement()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if exists(select 1 from eib_private.airx_native_usage where exam_id=old.id) then
   if new.pattern_code<>'CUSTOM' then raise exception 'EIB fixed patterns not enabled' using errcode='42501';end if;
   if (new.state='announced' and old.state<>'announced') or (new.enabled and not old.enabled) then
      perform eib_private.assert_native_airx(old.id,true);
   end if;
 end if;
 return new;
end $$;
revoke all on function eib_private.guard_airx_announcement() from public,anon,authenticated;
create trigger eib_airx_announcement_guard before update on public.airx_exams
for each row execute function eib_private.guard_airx_announcement();

-- Guard EIB-only native student entry points. Existing native implementations
-- are preserved verbatim under a non-exposed private schema; ordinary AIR-X
-- delegates unchanged. No direct execution of the preserved originals.
create function eib_private.require_airx_student(p_exam_id uuid)
returns void language plpgsql security invoker set search_path='' as $$
declare u uuid:=auth.uid();m jsonb;d jsonb;
begin
 if not eib_private.assert_native_airx(p_exam_id,false) then return; end if;
 if u is null or not exists(select 1 from public.profiles where id=u and lower(role)='student' and is_active is true)
 then raise exception 'not authorized' using errcode='42501';end if;
 m:=public.examhub_subscription_status();d:=public.examhub_student_session_status();
 if m->>'plan' is distinct from 'premium' or m->'can_airx' is distinct from 'true'::jsonb
 or m->'legacy_pending_review' is distinct from 'false'::jsonb or coalesce((m->>'expires_at')::timestamptz<=clock_timestamp(),true)
 or d->'allowed' is distinct from 'true'::jsonb or d->'paid' is distinct from 'true'::jsonb or d->>'code' is distinct from 'OK'
 then raise exception 'current Premium session required' using errcode='42501';end if;
end $$;
revoke all on function eib_private.require_airx_student(uuid) from public,anon,authenticated,service_role;

alter function public.airx_student_open(uuid) set schema eib_private;
alter function public.airx_save_answer(uuid,uuid,text) set schema eib_private;
alter function public.airx_submit(uuid) set schema eib_private;
alter function public.airx_student_result(uuid) set schema eib_private;
revoke all on function eib_private.airx_student_open(uuid),eib_private.airx_save_answer(uuid,uuid,text),eib_private.airx_submit(uuid),eib_private.airx_student_result(uuid) from public,anon,authenticated,service_role;

create function public.airx_student_open(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
begin perform eib_private.require_airx_student(p_exam_id);return eib_private.airx_student_open(p_exam_id);end $$;
create function public.airx_save_answer(p_exam_id uuid,p_question_id uuid,p_option text) returns jsonb language plpgsql security definer set search_path='' as $$
begin perform eib_private.require_airx_student(p_exam_id);return eib_private.airx_save_answer(p_exam_id,p_question_id,p_option);end $$;
create function public.airx_submit(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
begin perform eib_private.require_airx_student(p_exam_id);return eib_private.airx_submit(p_exam_id);end $$;
create function public.airx_student_result(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
begin perform eib_private.require_airx_student(p_exam_id);return eib_private.airx_student_result(p_exam_id);end $$;
revoke all on function public.airx_student_open(uuid),public.airx_save_answer(uuid,uuid,text),public.airx_submit(uuid),public.airx_student_result(uuid) from public,anon,authenticated;
grant execute on function public.airx_student_open(uuid),public.airx_save_answer(uuid,uuid,text),public.airx_submit(uuid),public.airx_student_result(uuid) to authenticated,service_role;
alter function public.airx_admin_readiness(uuid) set schema eib_private;
revoke all on function eib_private.airx_admin_readiness(uuid) from public,anon,authenticated,service_role;
create function public.airx_admin_readiness(p_exam_id uuid) returns jsonb language plpgsql security definer set search_path='' as $$
declare r jsonb;
begin
 r:=eib_private.airx_admin_readiness(p_exam_id);
 if exists(select 1 from eib_private.airx_native_usage where exam_id=p_exam_id) then
  begin
   perform eib_private.assert_native_airx(p_exam_id,true);
   return r||jsonb_build_object('eib_provenance',true,'eib_release_ready',true);
  exception when insufficient_privilege then
   return r||jsonb_build_object('ready',false,'eib_provenance',true,'eib_release_ready',false);
  end;
 end if;
 return r;
end $$;
revoke all on function public.airx_admin_readiness(uuid) from public,anon,authenticated;
grant execute on function public.airx_admin_readiness(uuid) to authenticated,service_role;
commit;
