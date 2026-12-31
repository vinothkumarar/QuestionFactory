// Mount only in a separately approved authenticated admin portal.
// No production keys, endpoint auto-discovery, or generation/enable action.
import {createReleaseClient,mountReleasePanel,mountManifestPanel} from './release-client.mjs';
export function createExamFitClient(supabase){
 const invoke=createReleaseClient(supabase);
 const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
 const valid=v=>typeof v==='string'&&uuid.test(v);
 return {
  async review(candidate,evidence){if(!valid(candidate)||typeof evidence!=='string'||evidence.trim().length<20||evidence.length>8000)throw Error('Valid candidate ID and independent evidence required.');return invoke('review_exam_fit',{candidate_id:candidate,exam_code:'JEE_MAIN',evidence});},
  async revoke(candidate){if(!valid(candidate))throw Error('Valid candidate ID required.');return invoke('revoke_exam_fit',{candidate_id:candidate,exam_code:'JEE_MAIN'});},
  async preflight(exam){if(!valid(exam))throw Error('Valid draft exam UUID required.');const r=await invoke('jee_preflight',{exam_id:exam});
   if(r.publish_authorized!==false||r.student_visible!==false||r.pattern!=='JEE_MAIN'||typeof r.preflight_passed!=='boolean')throw Error('Unsafe readiness response.');return r;}
 };
}
export function mountEibAdminPortal(root,supabase){
 const doc=root.ownerDocument,n=(tag,t)=>{const el=doc.createElement(tag);if(t!==undefined)el.textContent=t;return el;};
 const title=n('h2','Exam Intelligence Bank'),review=n('section'),paper=n('section'),fit=n('section');
 mountReleasePanel(review,supabase);mountManifestPanel(paper,supabase);
 const api=createExamFitClient(supabase),status=n('p','JEE Main readiness preview only. Fixed and mixed publication disabled.');
 status.setAttribute('role','status');
 const cid=n('input'),evidence=n('textarea'),exam=n('input');
 cid.placeholder='EIB candidate UUID';evidence.placeholder='Independent exam suitability evidence';exam.placeholder='JEE Main draft UUID';
 const approve=n('button','Record exam fit'),revoke=n('button','Revoke exam fit'),check=n('button','Check 75-question paper');
 let busy=false;
 async function run(fn){if(busy)return;busy=true;approve.disabled=revoke.disabled=check.disabled=true;try{await fn();}catch(e){status.textContent=e.message;}finally{busy=false;approve.disabled=revoke.disabled=check.disabled=false;}}
 approve.addEventListener('click',()=>run(async()=>{if(!doc.defaultView.confirm('Record independent JEE exam suitability? No student release.'))return;await api.review(cid.value.trim(),evidence.value);status.textContent='Private fit review recorded.';}));
 revoke.addEventListener('click',()=>run(async()=>{if(!doc.defaultView.confirm('Revoke JEE suitability review?'))return;await api.revoke(cid.value.trim());status.textContent='Fit review revoked.';}));
 check.addEventListener('click',()=>run(async()=>{const r=await api.preflight(exam.value.trim());status.textContent=(r.preflight_passed?'Preflight passed.':'Preflight blocked.')+' Physics: '+r.subject_counts.Physics+'/25; Chemistry: '+r.subject_counts.Chemistry+'/25; Maths: '+r.subject_counts.Maths+'/25. '+(r.reasons??[]).join(', ')+'. Publication is disabled.';}));
 fit.append(n('h2','JEE Main paper readiness'),cid,evidence,approve,revoke,exam,check,status);
 root.replaceChildren(title,review,paper,fit);
}
