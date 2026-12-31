-- DRAFT: only after migration-draft.sql. No existing table changes or question
-- publication. Disabled by default even if installed; CI enables synthetic gate.
begin;
create table eib_private.delivery_control (
  singleton boolean primary key default true check(singleton),
  premium_delivery_enabled boolean not null default false
);
insert into eib_private.delivery_control(singleton) values(true);
create table eib_private.delivery_manifests (
  id uuid primary key default gen_random_uuid(),
  channel text not null check(channel in ('premium','airx')),
  scope_id uuid not null,
  prepared_by uuid not null,
  prepared_at timestamptz not null default now(),
  unique(channel,scope_id)
);
create table eib_private.delivery_items (
  manifest_id uuid not null references eib_private.delivery_manifests(id),
  position integer not null check(position between 1 and 200),
  candidate_id uuid not null references eib_private.candidates(id),
  primary key(manifest_id,position),
  unique(manifest_id,candidate_id)
);
alter table eib_private.delivery_control enable row level security;
alter table eib_private.delivery_manifests enable row level security;
alter table eib_private.delivery_items enable row level security;
revoke all on eib_private.delivery_control,eib_private.delivery_manifests,eib_private.delivery_items from public,anon,authenticated;
grant select,insert,update on eib_private.delivery_manifests,eib_private.delivery_items to service_role;
grant select on eib_private.delivery_control to service_role;

-- Lock eligibility rows until transaction ends. Whole-paper fail-closed if
-- any question is revoked, unreviewed, wrong-channel or missing.
create function eib_private.lock_delivery_candidate(p_id uuid,p_channel text)
returns boolean language plpgsql security invoker set search_path='' as $$
begin
  perform 1 from eib_private.candidates c
    join eib_private.source_approvals s on s.reference_id=c.reference_id
    join eib_private.reviews v on v.candidate_id=c.id
    join eib_private.releases r on r.candidate_id=c.id
    where c.id=p_id and s.revoked_at is null and r.revoked_at is null
      and r.channel=p_channel and v.verdict='pass'
      and v.reviewer<>c.created_by and v.reviewer<>r.approved_by
    for share of c,s,v,r;
  return found;
end $$;
revoke all on function eib_private.lock_delivery_candidate(uuid,text) from public,anon,authenticated;
grant execute on function eib_private.lock_delivery_candidate(uuid,text) to service_role;

-- Only the server may prepare a manifest; actor must be verified by the EIB
-- admin boundary. No insertion into questions, tests, test_sessions or AIR-X.
create function public.eib_prepare_delivery(p_actor uuid,p_channel text,p_scope_id uuid,p_candidate_ids uuid[])
returns jsonb language plpgsql security invoker set search_path='' as $$
declare mid uuid; cid uuid; n int;
begin
  if p_actor is null or not exists(select 1 from public.profiles where id=p_actor and role='admin' and is_active is true) then
    raise exception 'not authorized' using errcode='42501';
  end if;
  n:=cardinality(p_candidate_ids);
  if p_channel is null or p_channel not in ('premium','airx') or p_scope_id is null
    or n is null or n<1 or n>200
    or n<>(select count(distinct x) from unnest(p_candidate_ids) u(x)) then
    raise exception 'invalid manifest' using errcode='22023';
  end if;
  if p_channel='premium' then
    if n>20 then raise exception 'practice limit is 20'; end if;
    perform 1 from public.test_sessions t where t.id=p_scope_id and t.session_type='eib_pyq'
      and t.user_id is not null and t.submitted_at is null and t.started_at<=clock_timestamp() and t.expires_at>clock_timestamp() for share;
  else
    perform 1 from public.airx_exams e where e.id=p_scope_id and e.state='draft' for share;
  end if;
  if not found then raise exception 'invalid exam scope' using errcode='42501'; end if;
  for cid in select x from unnest(p_candidate_ids) u(x) order by x loop
    if not eib_private.lock_delivery_candidate(cid,p_channel) then
      raise exception 'candidate not releasable' using errcode='42501';
    end if;
  end loop;
  insert into eib_private.delivery_manifests(channel,scope_id,prepared_by) values(p_channel,p_scope_id,p_actor) returning id into mid;
  insert into eib_private.delivery_items(manifest_id,position,candidate_id)
    select mid,ord::int,x from unnest(p_candidate_ids) with ordinality u(x,ord);
  insert into eib_private.audit(actor,action,target) values(p_actor,'prepare_delivery',mid::text);
  return jsonb_build_object('manifest_id',mid,'channel',p_channel,'question_count',n,'student_visible',false);
end $$;
revoke all on function public.eib_prepare_delivery(uuid,text,uuid,uuid[]) from public,anon,authenticated;
grant execute on function public.eib_prepare_delivery(uuid,text,uuid,uuid[]) to service_role;

