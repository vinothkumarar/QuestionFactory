-- CI only: synthetic source, reviewed candidates and disposable native scopes.
\set ON_ERROR_STOP on
begin;
insert into public.subtopics values('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','P1_CH1_ST1',true);
insert into public.question_cire_catalog values('P1_CH1_ST1','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','ci-current',
'{"_cire_review":{"status":"active"},"concepts":[{"patterns":[{"possibilities":[{"id":"ci-p1","status":"generated"},{"id":"ci-p2","status":"generated"},{"id":"ci-p3","status":"generated"}]}]}]}');
insert into public.airx_exams(id,state) values('dddddddd-dddd-4ddd-8ddd-dddddddddddd','draft'),('eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','draft'),('ffffffff-ffff-4fff-8fff-ffffffffffff','draft');
insert into public.questions values('11111111-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
insert into public.airx_questions(id,exam_id,source_question_id,position,question_text,option_a,option_b,option_c,option_d,correct_option,marks,negative_marks)
 values('22222222-aaaa-4aaa-8aaa-aaaaaaaaaaaa','ffffffff-ffff-4fff-8fff-ffffffffffff','11111111-aaaa-4aaa-8aaa-aaaaaaaaaaaa',1,'Synthetic ordinary bank question','One','Two','Three','Four','A',4,1);
do $$
begin
 if not exists(select 1 from public.airx_question_usage where question_id='11111111-aaaa-4aaa-8aaa-aaaaaaaaaaaa') then raise exception 'normal usage trigger broken';end if;
 if has_function_privilege('anon','public.eib_start_premium(text,integer)','execute') or
 has_function_privilege('authenticated','public.eib_attach_airx_native(uuid,uuid,numeric,numeric)','execute') or
 has_function_privilege('authenticated','eib_private.airx_student_open(uuid)','execute') or
 has_function_privilege('authenticated','eib_private.airx_student_result(uuid)','execute') then raise exception 'unexpected privileges';end if;
end $$;
set local role service_role;
do $$
declare a uuid:='11111111-1111-4111-8111-111111111111';b uuid:='22222222-2222-4222-8222-222222222222';cid uuid;ids uuid[]:='{}';k int;chan text;
begin
 perform public.eib_admin_pilot(a,'approve_reference',jsonb_build_object('reference_id','ci-phase9','evidence','Synthetic source evidence, no real permissions.'));
 for k in 1..4 loop
  cid:=(public.eib_admin_pilot(a,'create_candidate',jsonb_build_object('reference_id','ci-phase9','subtopic_code','P1_CH1_ST1',
    'possibility_id',case when k=4 then 'ci-stale' else 'ci-p'||k end,'catalog_revision',case when k=4 then 'old-revision' else 'ci-current' end,
    'content_type','original_pyq_inspired','question','Synthetic phase nine candidate '||k,'options',jsonb_build_array('One','Two','Three','Four'),
    'correct_index',0,'explanation','Synthetic restricted explanation '||k))->>'candidate_id')::uuid;
  ids:=array_append(ids,cid);chan:=case when k=3 then 'airx' else 'premium' end;
  perform public.eib_admin_pilot(b,'review',jsonb_build_object('candidate_id',cid,'verdict','pass','academic_evidence','Synthetic academic evidence.',
    'originality_evidence','Synthetic originality evidence.','mapping_evidence','Synthetic CIRE mapping evidence.'));
  perform public.eib_admin_pilot(a,'approve_private_release',jsonb_build_object('candidate_id',cid,'channel',chan));
 end loop;
 perform public.eib_prepare_delivery(a,'airx','dddddddd-dddd-4ddd-8ddd-dddddddddddd',ids[3:3]);
 perform public.eib_prepare_delivery(a,'airx','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',ids[3:3]);
 perform set_config('eib.ci_phase9_ids',array_to_json(ids)::text,true);
end $$;
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_attach_airx_native('11111111-1111-4111-8111-111111111111','dddddddd-dddd-4ddd-8ddd-dddddddddddd');exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'draft attach enabled by default';end if;
end $$;
reset role;
update eib_private.delivery_control set premium_delivery_enabled=true,airx_draft_bridge_enabled=true where singleton;
set local role service_role;
select public.eib_attach_airx_native('11111111-1111-4111-8111-111111111111','dddddddd-dddd-4ddd-8ddd-dddddddddddd');
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_attach_airx_native('11111111-1111-4111-8111-111111111111','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee');exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'EIB candidate reused in another AIR-X draft';end if;
end $$;
reset role;
do $$
declare denied boolean:=false; n uuid;
begin
 select id into n from public.airx_questions where exam_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd' and source_question_id is null and eib_candidate_id is not null;
 if n is null or not exists(select 1 from eib_private.airx_native_usage where native_question_id=n)
 or exists(select 1 from public.airx_question_usage where exam_id='dddddddd-dddd-4ddd-8ddd-dddddddddddd')
 then raise exception 'separate provenance failed';end if;
 perform set_config('eib.ci_native_id',n::text,true);
 begin update public.airx_questions set correct_option='B' where id=n;exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'native snapshot mutable';end if;
 denied:=false;
 begin update public.airx_exams set state='announced' where id='dddddddd-dddd-4ddd-8ddd-dddddddddddd';exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'announcement allowed while gate off';end if;
end $$;
-- Student automatic start and history.
set local role authenticated;
select set_config('eib.ci_uid','33333333-3333-4333-8333-333333333333',true);
select set_config('eib.ci_membership',jsonb_build_object('plan','premium','can_pyq',true,'can_airx',true,'legacy_pending_review',false,'expires_at',now()+interval '1 day')::text,true);
select set_config('eib.ci_session','{"allowed":true,"paid":true,"code":"OK"}',true);
do $$
declare paper jsonb; r jsonb; sid uuid; correct_id text; retry_id text; sid2 uuid; hist jsonb;
begin
 paper:=public.eib_start_premium('P1_CH1_ST1',20);
 if jsonb_array_length(paper->'questions')<>2 or paper->>'resumed' is distinct from 'false' then raise exception 'selection failed or stale/wrong channel selected';end if;
 sid:=(paper->>'session_id')::uuid;correct_id:=paper->'questions'->0->>'id';retry_id:=paper->'questions'->1->>'id';
 r:=public.eib_start_premium(null,1);
 if r->>'session_id' is distinct from sid::text or r->>'resumed' is distinct from 'true' then raise exception 'open attempt not resumed';end if;
 r:=public.eib_submit_premium(sid,jsonb_build_array(jsonb_build_object('question_id',correct_id,'selected_option','A')));
 if r->>'score' is distinct from '4' then raise exception 'native session score wrong';end if;
 paper:=public.eib_start_premium(null,20);
 sid2:=(paper->>'session_id')::uuid;
 if sid2=sid or jsonb_array_length(paper->'questions')<>1 or paper->'questions'->0->>'id' is distinct from retry_id then raise exception 'correct-answer repeat or retry failed';end if;
 hist:=public.eib_premium_history(20,0);
 if jsonb_array_length(hist)<>2 or not exists(select 1 from jsonb_array_elements(hist) h where h->>'session_id'=sid::text and h->>'score'='4')
 then raise exception 'history missing';end if;
 if hist::text like '%Synthetic restricted explanation%' then raise exception 'private answer leak in history';end if;
 perform set_config('eib.ci_uid','44444444-4444-4444-8444-444444444444',true);
 if public.eib_premium_history(20,0) is distinct from '[]'::jsonb then raise exception 'cross-user history';end if;
 perform set_config('eib.ci_uid','33333333-3333-4333-8333-333333333333',true);
end $$;
reset role;
-- Native EIB gate explicitly enabled only in disposable test.
update eib_private.delivery_control set airx_student_delivery_enabled=true where singleton;
update public.airx_exams set state='announced',enabled=true,starts_at=now()-interval '1 minute',ends_at=now()+interval '1 hour',results_at=now()+interval '2 hours'
 where id in ('dddddddd-dddd-4ddd-8ddd-dddddddddddd','ffffffff-ffff-4fff-8fff-ffffffffffff');
set local role authenticated;
do $$
declare out jsonb; eid uuid:='dddddddd-dddd-4ddd-8ddd-dddddddddddd';nid uuid:=current_setting('eib.ci_native_id')::uuid;denied boolean:=false;
begin
 out:=public.airx_student_open(eid);
 if out->>'engine' is distinct from 'native-fixture' or out->'questions'->0 ? 'correct_option' then raise exception 'native open/answer protection failed';end if;
 out:=public.airx_save_answer(eid,nid,'A');
 if out->>'saved' is distinct from 'true' then raise exception 'native save failed';end if;
 out:=public.airx_submit(eid);
 if out->>'accepted' is distinct from 'true' then raise exception 'native submit failed';end if;
 begin perform public.airx_student_result(eid);exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'early result allowed';end if;
end $$;
reset role;
update public.airx_exams set ends_at=now()-interval '1 minute',results_at=now()-interval '1 second' where id='dddddddd-dddd-4ddd-8ddd-dddddddddddd';
set local role authenticated;
do $$
declare out jsonb;
begin
 out:=public.airx_student_result('dddddddd-dddd-4ddd-8ddd-dddddddddddd');
 if out->>'score' is distinct from '4' or out->>'rank' is distinct from '1' or out->>'engine' is distinct from 'native-fixture' then raise exception 'native score/rank delegation failed';end if;
end $$;
reset role;
set local role service_role;
select public.eib_admin_pilot('11111111-1111-4111-8111-111111111111','revoke_release',jsonb_build_object('candidate_id',current_setting('eib.ci_phase9_ids')::jsonb->>2));
reset role;
update eib_private.delivery_control set airx_student_delivery_enabled=false where singleton;
set local role authenticated;
do $$
declare denied boolean:=false;out jsonb;
begin
 begin perform public.airx_student_result('dddddddd-dddd-4ddd-8ddd-dddddddddddd');exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'revoked/disabled EIB result leaked';end if;
 out:=public.airx_student_open('ffffffff-ffff-4fff-8fff-ffffffffffff');
 if out->>'engine' is distinct from 'native-fixture' or jsonb_array_length(out->'questions')<>1 then raise exception 'ordinary AIR-X regression';end if;
end $$;
rollback;
