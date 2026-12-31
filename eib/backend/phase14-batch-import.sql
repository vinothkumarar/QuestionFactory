-- Additive owner-only private intake. No modification of existing CIRE or question tables.
begin;
set local lock_timeout='3s';
do $$begin
 if (select premium_delivery_enabled from eib_private.delivery_control where singleton) is distinct from false then
  raise exception 'student delivery must remain disabled'; end if;
end $$;
-- Use authoritative source revision when present; otherwise fingerprint the exact
-- current JSONB content inside EIB, never update CIRE or invent source_sha.
create function eib_private.catalog_revision(p_source_sha text,p_catalog jsonb)
returns text language sql immutable security invoker set search_path='' as $$
 select case when nullif(btrim(p_source_sha),'') is not null then p_source_sha
  when p_catalog is not null then 'content-sha256:'||encode(sha256(convert_to(p_catalog::text,'UTF8')),'hex') else null end
$$;
revoke all on function eib_private.catalog_revision(text,jsonb) from public,anon,authenticated;
grant execute on function eib_private.catalog_revision(text,jsonb) to service_role;
-- Keep existing EIB release/delivery revalidation consistent with the same
-- fallback (not a source permission or automatic mapping approval).
create or replace function eib_private.current_catalog_path(p_candidate uuid)
returns boolean language sql stable security invoker set search_path='' as $$
 select coalesce((select count(*)=1
   from eib_private.candidates c
   join public.subtopics s on s.code=c.subtopic_code and s.is_master_active is true
   join public.question_cire_catalog cat on cat.subtopic_code=c.subtopic_code and cat.subtopic_id=s.id
     and eib_private.catalog_revision(cat.source_sha,cat.catalog)=c.catalog_revision and cat.catalog->'_cire_review'->>'status'='active'
   cross join lateral jsonb_array_elements(case when jsonb_typeof(cat.catalog->'concepts')='array' then cat.catalog->'concepts' else '[]'::jsonb end) co
   cross join lateral jsonb_array_elements(case when jsonb_typeof(co->'patterns')='array' then co->'patterns' else '[]'::jsonb end) qp
   cross join lateral jsonb_array_elements(case when jsonb_typeof(qp->'possibilities')='array' then qp->'possibilities' else '[]'::jsonb end) p
   where c.id=p_candidate and p->>'id'=c.possibility_id
     and lower(coalesce(p->>'status','')) not in ('rejected','disabled','archived','deprecated','inactive','retired','deleted','needs_correction','invalid','blocked','quarantined')),false)
$$;
revoke all on function eib_private.current_catalog_path(uuid) from public,anon,authenticated;
grant execute on function eib_private.current_catalog_path(uuid) to service_role;

create table eib_private.batch_import_provenance(
 reference_id text not null references eib_private.source_approvals(reference_id),
 draft_id text not null check(length(btrim(draft_id)) between 1 and 200),
 candidate_id uuid not null unique references eib_private.candidates(id),
 payload_sha text not null check(length(payload_sha)=64),
 target_difficulty text not null check(target_difficulty in ('S1','S2','S3','S4')),
 mapping_evidence text not null check(length(btrim(mapping_evidence)) between 20 and 8000),
 imported_by uuid not null,
 imported_at timestamptz not null default now(),
 primary key(reference_id,draft_id)
);
alter table eib_private.batch_import_provenance enable row level security;
revoke all on eib_private.batch_import_provenance from public,anon,authenticated,service_role;
grant select,insert on eib_private.batch_import_provenance to service_role;

create function public.eib_owner_batch(p_actor uuid,p_mode text,p_rows jsonb)
returns jsonb language plpgsql security invoker set search_path='' as $fn$
declare
 item jsonb; opts jsonb; blockers text[]; output jsonb:='[]'; result jsonb; rownum int:=0;
 ref text; did text; v_code text; diff text; pid text; rev text; choice text; qtext text; norm text;
 sid uuid; cat jsonb; live_rev text; paths jsonb; matches int; total_matches int; sha text; existing eib_private.batch_import_provenance%rowtype;
 ready int:=0; repeated int:=0; imported int:=0; cid uuid; valid_rows jsonb:='[]'; r jsonb; answer_idx int;
