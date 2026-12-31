// Mount on the trusted Exam-Hub admin origin using the EXISTING authenticated
// Supabase client. No new login, no token copying or storage, no write controls.
export function createOwnerPilotClient(supabase){
 if(!supabase?.auth?.getSession||!supabase?.functions?.invoke)throw Error('Existing admin session required.');
 return async()=>{
  const {data,error}=await supabase.auth.getSession();
  const token=data?.session?.access_token;
  if(error||!token)throw Error('Sign in using the existing Exam-Hub administrator account.');
  const result=await supabase.functions.invoke('eib-owner-pilot',{
   body:{action:'list',payload:{}},headers:{Authorization:'Bearer '+token}
  });
  if(result.error||!Array.isArray(result.data))throw Error('Owner verification failed. No data shown.');
  return result.data;
 };
}
export function mountOwnerPilot(root,supabase){
 const read=createOwnerPilotClient(supabase),doc=root.ownerDocument;
 const node=(tag,text)=>{const el=doc.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
 const title=node('h2','EIB — owner pilot'),status=node('p','Student delivery disabled. Verify your existing administrator session.');
 const button=node('button','Verify owner access'),table=node('div');button.type='button';status.setAttribute('role','status');
 button.addEventListener('click',async()=>{
  if(button.disabled)return;button.disabled=true;table.replaceChildren();status.textContent='Verifying…';
  try{
   const rows=await read();
   status.textContent='Owner access verified. '+rows.length+' private candidates returned. No student delivery.';
   if(rows.length){const t=node('table'),hr=node('tr');for(const label of ['Subtopic','Reference','Status'])hr.append(node('th',label));t.append(hr);
    for(const row of rows){const tr=node('tr');for(const v of [row.subtopic_code,row.reference_id,row.state])tr.append(node('td',String(v??'—')));t.append(tr);}table.append(t);}
  }catch(e){status.textContent=e.message;}finally{button.disabled=false;}
 });
 root.replaceChildren(title,status,button,table);
}
