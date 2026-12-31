// Private management SQL only. Never send a service token or database query to a browser.
// Single read-only snapshot, limited to at most 20 reviewed draft targets.
// No dispatch, SQL DDL, DML, question text or student data.
export function buildCoverageSnapshotQuery(rows){
 if(!Array.isArray(rows)||!rows.length||rows.length>20)throw Error('Expected 1–20 draft rows');
 const targets=new Map();
 for(const r of rows){
  if(typeof r?.subtopic_code!=='string'||!/^([A-Z][A-Z0-9]*[0-9]+)_CH[0-9]+_ST[0-9]+$/.test(r.subtopic_code)||r.subtopic_code.length>80||
     typeof r.reference_id!=='string'||!/^[-a-zA-Z0-9_.:]{1,200}$/.test(r.reference_id))throw Error('Invalid target code or reference');
  const key=r.subtopic_code+'|'+r.reference_id;
  targets.set(key,"('"+r.subtopic_code+"','"+r.reference_id+"')");
 }
 return `with targets(code,reference_id) as (values ${[...targets.values()].join(',')})
select t.code,t.reference_id, s.subtopic_name,s.is_master_active,ch.code as chapter_code,
c.catalog->'_cire_review'->>'status' as catalog_status,c.synced_at,c.source_sha,c.possibility_count,
case when c.catalog is not null then eib_private.catalog_revision(c.source_sha,c.catalog) end as revision,
coalesce((select jsonb_agg(jsonb_build_object('id',p->>'id','difficulty',p->>'difficulty','status',p->>'status','givens',p->'givens','unknown',p->'unknown','reasoning_steps',p->'reasoning_steps','concept',co->>'name','question_codes',p->'question_codes','saved_count',pr.saved_count,'legacy_match_count',pr.legacy_match_count,'pending_review_count',pr.pending_review_count,'coverage_status',pr.coverage_status) order by p->>'id') from jsonb_array_elements(case when jsonb_typeof(c.catalog->'concepts')='array' then c.catalog->'concepts' else '[]'::jsonb end) co cross join lateral jsonb_array_elements(co->'patterns') qp cross join lateral jsonb_array_elements(qp->'possibilities') p left join public.question_cire_possibility_progress pr on pr.subtopic_code=t.code and pr.possibility_id=p->>'id'), '[]'::jsonb) paths,
coalesce((select jsonb_agg(jsonb_build_object('task',q.task,'queue_status',q.status,'item_status',i.status,'updated_at',i.updated_at) order by i.updated_at desc) from public.factory_batch_queue_items i join public.factory_batch_queues q on q.id=i.queue_id where i.subtopic_code=t.code and (q.status not in ('completed','stopped','cancelled','canceled','failed') or i.status not in ('done','skipped','failed','cancelled','canceled'))),'[]'::jsonb) queue_items,
coalesce((select jsonb_agg(jsonb_build_object('status',x.status,'updated_at',x.updated_at)) from public.catalog_generation_sessions x where x.subtopic_code=t.code and x.status not in ('completed','done','failed','stopped','cancelled','canceled')),'[]'::jsonb) sessions,
coalesce((select jsonb_agg(jsonb_build_object('status',x.status,'scope',x.scope,'updated_at',x.updated_at)) from public.question_factory_jobs x where (x.subtopic_id=s.id or x.chapter_id=ch.id) and x.status not in ('completed','done','failed','stopped','cancelled','canceled','success','succeeded')),'[]'::jsonb) jobs,
coalesce((select jsonb_agg(jsonb_build_object('status',x.status,'kind',x.candidate_kind,'key',x.candidate_key,'title',x.title) order by x.candidate_key) from public.cire_missing_candidates x where x.subtopic_code=t.code),'[]'::jsonb) missing_candidates,
(select premium_delivery_enabled from eib_private.delivery_control where singleton) as student_delivery,
(select exists(select 1 from eib_private.source_approvals where reference_id=t.reference_id and revoked_at is null)) as source_cleared,
 (select exists(select 1 from eib_private.source_registry r where r.reference_id=t.reference_id)) as source_registered,
coalesce((select jsonb_agg(jsonb_build_object('task',q.task,'queue_status',q.status,'updated_at',q.updated_at)) from public.factory_batch_queues q where q.chapter_id=ch.id and q.status not in ('completed','stopped','cancelled','canceled','failed')),'[]'::jsonb) chapter_queues,
coalesce((select jsonb_agg(jsonb_build_object('status',i.status,'job_status',q.status)) from public.cire_quality_job_items i join public.cire_quality_jobs q on q.id=i.job_id where i.subtopic_code=t.code and (i.status not in ('completed','done','skipped','failed','cancelled','canceled','activated','attention') or q.status not in ('completed','done','failed','stopped','cancelled','canceled'))),'[]'::jsonb) quality_jobs,
now() as checked_at
from targets t left join public.subtopics s on s.code=t.code left join public.chapters ch on ch.id=s.chapter_id left join public.question_cire_catalog c on c.subtopic_code=t.code and c.subtopic_id=s.id order by t.code,t.reference_id;`;
}

