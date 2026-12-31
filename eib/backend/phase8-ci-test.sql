-- CI only. Synthetic paper and responders; all writes roll back.
\set ON_ERROR_STOP on
begin;
do $$
begin
 if has_function_privilege('anon','public.eib_submit_premium(uuid,jsonb)','EXECUTE') or
    has_function_privilege('anon','public.eib_premium_result(uuid)','EXECUTE') or
    has_function_privilege('authenticated','eib_private.practice_context(uuid,text)','EXECUTE') or
    has_table_privilege('authenticated','eib_private.practice_responses','SELECT') then raise exception 'unexpected privileges'; end if;
end $$;
insert into public.test_sessions(id,user_id,session_type,started_at,expires_at,duration_seconds,total_questions)
 values('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','33333333-3333-4333-8333-333333333333','eib_pyq',now()-interval '1 minute',now()+interval '1 hour',86400,3);
insert into public.airx_exams values ('dddddddd-dddd-4ddd-8ddd-dddddddddddd','draft');
set local role service_role;
do $$
declare a uuid:='11111111-1111-4111-8111-111111111111'; b uuid:='22222222-2222-4222-8222-222222222222';
 ids uuid[]:='{}'; cid uuid; payload jsonb; k int; chan text; preview jsonb; ranks jsonb;
begin
 perform public.eib_admin_pilot(a,'approve_reference',jsonb_build_object('reference_id','ci-phase8','evidence','Synthetic CI source evidence, not actual rights.'));
 for k in 1..4 loop
   chan:=case when k=4 then 'airx' else 'premium' end;
   payload:=jsonb_build_object('reference_id','ci-phase8','subtopic_code','P1_CH1_ST1','possibility_id','synthetic-'||k,'catalog_revision','ci',
     'content_type','original_pyq_inspired','question','Synthetic Phase 8 question '||k,'options',jsonb_build_array('one','two','three','four'),
     'correct_index',2,'explanation','Synthetic private explanation '||k);
   cid:=(public.eib_admin_pilot(a,'create_candidate',payload)->>'candidate_id')::uuid;
   ids:=array_append(ids,cid);
   perform public.eib_admin_pilot(b,'review',jsonb_build_object('candidate_id',cid,'verdict','pass','academic_evidence','Synthetic academic evidence only.',
     'originality_evidence','Synthetic originality evidence only.','mapping_evidence','Synthetic mapping evidence only.'));
   perform public.eib_admin_pilot(a,'approve_private_release',jsonb_build_object('candidate_id',cid,'channel',chan));
 end loop;
 perform public.eib_prepare_delivery(a,'premium','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',ids[1:3]);
 perform public.eib_prepare_delivery(a,'airx','dddddddd-dddd-4ddd-8ddd-dddddddddddd',ids[4:4]);
 perform set_config('eib.ci_ids',array_to_json(ids)::text,true);
 preview:=public.eib_airx_manifest_preview(a,'dddddddd-dddd-4ddd-8ddd-dddddddddddd');
 -- Read the exact A/B/C/D snapshot contract and exercise the same scoring,
 -- competition-rank and percentile expressions as existing AIR-X result RPC.
 -- This is a compatibility test, NOT a new AIR-X ranking runtime or a write
 -- to the existing AIR-X tables.
 with q as (select * from jsonb_to_recordset(preview->'questions') x(eib_candidate_id uuid,correct_option text)),
 responses as (select * from (values(1,'C'::text),(2,'C'::text),(3,null::text),(4,'A'::text)) v(user_no,selected_option)),
 evaluated as (select r.user_no,coalesce(sum(case when r.selected_option is null then 0 when r.selected_option=q.correct_option then 4 else -1 end),0)::numeric score
   from responses r cross join q group by r.user_no),
 ranked as (select e.*,rank() over(order by score desc) as rank_no,(select count(*) from evaluated z where z.score<=e.score) at_or_below,count(*) over() participants from evaluated e)
 select jsonb_agg(jsonb_build_array(score,rank_no,round(100.0*at_or_below/nullif(participants,0),2)) order by user_no) into ranks from ranked;
 if ranks is distinct from '[[4,1,100],[4,1,100],[0,3,50],[-1,4,25]]'::jsonb then raise exception 'AIR-X score/rank contract failed: %',ranks; end if;
