// Extends Phase 16 with read-only native selector context and legacy reconciliation.
// No question text, answer, identity of students, external request, write or dispatch.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
import {prepareBatch} from '../admin/batch-client.mjs';
import {buildCoverageSnapshotQuery} from './coverage-snapshot.mjs';
export function buildHandoffSnapshotQuery(rows){
 const base=buildCoverageSnapshotQuery(rows).replace(/;\s*$/,'');
 return `with base as (${base})
 select b.*,c.catalog as raw_catalog,
 (select count(*) from public.questions q where q.subtopic_id=s.id) as native_question_count,
 (select count(*) from public.questions q where q.subtopic_id=s.id and lower(coalesce(q.status,''))='draft') as native_draft_count,
 (select count(*) from public.questions q where q.subtopic_id=s.id and lower(coalesce(q.status,''))='active' and q.is_verified is true) as native_verified_active_count,
 (select count(*) from public.questions q where q.subtopic_id=s.id
  and not exists(select 1 from public.question_catalog_provenance p where p.question_id=q.id and p.subtopic_code=b.code)
  and not exists(select 1 from public.question_cire_reconciliation r where r.question_id=q.id and r.subtopic_code=b.code and r.catalog_synced_at=c.synced_at)) as native_unreconciled_count,
 coalesce((select jsonb_agg(jsonb_build_object('question_id',q.id,'possibility_id',p.possibility_id,'concept_id',p.concept_id,'qp_id',p.qp_id,'archetype_id',p.archetype_id,'set_no',q.set_no,'status',q.status,'is_verified',q.is_verified,'semantic_verdict',p.semantic_review->>'verdict') order by q.id)
 from public.question_catalog_provenance p join public.questions q on q.id=p.question_id and q.subtopic_id=s.id
 where p.subtopic_code=b.code and lower(coalesce(q.status,''))='active' and q.is_verified is true and p.semantic_review->>'verdict'='pass'),'[]'::jsonb) as native_reuse_candidates
 from base b left join public.subtopics s on s.code=b.code
 left join public.question_cire_catalog c on c.subtopic_code=b.code and c.subtopic_id=s.id
 order by b.code,b.reference_id;`;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const draft=process.argv[2];if(!draft)throw Error('Usage: node qf-handoff-snapshot.mjs PRIVATE-DRAFT.json');
 process.stdout.write(buildHandoffSnapshotQuery(prepareBatch(JSON.parse(fs.readFileSync(draft,'utf8'))))+'\n');
}
