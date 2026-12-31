-- Disposable isolated database; source and question rows below are synthetic.
begin;
alter table public.questions add column subtopic_id uuid,add column question_text text;
grant select on public.questions to service_role;
grant select,update on public.subtopics,public.question_cire_catalog to service_role;
insert into public.subtopics values('66666666-6666-4666-8666-666666666666','P1_CH1_ST1',true);
insert into public.question_cire_catalog values('P1_CH1_ST1','66666666-6666-4666-8666-666666666666','fixture-rev',
 '{"_cire_review":{"status":"active"},"concepts":[{"name":"Synthetic concept","patterns":[{"possibilities":[{"id":"fixture-path","difficulty":"S2","givens":"Fixture given","unknown":"Fixture unknown","reasoning_steps":["Step one","Step two"]}]}]}]}'::jsonb);
set local role service_role;
do $test$
declare a uuid:='77777777-7777-4777-8777-777777777777';q jsonb;quality jsonb;r jsonb;src jsonb;denied boolean:=false;ref text:='jee-main-2026-apr02-s1';
begin
 src:=jsonb_build_object('reference_id',ref,'evidence','Synthetic authorization evidence for isolated testing only; not real permission.','evidence_url','https://example.org/fixture','acknowledge_internal_only',true);
 r:=public.eib_owner_source(a,'list','{}');
 if r->0->>'state'<>'pending' then raise exception 'new source not pending';end if;
 begin perform public.eib_owner_source(a,'approve',src||'{"acknowledge_internal_only":false}');exception when invalid_parameter_value then denied:=true;end;
 if not denied then raise exception 'unacknowledged approval accepted';end if;
 r:=public.eib_owner_source(a,'approve',src);
 if r->>'state'<>'approved_internal_only' or r->>'reproduction_permission'<>'false' or (select count(*) from eib_private.source_review_events)<>1 then raise exception 'source decision failed';end if;
 r:=public.eib_owner_source(a,'approve',src);if r->>'state'<>'already_approved_internal_only' then raise exception 'source retry failed';end if;
 q:=jsonb_build_object('reference_id',ref,'draft_id','auto-fixture','subtopic_code','P1_CH1_ST1','target_difficulty','S2','content_type','original_pyq_inspired','question_type','MCQ','question_text','Synthetic certified question about a skill.', 'option_a','one','option_b','two','option_c','three','option_d','four','correct_option','B','answer','two','explanation','Synthetic mathematical explanation.');
 quality:='{"version":"eib-deterministic-v1","status":"verified_supported","rule":"dimensional_power","expected_option":"B","evidence":"Synthetic trusted verifier evidence.","signature":{"givens":" fixture GIVEN ","unknown":"Fixture unknown","reasoning_steps":["Step one","Step two"]}}'::jsonb;
 r:=public.eib_owner_batch_checked(a,'preview',jsonb_build_array(q),jsonb_build_array(quality));
 if r->>'ready_count'<>'1' or r->'rows'->0->>'mapping_status'<>'unique_exact_signature_match' then raise exception 'exact auto mapping failed %',r;end if;
 r:=public.eib_owner_batch_checked(a,'import',jsonb_build_array(q),jsonb_build_array(quality||'{"status":"needs_review"}'));
 if r->>'blocked_count'<>'1' or r->>'imported_count'<>'0' then raise exception 'unverified import allowed %',r;end if;
 r:=public.eib_owner_batch_checked(a,'preview',jsonb_build_array(q),jsonb_build_array(quality||'{"signature":{"givens":"Fixture given","unknown":"Different unknown","reasoning_steps":["Step one","Step two"]}}'));
 if r->>'blocked_count'<>'1' or r->'rows'->0->>'mapping_status'<>'needs_exact_mapping' then raise exception 'non-exact signature accepted %',r;end if;
 denied:=false;begin perform public.eib_owner_batch(a,'import',jsonb_build_array(q));exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'legacy unchecked import allowed';end if;
 r:=public.eib_owner_batch_checked(a,'import',jsonb_build_array(q),jsonb_build_array(quality));
 if r->>'imported_count'<>'1' or r->>'student_visible'<>'false' or (select count(*) from eib_private.machine_quality_evidence)<>1 or exists(select 1 from eib_private.reviews) or exists(select 1 from eib_private.releases) then raise exception 'checked intake failed %',r;end if;
 r:=public.eib_owner_batch_checked(a,'import',jsonb_build_array(q),jsonb_build_array(quality));if r->>'already_imported_count'<>'1' or r->>'imported_count'<>'0' then raise exception 'retry failed %',r;end if;
 r:=public.eib_owner_source(a,'revoke',src);
 if r->>'state'<>'revoked' or (select count(*) from eib_private.source_review_events)<>2 then raise exception 'source revoke failed';end if;
 r:=public.eib_owner_batch_checked(a,'preview',jsonb_build_array(q),jsonb_build_array(quality));if r->>'blocked_count'<>'1' then raise exception 'revoked source accepted %',r;end if;
 denied:=false;begin perform public.eib_owner_source('33333333-3333-4333-8333-333333333333','list','{}');exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'student source access';end if;
end $test$;
reset role;
rollback;
