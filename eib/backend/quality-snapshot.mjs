// Phase 18: private, bounded, read-only audit. No stored question wording or answers
// leave the database. Only counts, flags, and private IDs of exceptions are returned.
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {verifyDraft} from './quality-rules.mjs';
export const draftFingerprint=row=>createHash('sha256').update(JSON.stringify(row),'utf8').digest('hex');
import {pathToFileURL} from 'node:url';
import {prepareBatch} from '../admin/batch-client.mjs';
const sqlText=s=>"convert_from(decode('"+Buffer.from(s,'utf8').toString('hex')+"','hex'),'UTF8')";
export function buildQualitySnapshotQuery(rows){
 if(!Array.isArray(rows)||rows.length<1||rows.length>20)throw Error('Expected 1–20 private drafts');
 const keys=new Set();
 for(const r of rows){
  if(!/^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$/.test(r?.subtopic_code??'')||
   typeof r.reference_id!=='string'||r.reference_id.length<1||r.reference_id.length>200||
   typeof r.draft_id!=='string'||r.draft_id.length<1||r.draft_id.length>200||
   !['S1','S2','S3','S4'].includes(r.target_difficulty)||
   typeof r.question_text!=='string'||r.question_text.length<10||r.question_text.length>12000)throw Error('Invalid audit target');
  const k=r.reference_id+'\0'+r.draft_id;if(keys.has(k))throw Error('Duplicate draft identity');keys.add(k);
 }
 if(Buffer.byteLength(JSON.stringify(rows),'utf8')>262144)throw Error('Batch exceeds 256 KiB');
 const values=rows.map((r,i)=>{
  const result=verifyDraft(r);
  return '('+[i+1,r.reference_id,r.draft_id,r.subtopic_code,r.question_text,r.target_difficulty,draftFingerprint(r)].map((v,j)=>j===0?v:sqlText(v)).join(',')+','+(result.status==='verified_supported'?sqlText(JSON.stringify(result.signature))+'::jsonb':'NULL::jsonb')+')';
 }).join(',');
 return `with drafts(row_no,reference_id,draft_id,code,stem,difficulty,payload_fingerprint,reasoning) as (values ${values}),
 targets as (select distinct code from drafts),
 bank as (
 select s.code,q.id,q.question_code,q.status,q.is_verified,q.difficulty,q.question_type,q.correct_option,
 lower(regexp_replace(btrim(q.question_text),'[[:space:]]+',' ','g')) as norm,
 lower(regexp_replace(btrim(q.answer),'[[:space:]]+',' ','g')) as answer_norm,
 array(select lower(regexp_replace(btrim(v),'[[:space:]]+',' ','g')) from unnest(array[q.option_a,q.option_b,q.option_c,q.option_d]) v) as opts,
 length(btrim(coalesce(q.explanation,''))) as explanation_len,
 s.is_master_active,
 coalesce(c.catalog->'_cire_review'->>'status'='active',false) as catalog_active,
 (select count(*) from public.question_catalog_provenance p where p.question_id=q.id and p.subtopic_code=s.code) as provenance_count,
 (select count(*) from public.question_catalog_provenance p
   cross join lateral jsonb_array_elements(case when jsonb_typeof(c.catalog->'concepts')='array' then c.catalog->'concepts' else '[]'::jsonb end) co
   cross join lateral jsonb_array_elements(case when jsonb_typeof(co->'patterns')='array' then co->'patterns' else '[]'::jsonb end) qp
   cross join lateral jsonb_array_elements(case when jsonb_typeof(qp->'possibilities')='array' then qp->'possibilities' else '[]'::jsonb end) po
   where p.question_id=q.id and p.subtopic_code=s.code and p.semantic_review->>'verdict'='pass'
   and p.concept_id=co->>'id' and p.qp_id=qp->>'id' and p.possibility_id=po->>'id'
   and jsonb_array_length(case when jsonb_typeof(qp->'archetypes')='array' then qp->'archetypes' else '[]'::jsonb end)=1
   and p.archetype_id=qp->'archetypes'->0->>'id'
   and lower(coalesce(po->>'status','')) not in ('redundant','saturated','rejected','disabled','archived','deprecated','inactive','retired','deleted','needs_correction','invalid','blocked','quarantined')
   and upper(btrim(q.difficulty))=po->>'difficulty') as matching_difficulty_paths,
 exists(select 1 from public.question_cire_reconciliation r where r.question_id=q.id and r.subtopic_code=s.code and r.catalog_synced_at=c.synced_at) as reconciled
 from targets t join public.subtopics s on s.code=t.code
 join public.questions q on q.subtopic_id=s.id
 left join public.question_cire_catalog c on c.subtopic_code=s.code and c.subtopic_id=s.id
 ),
 flags as (
 select b.*,regexp_replace(norm,'[0-9]+([.,][0-9]+)?','#','g') as mask,
 lower(btrim(coalesce(question_type,''))) in ('mcq','single correct','single_correct') as supported_type,
 coalesce(length(norm),0)>=10 as stem_ok,
 (select count(distinct x) from unnest(opts) x where nullif(x,'') is not null)=4 as options_ok,
 coalesce(correct_option in ('A','B','C','D'),false) as key_ok,
 case when correct_option in ('A','B','C','D') then coalesce(answer_norm=opts[strpos('ABCD',correct_option)],false) else false end as text_answer_ok,
 coalesce(answer_norm=lower(correct_option),false) as letter_answer_only,
 coalesce(norm=any(opts),false) as stem_matches_option,
 coalesce(upper(btrim(difficulty)) in ('S1','S2','S3','S4'),false) as difficulty_label_ok
 from bank b),
 checked as (
 select f.*,
 (supported_type and stem_ok and options_ok and key_ok and (text_answer_ok or letter_answer_only)
 and not stem_matches_option and explanation_len>=10) as structure_ok,
 (catalog_active and provenance_count=1 and matching_difficulty_paths=1) as catalog_difficulty_match
 from flags f),
 exact_groups as (select code,norm,count(*) n,array_agg(id order by id) ids from checked where norm is not null and norm<>'' group by code,norm having count(*)>1),
 numeric_groups as (select code,mask,count(*) n,array_agg(id order by id) ids from checked where norm is not null and norm<>'' group by code,mask having count(distinct norm)>1),
 draft_norm as (select d.*,lower(regexp_replace(btrim(stem),'[[:space:]]+',' ','g')) as norm from drafts d),
 draft_flags as (select d.*,regexp_replace(norm,'[0-9]+([.,][0-9]+)?','#','g') mask from draft_norm d)
 select 'native' kind,t.code,null::int row_no,jsonb_build_object(
 'question_count',count(c.id),'active_count',count(c.id) filter(where lower(c.status)='active'),
 'draft_count',count(c.id) filter(where lower(c.status)='draft'),
 'verified_active_count',count(c.id) filter(where lower(c.status)='active' and c.is_verified is true),
 'unverified_active_count',count(c.id) filter(where lower(c.status)='active' and c.is_verified is distinct from true),
 'structural_pass',count(c.id) filter(where c.structure_ok),
 'structural_exception',count(c.id) filter(where not c.structure_ok),
 'unsupported_type',count(c.id) filter(where not c.supported_type),
 'missing_or_duplicate_options',count(c.id) filter(where c.supported_type and not c.options_ok),
 'missing_or_invalid_key',count(c.id) filter(where c.supported_type and not c.key_ok),
 'answer_inconsistent',count(c.id) filter(where c.supported_type and not c.text_answer_ok and not c.letter_answer_only),
 'letter_answer_only',count(c.id) filter(where c.supported_type and c.letter_answer_only and not c.text_answer_ok),
 'missing_or_short_explanation',count(c.id) filter(where c.explanation_len<10),
 'invalid_difficulty_label',count(c.id) filter(where not c.difficulty_label_ok),
 'catalog_difficulty_matched',count(c.id) filter(where c.catalog_difficulty_match),
 'unreconciled_count',count(c.id) filter(where c.provenance_count=0 and not c.reconciled),
 'structural_exception_ids',coalesce(jsonb_agg(c.id order by c.id) filter(where not c.structure_ok),'[]'::jsonb),
 'exact_duplicate_groups',coalesce((select jsonb_agg(jsonb_build_object('count',g.n,'ids',g.ids) order by g.norm) from exact_groups g where g.code=t.code),'[]'::jsonb),
 'numeric_variant_groups',coalesce((select jsonb_agg(jsonb_build_object('count',g.n,'ids',g.ids) order by g.mask) from numeric_groups g where g.code=t.code),'[]'::jsonb),
 'checked_at',now()) as data
 from targets t left join checked c on c.code=t.code group by t.code
 union all
 select 'draft',d.code,d.row_no,jsonb_build_object('draft_id',d.draft_id,'reference_id',d.reference_id,
 'exact_native_count',(select count(*) from checked b where b.code=d.code and b.norm=d.norm),
 'numeric_native_count',(select count(*) from checked b where b.code=d.code and b.mask=d.mask and b.norm<>d.norm),
 'exact_private_count',(select count(*) from eib_private.candidates e where lower(regexp_replace(btrim(e.question),'[[:space:]]+',' ','g'))=d.norm),
 'numeric_private_count',(select count(*) from eib_private.candidates e where e.subtopic_code=d.code
 and regexp_replace(lower(regexp_replace(btrim(e.question),'[[:space:]]+',' ','g')),'[0-9]+([.,][0-9]+)?','#','g')=d.mask
 and lower(regexp_replace(btrim(e.question),'[[:space:]]+',' ','g'))<>d.norm),
 'exact_batch_count',(select count(*) from draft_flags x where x.row_no<>d.row_no and x.norm=d.norm),
 'numeric_batch_count',(select count(*) from draft_flags x where x.row_no<>d.row_no and x.code=d.code and x.mask=d.mask and x.norm<>d.norm),
 'payload_fingerprint',d.payload_fingerprint,
 'catalog_active',coalesce(c.catalog->'_cire_review'->>'status'='active',false),
 'catalog_revision',case when c.catalog is not null then eib_private.catalog_revision(c.source_sha,c.catalog) end,
 'exact_signature_count',coalesce(m.total,0),'same_difficulty_signature_count',coalesce(m.same_difficulty,0),
 'source_cleared',exists(select 1 from eib_private.source_approvals a where a.reference_id=d.reference_id and a.revoked_at is null),
 'student_delivery',(select premium_delivery_enabled from eib_private.delivery_control where singleton),
 'checked_at',now())
 from draft_flags d left join public.subtopics s on s.code=d.code and s.is_master_active is true
 left join public.question_cire_catalog c on c.subtopic_code=d.code and c.subtopic_id=s.id
 left join lateral (
 select count(*) total,count(*) filter(where po->>'difficulty'=d.difficulty) same_difficulty
 from jsonb_array_elements(case when jsonb_typeof(c.catalog->'concepts')='array' then c.catalog->'concepts' else '[]'::jsonb end) co
 cross join lateral jsonb_array_elements(case when jsonb_typeof(co->'patterns')='array' then co->'patterns' else '[]'::jsonb end) qp
 cross join lateral jsonb_array_elements(case when jsonb_typeof(qp->'possibilities')='array' then qp->'possibilities' else '[]'::jsonb end) po
 where d.reasoning is not null and c.catalog->'_cire_review'->>'status'='active'
 and nullif(btrim(po->>'id'),'') is not null
 and lower(coalesce(po->>'status','')) not in ('redundant','saturated','rejected','disabled','archived','deprecated','inactive','retired','deleted','needs_correction','invalid','blocked','quarantined')
 and eib_private.reasoning_signature(po)=eib_private.reasoning_signature(d.reasoning)
 ) m on true
 order by kind,code,row_no;`;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const draft=process.argv[2];if(!draft)throw Error('Usage: node quality-snapshot.mjs PRIVATE-DRAFT.json');
 process.stdout.write(buildQualitySnapshotQuery(prepareBatch(JSON.parse(fs.readFileSync(draft,'utf8'))))+'\n');
}
