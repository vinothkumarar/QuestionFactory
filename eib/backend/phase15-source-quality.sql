-- EIB-only source decisions and deterministic quality gate. No native workflow changes.
begin;
set local lock_timeout='3s';
do $$begin
 if (select premium_delivery_enabled from eib_private.delivery_control where singleton) is distinct from false then raise exception 'student gate must remain off';end if;
end $$;
create table eib_private.source_registry(
 reference_id text primary key, authority text not null, exam text not null,
 paper_label text not null, document_url text not null, policy_url text not null,
 policy_note text not null, recorded_at timestamptz not null default now()
);
create table eib_private.source_review_events(
 event_id uuid primary key default gen_random_uuid(),reference_id text not null references eib_private.source_registry(reference_id),
 actor uuid not null, decision text not null check(decision in ('approve_internal_pattern_analysis','revoke')),
 scope text not null check(scope='internal_abstract_pattern_analysis_only'),
 evidence_url text not null,evidence text not null,occurred_at timestamptz not null default now()
);
create table eib_private.machine_quality_evidence(
 candidate_id uuid primary key references eib_private.candidates(id),
 payload_sha text not null check(length(payload_sha)=64),
 verifier text not null check(verifier='eib-deterministic-v1'),
 rule text not null,expected_option text not null check(expected_option in ('A','B','C','D')),
 evidence text not null,actor uuid not null,created_at timestamptz not null default now()
);
alter table eib_private.source_registry enable row level security;
alter table eib_private.source_review_events enable row level security;
alter table eib_private.machine_quality_evidence enable row level security;
revoke all on eib_private.source_registry,eib_private.source_review_events,eib_private.machine_quality_evidence from public,anon,authenticated,service_role;
grant select on eib_private.source_registry to service_role;
grant select,insert on eib_private.source_review_events,eib_private.machine_quality_evidence to service_role;
-- Metadata only. The official policy permits some material under conditions;
-- the archive listing is NOT evidence of specific reproduction permission.
insert into eib_private.source_registry(reference_id,authority,exam,paper_label,document_url,policy_url,policy_note)
values('jee-main-2026-apr02-s1','National Testing Agency','JEE Main','B.Tech · 2 Apr 2026 · Shift 1',
'https://cdnbbsr.s3waas.gov.in/s3f8e59f4b2fe7c5705bf878bbd494ccdf/uploads/2026/04/202604092096865379.pdf',
'https://jeemain.nta.nic.in/copyright-policy/',
'Official archive listing verified; general copyright policy has conditions and excludes explicitly NTA- or third-party-owned material. No permission to reproduce this paper has been established. Review abstract internal analysis only; never copy question wording, distinctive scenarios, figures or options.');

