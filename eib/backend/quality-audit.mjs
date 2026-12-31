// Phase 18 evidence only. No generation, import, release, or native bank mutation.
// Deterministic answer certificates are limited to explicit supported templates.
import {verifyDraft} from './quality-rules.mjs';
import {signature} from './coverage-gap.mjs';
import {draftFingerprint} from './quality-snapshot.mjs';
const norm=v=>typeof v==='string'?v.trim().replace(/\s+/g,' ').toLowerCase():'';
const integer=v=>Number.isSafeInteger(v)&&v>=0;
const safe={generation_authorized:false,dispatch_authorized:false,publication_authorized:false,student_visible:false};
const nativeKeys=['question_count','active_count','draft_count','verified_active_count','unverified_active_count','structural_pass','structural_exception','unsupported_type','missing_or_duplicate_options','missing_or_invalid_key','answer_inconsistent','letter_answer_only','missing_or_short_explanation','invalid_difficulty_label','catalog_difficulty_matched','unreconciled_count'];
const countKeys=['exact_native_count','exact_private_count','exact_batch_count','numeric_native_count','numeric_private_count','numeric_batch_count','exact_signature_count','same_difficulty_signature_count'];
export function structuralCheck(row){
 const errors=[],warnings=[];
 const stem=norm(row.question_text),exp=norm(row.explanation);
 const options=['a','b','c','d'].map(k=>norm(row['option_'+k]));
 if(!row.draft_id?.trim()||!row.reference_id?.trim()||!row.subtopic_code?.trim())errors.push('missing_identity');
 if(row.question_type!=='MCQ'||row.content_type!=='original_pyq_inspired')errors.push('unsupported_question_type');
 if(stem.length<10||stem.length>12000)errors.push('invalid_stem');
 if(exp.length<10||exp.length>16000)errors.push('invalid_explanation');
 else if(exp.length<20)warnings.push('short_explanation_review');
 if(options.some(x=>!x||x.length>4000)||new Set(options).size!==4)errors.push('missing_or_duplicate_options');
 if(!['A','B','C','D'].includes(row.correct_option))errors.push('invalid_correct_option');
 else if(!norm(row.answer)||norm(row.answer)!==options['ABCD'.indexOf(row.correct_option)])errors.push('answer_option_mismatch');
 if(stem&&options.includes(stem))errors.push('stem_matches_option');
 if(!['S1','S2','S3','S4'].includes(row.target_difficulty))errors.push('invalid_difficulty_label');
 return {passed:errors.length===0,errors,warnings};
}
function groupSummary(groups,max){
 if(!Array.isArray(groups))throw Error('Invalid duplicate audit groups');
 const ids=new Set();
 for(const g of groups){
  if(!integer(g?.count)||g.count<2||!Array.isArray(g.ids)||g.ids.length!==g.count||g.ids.some(id=>typeof id!=='string'||!id||ids.has(id)))throw Error('Invalid or overlapping duplicate group');
  for(const id of g.ids){if(ids.has(id))throw Error('Duplicate ID in group');ids.add(id);}
 }
 if(ids.size>max)throw Error('Invalid duplicate audit size');
 return {group_count:groups.length,involved_row_count:ids.size,groups};
}
export function buildQualityAudit(rows,snapshot){
 if(!Array.isArray(rows)||!rows.length||rows.length>20||!Array.isArray(snapshot))throw Error('Invalid inputs');
 const native=new Map(),draft=new Map(),timestamps=new Set();
 for(const x of snapshot){
  if(!x?.data?.checked_at)throw Error('Missing snapshot timestamp');
  timestamps.add(x.data.checked_at);
  if(x.kind==='native'){if(native.has(x.code))throw Error('Duplicate native audit scope');native.set(x.code,x.data);}
  else if(x.kind==='draft'){if(draft.has(x.row_no))throw Error('Duplicate draft snapshot');draft.set(x.row_no,x);}
  else throw Error('Unknown snapshot type');
 }
 if(timestamps.size!==1||draft.size!==rows.length||native.size!==new Set(rows.map(r=>r.subtopic_code)).size)throw Error('Incomplete or inconsistent snapshot');
 const nativeReports=[];
 for(const code of new Set(rows.map(r=>r.subtopic_code))){
  const n=native.get(code);
  if(!n||!nativeKeys.every(k=>integer(n[k])&&n[k]<=n.question_count)||n.structural_pass+n.structural_exception!==n.question_count||
   n.verified_active_count+n.unverified_active_count!==n.active_count||n.active_count+n.draft_count>n.question_count||
   !Array.isArray(n.structural_exception_ids)||n.structural_exception_ids.length!==n.structural_exception||
   new Set(n.structural_exception_ids).size!==n.structural_exception)throw Error('Incomplete native audit counts');
  nativeReports.push({subtopic_code:code,...Object.fromEntries(nativeKeys.map(k=>[k,n[k]])),
   structural_exception_ids:n.structural_exception_ids,exact_duplicates:groupSummary(n.exact_duplicate_groups,n.question_count),
   numeric_variants:groupSummary(n.numeric_variant_groups,n.question_count),
   academic_correctness_verified_by_this_audit:false,difficulty_calibration_verified:false,...safe});
 }
 const logic=rows.map(verifyDraft);
 const output=rows.map((r,i)=>{
  const x=draft.get(i+1),d=x?.data;
  if(!d||x.code!==r.subtopic_code||d.draft_id!==r.draft_id||d.reference_id!==r.reference_id||
   d.payload_fingerprint!==draftFingerprint(r)||d.student_delivery!==false||typeof d.source_cleared!=='boolean'||
   typeof d.catalog_active!=='boolean'||!countKeys.every(k=>integer(d[k]))||
   d.same_difficulty_signature_count>d.exact_signature_count||d.exact_batch_count>=rows.length||d.numeric_batch_count>=rows.length||
   d.exact_native_count>native.get(r.subtopic_code).question_count||d.numeric_native_count>native.get(r.subtopic_code).question_count)
   throw Error('Draft snapshot mismatched or unavailable; refresh private audit.');
  const structure=structuralCheck(r),answer=logic[i];
  const exact=d.exact_native_count+d.exact_private_count+d.exact_batch_count;
  const variants=d.numeric_native_count+d.numeric_private_count+d.numeric_batch_count;
  const sig=answer.status==='verified_supported'?signature(answer.signature):null;
  const reasoningPeerCount=sig?logic.filter((v,j)=>j!==i&&rows[j].subtopic_code===r.subtopic_code&&v.status==='verified_supported'&&signature(v.signature)===sig).length:0;
  const blockers=[...structure.errors];
  if(answer.status!=='verified_supported')blockers.push('independent_answer_review_required');
  if(exact)blockers.push('exact_text_duplicate_review');
  if(variants||reasoningPeerCount)blockers.push('similarity_risk_review_not_rejection');
  let mapping='missing_or_inactive_catalog';
  if(d.catalog_active){
   if(!d.catalog_revision)mapping='catalog_revision_missing';
   else if(d.exact_signature_count>1)mapping='ambiguous_reasoning_match';
   else if(d.exact_signature_count===1&&d.same_difficulty_signature_count===1)mapping='exact_catalog_difficulty_match';
   else if(d.exact_signature_count===1)mapping='difficulty_conflict';
   else mapping='semantic_mapping_required';
  }
  if(mapping!=='exact_catalog_difficulty_match')blockers.push(mapping);
  if(!d.source_cleared)blockers.push('source_clearance_required');
  // Even clean flags are not independent academic, semantic originality, exam
  // pattern or empirical difficulty evidence. This stage cannot confer release.
  blockers.push('independent_academic_originality_and_exam_fit_review_required');
  return {draft_id:r.draft_id,subtopic_code:r.subtopic_code,difficulty:r.target_difficulty,
   structure,answer:{status:answer.status,rule:answer.rule,expected_option:answer.expected_option,evidence:answer.evidence},
   exact_text_matches:exact,digit_masked_variant_matches:variants,reasoning_signature_peers:reasoningPeerCount,
   uniqueness_state:exact?'exact_text_review':variants||reasoningPeerCount?'similarity_review':'no_matches_in_screened_scope',
   mapping_state:mapping,difficulty_calibration_verified:false,semantic_originality_verified:false,
   source_cleared:d.source_cleared,blockers,...safe};
 });
 return {...safe,mode:'private_quality_audit',checked_at:[...timestamps][0],recheck_required:true,generation_calls:0,database_writes:0,
  draft_count:output.length,deterministic_answer_pass_count:output.filter(r=>r.answer.status==='verified_supported').length,
  structural_pass_count:output.filter(r=>r.structure.passed).length,rows:output,native:nativeReports};
}
