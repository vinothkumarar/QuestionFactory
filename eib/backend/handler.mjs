// A server-only handler for a future isolated Supabase Edge Function.
// Never put the service role key or admin allowlist in the HTML or student app.
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const fields = {
  list: [],
  get_candidate: ['candidate_id'],
  approve_reference: ['reference_id','evidence'],
  revoke_reference: ['reference_id'],
  create_candidate: ['reference_id','subtopic_code','possibility_id','catalog_revision','content_type','question','options','correct_index','explanation'],
  review: ['candidate_id','academic_evidence','originality_evidence','mapping_evidence','verdict'],
  approve_private_release: ['candidate_id','channel'],
  revoke_release: ['candidate_id'],
  prepare_delivery: ['channel','scope_id','candidate_ids'],
  airx_manifest_preview: ['exam_id'],
  attach_airx_native: ['exam_id','marks','negative_marks'],
  review_exam_fit: ['candidate_id','exam_code','evidence'],
  revoke_exam_fit: ['candidate_id','exam_code'],
  jee_preflight: ['exam_id']
};
const reply = (status, value) => new Response(JSON.stringify(value), {
  status,headers:{'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'}
});
export function createHandler({url,anonKey,serviceKey,adminIds,fetcher=fetch}) {
  const base = new URL(url);
  if(base.protocol!=='https:' || base.pathname!=='/' || base.search || base.hash || base.username || base.password ||
     !anonKey || !serviceKey || anonKey===serviceKey || !Array.isArray(adminIds) || !adminIds.length ||
     adminIds.some(id=>!uuid.test(id))) throw new Error('Invalid server configuration');
  const allow = new Set(adminIds.map(id=>id.toLowerCase()));
  async function read(path, key, bearer, init={}) {
    const response=await fetcher(new URL(path,base),{...init,redirect:'error',
      headers:{apikey:key,authorization:'Bearer '+bearer,'content-type':'application/json'}});
    if(!response.ok) return {ok:false,status:response.status};
    return {ok:true,data:await response.json()};
  }
  return async function handle(request) {
    if(request.method!=='POST') return reply(405,{error:'method_not_allowed'});
    const token=request.headers.get('authorization')?.match(/^Bearer ([^\s,]+)$/i)?.[1];
    if(!token || token===serviceKey || token===anonKey) return reply(401,{error:'authentication_required'});
    try {
      const auth=await read('/auth/v1/user',anonKey,token);
      if(!auth.ok) return reply(auth.status===401||auth.status===403?401:503,{error:'authentication_failed'});
      const id=auth.data?.id;
      if(typeof id!=='string'||!uuid.test(id)||!allow.has(id.toLowerCase()))
        return reply(403,{error:'admin_required'});
      const profile=await read('/rest/v1/profiles?select=id,role,is_active&id=eq.'+encodeURIComponent(id),serviceKey,serviceKey);
      if(!profile.ok) return reply(503,{error:'authorization_unavailable'});
      if(!Array.isArray(profile.data)||profile.data.length!==1||profile.data[0].id!==id||
         profile.data[0].role!=='admin'||profile.data[0].is_active!==true) return reply(403,{error:'admin_required'});
      if(!request.headers.get('content-type')?.toLowerCase().startsWith('application/json')) return reply(415,{error:'json_required'});
      // Bound request size before parsing; do not trust Content-Length.
      const reader=request.body?.getReader();
      if(!reader) return reply(400,{error:'invalid_request'});
      let size=0, chunks=[];
      while(true){const {done,value}=await reader.read();if(done)break;
        size+=value.byteLength;if(size>65536){await reader.cancel();return reply(413,{error:'request_too_large'});}chunks.push(value);}
      let input;
      try { input=JSON.parse(await new Blob(chunks).text()); } catch {return reply(400,{error:'invalid_json'});}
      if(!input||typeof input!=='object'||Array.isArray(input)||
         Object.keys(input).sort().join(',')!=='action,payload'||
         typeof input.action!=='string'||!Object.hasOwn(fields,input.action)) return reply(400,{error:'invalid_action'});
      const p=input.payload, required=fields[input.action];
      if(!p||typeof p!=='object'||Array.isArray(p)||Object.keys(p).length!==required.length||
         !required.every(k=>Object.hasOwn(p,k))) return reply(400,{error:'invalid_fields'});
      if(required.some(k=>k==='correct_index'?!(Number.isInteger(p[k])&&p[k]>=0&&p[k]<=3):
        k==='marks'?!(typeof p[k]==='number'&&Number.isFinite(p[k])&&p[k]>0&&p[k]<=1000):
        k==='negative_marks'?!(typeof p[k]==='number'&&Number.isFinite(p[k])&&p[k]>=0&&p[k]<=1000):
        k==='candidate_ids'?!(Array.isArray(p[k])&&p[k].length>=1&&p[k].length<=200&&p[k].every(v=>typeof v==='string'&&uuid.test(v))&&new Set(p[k].map(v=>v.toLowerCase())).size===p[k].length):
        k==='options'?!(Array.isArray(p[k])&&p[k].length===4&&p[k].every(v=>typeof v==='string'&&v.trim())):
        !(typeof p[k]==='string'&&p[k].trim()))) return reply(400,{error:'invalid_values'});
      if(['candidate_id','scope_id','exam_id'].some(k=>p[k]&&!uuid.test(p[k]))) return reply(400,{error:'invalid_candidate'});
      if(input.action==='create_candidate'&&p.content_type!=='original_pyq_inspired') return reply(400,{error:'original_only'});
      if(input.action==='review'&&!['pass','reject'].includes(p.verdict)) return reply(400,{error:'invalid_verdict'});
      if(['approve_private_release','prepare_delivery'].includes(input.action)&&!['premium','airx'].includes(p.channel)) return reply(400,{error:'invalid_channel'});
      if(input.action==='prepare_delivery'&&p.channel==='premium'&&p.candidate_ids.length>20)return reply(400,{error:'invalid_count'});
      if(['review_exam_fit','revoke_exam_fit'].includes(input.action)&&p.exam_code!=='JEE_MAIN')return reply(400,{error:'invalid_exam'});
      let rpcName='eib_admin_pilot',args={p_actor:id,p_action:input.action,p_payload:p};
      if(input.action==='prepare_delivery'){rpcName='eib_prepare_delivery';args={p_actor:id,p_channel:p.channel,p_scope_id:p.scope_id,p_candidate_ids:p.candidate_ids};}
      if(input.action==='airx_manifest_preview'){rpcName='eib_airx_manifest_preview';args={p_actor:id,p_exam_id:p.exam_id};}
      if(input.action==='attach_airx_native'){rpcName='eib_attach_airx_native';args={p_actor:id,p_exam_id:p.exam_id,p_marks:p.marks,p_negative_marks:p.negative_marks};}
      if(input.action==='review_exam_fit'){rpcName='eib_review_exam_fit';args={p_actor:id,p_candidate_id:p.candidate_id,p_exam_code:p.exam_code,p_evidence:p.evidence};}
      if(input.action==='revoke_exam_fit'){rpcName='eib_revoke_exam_fit';args={p_actor:id,p_candidate_id:p.candidate_id,p_exam_code:p.exam_code};}
      if(input.action==='jee_preflight'){rpcName='eib_jee_preflight';args={p_actor:id,p_exam_id:p.exam_id};}
      const rpc=await read('/rest/v1/rpc/'+rpcName,serviceKey,serviceKey,{method:'POST',body:JSON.stringify(args)});
      return rpc.ok?reply(200,rpc.data):reply(rpc.status>=500?503:409,{error:'operation_not_completed'});
    } catch {return reply(503,{error:'service_unavailable'});}
  };
}
