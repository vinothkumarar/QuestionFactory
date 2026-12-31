// Dedicated owner batch endpoint (private drafts only). The database rechecks the private owner
// allowlist and active super_admin role on every call. No client-supplied actor.
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const reply=(status,v)=>new Response(JSON.stringify(v),{status,headers:{
 'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'}});
export function createOwnerBatch({url,anonKey,serviceKey,fetcher=fetch}){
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
   if(!(input.action==='preview'&&Object.keys(p).join(',')==='rows')&&
      !(input.action==='import'&&Object.keys(p).sort().join(',')==='confirm_private_import,rows'&&p.confirm_private_import===true))
    return reply(403,{error:'unsupported_or_unconfirmed_action'});
   if(!Array.isArray(p.rows)||p.rows.length<1||p.rows.length>20||p.rows.some(r=>!r||typeof r!=='object'||Array.isArray(r)))
    return reply(400,{error:'batch_limit_or_invalid_rows'});
   const rpc=await read('/rest/v1/rpc/eib_owner_batch',serviceKey,serviceKey,{method:'POST',
    body:JSON.stringify({p_actor:id,p_mode:input.action,p_rows:p.rows})});
   if(!rpc.ok)return reply(rpc.status===401||rpc.status===403?403:rpc.status>=500?503:409,{error:'operation_not_completed'});
   return reply(200,await rpc.json());
  }catch{return reply(503,{error:'service_unavailable'});}
 };
}
