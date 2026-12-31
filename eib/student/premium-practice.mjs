// Staging-only mount into existing authenticated student portal.
// Reserved EIB session must be allocated by a trusted backend; no creation here.
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function createPremiumPracticeClient(supabase,sessionId){
 if(!supabase?.auth?.getSession||!supabase?.rpc||typeof sessionId!=='string'||!UUID.test(sessionId))throw Error('Authenticated EIB session required.');
 async function call(name,args={}){
   const {data,error}=await supabase.auth.getSession();
   if(error||!data?.session?.access_token)throw Error('Sign in again to continue.');
   const r=await supabase.rpc(name,{p_session_id:sessionId,...args});
   if(r.error||!r.data||typeof r.data!=='object'||r.data.session_id!==sessionId)throw Error('Session unavailable. Check membership, connection or attempt status.');
   return r.data;
 }
 return {
   async open(){
     const r=await call('eib_premium_paper');
     if(!Array.isArray(r.questions)||!r.questions.length||r.questions.length>20||r.questions.some(q=>!UUID.test(q.id)||!Array.isArray(q.options)||q.options.length!==4||q.options.some(o=>typeof o!=='string')||typeof q.question_text!=='string'||['correct_option','correct_index','explanation'].some(k=>Object.hasOwn(q,k))))throw Error('Unsafe paper response.');
     return r;
   },
   async submit(answers){
     if(!Array.isArray(answers)||answers.length>20||answers.some(a=>!a||!UUID.test(a.question_id)||!['A','B','C','D',null].includes(a.selected_option)||Object.keys(a).some(k=>!['question_id','selected_option'].includes(k)))||new Set(answers.map(a=>a.question_id)).size!==answers.length)throw Error('Invalid answer selections.');
     return call('eib_submit_premium',{p_answers:answers});
   },
   async result(){
     const r=await call('eib_premium_result');
     if(!Array.isArray(r.answers)||r.answers.some(a=>a.selected_option==null&&(a.correct_option!=null||a.explanation!=null)))throw Error('Unsafe result response.');
     return r;
   }
 };
}
export function mountPremiumPractice(root,supabase,sessionId){
 const api=createPremiumPracticeClient(supabase,sessionId),doc=root.ownerDocument;
 const n=(tag,text)=>{const e=doc.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
 const title=n('h2','PYQ-inspired practice'),status=n('p','Open your assigned practice paper.');status.setAttribute('role','status');
 const open=n('button','Open paper'),view=n('button','View submitted result'),form=n('form'),body=n('div');
 const submit=n('button','Submit answers');submit.type='submit';submit.disabled=true;
 let paper=null, busy=false,submitted=false,selections=new Map();
 async function run(fn){
   if(busy)return;busy=true;open.disabled=true;view.disabled=true;submit.disabled=true;
   try{await fn();}catch(e){status.textContent=e.message||'Session unavailable.';}
   finally{busy=false;open.disabled=submitted;view.disabled=false;submit.disabled=!paper||submitted;}
 }
 function showResult(r){
   submitted=true;paper=null;selections.clear();body.replaceChildren();
   status.textContent='Score '+r.score+' / '+r.maximum_marks+' · Correct '+r.correct_count+' · Wrong '+r.wrong_count+' · Unanswered '+r.unanswered_count;
   for(const a of r.answers){const box=n('section');box.append(n('h3','Question '+a.position),n('p',a.question_text));
     if(a.selected_option==null)box.append(n('p','Unanswered — solution not available.'));
     else box.append(n('p','Your answer: '+a.selected_option+' · Correct: '+a.correct_option),n('p',a.explanation||''));body.append(box);}
 }
 open.addEventListener('click',()=>run(async()=>{
   if(paper)return;
   const r=await api.open();paper=r;selections.clear();body.replaceChildren();
   status.textContent=r.questions.length+' questions · Submit when ready.';
   for(const q of r.questions){const box=n('fieldset'),legend=n('legend','Question '+q.position);box.append(legend,n('p',q.question_text));
     q.options.forEach((opt,i)=>{const label=n('label'),radio=n('input');radio.type='radio';radio.name=q.id;radio.value='ABCD'[i];
       radio.addEventListener('change',()=>selections.set(q.id,radio.value));label.append(radio,doc.createTextNode(' '+radio.value+'. '+opt));box.append(label,n('br'));});
     const clear=n('button','Clear selection');clear.type='button';clear.addEventListener('click',()=>{selections.delete(q.id);for(const el of box.querySelectorAll('input'))el.checked=false;});box.append(clear);body.append(box);}
 }));
 form.addEventListener('submit',e=>{e.preventDefault();run(async()=>{
   if(!paper||submitted)return;
   if(!doc.defaultView.confirm('Submit this attempt? You cannot change the answers afterwards.'))return;
   const r=await api.submit([...selections].map(([question_id,selected_option])=>({question_id,selected_option})));
   // Mark local submission before fetching result to avoid replay if fetch fails.
   submitted=true;paper=null;body.replaceChildren();status.textContent='Submitted. Score '+r.score+' / '+r.maximum_marks+'.';
   showResult(await api.result());
 });});
 view.addEventListener('click',()=>run(async()=>showResult(await api.result())));
 form.append(body,submit);root.replaceChildren(title,status,open,view,form);
 return {element:root};
}
