-- DRAFT: pure EIB additions. Does not alter AIR-X native tables/functions or
-- grant fixed-pattern/mixed paper publication. Current master exam scope is
-- reused without fabricating normal question IDs.
begin;
create table eib_private.exam_fit_reviews (
 candidate_id uuid not null references eib_private.candidates(id),
 exam_id uuid not null,
 subject_id uuid not null,
 catalog_revision text not null,
 reviewer uuid not null,
 evidence text not null check(length(btrim(evidence)) between 20 and 8000),
 approved_at timestamptz not null default now(),
 revoked_at timestamptz,
 primary key(candidate_id,exam_id)
);
alter table eib_private.exam_fit_reviews enable row level security;
revoke all on eib_private.exam_fit_reviews from public,anon,authenticated;
grant select,insert,update on eib_private.exam_fit_reviews to service_role;

-- Resolve subject using the canonical ST/chapter/unit hierarchy and current
-- subject-level exam scope. Never infer subject from the prefix or reference.
create function eib_private.candidate_exam_scope(p_candidate uuid,p_exam_code text)
returns table(exam_id uuid,subject_id uuid,subject_name text,catalog_revision text)
language sql stable security invoker set search_path='' as $$
 select distinct e.id,s.id,s.subject_name,c.catalog_revision
 from eib_private.candidates c
 join public.subtopics st on st.code=c.subtopic_code and st.is_master_active is true
 join public.chapters ch on ch.id=st.chapter_id
 join public.units u on u.id=ch.unit_id
 join public.subjects s on s.id=u.subject_id
 join public.examhub_exam_subject_scope m on m.subject_id=s.id
 join public.exams e on e.id=m.exam_id
 where c.id=p_candidate and upper(btrim(e.code))=p_exam_code
 and eib_private.current_catalog_path(c.id)
$$;
revoke all on function eib_private.candidate_exam_scope(uuid,text) from public,anon,authenticated;
grant execute on function eib_private.candidate_exam_scope(uuid,text) to service_role;

