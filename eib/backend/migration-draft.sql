-- DRAFT ONLY: apply to an isolated Supabase staging project before production.
-- No changes to existing questions, CIRE, tests, memberships or workflows.
begin;
create schema eib_private;
revoke all on schema eib_private from public, anon, authenticated;
grant usage on schema eib_private to service_role;
create table eib_private.source_approvals (
  reference_id text primary key check (length(reference_id) between 1 and 200),
  evidence text not null check (length(btrim(evidence)) between 20 and 8000),
  approved_by uuid not null,
  approved_at timestamptz not null default now(),
  revoked_at timestamptz
);
create table eib_private.candidates (
  id uuid primary key default gen_random_uuid(),
  reference_id text not null references eib_private.source_approvals(reference_id),
  subtopic_code text not null check (subtopic_code ~ '^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$'),
  possibility_id text not null check (length(btrim(possibility_id)) between 1 and 200),
  catalog_revision text not null check (length(btrim(catalog_revision)) between 1 and 200),
  question text not null check (length(btrim(question)) between 10 and 12000),
  options jsonb not null check (jsonb_typeof(options) = 'array' and jsonb_array_length(options) = 4),
  correct_index integer not null check(correct_index between 0 and 3),
  explanation text not null check(length(btrim(explanation)) between 10 and 16000),
  created_by uuid not null,
  created_at timestamptz not null default now()
);
-- Exact normalized-text duplicate guard; semantic/cross-bank review is separate.
create unique index eib_candidate_text_unique on eib_private.candidates
  (md5(lower(regexp_replace(btrim(question), '[[:space:]]+', ' ', 'g'))));
create table eib_private.reviews (
  candidate_id uuid primary key references eib_private.candidates(id),
  reviewer uuid not null,
  academic_evidence text not null check(length(btrim(academic_evidence)) between 20 and 8000),
  originality_evidence text not null check(length(btrim(originality_evidence)) between 20 and 8000),
  mapping_evidence text not null check(length(btrim(mapping_evidence)) between 20 and 8000),
  verdict text not null check(verdict in ('pass','reject')),
  reviewed_at timestamptz not null default now()
);
create table eib_private.releases (
  candidate_id uuid primary key references eib_private.candidates(id),
  approved_by uuid not null,
  approved_at timestamptz not null default now(),
  revoked_at timestamptz,
  channel text not null check(channel in ('premium','airx'))
);
create table eib_private.audit (
  event_id bigint generated always as identity primary key,
  actor uuid not null,
  action text not null,
  target text not null,
  occurred_at timestamptz not null default now()
);
alter table eib_private.source_approvals enable row level security;
alter table eib_private.candidates enable row level security;
alter table eib_private.reviews enable row level security;
alter table eib_private.releases enable row level security;
alter table eib_private.audit enable row level security;
revoke all on all tables in schema eib_private from public, anon, authenticated;
revoke all on all sequences in schema eib_private from public, anon, authenticated;
grant select, insert, update on all tables in schema eib_private to service_role;
grant usage, select on all sequences in schema eib_private to service_role;