create function public.eib_owner_source(p_actor uuid,p_action text,p_payload jsonb)
returns jsonb language plpgsql security invoker set search_path='' as $f$
declare ref text; ev text; link text; decision text; record_row eib_private.source_registry%rowtype;
begin
 if p_actor is null or not exists(select 1 from public.profiles p join eib_private.pilot_admin_allowlist a on a.user_id=p.id where p.id=p_actor and p.role='super_admin' and p.is_active and a.revoked_at is null)
 then raise exception 'not authorized' using errcode='42501';end if;
 if jsonb_typeof(p_payload) is distinct from 'object' then raise exception 'invalid payload' using errcode='22023';end if;
 if p_action='list' then
  return coalesce((select jsonb_agg(jsonb_build_object('reference_id',s.reference_id,'authority',s.authority,'exam',s.exam,'paper_label',s.paper_label,'document_url',s.document_url,'policy_url',s.policy_url,'policy_note',s.policy_note,'state',case when a.reference_id is null then 'pending' when a.revoked_at is not null then 'revoked' else 'approved_internal_only' end) order by s.reference_id)
   from eib_private.source_registry s left join eib_private.source_approvals a on a.reference_id=s.reference_id),'[]'::jsonb);
 end if;
 if p_action is null or p_action not in ('approve','revoke') or (select premium_delivery_enabled from eib_private.delivery_control where singleton) is distinct from false then raise exception 'invalid source action or active delivery' using errcode='42501';end if;
 ref:=p_payload->>'reference_id';ev:=btrim(p_payload->>'evidence');link:=btrim(p_payload->>'evidence_url');
 if coalesce(length(ev),0) not between 40 and 6000 or coalesce(length(link),0) not between 12 and 1000
  or link !~ '^https://[A-Za-z0-9.-]+(/[^[:space:]]*)?$' then raise exception 'specific evidence and HTTPS evidence URL required' using errcode='22023';end if;
 select * into record_row from eib_private.source_registry s where s.reference_id=ref;
 if not found then raise exception 'reference not registered' using errcode='22023';end if;
 if not pg_try_advisory_xact_lock(hashtext('eib-source-review'),hashtext(ref)) then raise exception 'source review busy' using errcode='55P03';end if;
 if p_action='approve' then
  if p_payload->'acknowledge_internal_only' is distinct from 'true'::jsonb then raise exception 'internal-only acknowledgement required' using errcode='22023';end if;
  if exists(select 1 from eib_private.source_approvals a where a.reference_id=ref and a.revoked_at is null) then
   return jsonb_build_object('state','already_approved_internal_only','reference_id',ref,'student_visible',false);end if;
  decision:='approve_internal_pattern_analysis';
  insert into eib_private.source_approvals(reference_id,evidence,approved_by)
  values(ref,jsonb_build_object('scope','internal_abstract_pattern_analysis_only','evidence_url',link,'owner_review_basis',ev,'reproduction_permission',false)::text,p_actor)
  on conflict(reference_id) do update set evidence=excluded.evidence,approved_by=excluded.approved_by,approved_at=now(),revoked_at=null;
 else
  decision:='revoke';
  update eib_private.source_approvals a set revoked_at=now() where a.reference_id=ref and a.revoked_at is null;
  if not found then raise exception 'no active source decision' using errcode='22023';end if;
 end if;
 insert into eib_private.source_review_events(reference_id,actor,decision,scope,evidence_url,evidence)
 values(ref,p_actor,decision,'internal_abstract_pattern_analysis_only',link,ev);
 insert into eib_private.audit(actor,action,target) values(p_actor,decision,ref);
 return jsonb_build_object('reference_id',ref,'state',case when p_action='approve' then 'approved_internal_only' else 'revoked' end,'student_visible',false,'reproduction_permission',false);
