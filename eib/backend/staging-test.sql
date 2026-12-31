-- Run only in a disposable staging database after applying migration-draft.sql.
-- psql -v author=<staging-admin-uuid> -v reviewer=<different-staging-admin-uuid> -f staging-test.sql
\set ON_ERROR_STOP on
begin;
select set_config('eib.test_author', :'author', true);
select set_config('eib.test_reviewer', :'reviewer', true);
do $$
begin
  if has_schema_privilege('anon','eib_private','USAGE')
      or has_schema_privilege('authenticated','eib_private','USAGE')
      or has_function_privilege('anon','public.eib_admin_pilot(uuid,text,jsonb)','EXECUTE')
      or has_function_privilege('authenticated','public.eib_admin_pilot(uuid,text,jsonb)','EXECUTE')
      or not has_function_privilege('service_role','public.eib_admin_pilot(uuid,text,jsonb)','EXECUTE') then
    raise exception 'unexpected privileges';
  end if;
end $$;
set local role service_role;
do $$
declare
  a uuid:=current_setting('eib.test_author')::uuid;
  b uuid:=current_setting('eib.test_reviewer')::uuid;
  ref text:='staging-only-'||gen_random_uuid()::text;
  payload jsonb;
  review jsonb;
  rel jsonb;
  cid uuid;
  rejected_id uuid;
  out jsonb;
  denied boolean;
begin
  if a=b then raise exception 'two distinct staging admins required'; end if;
  payload:=jsonb_build_object('reference_id',ref,'subtopic_code','P1_CH1_ST1',
    'possibility_id','synthetic-only','catalog_revision','staging-only','content_type','original_pyq_inspired',
    'question','Synthetic staging question '||ref,'options',jsonb_build_array('One','Two','Three','Four'),
    'correct_index',0,'explanation','Synthetic staging explanation, not academic content.');
  denied:=false;
  begin perform public.eib_admin_pilot(a,'create_candidate',payload); exception when others then denied:=true; end;
  if not denied then raise exception 'uncleared source accepted'; end if;
  perform public.eib_admin_pilot(a,'approve_reference',jsonb_build_object('reference_id',ref,'evidence','Synthetic test clearance only; transaction rolled back.'));
  out:=public.eib_admin_pilot(a,'create_candidate',payload);
  cid:=(out->>'candidate_id')::uuid;
  if cid is null then raise exception 'candidate not created'; end if;
  denied:=false;
  begin perform public.eib_admin_pilot(a,'create_candidate',payload); exception when unique_violation then denied:=true; end;
  if not denied then raise exception 'duplicate accepted'; end if;
  review:=jsonb_build_object('candidate_id',cid,'verdict','pass','academic_evidence','Synthetic staging academic evidence only.',
      'originality_evidence','Synthetic staging originality evidence only.','mapping_evidence','Synthetic staging mapping evidence only.');
  rel:=jsonb_build_object('candidate_id',cid,'channel','premium');
  denied:=false;
  begin perform public.eib_admin_pilot(a,'approve_private_release',rel); exception when others then denied:=true; end;
  if not denied then raise exception 'unreviewed release accepted'; end if;
  denied:=false;
  begin perform public.eib_admin_pilot(a,'review',review); exception when others then denied:=true; end;
  if not denied then raise exception 'self review accepted'; end if;
  perform public.eib_admin_pilot(b,'review',review);
  out:=public.eib_admin_pilot(a,'create_candidate',payload||jsonb_build_object('question','Rejected synthetic question '||ref));
  rejected_id:=(out->>'candidate_id')::uuid;
  perform public.eib_admin_pilot(b,'review',review||jsonb_build_object('candidate_id',rejected_id,'verdict','reject'));
  denied:=false;
  begin perform public.eib_admin_pilot(a,'approve_private_release',rel||jsonb_build_object('candidate_id',rejected_id)); exception when others then denied:=true; end;
  if not denied then raise exception 'rejected candidate accepted'; end if;
  denied:=false;
  begin perform public.eib_admin_pilot(b,'approve_private_release',rel); exception when others then denied:=true; end;
  if not denied then raise exception 'reviewer self-release accepted'; end if;
  out:=public.eib_admin_pilot(a,'approve_private_release',rel);
  if out->>'state' is distinct from 'approved_private' or out->>'student_visible' is distinct from 'false' then
    raise exception 'unexpected release state';
  end if;
  denied:=false;
  begin perform public.eib_admin_pilot(a,'approve_private_release',rel); exception when unique_violation then denied:=true; end;
  if not denied then raise exception 'duplicate release accepted'; end if;
  perform public.eib_admin_pilot(a,'revoke_reference',jsonb_build_object('reference_id',ref));
  denied:=false;
  begin perform public.eib_admin_pilot(a,'create_candidate',payload||jsonb_build_object('question','Another synthetic question '||ref)); exception when others then denied:=true; end;
  if not denied then raise exception 'revoked reference accepted'; end if;
  if not exists(select 1 from jsonb_array_elements(public.eib_admin_pilot(a,'list','{}')) q where q->>'id'=cid::text and q->>'state'='source_revoked') then
    raise exception 'revocation not reflected';
  end if;
  perform public.eib_admin_pilot(a,'revoke_release',jsonb_build_object('candidate_id',cid));
  if not exists(select 1 from eib_private.audit where actor=a and action='revoke_release' and target=cid::text) then
    raise exception 'audit event missing';
  end if;
end $$;
rollback;
