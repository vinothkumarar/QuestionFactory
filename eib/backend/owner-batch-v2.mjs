import {verifyDraft} from './quality-rules.mjs';
// Dedicated owner batch endpoint (private drafts only). The database rechecks the private owner
// allowlist and active super_admin role on every call. No client-supplied actor.
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const reply=(status,v)=>new Response(JSON.stringify(v),{status,headers:{
 'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'}});
export function createOwnerBatchV2({url,anonKey,serviceKey,fetcher=fetch}){
 const base=new URL(url);
 if(base.protocol!=='https:'||base.pathname!=='/'||base.search||base.hash||base.username||base.password||
 !anonKey||!serviceKey||anonKey===serviceKey)throw Error('Invalid server configuration');
 const read=async(path,key,bearer,init={})=>fetcher(new URL(path,base),{...init,redirect:'error',
 headers:{apikey:key,authorization:'Bearer '+bearer,'content-type':'application/json'}});
 return async request=>{
  if(request.method!=='POST')return reply(405,{error:'method_not_allowed'});
  const token=request.headers.get('authorization')?.match(/^Bearer ([^\s,]+)$/i)?.[1];
  if(!token||token===anonKey||token===serviceKey)return reply(401,{error:'authentication_required'});
  if(!request.headers.get('content-type')?.toLowerCase().startsWith('application/json'))return reply(415,{error:'json_required'});
  try{
   const auth=await read('/auth/v1/user',anonKey,token);
   if(!auth.ok)return reply(auth.status===401||auth.status===403?401:503,{error:'authentication_failed'});
   const {id}=await auth.json(); if(typeof id!=='string'||!uuid.test(id))return reply(403,{error:'admin_required'});
   const reader=request.body?.getReader();if(!reader)return reply(400,{error:'invalid_request'});
   const chunks=[];let bytes=0;
   while(true){const {done,value}=await reader.read();if(done)break;bytes+=value.byteLength;
    if(bytes>270336){await reader.cancel();return reply(413,{error:'request_too_large'});}chunks.push(value);}
   let input;try{input=JSON.parse(await new Blob(chunks).text());}catch{return reply(400,{error:'invalid_json'});}
   if(!input||Array.isArray(input)||typeof input!=='object'||Object.keys(input).sort().join(',')!=='action,payload')
    return reply(400,{error:'invalid_request'});
   const p=input.payload;
   if(!p||Array.isArray(p)||typeof p!=='object')return reply(400,{error:'invalid_payload'});
   let rpc;
   if(['source_list','source_approve','source_revoke'].includes(input.action)){
    const action=input.action.slice(7),keys=Object.keys(p).sort().join(',');
    if(action==='list'&&keys!==''||action==='approve'&&(keys!=='acknowledge_internal_only,evidence,evidence_url,reference_id'||p.acknowledge_internal_only!==true)||
       action==='revoke'&&keys!=='evidence,evidence_url,reference_id')return reply(400,{error:'invalid_source_decision'});
    if(action!=='list'&&(!['reference_id','evidence','evidence_url'].every(k=>typeof p[k]==='string'&&p[k].trim())||p.evidence.length>6000||p.evidence_url.length>1000||p.reference_id.length>200))
      return reply(400,{error:'invalid_source_evidence'});
    rpc=await read('/rest/v1/rpc/eib_owner_source',serviceKey,serviceKey,{method:'POST',body:JSON.stringify({p_actor:id,p_action:action,p_payload:p})});
   }else{
    if(!(input.action==='preview'&&Object.keys(p).join(',')==='rows')&&
       !(input.action==='import'&&Object.keys(p).sort().join(',')==='confirm_private_import,rows'&&p.confirm_private_import===true))
      return reply(403,{error:'unsupported_or_unconfirmed_action'});
    if(!Array.isArray(p.rows)||p.rows.length<1||p.rows.length>20||p.rows.some(r=>!r||typeof r!=='object'||Array.isArray(r)))return reply(400,{error:'batch_limit_or_invalid_rows'});
    // p_quality is computed here, never accepted from a browser or row flags.
    const quality=p.rows.map(verifyDraft);
    rpc=await read('/rest/v1/rpc/eib_owner_batch_checked',serviceKey,serviceKey,{method:'POST',
     body:JSON.stringify({p_actor:id,p_mode:input.action,p_rows:p.rows,p_quality:quality})});
   }
   if(!rpc.ok)return reply(rpc.status===401||rpc.status===403?403:rpc.status>=500?503:409,{error:'operation_not_completed'});
   return reply(200,await rpc.json());
  }catch{return reply(503,{error:'service_unavailable'});}
 };
}