-- Student RPC: derives identity from authenticated JWT context, never from
-- user parameters. Security definer is limited to a fixed answer-free
-- projection because ordinary students must not read the private tables.
-- Existing authoritative subscription/session functions are invoked IN this
-- transaction. No scoring, answer submission or live delivery is enabled.
create function public.eib_premium_paper(p_session_id uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); membership jsonb; paid_session jsonb; mid uuid; cid uuid; result jsonb; deadline timestamptz;
begin
  if u is null or not exists(select 1 from public.profiles where id=u and lower(role)='student' and is_active is true) then
    raise exception 'not authorized' using errcode='42501';
  end if;
  perform 1 from eib_private.delivery_control where singleton and premium_delivery_enabled for share;
  if not found then raise exception 'delivery disabled' using errcode='42501'; end if;
  membership:=public.examhub_subscription_status();
  if membership->>'plan' is distinct from 'premium' or membership->'can_pyq' is distinct from 'true'::jsonb
    or membership->'legacy_pending_review' is distinct from 'false'::jsonb or
    coalesce((membership->>'expires_at')::timestamptz<=clock_timestamp(),true) then
    raise exception 'active premium required' using errcode='42501';
  end if;
  paid_session:=public.examhub_student_session_status();
  if paid_session->'allowed' is distinct from 'true'::jsonb or paid_session->'paid' is distinct from 'true'::jsonb
    or paid_session->>'code' is distinct from 'OK' then
    raise exception 'current paid session required' using errcode='42501';
  end if;
  select t.expires_at into deadline from public.test_sessions t where t.id=p_session_id and t.user_id=u
    and t.session_type='eib_pyq' and t.submitted_at is null and t.started_at<=clock_timestamp()
    and t.expires_at>clock_timestamp() for share;
  if not found then raise exception 'session unavailable' using errcode='42501'; end if;
  select m.id into mid from eib_private.delivery_manifests m where channel='premium' and scope_id=p_session_id for share;
  if not found then raise exception 'paper unavailable' using errcode='42501'; end if;
  for cid in select candidate_id from eib_private.delivery_items where manifest_id=mid order by candidate_id loop
    if not eib_private.lock_delivery_candidate(cid,'premium') then
      raise exception 'paper unavailable' using errcode='42501';
    end if;
  end loop;
  if clock_timestamp()>=deadline or clock_timestamp()>=(membership->>'expires_at')::timestamptz then
    raise exception 'session unavailable' using errcode='42501';
  end if;
  select jsonb_agg(jsonb_build_object('id',c.id,'position',i.position,'question_text',c.question,
    'options',c.options) order by i.position) into result
    from eib_private.delivery_items i join eib_private.candidates c on c.id=i.candidate_id where i.manifest_id=mid;
  if result is null then raise exception 'paper unavailable' using errcode='42501'; end if;
  return jsonb_build_object('session_id',p_session_id,'expires_at',deadline,'questions',result);
end $$;
revoke all on function public.eib_premium_paper(uuid) from public,anon,authenticated;
grant execute on function public.eib_premium_paper(uuid) to authenticated;

-- AIR-X bridge: private preview only. Produces the existing A/B/C/D snapshot
-- shape for authorized server review; NOT inserted into airx_questions.
-- Existing AIR-X source_question_id/provenance, question usage, scoring and
-- revocation-at-open/result must be integrated before any student exposure.
create function public.eib_airx_manifest_preview(p_actor uuid,p_exam_id uuid)
returns jsonb language plpgsql security invoker set search_path='' as $$
declare mid uuid; cid uuid; result jsonb;
begin
  if p_actor is null or not exists(select 1 from public.profiles where id=p_actor and role='admin' and is_active is true) then
    raise exception 'not authorized' using errcode='42501';
  end if;
  perform 1 from public.airx_exams where id=p_exam_id and state='draft' for share;
  if not found then raise exception 'draft exam required' using errcode='42501'; end if;
  select id into mid from eib_private.delivery_manifests where channel='airx' and scope_id=p_exam_id for share;
  if not found then raise exception 'manifest unavailable' using errcode='42501'; end if;
  for cid in select candidate_id from eib_private.delivery_items where manifest_id=mid order by candidate_id loop
    if not eib_private.lock_delivery_candidate(cid,'airx') then raise exception 'manifest unavailable' using errcode='42501'; end if;
  end loop;
  select jsonb_agg(jsonb_build_object('eib_candidate_id',c.id,'position',i.position,'question_text',c.question,
    'option_a',c.options->>0,'option_b',c.options->>1,'option_c',c.options->>2,'option_d',c.options->>3,
    'correct_option',substr('ABCD',c.correct_index+1,1),'explanation',c.explanation) order by i.position)
    into result from eib_private.delivery_items i join eib_private.candidates c on c.id=i.candidate_id where i.manifest_id=mid;
  if result is null then raise exception 'manifest unavailable' using errcode='42501'; end if;
  return jsonb_build_object('exam_id',p_exam_id,'student_visible',false,'preview_only',true,'questions',result);
end $$;
revoke all on function public.eib_airx_manifest_preview(uuid,uuid) from public,anon,authenticated;
grant execute on function public.eib_airx_manifest_preview(uuid,uuid) to service_role;
commit;
