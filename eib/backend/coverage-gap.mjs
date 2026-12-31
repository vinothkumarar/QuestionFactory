// Read-only EIB -> existing CIRE / QF routing. A report is never execution authority.
import {verifyDraft} from './quality-rules.mjs';
const excluded=new Set(['rejected','disabled','archived','deprecated','inactive','retired','deleted','needs_correction','invalid','blocked','quarantined']);
const clean=v=>typeof v==='string'?v.trim().replace(/\s+/g,' ').toLowerCase():null;
export function signature(v){
 if(!v||!clean(v.givens)||!clean(v.unknown))return null;
 const steps=typeof v.reasoning_steps==='string'?[v.reasoning_steps]:v.reasoning_steps;
 if(!Array.isArray(steps)||!steps.length||steps.some(x=>!clean(x)))return null;
 return JSON.stringify([clean(v.givens),clean(v.unknown),steps.map(clean)]);
}
const integer=v=>Number.isInteger(v)&&v>=0;
const validProgress=p=>integer(p.saved_count)&&integer(p.legacy_match_count)&&integer(p.pending_review_count)&&['eligible','uncovered','covered','review_required'].includes(p.coverage_status);
const covered=p=>validProgress(p)&&(p.saved_count>0||p.legacy_match_count>0||p.coverage_status==='covered'||(Array.isArray(p.question_codes)&&p.question_codes.length>0));
const pending=p=>validProgress(p)&&(p.pending_review_count>0||p.coverage_status==='review_required');
const activity=['queue_items','chapter_queues','sessions','jobs','quality_jobs'];
const emptyOutput={generation_authorized:false,dispatch_authorized:false,student_visible:false,publication_authorized:false};
export function buildCoverageGapReport(rows,snapshots){
 if(!Array.isArray(rows)||rows.length<1||rows.length>20||!Array.isArray(snapshots))throw Error('Invalid coverage inputs');
 const snapshotsByKey=new Map();for(const s of snapshots){const k=s.code+'|'+s.reference_id;if(snapshotsByKey.has(k))throw Error('Ambiguous current snapshot');snapshotsByKey.set(k,s);}
 const seen=new Map(),out=[];
 for(const row of rows){
  const s=snapshotsByKey.get(row.subtopic_code+'|'+row.reference_id),q=verifyDraft(row),sig=signature(q.signature);
  const r={draft_id:row.draft_id,reference_id:row.reference_id,subtopic_code:row.subtopic_code,difficulty:row.target_difficulty,answer_validated:q.status==='verified_supported',source_state:s?.source_registered===true?(s.source_cleared===true?'cleared_internal_only':'pending_or_revoked'):'unknown_or_unregistered',checked_at:s?.checked_at??null,...emptyOutput,blockers:[]};
  out.push(r);
  if(r.source_state!=='cleared_internal_only')r.blockers.push('source_clearance_required');
  function route(state,action){r.route=state;r.next_action=action;}
  if(!s||s.student_delivery!==false||s.is_master_active!==true||!s.checked_at||!Array.isArray(s.paths)||!Array.isArray(s.missing_candidates)||activity.some(k=>!Array.isArray(s[k]))||!['S1','S2','S3','S4'].includes(r.difficulty)){route('snapshot_or_master_review','Verify current protected snapshot and active master mapping.');continue;}
  r.subtopic_name=s.subtopic_name;r.chapter_code=s.chapter_code;r.catalog_revision=s.revision??null;r.catalog_status=s.catalog_status??'missing';r.active_work_count=activity.reduce((n,k)=>n+s[k].length,0);r.existing_candidate_count=s.missing_candidates.length;
  const paths=s.paths.filter(p=>p&&typeof p.id==='string'&&p.id.trim()&&!excluded.has(String(p.status??'').toLowerCase()));
  if(s.paths.some(p=>!p||typeof p.id!=='string'||!p.id.trim())||new Set(s.paths.map(p=>p.id)).size!==s.paths.length||paths.some(p=>!['S1','S2','S3','S4'].includes(p.difficulty))){route('ambiguous_catalog','Resolve malformed or duplicate catalog paths.');continue;}
  r.eligible_path_count=paths.length;r.covered_path_count=paths.filter(covered).length;r.same_difficulty_paths=paths.filter(p=>p.difficulty===r.difficulty).map(p=>({id:p.id,concept:p.concept,unknown:p.unknown,coverage_status:p.coverage_status,covered:covered(p),pending_review:pending(p)}));
  r.pending_related_reviews=r.same_difficulty_paths.filter(p=>p.pending_review).length;
  if(!r.answer_validated||!sig){route('unsupported_reasoning_review','Review the reasoning and answer before comparing catalogs.');continue;}
  const dedupe=row.subtopic_code+'|'+sig;
  if(seen.has(dedupe)){r.existing_draft_id=seen.get(dedupe);route('duplicate_reasoning_target','Reuse the already identified reasoning target; do not create another request.');continue;}seen.set(dedupe,row.draft_id);
  if(r.active_work_count){route('wait_existing_work','Wait for existing chapter, question, catalog or quality activity and refresh.');continue;}
  if(r.existing_candidate_count){route('review_existing_candidate','Inspect existing CIRE missing-candidate records before proposing another.');continue;}
  if(!s.revision&&s.catalog_status===null&&s.paths.length===0){route('missing_catalog','Use the normal CIRE chapter catalog workflow for this active master subtopic; recheck before submitting any work.');continue;}
  if(s.catalog_status!=='active'||!s.revision){route('catalog_not_active','Resolve the existing catalog review through CIRE; do not start question generation.');continue;}
  if(!integer(s.possibility_count)||s.possibility_count!==s.paths.length){route('catalog_snapshot_incomplete','Refresh the complete catalog inventory before comparing targets.');continue;}
  const matches=paths.filter(p=>signature(p)===sig);
  r.exact_matches=matches.map(p=>({id:p.id,difficulty:p.difficulty,covered:covered(p),pending_review:pending(p)}));
  if(matches.length>1){route('ambiguous_exact_match','Review duplicate exact signatures without generating another path.');continue;}
  if(matches.length===1){
   const p=matches[0];if(p.difficulty!==r.difficulty){route('difficulty_conflict','Review the existing reasoning path difficulty; do not duplicate it.');continue;}
   if(!validProgress(p)){route('progress_unverified','Refresh QF coverage before deciding reuse or generation.');continue;}
   if(pending(p)){route('review_pending','Resolve pending QF review for existing reasoning path.');continue;}
   if(covered(p)){route('reuse_existing_coverage','Review the existing QF question and reuse if eligible; no generation.');continue;}
   route('uncovered_existing_path','Use the existing scoped QF selector after fresh coverage, rights and review checks; never dispatch from this report.');continue;
  }
  if(paths.some(p=>!signature(p)||!validProgress(p))){route('catalog_comparison_incomplete','Review incomplete path signatures or QF progress; do not assert absence.');continue;}
  if(r.pending_related_reviews){route('review_related_pending','Resolve pending review and compare the existing paths semantically before requesting a new possibility.');continue;}
  route('semantic_gap_review','No exact ordered signature; compare related paths for semantic equivalence. Only propose a new CIRE possibility after independent gap review.');
 }
 return {...emptyOutput,mode:'read_only_coverage_gap_review',rows:out,source_clearance_required_count:out.filter(r=>r.blockers.includes('source_clearance_required')).length,route_counts:out.reduce((a,r)=>(a[r.route]=(a[r.route]??0)+1,a),{}),generation_calls:0,database_writes:0,recheck_required:true};
}
