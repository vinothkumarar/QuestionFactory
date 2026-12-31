-- Owner-approved installation only; no role, profile or native exam modifications.
begin;
set local lock_timeout='3s';
set local statement_timeout='90s';
do $guard$
begin
 if (select premium_delivery_enabled from eib_private.delivery_control where singleton) is distinct from false then
  raise exception 'delivery must remain off';
 end if;
 if (select count(*) from public.profiles where role='super_admin' and is_active is true)<>1 then
  raise exception 'expected precisely one existing active owner';
 end if;
end $guard$;
create table eib_private.pilot_admin_allowlist (
 user_id uuid primary key references public.profiles(id),
 added_at timestamptz not null default now(),
 revoked_at timestamptz
);
alter table eib_private.pilot_admin_allowlist enable row level security;
revoke all on eib_private.pilot_admin_allowlist from public,anon,authenticated,service_role;
grant select on eib_private.pilot_admin_allowlist to service_role;
insert into eib_private.pilot_admin_allowlist(user_id)
 select id from public.profiles where role='super_admin' and is_active is true;
create or replace function public.eib_admin_pilot(p_actor uuid, p_action text, p_payload jsonb)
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
  if not exists(select 1 from public.profiles p join eib_private.pilot_admin_allowlist a on a.user_id=p.id
      where p.id=p_actor and p.role='super_admin' and p.is_active is true and a.revoked_at is null) then
    raise exception 'not authorized' using errcode='42501';
  end if;
  if p_action is null or p_action not in ('list','get_candidate') then
    raise exception 'read-only pilot' using errcode='42501';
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

revoke all on function public.eib_admin_pilot(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.eib_admin_pilot(uuid,text,jsonb) to service_role;
-- Verify and maintain the double student lock (including when applied in CI).
revoke execute on function public.eib_premium_paper(uuid), public.eib_submit_premium(uuid,jsonb),
 public.eib_premium_result(uuid), public.eib_start_premium(text,integer), public.eib_premium_history(integer,integer)
 from public,anon,authenticated,service_role;
do $guard$
begin
 if (select count(*) from eib_private.pilot_admin_allowlist)<>1
 or has_table_privilege('authenticated','eib_private.pilot_admin_allowlist','SELECT,INSERT,UPDATE,DELETE')
 or has_table_privilege('service_role','eib_private.pilot_admin_allowlist','INSERT,UPDATE,DELETE')
 or exists(select 1 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'eib_%' and (has_function_privilege('anon',p.oid,'EXECUTE') or has_function_privilege('authenticated',p.oid,'EXECUTE')))
 then raise exception 'unsafe owner pilot grants'; end if;
end $guard$;
-- Read-only authorization smoke under the same service-role used by Edge.
-- Derive the authorized actor internally; never print account identifiers.
set local role service_role;
do $smoke$
declare owner_id uuid; denied boolean:=false;
begin
 select user_id into strict owner_id from eib_private.pilot_admin_allowlist;
 if jsonb_typeof(public.eib_admin_pilot(owner_id,'list','{}'::jsonb)) is distinct from 'array' then
  raise exception 'owner list failed';
 end if;
 begin
  perform public.eib_admin_pilot(owner_id,'approve_private_release','{}'::jsonb);
 exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'pilot writes not blocked';end if;
 denied:=false;
 begin
  perform public.eib_admin_pilot((select id from public.profiles where role='student' and is_active is true limit 1),'list','{}'::jsonb);
 exception when insufficient_privilege or raise_exception then denied:=true;end;
 if not denied then raise exception 'student allowed';end if;
end $smoke$;
reset role;
commit;