begin
 if p_actor is null or not exists(select 1 from public.profiles p join eib_private.pilot_admin_allowlist a on a.user_id=p.id
  where p.id=p_actor and p.role='super_admin' and p.is_active and a.revoked_at is null) then
  raise exception 'not authorized' using errcode='42501'; end if;
 if p_mode is null or p_mode not in ('preview','import') or jsonb_typeof(p_rows) is distinct from 'array' then
  raise exception 'invalid batch' using errcode='22023';end if;
 if jsonb_array_length(p_rows) not between 1 and 20 or octet_length(p_rows::text)>262144 then
  raise exception 'batch limit is 20 rows or 256 KiB' using errcode='22023';end if;
 if (select premium_delivery_enabled from eib_private.delivery_control where singleton) is distinct from false then
  raise exception 'disabled pilot only' using errcode='42501';end if;
 if p_mode='import' then
  if not pg_try_advisory_xact_lock(145014,14) then raise exception 'another EIB import is running' using errcode='55P03';end if;
  perform set_config('lock_timeout','1500ms',true);
  -- Do not turn off or alter existing delivery, role or CIRE controls.
  perform 1 from eib_private.delivery_control where singleton and not premium_delivery_enabled;
  if not found then raise exception 'delivery gate changed' using errcode='42501';end if;
 end if;
 for item in select value from jsonb_array_elements(p_rows)
 loop
  rownum:=rownum+1;blockers:='{}';paths:='[]';sid:=null;cat:=null;live_rev:=null;matches:=0;total_matches:=0;
  if jsonb_typeof(item) is distinct from 'object' then
   output:=output||jsonb_build_array(jsonb_build_object('row',rownum,'blockers',array['invalid_row'],'state','blocked'));continue;
  end if;
  ref:=item->>'reference_id';did:=item->>'draft_id';v_code:=item->>'subtopic_code';diff:=item->>'target_difficulty';
  pid:=item->>'possibility_id';rev:=item->>'catalog_revision';choice:=item->>'correct_option';qtext:=item->>'question_text';
  sha:=encode(sha256(convert_to(item::text,'UTF8')),'hex');
  norm:=lower(regexp_replace(btrim(qtext),'[[:space:]]+',' ','g'));
  opts:=jsonb_build_array(item->'option_a',item->'option_b',item->'option_c',item->'option_d');
  if jsonb_typeof(item->'draft_id') is distinct from 'string' or coalesce(length(btrim(did)),0) not between 1 and 200
    or jsonb_typeof(item->'reference_id') is distinct from 'string' or coalesce(length(btrim(ref)),0) not between 1 and 200 then blockers:=array_append(blockers,'invalid_identity');end if;
  if v_code is null or v_code !~ '^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$' then blockers:=array_append(blockers,'invalid_subtopic');end if;
  if diff is null or diff not in ('S1','S2','S3','S4') or item->>'question_type' is distinct from 'MCQ'
    or item->>'content_type' is distinct from 'original_pyq_inspired' then blockers:=array_append(blockers,'invalid_type_or_difficulty');end if;
  if jsonb_typeof(item->'question_text') is distinct from 'string' or coalesce(length(btrim(qtext)),0) not between 10 and 12000
    or jsonb_typeof(item->'explanation') is distinct from 'string' or coalesce(length(btrim(item->>'explanation')),0) not between 10 and 16000 then blockers:=array_append(blockers,'invalid_question_or_explanation');end if;
  if (select count(distinct lower(regexp_replace(btrim(o.v#>>'{}'),'[[:space:]]+',' ','g'))) from jsonb_array_elements(opts) o(v)
   where jsonb_typeof(o.v)='string' and length(btrim(o.v#>>'{}')) between 1 and 4000)<>4 then blockers:=array_append(blockers,'invalid_options');end if;
  answer_idx:=strpos('ABCD',coalesce(choice,''))-1;
  if choice is null or choice not in ('A','B','C','D') or jsonb_typeof(item->'answer') is distinct from 'string'
   or lower(regexp_replace(btrim(item->>'answer'),'[[:space:]]+',' ','g')) is distinct from
      lower(regexp_replace(btrim(opts->>answer_idx),'[[:space:]]+',' ','g')) then blockers:=array_append(blockers,'answer_mismatch');end if;
  if (select count(*) from jsonb_array_elements(p_rows) x where lower(btrim(x->>'reference_id'))=lower(btrim(ref)) and lower(btrim(x->>'draft_id'))=lower(btrim(did)))>1
   or (select count(*) from jsonb_array_elements(p_rows) x where lower(regexp_replace(btrim(x->>'question_text'),'[[:space:]]+',' ','g'))=norm)>1 then blockers:=array_append(blockers,'duplicate_in_batch');end if;
  if p_mode='import' then perform 1 from eib_private.source_approvals where reference_id=ref and revoked_at is null for share;
  else perform 1 from eib_private.source_approvals where reference_id=ref and revoked_at is null;end if;
  if not found then blockers:=array_append(blockers,'source_not_cleared');end if;

  if p_mode='import' then
   select s.id into sid from public.subtopics s where s.code=v_code and s.is_master_active is true for share;
   if sid is not null then select c.catalog,eib_private.catalog_revision(c.source_sha,c.catalog) into cat,live_rev from public.question_cire_catalog c where c.subtopic_code=v_code and c.subtopic_id=sid for share;end if;
  else
   select s.id into sid from public.subtopics s where s.code=v_code and s.is_master_active is true;
   if sid is not null then select c.catalog,eib_private.catalog_revision(c.source_sha,c.catalog) into cat,live_rev from public.question_cire_catalog c where c.subtopic_code=v_code and c.subtopic_id=sid;end if;
  end if;
  if sid is null then blockers:=array_append(blockers,'master_topic_unavailable');
  elsif cat is null or cat->'_cire_review'->>'status' is distinct from 'active' then blockers:=array_append(blockers,'catalog_unavailable');
  else
   -- Paths are hints only; the owner supplies reviewed exact-pedagogy evidence.
   select coalesce(jsonb_agg(jsonb_build_object('possibility_id',p->>'id','difficulty',p->>'difficulty',
     'concept',left(coalesce(co->>'name',co->>'title',''),180),'unknown',left(coalesce(p->>'unknown',''),240)) order by p->>'id') filter(where p->>'difficulty'=diff),'[]'::jsonb),
    count(*) filter(where p->>'id'=pid and p->>'difficulty'=diff),count(*) filter(where p->>'id'=pid)
   into paths,matches,total_matches
   from jsonb_array_elements(case when jsonb_typeof(cat->'concepts')='array' then cat->'concepts' else '[]'::jsonb end) co
   cross join lateral jsonb_array_elements(case when jsonb_typeof(co->'patterns')='array' then co->'patterns' else '[]'::jsonb end) qp
   cross join lateral jsonb_array_elements(case when jsonb_typeof(qp->'possibilities')='array' then qp->'possibilities' else '[]'::jsonb end) p
   where nullif(btrim(p->>'id'),'') is not null
     and lower(coalesce(p->>'status','')) not in ('rejected','disabled','archived','deprecated','inactive','retired','deleted','needs_correction','invalid','blocked','quarantined');
   if nullif(btrim(live_rev),'') is null then blockers:=array_append(blockers,'catalog_revision_missing');
   elsif rev is distinct from live_rev or length(rev)>200 then blockers:=array_append(blockers,'catalog_revision_stale_or_missing');end if;
   if matches<>1 or total_matches<>1 or coalesce(length(btrim(pid)),0) not between 1 and 200 then blockers:=array_append(blockers,'exact_path_unverified');end if;
  end if;
  if jsonb_typeof(item->'mapping_evidence') is distinct from 'string' or coalesce(length(btrim(item->>'mapping_evidence')),0) not between 20 and 8000
   then blockers:=array_append(blockers,'mapping_evidence_required');end if;
  -- Avoid querying the normal question bank for blocked rows. Exact text only;
  -- numeric variations and semantic similarities remain independent-review tasks.
  if cardinality(blockers)=0 then
   select * into existing from eib_private.batch_import_provenance where reference_id=ref and draft_id=did;
   if found then
    if existing.payload_sha=sha then
     repeated:=repeated+1;
     output:=output||jsonb_build_array(jsonb_build_object('row',rownum,'draft_id',did,'subtopic_code',v_code,'state','already_imported','candidate_id',existing.candidate_id,'blockers','[]'::jsonb,'paths',paths,'catalog_revision',live_rev));continue;
    else blockers:=array_append(blockers,'draft_identity_conflict');end if;
   end if;
   if exists(select 1 from eib_private.candidates c where md5(lower(regexp_replace(btrim(c.question),'[[:space:]]+',' ','g')))=md5(norm))
    then blockers:=array_append(blockers,'duplicate_private_bank');end if;
   if exists(select 1 from public.questions q where q.subtopic_id=sid and lower(regexp_replace(btrim(q.question_text),'[[:space:]]+',' ','g'))=norm)
    then blockers:=array_append(blockers,'duplicate_question_factory');end if;
  end if;
  if cardinality(blockers)=0 then
   ready:=ready+1;valid_rows:=valid_rows||jsonb_build_array(jsonb_build_object('item',item,'sha',sha));
  end if;
  result:=jsonb_build_object('row',rownum,'draft_id',left(coalesce(did,''),200),'subtopic_code',left(coalesce(v_code,''),100),'state',case when cardinality(blockers)=0 then 'ready_for_private_import' else 'blocked' end,
    'blockers',to_jsonb(blockers),'paths',paths,'catalog_revision',live_rev,'academic_review_required',true,'publish_authorized',false);
  output:=output||jsonb_build_array(result);
 end loop;
 -- Atomic all-or-nothing batch. A retry of an unchanged already-imported draft is harmless.
 if p_mode='import' and ready+repeated=jsonb_array_length(p_rows) then
  if (select premium_delivery_enabled from eib_private.delivery_control where singleton) is distinct from false then raise exception 'delivery gate changed' using errcode='42501';end if;
  for r in select value from jsonb_array_elements(valid_rows) loop
   item:=r->'item';sha:=r->>'sha';
   insert into eib_private.candidates(reference_id,subtopic_code,possibility_id,catalog_revision,question,options,correct_index,explanation,created_by)
   values(item->>'reference_id',item->>'subtopic_code',item->>'possibility_id',item->>'catalog_revision',item->>'question_text',
    jsonb_build_array(item->'option_a',item->'option_b',item->'option_c',item->'option_d'),strpos('ABCD',item->>'correct_option')-1,item->>'explanation',p_actor)
   returning id into cid;
   insert into eib_private.batch_import_provenance(reference_id,draft_id,candidate_id,payload_sha,target_difficulty,mapping_evidence,imported_by)
   values(item->>'reference_id',item->>'draft_id',cid,sha,item->>'target_difficulty',item->>'mapping_evidence',p_actor);
   insert into eib_private.audit(actor,action,target) values(p_actor,'batch_import_private',cid::text);
   imported:=imported+1;
  end loop;
 end if;
 return jsonb_build_object('mode',p_mode,'rows',output,'ready_count',ready,'already_imported_count',repeated,
  'blocked_count',jsonb_array_length(p_rows)-ready-repeated,'imported_count',imported,'publication_authorized',false,'student_visible',false);
end $fn$;
revoke all on function public.eib_owner_batch(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.eib_owner_batch(uuid,text,jsonb) to service_role;
do $$begin
 if has_table_privilege('authenticated','eib_private.batch_import_provenance','SELECT,INSERT,UPDATE,DELETE')
 or has_table_privilege('anon','eib_private.batch_import_provenance','SELECT,INSERT,UPDATE,DELETE')
 or has_function_privilege('authenticated','public.eib_owner_batch(uuid,text,jsonb)','EXECUTE')
 or has_function_privilege('anon','public.eib_owner_batch(uuid,text,jsonb)','EXECUTE')
 then raise exception 'batch intake exposed';end if;end $$;
commit;
