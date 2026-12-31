// Mount inside the authenticated STAGING admin portal with its existing
// Supabase client. No hardcoded keys, credentials, browser token storage or
// automatic connection to production.
const actions=new Set(['list','get_candidate','approve_reference','revoke_reference','create_candidate','review','approve_private_release','revoke_release','prepare_delivery','airx_manifest_preview','attach_airx_native','review_exam_fit','revoke_exam_fit','jee_preflight']);
export function createReleaseClient(supabase){
  if(!supabase?.auth?.getSession||!supabase?.functions?.invoke)throw Error('Authenticated staging client required');
  return async(action,payload={})=>{
    if(!actions.has(action))throw Error('Invalid administrative action');
    const {data,error}=await supabase.auth.getSession();
    const token=data?.session?.access_token;
    if(error||!token)throw Error('Sign in to staging as an authorized admin.');
    const res=await supabase.functions.invoke('eib-admin-staging',{
      body:{action,payload},headers:{Authorization:'Bearer '+token}
    });
    if(res.error||!res.data||res.data.error)throw Error('Operation not completed. Refresh status before retrying.');
    return res.data;
  };
}
export function mountReleasePanel(root,supabase){
  const invoke=createReleaseClient(supabase),doc=root.ownerDocument;
  const node=(tag,text)=>{const el=doc.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
  let busy=false,selected=null;
  const message=node('p','Staging only. No student visibility or generation dispatch.');message.setAttribute('role','status');
  const table=node('div'),detail=node('div'),controls=node('div');
  const heading=node('h2','EIB candidate review and private release');
  const refresh=node('button','Refresh candidates');
  const form=node('form'),action=node('select');
  const choices=[
    ['approve_reference','Approve source for analysis'],['revoke_reference','Revoke source clearance'],
    ['review_pass','Record independent pass'],['review_reject','Record rejection'],
    ['approve_private_release','Approve private release'],['revoke_release','Revoke private release']
  ];
  for(const [value,label] of choices){const o=node('option',label);o.value=value;action.append(o);}
  const fields=node('div'),submit=node('button','Submit decision');submit.type='submit';
  const names={
    approve_reference:[['reference_id','Reference ID'],['evidence','Source clearance evidence']],
    revoke_reference:[['reference_id','Reference ID']],
    review_pass:[['academic_evidence','Academic evidence'],['originality_evidence','Originality and cross-bank evidence'],['mapping_evidence','Current CIRE mapping evidence']],
    review_reject:[['academic_evidence','Academic evidence'],['originality_evidence','Originality evidence'],['mapping_evidence','Mapping evidence']],
    approve_private_release:[['channel','Private release channel']],
    revoke_release:[]
  };
  function renderFields(){
    fields.replaceChildren();
    for(const [name,label] of names[action.value]){
      const wrap=node('label',label+' ');let input;
      if(name==='channel'){
        input=node('select');for(const v of ['premium','airx']){const o=node('option',v);o.value=v;input.append(o);}
      } else {
        input=node(name==='reference_id'?'input':'textarea');input.required=true;input.maxLength=name==='reference_id'?200:8000;
        if(name==='reference_id'&&selected)input.value=selected.reference_id;
        if(name!=='reference_id')input.minLength=20;
      }
      input.name=name;wrap.append(input);fields.append(wrap,node('br'));
    }
  }
  async function locked(task){
    if(busy)return;busy=true;refresh.disabled=true;submit.disabled=true;message.textContent='Working…';
    try{await task();}catch(e){message.textContent=e.message||'Operation not completed.';}finally{busy=false;refresh.disabled=false;submit.disabled=false;}
  }
  async function list(){
    const rows=await invoke('list');
    if(!Array.isArray(rows))throw Error('Invalid server response');
    table.replaceChildren();detail.replaceChildren();selected=null;renderFields();
    const t=node('table'),head=node('tr');
    for(const v of ['Subtopic','Reference','State','Inspect'])head.append(node('th',v));t.append(head);
    for(const row of rows){
      const tr=node('tr');for(const v of [row.subtopic_code,row.reference_id,row.state])tr.append(node('td',String(v??'')));
      const cell=node('td'),inspect=node('button','Inspect');inspect.type='button';cell.append(inspect);tr.append(cell);t.append(tr);
      inspect.addEventListener('click',()=>locked(async()=>{
        const c=await invoke('get_candidate',{candidate_id:row.id});selected={...row};
        detail.replaceChildren(node('h3','Private candidate'),node('p',String(c.question??'')));
        const opts=node('ol');for(const o of c.options??[])opts.append(node('li',String(o)));detail.append(opts);
        detail.append(node('p','Correct option: '+(Number(c.correct_index)+1)),node('p',String(c.explanation??'')));
        renderFields();message.textContent='Candidate selected. Evidence and decisions are recorded by the server.';
      }));
    }
    table.append(t);message.textContent=rows.length+' private records (up to 200).';
  }
  refresh.addEventListener('click',()=>locked(list));action.addEventListener('change',renderFields);
  form.addEventListener('submit',event=>{event.preventDefault();locked(async()=>{
    const chosen=action.value;
    const payload=Object.fromEntries(new FormData(form).entries());delete payload.action;
    if(!chosen.endsWith('reference')){
      if(!selected)throw Error('Inspect a candidate before recording a decision.');
      payload.candidate_id=selected.id;
    }
    let operation=chosen;
    if(chosen==='review_pass'||chosen==='review_reject'){operation='review';payload.verdict=chosen==='review_pass'?'pass':'reject';}
    if(!doc.defaultView.confirm('Record this private administrative decision? No student content will be released.')){message.textContent='Cancelled.';return;}
    await invoke(operation,payload);await list();message.textContent='Decision recorded; refreshed private records.';
  });});
  form.append(action,fields,submit);controls.append(form);root.replaceChildren(heading,message,refresh,table,detail,controls);renderFields();
  return {refresh:()=>locked(list)};
}

// Separate staging-only panel: select already approved candidate UUIDs in
// desired paper order. No automatic generation, publication or session creation.
export function mountManifestPanel(root,supabase){
 const invoke=createReleaseClient(supabase),doc=root.ownerDocument;
 const make=(tag,text)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
 const title=make('h2','Prepare private EIB paper'),status=make('p','No student release. Use an existing staging scope.');status.setAttribute('role','status');
 const form=make('form'),channel=make('select');
 for(const v of ['premium','airx']){const o=make('option',v==='premium'?'Premium practice':'AIR-X draft');o.value=v;channel.append(o);}
 const scope=make('input');scope.required=true;scope.placeholder='Existing session or exam UUID';
 const ids=make('textarea');ids.required=true;ids.placeholder='One approved candidate UUID per line, in paper order';ids.rows=5;
 const submit=make('button','Prepare private manifest');submit.type='submit';
 const preview=make('button','Check AIR-X draft manifest');preview.type='button';
 const attach=make('button','Attach to empty CUSTOM draft');attach.type='button';
 const marks=make('input');marks.type='number';marks.value='4';marks.min='0.01';marks.max='1000';marks.step='any';
 const negative=make('input');negative.type='number';negative.value='1';negative.min='0';negative.max='1000';negative.step='any';
 const label=(t,input)=>{const n=make('label',t+' ');n.append(input);return n;};
 let busy=false;
 async function run(fn){if(busy)return;busy=true;submit.disabled=true;preview.disabled=true;attach.disabled=true;
  try{await fn();}catch(e){status.textContent=e.message||'Operation not completed.';}finally{busy=false;submit.disabled=false;preview.disabled=false;attach.disabled=false;}}
 form.addEventListener('submit',e=>{e.preventDefault();run(async()=>{
  const candidate_ids=ids.value.trim().split(/\s+/).filter(Boolean);
  if(!doc.defaultView.confirm('Prepare this private paper? No student questions will be published.'))return;
  const r=await invoke('prepare_delivery',{channel:channel.value,scope_id:scope.value.trim(),candidate_ids});
  status.textContent='Private manifest prepared: '+String(r.question_count??'')+' questions. Student delivery remains disabled.';
 });});
 preview.addEventListener('click',()=>run(async()=>{
  if(channel.value!=='airx')throw Error('Choose AIR-X draft.');
  const r=await invoke('airx_manifest_preview',{exam_id:scope.value.trim()});
  if(r.preview_only!==true||r.student_visible!==false||!Array.isArray(r.questions))throw Error('Unexpected preview response.');
  status.textContent='Validated draft manifest: '+r.questions.length+' private questions. No exam modification.';
 }));
 attach.addEventListener('click',()=>run(async()=>{
  if(channel.value!=='airx')throw Error('Choose AIR-X draft.');
  if(!doc.defaultView.confirm('Attach this immutable EIB paper to an empty CUSTOM staging draft? This does not announce or enable the exam.'))return;
  const r=await invoke('attach_airx_native',{exam_id:scope.value.trim(),marks:Number(marks.value),negative_marks:Number(negative.value)});
  if(r.state!=='draft'||r.student_visible!==false)throw Error('Unexpected attach response.');
  status.textContent='Attached '+r.question_count+' EIB questions to the native draft. No student release.';
 }));
 form.append(label('Channel',channel),make('br'),label('Scope UUID',scope),make('br'),label('Candidate IDs',ids),make('br'),label('Correct marks',marks),label('Negative marks',negative),make('br'),submit,preview,attach);
 root.replaceChildren(title,status,form);
}