end $f$;
revoke all on function public.eib_owner_source(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.eib_owner_source(uuid,text,jsonb) to service_role;

-- Canonical exact semantic-signature representation. Ordered steps preserved;
-- no token similarity or inferred matches are promoted automatically.
create function eib_private.reasoning_signature(p_value jsonb)
returns jsonb language plpgsql immutable security invoker set search_path='' as $f$
declare steps jsonb; normsteps jsonb; g text; u text;
begin
 if jsonb_typeof(p_value) is distinct from 'object' or jsonb_typeof(p_value->'givens') is distinct from 'string' or jsonb_typeof(p_value->'unknown') is distinct from 'string' then return null;end if;
 g:=lower(regexp_replace(btrim(p_value->>'givens'),'[[:space:]]+',' ','g'));
 u:=lower(regexp_replace(btrim(p_value->>'unknown'),'[[:space:]]+',' ','g'));
 if g='' or u='' then return null;end if;
 steps:=p_value->'reasoning_steps';
 if jsonb_typeof(steps)='string' then steps:=jsonb_build_array(steps);end if;
 if jsonb_typeof(steps) is distinct from 'array' then return null;end if;
 if jsonb_array_length(steps)=0 or exists(select 1 from jsonb_array_elements(steps) x(v) where jsonb_typeof(x.v) is distinct from 'string' or btrim(x.v#>>'{}')='') then return null;end if;
 select jsonb_agg(lower(regexp_replace(btrim(x.v#>>'{}'),'[[:space:]]+',' ','g')) order by x.n) into normsteps from jsonb_array_elements(steps) with ordinality x(v,n);
 return jsonb_build_array(g,u,normsteps);
end $f$;
revoke all on function eib_private.reasoning_signature(jsonb) from public,anon,authenticated;
grant execute on function eib_private.reasoning_signature(jsonb) to service_role;

-- Move tested transactional core into the non-exposed schema; keep legacy
-- public preview working but permanently require server-side quality for import.
alter function public.eib_owner_batch(uuid,text,jsonb) set schema eib_private;
alter function eib_private.eib_owner_batch(uuid,text,jsonb) rename to owner_batch_core;
revoke all on function eib_private.owner_batch_core(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function eib_private.owner_batch_core(uuid,text,jsonb) to service_role;
create function public.eib_owner_batch(p_actor uuid,p_mode text,p_rows jsonb)
returns jsonb language plpgsql security invoker set search_path='' as $f$
begin
 if p_mode is distinct from 'preview' then raise exception 'checked batch endpoint required' using errcode='42501';end if;
 return eib_private.owner_batch_core(p_actor,p_mode,p_rows);
end $f$;
revoke all on function public.eib_owner_batch(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.eib_owner_batch(uuid,text,jsonb) to service_role;

create function public.eib_owner_batch_checked(p_actor uuid,p_mode text,p_rows jsonb,p_quality jsonb)
returns jsonb language plpgsql security invoker set search_path='' as $f$
declare item jsonb; quality jsonb; outrow jsonb; prepared jsonb:='[]'; mapstates jsonb:='[]'; finalrows jsonb:='[]';
 initial jsonb; finalresult jsonb; label text; p_id text; rev text; exact_count int; i int:=0; ready int:=0; repeated int:=0; blocked int:=0; qpassed int:=0; imported int:=0; ok boolean; signature jsonb; prov eib_private.batch_import_provenance%rowtype;
begin
 if p_actor is null or not exists(select 1 from public.profiles p join eib_private.pilot_admin_allowlist a on a.user_id=p.id where p.id=p_actor and p.role='super_admin' and p.is_active and a.revoked_at is null) then raise exception 'not authorized' using errcode='42501';end if;
 if p_mode is null or p_mode not in ('preview','import') or jsonb_typeof(p_rows) is distinct from 'array' or jsonb_typeof(p_quality) is distinct from 'array' then raise exception 'invalid check batch' using errcode='22023';end if;
 if jsonb_array_length(p_rows) not between 1 and 20 or jsonb_array_length(p_rows)<>jsonb_array_length(p_quality) or octet_length(p_rows::text)>262144 then raise exception 'invalid check batch bounds' using errcode='22023';end if;
 for item in select value from jsonb_array_elements(p_rows) loop
  quality:=p_quality->i;if jsonb_typeof(quality) is distinct from 'object' then quality:='{"status":"needs_review"}'::jsonb;end if;i:=i+1;label:='needs_exact_mapping';
  ok:=coalesce(quality->>'version'='eib-deterministic-v1' and quality->>'status'='verified_supported' and quality->>'rule' in ('dimensional_power','cylinder_uncertainty_comparison','trajectory_torque_zero') and quality->>'expected_option'=item->>'correct_option' and length(quality->>'evidence') between 10 and 1000,false);
  if ok then qpassed:=qpassed+1;end if;
  signature:=case when ok then eib_private.reasoning_signature(quality->'signature') else null end;
  if nullif(btrim(item->>'possibility_id'),'') is not null then label:='owner_mapping_requires_review';
  elsif signature is not null then
   select count(*),min(p->>'id'),min(eib_private.catalog_revision(c.source_sha,c.catalog)) into exact_count,p_id,rev
   from public.subtopics s join public.question_cire_catalog c on c.subtopic_code=s.code and c.subtopic_id=s.id
    cross join lateral jsonb_array_elements(case when jsonb_typeof(c.catalog->'concepts')='array' then c.catalog->'concepts' else '[]'::jsonb end) co
    cross join lateral jsonb_array_elements(case when jsonb_typeof(co->'patterns')='array' then co->'patterns' else '[]'::jsonb end) qp
    cross join lateral jsonb_array_elements(case when jsonb_typeof(qp->'possibilities')='array' then qp->'possibilities' else '[]'::jsonb end) p
   where s.code=item->>'subtopic_code' and s.is_master_active and c.catalog->'_cire_review'->>'status'='active'
    and p->>'difficulty'=item->>'target_difficulty' and nullif(btrim(p->>'id'),'') is not null
    and lower(coalesce(p->>'status','')) not in ('rejected','disabled','archived','deprecated','inactive','retired','deleted','needs_correction','invalid','blocked','quarantined')
    and eib_private.reasoning_signature(p)=signature;
   if exact_count=1 and rev is not null then
    label:='unique_exact_signature_match';
    item:=item||jsonb_build_object('possibility_id',p_id,'catalog_revision',rev,'mapping_evidence','Unique exact ordered reasoning-signature match from deterministic verifier '||(quality->>'rule')||'. Independent review still required.');
   elsif exact_count>1 then label:='ambiguous_signature_match';end if;
  end if;
  prepared:=prepared||jsonb_build_array(item);mapstates:=mapstates||jsonb_build_array(jsonb_build_object('mapping_status',label,'quality_verified',ok,'machine_review',quality-'signature'));
 end loop;
 initial:=eib_private.owner_batch_core(p_actor,'preview',prepared);
 i:=0;
 for outrow in select value from jsonb_array_elements(initial->'rows') loop
  if mapstates->i->'quality_verified' is distinct from 'true'::jsonb then
   outrow:=outrow||jsonb_build_object('state','blocked','blockers',coalesce(outrow->'blockers','[]'::jsonb)||jsonb_build_array('deterministic_quality_review_required'));
  end if;
  outrow:=outrow||(mapstates->i);i:=i+1;
  if outrow->>'state'='ready_for_private_import' then ready:=ready+1;
  elsif outrow->>'state'='already_imported' then repeated:=repeated+1;else blocked:=blocked+1;end if;
  finalrows:=finalrows||jsonb_build_array(outrow);
 end loop;
 if p_mode='import' and blocked=0 then
  finalresult:=eib_private.owner_batch_core(p_actor,'import',prepared);
  imported:=(finalresult->>'imported_count')::int;
  ready:=(finalresult->>'ready_count')::int;repeated:=(finalresult->>'already_imported_count')::int;blocked:=(finalresult->>'blocked_count')::int;
  finalrows:='[]';i:=0;
  for outrow in select value from jsonb_array_elements(finalresult->'rows') loop
   finalrows:=finalrows||jsonb_build_array(outrow||(mapstates->i));
   if blocked=0 then
    item:=prepared->i;quality:=p_quality->i;
    select * into strict prov from eib_private.batch_import_provenance b where b.reference_id=item->>'reference_id' and b.draft_id=item->>'draft_id';
    insert into eib_private.machine_quality_evidence(candidate_id,payload_sha,verifier,rule,expected_option,evidence,actor)
    values(prov.candidate_id,prov.payload_sha,quality->>'version',quality->>'rule',quality->>'expected_option',quality->>'evidence',p_actor)
    on conflict(candidate_id) do nothing;
   end if;
   i:=i+1;
  end loop;
 end if;
 return jsonb_build_object('mode',p_mode,'rows',finalrows,'ready_count',ready,'blocked_count',blocked,'already_imported_count',repeated,'imported_count',imported,'quality_verified_count',qpassed,'publication_authorized',false,'student_visible',false,'independent_academic_review_required',true);
end $f$;
revoke all on function public.eib_owner_batch_checked(uuid,text,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.eib_owner_batch_checked(uuid,text,jsonb,jsonb) to service_role;
do $$begin
 if exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='eib_private' and c.relkind='r' and (not c.relrowsecurity or has_table_privilege('anon',c.oid,'SELECT,INSERT,UPDATE,DELETE') or has_table_privilege('authenticated',c.oid,'SELECT,INSERT,UPDATE,DELETE')))
 or exists(select 1 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'eib_%' and (has_function_privilege('anon',p.oid,'EXECUTE') or has_function_privilege('authenticated',p.oid,'EXECUTE'))) then raise exception 'EIB exposure detected';end if;
end $$;
commit;
