import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHandler} from './handler.mjs';
const id='11111111-1111-4111-8111-111111111111';
const other='22222222-2222-4222-8222-222222222222';
const config={url:'https://example.supabase.co',anonKey:'anon-test',serviceKey:'service-test',adminIds:[id]};
function fixture({user=id,role='admin',active=true,authStatus=200,profileStatus=200,rpcStatus=200,broken=false}={}){
  let calls=[];
  const fetcher=async (url,init)=>{
    calls.push({path:url.pathname,query:url.search,init});
    if(broken)throw Error('secret-test');
    const make=(value,status)=>new Response(JSON.stringify(value),{status});
    if(url.pathname==='/auth/v1/user')return make({id:user},authStatus);
    if(url.pathname==='/rest/v1/profiles')return make([{id:user,role,is_active:active}],profileStatus);
    return make({state:'approved_private',student_visible:false},rpcStatus);
  };
  const handle=createHandler({...config,fetcher});
  const request=(body={action:'list',payload:{}},token='user-token',method='POST',type='application/json')=>{
    const headers={'content-type':type};if(token)headers.authorization='Bearer '+token;
    return handle(new Request('https://test.invalid/',{method,headers,...(method==='POST'?{body:JSON.stringify(body)}:{})}));
  };
  return {calls,request,handle};
}
test('valid admin uses verified user identity, service key kept server-side',async()=>{
  const f=fixture(),r=await f.request();assert.equal(r.status,200);
  assert.equal(r.headers.get('cache-control'),'no-store');
  assert.equal(f.calls.length,3);assert.equal(f.calls[0].init.headers.authorization,'Bearer user-token');
  assert.equal(f.calls[1].init.headers.authorization,'Bearer service-test');
  assert.deepEqual(JSON.parse(f.calls[2].init.body),{p_actor:id,p_action:'list',p_payload:{}});
  assert.equal((await r.text()).includes('service-test'),false);
});
for(const [name,opts,status] of [
  ['unverified token',{authStatus:401},401],['not allowlisted',{user:other},403],
  ['student',{role:'student'},403],['inactive admin',{active:false},403],
  ['auth outage',{authStatus:500},503],['profile outage',{profileStatus:500},503],
  ['network error',{broken:true},503]
]) test(name,async()=>{const f=fixture(opts),r=await f.request();assert.equal(r.status,status);assert.ok(f.calls.length<3);assert.equal((await r.text()).includes('secret-test'),false);});
for(const token of ['',config.anonKey,config.serviceKey])test('reject missing or key bearer '+token,async()=>{const f=fixture();assert.equal((await f.request(undefined,token)).status,401);assert.equal(f.calls.length,0);});
test('reject client actor override',async()=>{const f=fixture();assert.equal((await f.request({action:'list',payload:{},actor:other})).status,400);assert.equal(f.calls.length,2);});
test('reject data leakage endpoints and extra fields',async()=>{for(const body of [{action:'student_questions',payload:{}},{action:'list',payload:{role:'admin'}},{action:'__proto__',payload:{}}]){const f=fixture();assert.equal((await f.request(body)).status,400);assert.equal(f.calls.length,2);}});
test('reject invalid channel',async()=>{const f=fixture();assert.equal((await f.request({action:'approve_private_release',payload:{candidate_id:id,channel:'free'}})).status,400);});
test('private approval never provides a student endpoint',async()=>{const f=fixture();const r=await f.request({action:'approve_private_release',payload:{candidate_id:id,channel:'premium'}});assert.equal(r.status,200);assert.equal((await r.json()).student_visible,false);});
test('RPC errors are generic, never treated as success',async()=>{const f=fixture({rpcStatus:400});assert.equal((await f.request()).status,409);});
test('reject malformed and oversized requests',async()=>{const f=fixture();assert.equal((await f.request({action:'list',payload:{a:'x'.repeat(70000)}})).status,413);assert.equal((await f.request(undefined,'user-token','POST','text/plain')).status,415);assert.equal((await f.request(undefined,'user-token','GET')).status,405);});
test('deny copied-original designation',async()=>{const f=fixture();let p={reference_id:'ref',subtopic_code:'P1_CH1_ST1',possibility_id:'p',catalog_revision:'rev',content_type:'original_pyq',question:'A question',options:['a','b','c','d'],correct_index:0,explanation:'Explanation'};assert.equal((await f.request({action:'create_candidate',payload:p})).status,400);assert.equal(f.calls.length,2);});
test('configuration fails closed',()=>{for(const overrides of [{adminIds:[]},{url:'http://example.com'},{serviceKey:'anon-test'}])assert.throws(()=>createHandler({...config,...overrides}));});
test('manifest preparation routes verified actor to exact private RPC',async()=>{const f=fixture();const r=await f.request({action:'prepare_delivery',payload:{channel:'premium',scope_id:other,candidate_ids:[id]}});assert.equal(r.status,200);assert.equal(f.calls[2].path,'/rest/v1/rpc/eib_prepare_delivery');assert.deepEqual(JSON.parse(f.calls[2].init.body),{p_actor:id,p_channel:'premium',p_scope_id:other,p_candidate_ids:[id]});});
test('manifest rejects duplicate candidates, count and invalid scope',async()=>{for(const p of [{channel:'airx',scope_id:other,candidate_ids:[id,id]},{channel:'premium',scope_id:'bad',candidate_ids:[id]},{channel:'premium',scope_id:other,candidate_ids:Array.from({length:21},(_,i)=>'11111111-1111-4111-8111-'+String(i).padStart(12,'0'))}]){const f=fixture();assert.equal((await f.request({action:'prepare_delivery',payload:p})).status,400);assert.equal(f.calls.length,2);}});
test('AIR-X preview private admin only',async()=>{const f=fixture();assert.equal((await f.request({action:'airx_manifest_preview',payload:{exam_id:other}})).status,200);assert.equal(f.calls[2].path,'/rest/v1/rpc/eib_airx_manifest_preview');assert.deepEqual(JSON.parse(f.calls[2].init.body),{p_actor:id,p_exam_id:other});const student=fixture({role:'student'});assert.equal((await student.request({action:'airx_manifest_preview',payload:{exam_id:other}})).status,403);});
test('native AIR-X attach is admin-only and sends validated marks and actor',async()=>{const f=fixture();const r=await f.request({action:'attach_airx_native',payload:{exam_id:other,marks:4,negative_marks:1}});assert.equal(r.status,200);assert.equal(f.calls[2].path,'/rest/v1/rpc/eib_attach_airx_native');assert.deepEqual(JSON.parse(f.calls[2].init.body),{p_actor:id,p_exam_id:other,p_marks:4,p_negative_marks:1});const bad=fixture();assert.equal((await bad.request({action:'attach_airx_native',payload:{exam_id:other,marks:0,negative_marks:-1}})).status,400);const student=fixture({role:'student'});assert.equal((await student.request({action:'attach_airx_native',payload:{exam_id:other,marks:4,negative_marks:1}})).status,403);});
test('JEE exam-fit review, revoke and preflight route through authenticated server identity',async()=>{for(const [action,payload,rpc] of [['review_exam_fit',{candidate_id:id,exam_code:'JEE_MAIN',evidence:'Independent exam calibration evidence.'},'eib_review_exam_fit'],['revoke_exam_fit',{candidate_id:id,exam_code:'JEE_MAIN'},'eib_revoke_exam_fit'],['jee_preflight',{exam_id:other},'eib_jee_preflight']]){const f=fixture();assert.equal((await f.request({action,payload})).status,200);assert.equal(f.calls[2].path,'/rest/v1/rpc/'+rpc);assert.equal(JSON.parse(f.calls[2].init.body).p_actor,id);}const denied=fixture({role:'student'});assert.equal((await denied.request({action:'jee_preflight',payload:{exam_id:other}})).status,403);});