-- Explicit independent exam-calibration attestation, separate from CIRE path
-- and academic review. Reviewer must differ from candidate author and releaser.
create function public.eib_review_exam_fit(p_actor uuid,p_candidate_id uuid,p_exam_code text,p_evidence text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare scope record; creator uuid; releaser uuid;
begin
 if p_actor is null or not exists(select 1 from public.profiles where id=p_actor and role='admin' and is_active is true)
 then raise exception 'not authorized' using errcode='42501';end if;
 if p_exam_code is distinct from 'JEE_MAIN' or p_evidence is null or length(btrim(p_evidence)) not between 20 and 8000
 then raise exception 'invalid fit review' using errcode='22023';end if;
 if not eib_private.lock_delivery_candidate(p_candidate_id,'airx') then raise exception 'candidate not releasable' using errcode='42501';end if;
 select c.created_by,r.approved_by into creator,releaser from eib_private.candidates c join eib_private.releases r on r.candidate_id=c.id where c.id=p_candidate_id;
 if p_actor in (creator,releaser) then raise exception 'independent exam reviewer required' using errcode='42501';end if;
 if (select count(*) from eib_private.candidate_exam_scope(p_candidate_id,p_exam_code))<>1 then raise exception 'ambiguous/stale exam scope' using errcode='42501';end if;
 select * into scope from eib_private.candidate_exam_scope(p_candidate_id,p_exam_code);
 if scope.subject_name not in ('Physics','Chemistry','Maths') then raise exception 'unsupported JEE subject' using errcode='42501';end if;
 insert into eib_private.exam_fit_reviews(candidate_id,exam_id,subject_id,catalog_revision,reviewer,evidence)
 values(p_candidate_id,scope.exam_id,scope.subject_id,scope.catalog_revision,p_actor,p_evidence);
 insert into eib_private.audit(actor,action,target) values(p_actor,'approve_exam_fit',p_candidate_id::text);
 return jsonb_build_object('candidate_id',p_candidate_id,'exam_code',p_exam_code,'subject',scope.subject_name,'state','reviewed_private');
end $$;
revoke all on function public.eib_review_exam_fit(uuid,uuid,text,text) from public,anon,authenticated;
grant execute on function public.eib_review_exam_fit(uuid,uuid,text,text) to service_role;

create function public.eib_revoke_exam_fit(p_actor uuid,p_candidate_id uuid,p_exam_code text)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
 if p_actor is null or not exists(select 1 from public.profiles where id=p_actor and role='admin' and is_active is true)
 then raise exception 'not authorized' using errcode='42501';end if;
 if p_exam_code is distinct from 'JEE_MAIN' then raise exception 'invalid exam' using errcode='22023';end if;
 update eib_private.exam_fit_reviews f set revoked_at=clock_timestamp()
 where f.candidate_id=p_candidate_id and f.revoked_at is null
 and exists(select 1 from public.exams e where e.id=f.exam_id and upper(btrim(e.code))=p_exam_code);
 if not found then raise exception 'fit review not found' using errcode='42501';end if;
 insert into eib_private.audit(actor,action,target) values(p_actor,'revoke_exam_fit',p_candidate_id::text);
 return jsonb_build_object('candidate_id',p_candidate_id,'exam_code',p_exam_code,'state','revoked');
end $$;
revoke all on function public.eib_revoke_exam_fit(uuid,uuid,text) from public,anon,authenticated;
grant execute on function public.eib_revoke_exam_fit(uuid,uuid,text) to service_role;

-- Private preview only. Audit native NORMAL draft rows plus proposed EIB
-- manifest against existing JEE MAIN pattern. No insert, announce or bypass.
create function public.eib_jee_preflight(p_actor uuid,p_exam_id uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare ex public.airx_exams%rowtype; mid uuid; cid uuid; selected int; native_count int; p_count int; c_count int; m_count int;
 bad_normal int; bad_eib int:=0; scope record; ready boolean; reasons text[]:='{}';
begin
 if p_actor is null or not exists(select 1 from public.profiles where id=p_actor and role='admin' and is_active is true)
 then raise exception 'not authorized' using errcode='42501';end if;
 select * into ex from public.airx_exams where id=p_exam_id for share;
 if not found or ex.pattern_code<>'JEE_MAIN' or ex.state<>'draft' or ex.enabled
 then raise exception 'JEE MAIN draft required' using errcode='42501';end if;
 select id into mid from eib_private.delivery_manifests where channel='airx' and scope_id=p_exam_id for share;
 if not found then raise exception 'private manifest required' using errcode='42501';end if;
 select count(*) into selected from eib_private.delivery_items where manifest_id=mid;
 select count(*),count(*) filter(where s.subject_name='Physics'),count(*) filter(where s.subject_name='Chemistry'),count(*) filter(where s.subject_name='Maths'),
 count(*) filter(where a.eib_candidate_id is not null or q.id is null or s.id is null or coalesce(s.subject_name,'') not in ('Physics','Chemistry','Maths')
  or lower(coalesce(q.status,''))<>'active' or upper(btrim(coalesce(q.question_type,''))) not in ('SCQ','SINGLE CORRECT')
  or a.marks<>4 or a.negative_marks<>1 or a.correct_option not in ('A','B','C','D') or nullif(btrim(a.question_text),'') is null
  or nullif(btrim(a.option_a),'') is null or nullif(btrim(a.option_b),'') is null or nullif(btrim(a.option_c),'') is null or nullif(btrim(a.option_d),'') is null
  or not coalesce(public.examhub_question_matches_exam(q.id,'JEE Main'),false))
 into native_count,p_count,c_count,m_count,bad_normal
 from public.airx_questions a left join public.questions q on q.id=a.source_question_id left join public.subjects s on s.id=q.subject_id
 where a.exam_id=p_exam_id;
 for cid in select candidate_id from eib_private.delivery_items where manifest_id=mid order by candidate_id loop
   if not eib_private.lock_delivery_candidate(cid,'airx') or not eib_private.current_catalog_path(cid)
    or exists(select 1 from eib_private.airx_native_usage where candidate_id=cid)
    or (select count(*) from eib_private.candidate_exam_scope(cid,'JEE_MAIN'))<>1 then bad_eib:=bad_eib+1;continue;end if;
   select * into scope from eib_private.candidate_exam_scope(cid,'JEE_MAIN');
   perform 1 from eib_private.exam_fit_reviews f join eib_private.candidates c on c.id=f.candidate_id
     join eib_private.releases r on r.candidate_id=c.id
    where f.candidate_id=cid and f.exam_id=scope.exam_id and f.subject_id=scope.subject_id and f.catalog_revision=scope.catalog_revision
     and f.revoked_at is null and f.reviewer<>c.created_by and f.reviewer<>r.approved_by for share of f;
   if not found then bad_eib:=bad_eib+1;continue;end if;
   case scope.subject_name when 'Physics' then p_count:=p_count+1;when 'Chemistry' then c_count:=c_count+1;
    when 'Maths' then m_count:=m_count+1;else bad_eib:=bad_eib+1;end case;
 end loop;
 if selected<1 or native_count+selected<>75 then reasons:=array_append(reasons,'question_count_expected_75');end if;
 if p_count<>25 or c_count<>25 or m_count<>25 then reasons:=array_append(reasons,'subject_quota_expected_25_each');end if;
 if ex.starts_at<=clock_timestamp() or ex.ends_at<>ex.starts_at+interval '180 minutes' or ex.results_at<ex.ends_at
 then reasons:=array_append(reasons,'schedule_invalid');end if;
 if bad_normal>0 then reasons:=array_append(reasons,'normal_questions_invalid');end if;
 if bad_eib>0 then reasons:=array_append(reasons,'eib_fit_or_provenance_invalid');end if;
 ready:=cardinality(reasons)=0;
 return jsonb_build_object('exam_id',p_exam_id,'pattern','JEE_MAIN','native_count',native_count,'proposed_eib_count',selected,
  'subject_counts',jsonb_build_object('Physics',p_count,'Chemistry',c_count,'Maths',m_count),
  'invalid_normal_count',bad_normal,'invalid_eib_count',bad_eib,'required_marks',4,'required_negative_marks',1,
  'preflight_passed',ready,'reasons',to_jsonb(reasons),'student_visible',false,'publish_authorized',false);
end $$;
revoke all on function public.eib_jee_preflight(uuid,uuid) from public,anon,authenticated;
grant execute on function public.eib_jee_preflight(uuid,uuid) to service_role;
commit;
