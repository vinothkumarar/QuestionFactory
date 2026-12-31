-- Disposable CI only; all fixtures and decisions roll back.
\set ON_ERROR_STOP on
begin;
do $$
begin
 if has_function_privilege('anon','public.eib_premium_paper(uuid)','EXECUTE')
    or not has_function_privilege('authenticated','public.eib_premium_paper(uuid)','EXECUTE')
    or has_function_privilege('authenticated','public.eib_prepare_delivery(uuid,text,uuid,uuid[])','EXECUTE')
    or has_function_privilege('authenticated','public.eib_airx_manifest_preview(uuid,uuid)','EXECUTE')
    or has_schema_privilege('authenticated','eib_private','USAGE') then raise exception 'unexpected grants'; end if;
end $$;
insert into public.test_sessions values
 ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','33333333-3333-4333-8333-333333333333','eib_pyq',now()-interval '1 minute',now()+interval '1 hour',null),
 ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','44444444-4444-4444-8444-444444444444','eib_pyq',now()-interval '1 minute',now()+interval '1 hour',null),
 ('cccccccc-cccc-4ccc-8ccc-cccccccccccc','33333333-3333-4333-8333-333333333333','mock',now()-interval '1 minute',now()+interval '1 hour',null);
insert into public.airx_exams values ('dddddddd-dddd-4ddd-8ddd-dddddddddddd','draft');
set local role service_role;
do $$
declare
 a uuid:='11111111-1111-4111-8111-111111111111';
 b uuid:='22222222-2222-4222-8222-222222222222';
 s uuid:='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
 exam uuid:='dddddddd-dddd-4ddd-8ddd-dddddddddddd';
 premium uuid; airx uuid; draft uuid; out jsonb; payload jsonb; r jsonb; denied boolean;
begin
 perform public.eib_admin_pilot(a,'approve_reference',jsonb_build_object('reference_id','ci-phase7','evidence','Synthetic CI fixture only, not actual rights evidence.'));
 payload:=jsonb_build_object('reference_id','ci-phase7','subtopic_code','P1_CH1_ST1','possibility_id','synthetic','catalog_revision','ci',
   'content_type','original_pyq_inspired','question','Synthetic premium paper fixture','options',jsonb_build_array('one','two','three','four'),
   'correct_index',2,'explanation','Synthetic secret answer explanation.');
 premium:=(public.eib_admin_pilot(a,'create_candidate',payload)->>'candidate_id')::uuid;
 airx:=(public.eib_admin_pilot(a,'create_candidate',payload||jsonb_build_object('question','Synthetic AIRX paper fixture'))->>'candidate_id')::uuid;
 draft:=(public.eib_admin_pilot(a,'create_candidate',payload||jsonb_build_object('question','Synthetic unreviewed candidate'))->>'candidate_id')::uuid;
 r:=jsonb_build_object('candidate_id',premium,'verdict','pass','academic_evidence','Synthetic academic evidence only.',
   'originality_evidence','Synthetic originality evidence only.','mapping_evidence','Synthetic mapping evidence only.');
 perform public.eib_admin_pilot(b,'review',r);
 perform public.eib_admin_pilot(b,'review',r||jsonb_build_object('candidate_id',airx));
 perform public.eib_admin_pilot(a,'approve_private_release',jsonb_build_object('candidate_id',premium,'channel','premium'));
 perform public.eib_admin_pilot(a,'approve_private_release',jsonb_build_object('candidate_id',airx,'channel','airx'));
 denied:=false;
 begin perform public.eib_prepare_delivery(a,'premium',s,array[premium,premium]); exception when others then denied:=true; end;
 if not denied then raise exception 'duplicate candidate allowed'; end if;
 denied:=false;
 begin perform public.eib_prepare_delivery(a,'premium',s,array[airx]); exception when others then denied:=true; end;
 if not denied then raise exception 'wrong channel allowed'; end if;
 denied:=false;
 begin perform public.eib_prepare_delivery(a,'premium',s,array[draft]); exception when others then denied:=true; end;
 if not denied then raise exception 'draft allowed'; end if;
 denied:=false;
 begin perform public.eib_prepare_delivery(a,'premium','cccccccc-cccc-4ccc-8ccc-cccccccccccc',array[premium]); exception when others then denied:=true; end;
 if not denied then raise exception 'ordinary mock session accepted'; end if;
 out:=public.eib_prepare_delivery(a,'premium',s,array[premium]);
 if out->>'student_visible' is distinct from 'false' or out->>'question_count' is distinct from '1' then raise exception 'invalid preparation'; end if;
 perform public.eib_prepare_delivery(a,'airx',exam,array[airx]);
 out:=public.eib_airx_manifest_preview(a,exam);
 if out->>'preview_only' is distinct from 'true' or out->>'student_visible' is distinct from 'false'
   or out->'questions'->0->>'correct_option' is distinct from 'C' then raise exception 'AIR-X shape incorrect'; end if;
 perform set_config('eib.ci_premium',premium::text,true);
 perform set_config('eib.ci_airx',airx::text,true);