end $$;
reset role;
update eib_private.delivery_control set premium_delivery_enabled=true where singleton;
set local role authenticated;
select set_config('eib.ci_uid','33333333-3333-4333-8333-333333333333',true);
select set_config('eib.ci_membership',jsonb_build_object('plan','premium','can_pyq',true,'legacy_pending_review',false,'expires_at',now()+interval '1 hour')::text,true);
select set_config('eib.ci_session','{"allowed":true,"paid":true,"code":"OK"}',true);
do $$
declare s uuid:='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'; ids jsonb:=current_setting('eib.ci_ids')::jsonb; out jsonb; denied boolean; responses jsonb;
begin
 denied:=false;
 begin perform public.eib_premium_result(s); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'pre-submit result leaked'; end if;
 responses:=jsonb_build_array(jsonb_build_object('question_id',ids->>0,'selected_option','C','time_spent_seconds',10),
   jsonb_build_object('question_id',ids->>1,'selected_option','A','time_spent_seconds',20));
 denied:=false;
 begin perform public.eib_submit_premium(s,responses||jsonb_build_array(jsonb_build_object('question_id',ids->>0,'selected_option','B'))); exception when invalid_parameter_value then denied:=true; end;
 if not denied then raise exception 'duplicate answer accepted'; end if;
 denied:=false;
 begin perform public.eib_submit_premium(s,jsonb_build_array(jsonb_build_object('question_id',ids->>3,'selected_option','C'))); exception when invalid_parameter_value then denied:=true; end;
 if not denied then raise exception 'external question accepted'; end if;
 denied:=false;
 begin perform public.eib_submit_premium(s,jsonb_build_array(jsonb_build_object('question_id',ids->>0,'selected_option','C','correct_option','C'))); exception when invalid_parameter_value then denied:=true; end;
 if not denied then raise exception 'client scoring fields accepted'; end if;
 perform set_config('eib.ci_uid','44444444-4444-4444-8444-444444444444',true);
 denied:=false;
 begin perform public.eib_submit_premium(s,responses); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'cross-user submission accepted'; end if;
 perform set_config('eib.ci_uid','33333333-3333-4333-8333-333333333333',true);
 out:=public.eib_submit_premium(s,responses);
 if out->>'score' is distinct from '3' or out->>'correct_count' is distinct from '1'
 or out->>'wrong_count' is distinct from '1' or out->>'unanswered_count' is distinct from '1'
 or out ? 'answers' then raise exception 'wrong or unsafe score summary: %',out; end if;
 out:=public.eib_premium_result(s);
 if jsonb_array_length(out->'answers')<>3 or out->'answers'->0->>'correct_option' is distinct from 'C'
 or out->'answers'->1->>'awarded' is distinct from '-1'
 or out->'answers'->2->>'correct_option' is not null or out->'answers'->2->>'explanation' is not null
 or out->'answers'->2->>'awarded' is distinct from '0' then raise exception 'answer protection/scoring failed'; end if;
 denied:=false;
 begin perform public.eib_submit_premium(s,responses); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'replay accepted'; end if;
end $$;
reset role;
do $$
begin
 if not exists(select 1 from public.test_sessions where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' and score=3 and submitted_at is not null and total_questions=3)
 then raise exception 'existing session score not updated'; end if;
end $$;
set local role service_role;
select public.eib_admin_pilot('11111111-1111-4111-8111-111111111111','revoke_release',jsonb_build_object('candidate_id',current_setting('eib.ci_ids')::jsonb->>0));
set local role authenticated;
do $$
declare denied boolean:=false;
begin
 begin perform public.eib_premium_result('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'); exception when insufficient_privilege then denied:=true; end;
 if not denied then raise exception 'revoked material leaked in result'; end if;
end $$;
rollback;
