// Accept only the existing private-draft format. Browser flags never confer clearance.
export function prepareBatch(input){
 if(!input||typeof input!=='object'||Array.isArray(input)||typeof input.reference_id!=='string'||
 !input.reference_id.trim()||input.reference_id.length>200||!Array.isArray(input.questions)||
 input.questions.length<1||input.questions.length>20)throw Error('Choose a private JSON batch with a reference ID and 1–20 questions.');
 const fields=['draft_id','subtopic_code','target_difficulty','question_type','question_text','option_a','option_b','option_c','option_d','correct_option','answer','explanation','possibility_id','catalog_revision','mapping_evidence'];
 return input.questions.map(q=>{
  if(!q||typeof q!=='object'||Array.isArray(q))throw Error('Invalid draft row.');
  const row={reference_id:input.reference_id,content_type:'original_pyq_inspired'};
  for(const k of fields){if(q[k]!==undefined){if(typeof q[k]!=='string')throw Error('Invalid string field: '+k);row[k]=q[k];}}return row;
 });
}
export function createBatchClient(supabase){
 if(!supabase?.auth?.getSession||!supabase?.functions?.invoke)throw Error('Existing admin session required.');
 return async(mode,rows)=>{
  if(!['preview','import'].includes(mode)||!Array.isArray(rows)||rows.length<1||rows.length>20)throw Error('Invalid batch request.');
  const {data,error}=await supabase.auth.getSession();const token=data?.session?.access_token;
  if(error||!token)throw Error('Sign in using the existing administrator account.');
  const payload={rows};if(mode==='import')payload.confirm_private_import=true;
  const res=await supabase.functions.invoke('eib-owner-batch',{body:{action:mode,payload},headers:{Authorization:'Bearer '+token}});
  const r=res.data;
  if(res.error||!r||r.mode!==mode||r.student_visible!==false||r.publication_authorized!==false||!Array.isArray(r.rows)||r.rows.length!==rows.length||
   !['ready_count','blocked_count','already_imported_count','imported_count'].every(k=>Number.isInteger(r[k])&&r[k]>=0&&r[k]<=rows.length)||
   r.ready_count+r.blocked_count+r.already_imported_count!==rows.length||
   (mode==='preview'&&r.imported_count!==0)||(mode==='import'&&(r.blocked_count>0?r.imported_count!==0:r.imported_count!==r.ready_count)))
   throw Error('Batch operation not verified. No success assumed; recheck before retrying.');
  return r;
 };
}
