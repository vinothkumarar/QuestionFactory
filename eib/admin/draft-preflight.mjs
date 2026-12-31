// Structural checks only. Never marks a candidate approved, imported or publishable.
const normal=s=>s.trim().replace(/\s+/g,' ').toLowerCase();
const valid=(x,max)=>typeof x==='string'&&x.trim().length>0&&x.length<=max;
const code=/^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$/;
export function preflightDraftBatch(input){
 if(!input||Array.isArray(input)||typeof input!=='object'||!valid(input.reference_id,200)||
 !Array.isArray(input.questions)||input.questions.length<1||input.questions.length>200)
  throw Error('Expected a reference ID and 1–200 original draft questions.');
 const ids=new Map(),texts=new Map();
 for(const q of input.questions){if(!q||typeof q!=='object'||Array.isArray(q))continue;
  if(valid(q.draft_id,200))ids.set(normal(q.draft_id),(ids.get(normal(q.draft_id))||0)+1);
  if(valid(q.question_text,12000))texts.set(normal(q.question_text),(texts.get(normal(q.question_text))||0)+1);
 }
 return input.questions.map((q,i)=>{
  const row=q&&typeof q==='object'&&!Array.isArray(q)?q:{};
  const errors=[],notes=[];
  if(!valid(row.draft_id,200))errors.push('Missing draft ID');else if(ids.get(normal(row.draft_id))>1)errors.push('Duplicate draft ID');
  if(!valid(row.subtopic_code,100)||!code.test(row.subtopic_code))errors.push('Invalid subtopic code');
  if(!['S1','S2','S3','S4'].includes(row.target_difficulty))errors.push('Invalid difficulty');
  if(row.question_type!=='MCQ')errors.push('Only single-correct MCQs accepted');
  if(!valid(row.question_text,12000)||row.question_text.trim().length<10)errors.push('Missing or invalid question');
  else if(texts.get(normal(row.question_text))>1)errors.push('Duplicate question text');
  const opts=['option_a','option_b','option_c','option_d'].map(k=>row[k]);
  if(opts.some(v=>!valid(v,4000))||new Set(opts.filter(v=>valid(v,4000)).map(normal)).size!==4)errors.push('Four distinct nonempty options required');
  if(!['A','B','C','D'].includes(row.correct_option))errors.push('Invalid correct option');
  if(!valid(row.answer,4000))errors.push('Missing answer text');
  else if(['A','B','C','D'].includes(row.correct_option)){
   const expected=opts['ABCD'.indexOf(row.correct_option)];
   if(valid(expected,4000)&&normal(expected)!==normal(row.answer))notes.push('Answer text differs from selected option; review needed');
  }
  if(!valid(row.explanation,16000)||row.explanation.trim().length<10)errors.push('Explanation required');
  return {draft_id:valid(row.draft_id,200)?row.draft_id:'Row '+(i+1),
    subtopic_code:valid(row.subtopic_code,100)?row.subtopic_code:'—',
    structure:errors.length?'needs_correction':'structure_pass',
    errors,notes,source_state:'not_verified',cire_state:'not_verified',academic_state:'not_verified',
    duplicate_bank_state:'not_verified',import_authorized:false,publish_authorized:false};
 });
}
