-- EIB existing-inventory audit; read-only, no row-level content or personal data.
-- Run only on the verified Exam-Hub project with an authorized read-only role.
select coalesce(nullif(trim(q.pyq_exam),''),'(missing)') as exam,
       coalesce(nullif(trim(q.source_type),''),'(missing)') as source_type,
       q.status,
       count(*) as tagged,
       count(*) filter (where q.is_verified is true) as marked_verified,
       count(*) filter (where q.pyq_year is not null) as with_year,
       count(*) filter (where nullif(trim(q.pyq_topic),'') is not null) as with_topic,
       count(*) filter (where exists (
         select 1 from public.question_catalog_provenance p where p.question_id=q.id
       )) as with_cire_provenance,
       count(*) filter (where exists (
         select 1 from public.master_active_subtopics s where s.id=q.subtopic_id
       )) as mapped_active_subtopic
from public.questions q
where q.pyq_inspired is true
group by 1,2,3
order by tagged desc;
-- Existing flags are not evidence of source permission, originality, or EIB readiness.
-- No promotion or regeneration is authorized by these results.
