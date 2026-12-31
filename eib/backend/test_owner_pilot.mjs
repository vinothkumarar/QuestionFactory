import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createOwnerPilot} from './owner-pilot.mjs';
import {exactOriginCors} from './cors.mjs';
const id='11111111-1111-4111-8111-111111111111';
function fixture({auth=200,rpc=200,user=id}={}){
 const calls=[];
 const handle=exactOriginCors(createOwnerPilot({url:'https://example.supabase.co',anonKey:'anon',serviceKey:'service',
 fetcher:async(url,init)=>{calls.push({path:url.pathname,init});return new Response(JSON.stringify(url.pathname==='/auth/v1/user'?{id:user}:[]),{status:url.pathname==='/auth/v1/user'?auth:rpc});}}),'https://exam-hub.in');
 return {calls,run:(body={action:'list',payload:{}},token='user-token',origin='https://exam-hub.in')=>handle(new Request('https://edge.invalid/',{method:'POST',headers:{authorization:'Bearer '+token,origin,'content-type':'application/json'},body:JSON.stringify(body)}))};
}
test('verified identity, allowlist enforced by RPC, exact origin',async()=>{const f=fixture();const r=await f.run();assert.equal(r.status,200);assert.equal(r.headers.get('access-control-allow-origin'),'https://exam-hub.in');assert.deepEqual(JSON.parse(f.calls[1].init.body),{p_actor:id,p_action:'list',p_payload:{}});assert.equal((await r.text()).includes('service'),false);});
test('reject unverified token and server keys',async()=>{assert.equal((await fixture({auth:401}).run()).status,401);for(const token of ['anon','service','']){const f=fixture();assert.equal((await f.run(undefined,token)).status,401);assert.equal(f.calls.length,0);}});
test('nonallowlisted actor or inactive owner gets no data',async()=>{const f=fixture({rpc:403});assert.equal((await f.run()).status,403);});
test('untrusted origin blocked without backend call',async()=>{const f=fixture();assert.equal((await f.run(undefined,undefined,'https://evil.invalid')).status,403);assert.equal(f.calls.length,0);});
test('no actor substitution, no writes, no AIR-X, no student delivery',async()=>{for(const action of ['approve_reference','create_candidate','approve_private_release','review','prepare_delivery','attach_airx_native','eib_start_premium','__proto__']){const f=fixture();assert.equal((await f.run({action,payload:{}})).status,403);assert.equal(f.calls.length,1);}const f=fixture();assert.equal((await f.run({action:'list',payload:{},actor:id})).status,400);});
test('oversize rejected and candidate lookup restricted',async()=>{const f=fixture();assert.equal((await f.run({action:'list',payload:{v:'x'.repeat(5000)}})).status,413);assert.equal((await f.run({action:'get_candidate',payload:{candidate_id:'invalid'}})).status,403);assert.equal((await f.run({action:'get_candidate',payload:{candidate_id:id}})).status,200);});