-- All writes are single transactions. The actor must come from the verified
-- server-side identity, never the browser. No student-facing API is created.
create function public.eib_admin_pilot(p_actor uuid, p_action text, p_payload jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  cid uuid;
  ref text;
  c eib_private.candidates%rowtype;
  r eib_private.reviews%rowtype;
  result jsonb;
begin
  if p_actor is null or jsonb_typeof(p_payload) is distinct from 'object' then
    raise exception 'invalid request';
  end if;
  -- Authoritative profile check, repeated on every database operation.
  if not exists(select 1 from public.profiles p where p.id=p_actor and p.role='admin' and p.is_active is true) then
    raise exception 'not authorized';
  end if;
  if p_action='list' then
    return coalesce((select jsonb_agg(to_jsonb(q)) from (
      select c0.id,c0.reference_id,c0.subtopic_code,c0.possibility_id,c0.catalog_revision,
        case when f.revoked_at is not null then 'source_revoked'
          when rel.revoked_at is not null then 'release_revoked'
          when rel.candidate_id is not null then 'approved_private'
          when rev.verdict='pass' then 'review_passed'
          when rev.verdict='reject' then 'rejected' else 'draft' end as state
      from eib_private.candidates c0
      join eib_private.source_approvals f on f.reference_id=c0.reference_id
      left join eib_private.reviews rev on rev.candidate_id=c0.id
      left join eib_private.releases rel on rel.candidate_id=c0.id
      order by c0.created_at desc,c0.id limit 200
    ) q),'[]'::jsonb);
  elsif p_action='get_candidate' then
    cid:=(p_payload->>'candidate_id')::uuid;
    select to_jsonb(c0) into result from eib_private.candidates c0 where c0.id=cid;
    if not found then raise exception 'candidate missing'; end if;
    return result;
  elsif p_action='approve_reference' then
    ref:=p_payload->>'reference_id';
    insert into eib_private.source_approvals(reference_id,evidence,approved_by)
      values(ref,p_payload->>'evidence',p_actor);
    result:=jsonb_build_object('reference_id',ref,'state','approved_for_analysis');
  elsif p_action='revoke_reference' then
    ref:=p_payload->>'reference_id';
    update eib_private.source_approvals set revoked_at=now() where reference_id=ref and revoked_at is null;
    if not found then raise exception 'reference missing or revoked'; end if;
    result:=jsonb_build_object('reference_id',ref,'state','revoked');
  elsif p_action='create_candidate' then
    ref:=p_payload->>'reference_id';
    perform 1 from eib_private.source_approvals where reference_id=ref and revoked_at is null for update;
    if not found then raise exception 'reference not cleared'; end if;
    if p_payload->>'content_type' is distinct from 'original_pyq_inspired' then raise exception 'invalid content type'; end if;
    if jsonb_typeof(p_payload->'options') is distinct from 'array' then raise exception 'invalid options'; end if;
    if (select count(distinct lower(regexp_replace(btrim(o.value #>> '{}'), '[[:space:]]+', ' ', 'g'))) from jsonb_array_elements(p_payload->'options') o(value)
        where jsonb_typeof(o.value)='string' and length(btrim(o.value #>> '{}')) between 1 and 4000) <> 4 then
      raise exception 'invalid options';
    end if;
    insert into eib_private.candidates(reference_id,subtopic_code,possibility_id,catalog_revision,question,options,correct_index,explanation,created_by)
      values(ref,p_payload->>'subtopic_code',p_payload->>'possibility_id',p_payload->>'catalog_revision',p_payload->>'question',
        p_payload->'options',(p_payload->>'correct_index')::integer,p_payload->>'explanation',p_actor) returning id into cid;
    result:=jsonb_build_object('candidate_id',cid,'state','draft');
  else
    cid:=(p_payload->>'candidate_id')::uuid;
    select * into c from eib_private.candidates where id=cid for update;
    if not found then raise exception 'candidate missing'; end if;
    if p_action='review' then
      perform 1 from eib_private.source_approvals where reference_id=c.reference_id and revoked_at is null for update;
      if not found or c.created_by=p_actor then raise exception 'reference blocked or self review'; end if;
      insert into eib_private.reviews(candidate_id,reviewer,academic_evidence,originality_evidence,mapping_evidence,verdict)
        values(cid,p_actor,p_payload->>'academic_evidence',p_payload->>'originality_evidence',p_payload->>'mapping_evidence',p_payload->>'verdict');
      result:=jsonb_build_object('candidate_id',cid,'state','review_recorded');
    elsif p_action='approve_private_release' then
      perform 1 from eib_private.source_approvals where reference_id=c.reference_id and revoked_at is null for update;
      if not found then raise exception 'reference blocked'; end if;
      select * into r from eib_private.reviews where candidate_id=cid;
      if not found or r.verdict <> 'pass' or r.reviewer=p_actor or r.reviewer=c.created_by then
        raise exception 'independent review and release approval required';
      end if;
      insert into eib_private.releases(candidate_id,approved_by,channel) values(cid,p_actor,p_payload->>'channel');
      result:=jsonb_build_object('candidate_id',cid,'state','approved_private','student_visible',false);
    elsif p_action='revoke_release' then
      update eib_private.releases set revoked_at=now() where candidate_id=cid and revoked_at is null;
      if not found then raise exception 'release missing or revoked'; end if;
      result:=jsonb_build_object('candidate_id',cid,'state','release_revoked','student_visible',false);
    else raise exception 'unknown action';
    end if;
  end if;
  insert into eib_private.audit(actor,action,target) values(p_actor,p_action,coalesce(cid::text,ref));
  return result;
end; $$;
revoke all on function public.eib_admin_pilot(uuid,text,jsonb) from public, anon, authenticated;
grant execute on function public.eib_admin_pilot(uuid,text,jsonb) to service_role;
commit;
