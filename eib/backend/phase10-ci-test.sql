-- CI only, synthetic rows, rollback.
\set ON_ERROR_STOP on
begin;
do $$
declare i int; subj uuid; unit uuid; chapter uuid; st uuid; q uuid; exam uuid:='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
begin
 insert into public.exams values('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','JEE_MAIN','JEE Main');
 insert into public.airx_exams(id,state,pattern_code,starts_at,ends_at,results_at)
 values(exam,'draft','JEE_MAIN',now()+interval '1 hour',now()+interval '4 hours',now()+interval '5 hours');
 for i in 1..3 loop
  subj:=gen_random_uuid();unit:=gen_random_uuid();chapter:=gen_random_uuid();st:=gen_random_uuid();
  insert into public.subjects values(subj,(array['Physics','Chemistry','Maths'])[i]);
  insert into public.units values(unit,subj);insert into public.chapters values(chapter,unit);
  insert into public.subtopics(id,code,is_master_active,chapter_id) values(st,(array['P1_CH1_ST1','C1_CH1_ST1','U1_CH1_ST1'])[i],true,chapter);
  insert into public.examhub_exam_subject_scope values('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',subj);
  for j in 1..case when i=1 then 24 else 25 end loop
   q:=gen_random_uuid();insert into public.questions(id,subject_id,subtopic_id,status,question_type) values(q,subj,st,'active','SCQ');
   insert into public.airx_questions(id,exam_id,source_question_id,position,question_text,option_a,option_b,option_c,option_d,correct_option,marks,negative_marks)
   values(gen_random_uuid(),exam,q,(i-1)*25+j,'Synthetic native question','One','Two','Three','Four','A',4,1);
  end loop;
  if i=1 then
   insert into public.question_cire_catalog values('P1_CH1_ST1',st,'ci-fit-current','{"_cire_review":{"status":"active"},"concepts":[{"patterns":[{"possibilities":[{"id":"ci-fit-p1","status":"generated"}]}]}]}');
  end if;
 end loop;
 if has_function_privilege('authenticated','public.eib_jee_preflight(uuid,uuid)','EXECUTE') or
 has_function_privilege('authenticated','public.eib_review_exam_fit(uuid,uuid,text,text)','EXECUTE')
 then raise exception 'exam-fit admin RPC exposed';end if;
end $$;
set local role service_role;
do $$
declare a uuid:='11111111-1111-4111-8111-111111111111';b uuid:='22222222-2222-4222-8222-222222222222';cid uuid;r jsonb;denied boolean:=false;
begin
 perform public.eib_admin_pilot(a,'approve_reference',jsonb_build_object('reference_id','ci-phase10','evidence','Synthetic policy evidence only, not actual rights.'));
 cid:=(public.eib_admin_pilot(a,'create_candidate',jsonb_build_object('reference_id','ci-phase10','subtopic_code','P1_CH1_ST1','possibility_id','ci-fit-p1','catalog_revision','ci-fit-current',
 'content_type','original_pyq_inspired','question','Synthetic phase ten candidate','options',jsonb_build_array('One','Two','Three','Four'),'correct_index',0,'explanation','Synthetic private explanation.'))->>'candidate_id')::uuid;
 perform public.eib_admin_pilot(b,'review',jsonb_build_object('candidate_id',cid,'verdict','pass','academic_evidence','Synthetic academic evidence only.',
 'originality_evidence','Synthetic originality evidence.','mapping_evidence','Synthetic mapping evidence.'));
 perform public.eib_admin_pilot(a,'approve_private_release',jsonb_build_object('candidate_id',cid,'channel','airx'));
 perform public.eib_prepare_delivery(a,'airx','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',array[cid]);
 r:=public.eib_jee_preflight(a,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
 if r->>'preflight_passed' is distinct from 'false' or r->>'invalid_eib_count' is distinct from '1' then raise exception 'unreviewed fit accepted';end if;
 begin perform public.eib_review_exam_fit(a,cid,'JEE_MAIN','Synthetic exam suitability review only.');exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'self-approved exam fit';end if;
 perform public.eib_review_exam_fit(b,cid,'JEE_MAIN','Synthetic independent single-correct JEE-level suitability review.');
 r:=public.eib_jee_preflight(a,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
 if r->>'preflight_passed' is distinct from 'true' or r->>'publish_authorized' is distinct from 'false'
  or r->'subject_counts' is distinct from '{"Physics":25,"Chemistry":25,"Maths":25}'::jsonb
 then raise exception 'valid mixed proposal failed or publication enabled: %',r;end if;
 perform set_config('eib.ci_fit_id',cid::text,true);
end $$;
reset role;
update public.airx_questions set marks=3 where exam_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' and position=1;
set local role service_role;
do $$
declare r jsonb;
begin
 r:=public.eib_jee_preflight('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
 if r->>'preflight_passed' is distinct from 'false' or r->>'invalid_normal_count' is distinct from '1' then raise exception 'bad native marks accepted';end if;
end $$;
reset role;
update public.airx_questions set marks=4 where exam_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' and position=1;
update public.question_cire_catalog set source_sha='ci-stale';
set local role service_role;
do $$
declare r jsonb;
begin
 r:=public.eib_jee_preflight('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
 if r->>'preflight_passed' is distinct from 'false' or r->>'invalid_eib_count' is distinct from '1' then raise exception 'stale CIRE fit accepted';end if;
end $$;
reset role;
update public.question_cire_catalog set source_sha='ci-fit-current';
set local role service_role;
select public.eib_revoke_exam_fit('11111111-1111-4111-8111-111111111111',current_setting('eib.ci_fit_id')::uuid,'JEE_MAIN');
do $$
declare r jsonb;
begin
 r:=public.eib_jee_preflight('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
 if r->>'preflight_passed' is distinct from 'false' then raise exception 'revoked fit accepted';end if;
end $$;
reset role;
-- Preflight must not add EIB snapshots or perform publication.
do $$
begin
 if (select count(*) from public.airx_questions where exam_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa')<>74
 or exists(select 1 from public.airx_questions where exam_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' and eib_candidate_id is not null)
 or exists(select 1 from public.airx_exams where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' and (state<>'draft' or enabled))
 then raise exception 'preflight mutated exam';end if;
end $$;
rollback;
