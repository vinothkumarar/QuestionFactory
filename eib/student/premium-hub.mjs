// Staging mount for existing student dashboard; uses same authenticated client.
import {mountPremiumPractice} from './premium-practice.mjs';
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function createPremiumHubClient(supabase){
 if(!supabase?.auth?.getSession||!supabase?.rpc)throw Error('Authenticated client required.');
 async function call(name,args){
  const {data,error}=await supabase.auth.getSession();
  if(error||!data?.session?.access_token)throw Error('Sign in again.');
  const r=await supabase.rpc(name,args);
  if(r.error||r.data==null)throw Error('EIB unavailable. Check membership or connection.');
  return r.data;
 }
 return {
  async start(code=null,count=20){
   if(code!==null&&(typeof code!=='string'||!(/^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$/).test(code))||!Number.isInteger(count)||count<1||count>20)throw Error('Invalid selection.');
   const r=await call('eib_start_premium',{p_subtopic_code:code,p_question_count:count});
   if(r.available===false&&r.reason==='no_eligible_questions')return {available:false};
   if(!UUID.test(r.session_id)||!Array.isArray(r.questions)||!r.questions.length||r.questions.length>20||
     r.questions.some(q=>['correct_option','correct_index','explanation'].some(k=>Object.hasOwn(q,k))))throw Error('Unsafe paper response.');
   return {available:true,session_id:r.session_id,resumed:r.resumed===true,question_count:r.questions.length};
  },
  async history(limit=20,offset=0){
   if(!Number.isInteger(limit)||limit<1||limit>100||!Number.isInteger(offset)||offset<0||offset>10000)throw Error('Invalid page.');
   const rows=await call('eib_premium_history',{p_limit:limit,p_offset:offset});
   if(!Array.isArray(rows)||rows.some(r=>!UUID.test(r.session_id)||!['open','expired','submitted','blocked','unavailable'].includes(r.status)||
     ['answers','questions','explanation','correct_option'].some(k=>Object.hasOwn(r,k))))throw Error('Unsafe history response.');
   return rows;
  }
 };
}
export function mountPremiumHub(root,supabase){
 const api=createPremiumHubClient(supabase),doc=root.ownerDocument,n=(tag,t)=>{const e=doc.createElement(tag);if(t!==undefined)e.textContent=t;return e;};
 const title=n('h2','PYQ-inspired Premium practice'),status=n('p','Start a new practice attempt or open your existing history.');status.setAttribute('role','status');
 const code=n('input');code.placeholder='Optional subtopic code';
 const start=n('button','Start or resume practice'),refresh=n('button','Refresh history'),history=n('div'),attempt=n('div');
 let busy=false;
 async function run(fn){if(busy)return;busy=true;start.disabled=true;refresh.disabled=true;try{await fn();}catch(e){status.textContent=e.message;}finally{busy=false;start.disabled=false;refresh.disabled=false;}}
 start.addEventListener('click',()=>run(async()=>{
  const r=await api.start(code.value.trim().toUpperCase()||null);
  if(!r.available){status.textContent='No eligible new or retry questions are available yet.';return;}
  status.textContent=(r.resumed?'Resumed':'Prepared')+' '+r.question_count+' questions.';
  mountPremiumPractice(attempt,supabase,r.session_id);
 }));
 refresh.addEventListener('click',()=>run(async()=>{
  const rows=await api.history();history.replaceChildren();
  for(const r of rows){const row=n('div'),text=n('span',String(r.started_at??'')+' · '+r.status+(r.score!=null?' · Score '+r.score+' / '+r.maximum_marks:''));
   row.append(text);if(['open','submitted'].includes(r.status)){const open=n('button',r.status==='open'?'Resume':'View result');open.addEventListener('click',()=>mountPremiumPractice(attempt,supabase,r.session_id));row.append(open);}history.append(row);}
  if(!rows.length)history.append(n('p','No EIB attempts yet.'));
 }));
 root.replaceChildren(title,status,code,start,refresh,history,attempt);
}