end $$;
reset role;
-- Test denied by default, then simulate an explicit isolated fixture activation.
set local role authenticated;
select set_config('eib.ci_uid','33333333-3333-4333-8333-333333333333',true);
select set_config('eib.ci_membership',jsonb_build_object('plan','premium','can_pyq',true,'legacy_pending_review',false,'expires_at',now()+interval '1 hour')::text,true);
select set_config('eib.ci_session','{"allowed":true,"paid":true,"code":"OK"}',true);
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_premium_paper('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'gate enabled by default'; end if;
end $$;
reset role;
update eib_private.delivery_control set premium_delivery_enabled=true where singleton;
set local role authenticated;
do $$
declare out jsonb; s uuid:='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'; denied boolean; entitlement text:=current_setting('eib.ci_membership'); sess text:=current_setting('eib.ci_session');
begin
 out:=public.eib_premium_paper(s);
 if jsonb_array_length(out->'questions')<>1 or (out->'questions'->0) ?| array['correct_index','correct_option','explanation','reference_id','review'] then
  raise exception 'answer or private provenance leaked'; end if;
 if out::text like '%Synthetic secret answer%' then raise exception 'explanation leaked'; end if;
 perform set_config('eib.ci_uid','44444444-4444-4444-8444-444444444444',true);
 denied:=false;
 begin perform public.eib_premium_paper(s); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'cross-user session allowed'; end if;
 perform set_config('eib.ci_uid','33333333-3333-4333-8333-333333333333',true);
 perform set_config('eib.ci_membership','{"plan":"basic","can_pyq":false}',true);
 denied:=false;
 begin perform public.eib_premium_paper(s); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'Basic access allowed'; end if;
 perform set_config('eib.ci_membership', (entitlement::jsonb||jsonb_build_object('expires_at',now()-interval '1 second'))::text,true);
 denied:=false;
 begin perform public.eib_premium_paper(s); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'expired premium allowed'; end if;
 perform set_config('eib.ci_membership',entitlement,true);
 perform set_config('eib.ci_session','{"allowed":false,"paid":true,"code":"SESSION_REPLACED"}',true);
 denied:=false;
 begin perform public.eib_premium_paper(s); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'replaced session allowed'; end if;
 perform set_config('eib.ci_session',sess,true);
end $$;
reset role;
update public.test_sessions set submitted_at=now() where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
set local role authenticated;
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_premium_paper('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'submitted session allowed'; end if;
end $$;
reset role;
update public.test_sessions set submitted_at=null where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
set local role service_role;
select public.eib_admin_pilot('11111111-1111-4111-8111-111111111111','revoke_release',jsonb_build_object('candidate_id',current_setting('eib.ci_premium')::uuid));
set local role authenticated;
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_premium_paper('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'revoked release allowed'; end if;
end $$;
set local role service_role;
select public.eib_admin_pilot('11111111-1111-4111-8111-111111111111','revoke_reference','{"reference_id":"ci-phase7"}');
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_airx_manifest_preview('11111111-1111-4111-8111-111111111111','dddddddd-dddd-4ddd-8ddd-dddddddddddd'); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'revoked source leaked through AIR-X preview'; end if;
end $$;
rollback;
