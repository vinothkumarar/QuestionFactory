// Dedicated read-only owner endpoint. The database rechecks the private owner
// allowlist and active super_admin role on every call. No client-supplied actor.
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const reply=(status,v)=>new Response(JSON.stringify(v),{status,headers:{
 'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'}});
export function createOwnerPilot({url,anonKey,serviceKey,fetcher=fetch}){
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
    if(bytes>4096){await reader.cancel();return reply(413,{error:'request_too_large'});}chunks.push(value);}
   let input;try{input=JSON.parse(await new Blob(chunks).text());}catch{return reply(400,{error:'invalid_json'});}
   if(!input||Array.isArray(input)||typeof input!=='object'||Object.keys(input).sort().join(',')!=='action,payload')
    return reply(400,{error:'invalid_request'});
   const p=input.payload;
   if(!p||Array.isArray(p)||typeof p!=='object')return reply(400,{error:'invalid_payload'});
   if(!(input.action==='list'&&Object.keys(p).length===0)&&
      !(input.action==='get_candidate'&&Object.keys(p).join(',')==='candidate_id'&&typeof p.candidate_id==='string'&&uuid.test(p.candidate_id)))
    return reply(403,{error:'read_only_pilot'});
   const rpc=await read('/rest/v1/rpc/eib_admin_pilot',serviceKey,serviceKey,{method:'POST',
    body:JSON.stringify({p_actor:id,p_action:input.action,p_payload:p})});
   if(!rpc.ok)return reply(rpc.status===401||rpc.status===403?403:rpc.status>=500?503:409,{error:'operation_not_completed'});
   return reply(200,await rpc.json());
  }catch{return reply(503,{error:'service_unavailable'});}
 };
}
