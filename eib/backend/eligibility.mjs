// Read-only student eligibility, never returns questions or starts exams.
// All RPCs run as the verified student's own JWT, never service-role.
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const respond=(status,body)=>new Response(JSON.stringify(body),{status,headers:{
  'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'}});
export function createEligibilityHandler({url,anonKey,fetcher=fetch,now=()=>Date.now()}){
  const base=new URL(url);
  if(base.protocol!=='https:'||base.pathname!=='/'||base.username||base.password||base.search||base.hash||!anonKey)throw Error('Invalid configuration');
  return async request=>{
    if(request.method!=='POST')return respond(405,{error:'method_not_allowed'});
    const token=request.headers.get('authorization')?.match(/^Bearer ([^\s,]+)$/i)?.[1];
    if(!token||token===anonKey)return respond(401,{error:'authentication_required'});
    const q=new URL(request.url).searchParams;
    const channel=q.get('channel'), exam=q.get('exam_id');
    if(!['premium','airx'].includes(channel)||q.getAll('channel').length!==1||q.getAll('exam_id').length>1||
      [...q.keys()].some(k=>!['channel','exam_id'].includes(k))||
      (channel==='airx'?(!exam||!UUID.test(exam)):exam!==null))return respond(400,{error:'invalid_scope'});
    const headers={apikey:anonKey,authorization:'Bearer '+token,'content-type':'application/json'};
    async function call(path,method='POST'){
      const res=await fetcher(new URL(path,base),{headers,method,redirect:'error',...(method==='POST'?{body:'{}'}:{})});
      if(!res.ok)throw Error('upstream_denied');
      return res.json();
    }
    const deny=(reason)=>respond(403,{eligible:false,reason,student_content_available:false});
    try{
      const user=await call('/auth/v1/user','GET');
      if(!UUID.test(user?.id||''))return deny('authentication_required');
      const membership=await call('/rest/v1/rpc/examhub_subscription_status');
      // Existing effective subscription RPC validates active student and live paid order.
      // Legacy/no-expiry access requires an explicit policy decision; do not infer.
      if(membership?.plan!=='premium'||membership?.legacy_pending_review!==false||
         typeof membership.expires_at!=='string'||!(Date.parse(membership.expires_at)>now())||
         membership[channel==='premium'?'can_pyq':'can_airx']!==true)return deny('active_premium_required');
      const session=await call('/rest/v1/rpc/examhub_student_session_status');
      if(session?.allowed!==true||session?.paid!==true||session?.code!=='OK')return deny('current_paid_session_required');
      if(channel==='airx'){
        const exams=await call('/rest/v1/rpc/airx_student_list');
        const matches=Array.isArray(exams)?exams.filter(x=>x?.id===exam):[];
        if(matches.length!==1)return deny('exam_unavailable');
        const e=matches[0];
        if(e.can_start!==true||e.submitted_at!==null||!(Date.parse(e.starts_at)<=now())||
          !(Date.parse(e.ends_at)>now()))return deny('exam_unavailable');
      }
      return respond(200,{eligible:true,channel,student_content_available:false});
    }catch{return respond(503,{eligible:false,reason:'verification_unavailable',student_content_available:false});}
  };
}
