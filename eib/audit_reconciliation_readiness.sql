-- Read-only plan for legacy PYQ-inspired questions. No original question text,
-- user data, mutations, or paid matching. Exact catalog ID and code must agree.
with tagged as (
  select q.id, q.status, coalesce(nullif(trim(q.pyq_exam),''),'(missing)') as exam,
         s.code, s.subtopic_name, s.id as subtopic_id,
         c.subtopic_code, c.synced_at, c.catalog #>> '{_cire_review,status}' as catalog_status,
         r.question_id as reconciled_id, r.status as reconciliation_status,
         r.catalog_synced_at, r.possibility_id,
         exists(select 1 from public.question_catalog_provenance p where p.question_id=q.id and p.subtopic_code=s.code) as has_provenance,
         exists(select 1 from public.question_cire_possibility_progress p where p.subtopic_code=s.code and p.possibility_id=r.possibility_id) as path_exists
  from public.questions q
  left join public.master_active_subtopics s on s.id=q.subtopic_id
  left join public.question_cire_catalog c on c.subtopic_code=s.code and c.subtopic_id=s.id
  left join public.question_cire_reconciliation r on r.question_id=q.id and r.subtopic_code=s.code
  where q.pyq_inspired is true
), categorized as (
  select *, case
    when code is null then 'master_mapping_review'
    when subtopic_code is null then 'catalog_missing_or_mapping_conflict'
    when catalog_status is distinct from 'active' then 'catalog_review'
    when has_provenance then 'existing_provenance_review'
    when reconciled_id is null then 'needs_reconciliation'
    when catalog_synced_at is distinct from synced_at then 'stale_reconciliation'
    when reconciliation_status='matched' and path_exists then 'cached_match_review'
    else 'unresolved_reconciliation'
  end as readiness
  from tagged
)
select code,subtopic_name,exam,status,readiness,count(*) as questions
from categorized
group by code,subtopic_name,exam,status,readiness
order by readiness,code,exam,status;
-- No readiness classification authorizes publication or establishes exam origin.
