-- Applies only to disposable eib_phase12 after phase12 tests rolled back.
begin;
alter table public.questions add column subtopic_id uuid,add column question_text text;
grant select on public.questions to service_role;
grant select,update on public.subtopics,public.question_cire_catalog to service_role;
insert into public.subtopics values('66666666-6666-4666-8666-666666666666','P1_CH1_ST1',true);
insert into public.question_cire_catalog values('P1_CH1_ST1','66666666-6666-4666-8666-666666666666','fixture-rev',
 '{"_cire_review":{"status":"active"},"concepts":[{"name":"Synthetic concept","patterns":[{"possibilities":[{"id":"fixture-path","difficulty":"S2","unknown":"Synthetic skill"}]}]}]}'::jsonb);
insert into eib_private.source_approvals(reference_id,evidence,approved_by) values('fixture-reference','Synthetic internal analysis permission only.','77777777-7777-4777-8777-777777777777');
set local role service_role;
do $test$
declare a uuid:='77777777-7777-4777-8777-777777777777';q jsonb;bad jsonb;r jsonb;denied boolean:=false;
begin
 q:='{"reference_id":"fixture-reference","draft_id":"fixture-1","subtopic_code":"P1_CH1_ST1","target_difficulty":"S2","content_type":"original_pyq_inspired","question_type":"MCQ","question_text":"Synthetic question about a skill.","option_a":"one","option_b":"two","option_c":"three","option_d":"four","correct_option":"B","answer":"two","explanation":"Synthetic mathematical explanation.","possibility_id":"fixture-path","catalog_revision":"fixture-rev","mapping_evidence":"Synthetic owner-reviewed exact reasoning match."}'::jsonb;
 r:=public.eib_owner_batch(a,'preview',jsonb_build_array(q));
 if r->>'ready_count'<>'1' or r->>'imported_count'<>'0' then raise exception 'preview failed %',r;end if;
 bad:=q||'{"reference_id":"unapproved","draft_id":"fixture-2","question_text":"Another distinct synthetic question."}';
 r:=public.eib_owner_batch(a,'import',jsonb_build_array(q,bad));
 if r->>'imported_count'<>'0' or r->>'blocked_count'<>'1' or exists(select 1 from eib_private.candidates) then raise exception 'atomic gate failed %',r;end if;
 r:=public.eib_owner_batch(a,'preview',jsonb_build_array(q||'{"answer":"wrong"}'));
 if not (r->'rows'->0->'blockers' ? 'answer_mismatch') then raise exception 'answer mismatch not detected';end if;
 r:=public.eib_owner_batch(a,'preview',jsonb_build_array(q||'{"catalog_revision":"old"}'));
 if not (r->'rows'->0->'blockers' ? 'catalog_revision_stale_or_missing') then raise exception 'stale revision allowed';end if;
 r:=public.eib_owner_batch(a,'preview',jsonb_build_array(q,q));
 if r->>'blocked_count'<>'2' then raise exception 'batch duplicate allowed';end if;
 begin perform public.eib_owner_batch('33333333-3333-4333-8333-333333333333','preview',jsonb_build_array(q));exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'student allowed';end if;
 r:=public.eib_owner_batch(a,'import',jsonb_build_array(q));
 if r->>'imported_count'<>'1' or r->>'student_visible'<>'false' or (select count(*) from eib_private.candidates)<>1
  or (select count(*) from eib_private.batch_import_provenance)<>1 then raise exception 'private import failed %',r;end if;
 r:=public.eib_owner_batch(a,'import',jsonb_build_array(q));
 if r->>'already_imported_count'<>'1' or r->>'imported_count'<>'0' then raise exception 'retry not idempotent %',r;end if;
 r:=public.eib_owner_batch(a,'preview',jsonb_build_array(q||'{"draft_id":"fixture-3"}'));
 if not (r->'rows'->0->'blockers' ? 'duplicate_private_bank') then raise exception 'private duplicate accepted';end if;
 if exists(select 1 from eib_private.releases) or exists(select 1 from eib_private.reviews) then raise exception 'unexpected release/review';end if;
end $test$;
reset role;
insert into public.questions(id,subtopic_id,question_text) values('88888888-8888-4888-8888-888888888888','66666666-6666-4666-8666-666666666666','Existing synthetic bank question.');
set local role service_role;
do $test$
declare r jsonb;
begin
 r:=public.eib_owner_batch('77777777-7777-4777-8777-777777777777','preview',
 '[{"reference_id":"fixture-reference","draft_id":"fixture-4","subtopic_code":"P1_CH1_ST1","target_difficulty":"S2","content_type":"original_pyq_inspired","question_type":"MCQ","question_text":"Existing synthetic bank question.","option_a":"one","option_b":"two","option_c":"three","option_d":"four","correct_option":"B","answer":"two","explanation":"Synthetic mathematical explanation.","possibility_id":"fixture-path","catalog_revision":"fixture-rev","mapping_evidence":"Synthetic owner-reviewed exact reasoning match."}]');
 if not (r->'rows'->0->'blockers' ? 'duplicate_question_factory') then raise exception 'ordinary bank duplicate accepted';end if;
end $test$;
reset role;
update public.question_cire_catalog set source_sha=null where subtopic_code='P1_CH1_ST1';
set local role service_role;
do $test$
declare r jsonb;rev text; q jsonb; cid uuid;
begin
 select eib_private.catalog_revision(source_sha,catalog) into rev from public.question_cire_catalog where subtopic_code='P1_CH1_ST1';
 if rev not like 'content-sha256:%' then raise exception 'fallback revision absent';end if;
 q:=jsonb_build_object('reference_id','fixture-reference','draft_id','fingerprint-fixture','subtopic_code','P1_CH1_ST1','target_difficulty','S2','content_type','original_pyq_inspired','question_type','MCQ','question_text','A fresh synthetic fingerprint exercise.','option_a','one','option_b','two','option_c','three','option_d','four','correct_option','B','answer','two','explanation','Synthetic mathematical explanation.','possibility_id','fixture-path','catalog_revision',rev,'mapping_evidence','Synthetic owner-reviewed exact reasoning match.');
 r:=public.eib_owner_batch('77777777-7777-4777-8777-777777777777','import',jsonb_build_array(q));
 if r->>'imported_count'<>'1' then raise exception 'fallback intake failed %',r;end if;
 select candidate_id into cid from eib_private.batch_import_provenance where draft_id='fingerprint-fixture';
 if not eib_private.current_catalog_path(cid) then raise exception 'fallback current path failed';end if;
end $test$;
reset role;
update public.question_cire_catalog set catalog=catalog||'{"changed":true}'::jsonb where subtopic_code='P1_CH1_ST1';
set local role service_role;
do $test$
begin
 if eib_private.current_catalog_path((select candidate_id from eib_private.batch_import_provenance where draft_id='fingerprint-fixture')) then raise exception 'changed content accepted old fingerprint';end if;
end $test$;
reset role;
rollback;
