import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createEligibilityHandler} from './eligibility.mjs';
const id='11111111-1111-4111-8111-111111111111', exam='22222222-2222-4222-8222-222222222222';
const now=()=>Date.parse('2026-12-31T10:00:00Z');
const defaults={plan:'premium',legacy_pending_review:false,expires_at:'2027-12-31T10:00:00Z',can_pyq:true,can_airx:true};
const schedule={id:exam,can_start:true,submitted_at:null,starts_at:'2026-12-31T09:00:00Z',ends_at:'2026-12-31T11:00:00Z',question_text:'must not leak'};
function fixture({membership=defaults,session={allowed:true,paid:true,code:'OK'},exams=[schedule],auth={id},fail=false}={}){
  const calls=[];
  const fetcher=async(url,init)=>{calls.push({path:url.pathname,headers:init.headers});
    if(fail)throw Error('network');
    const m={'/auth/v1/user':auth,'/rest/v1/rpc/examhub_subscription_status':membership,
      '/rest/v1/rpc/examhub_student_session_status':session,'/rest/v1/rpc/airx_student_list':exams};
    assert.ok(Object.hasOwn(m,url.pathname));return Response.json(m[url.pathname]);};
  const handler=createEligibilityHandler({url:'https://test.supabase.co',anonKey:'anon',fetcher,now});
  return {calls,request:(query='channel=premium',token='student-token')=>handler(new Request('https://example.test/?'+query,{method:'POST',headers:{authorization:'Bearer '+token}}))};
}
test('premium access checks existing verified user, live entitlement and paid session',async()=>{const f=fixture(),r=await f.request();assert.equal(r.status,200);assert.deepEqual(await r.json(),{eligible:true,channel:'premium',student_content_available:false});assert.equal(f.calls.length,3);assert.ok(f.calls.every(c=>c.headers.authorization==='Bearer student-token'&&c.headers.apikey==='anon'));});
for(const [name,m] of [['free',{plan:'free'}],['basic',{plan:'basic'}],['expired',{expires_at:'2020-01-01'}],['legacy pending',{legacy_pending_review:true}],['missing expiry',{expires_at:null}],['disabled PYQ',{can_pyq:false}]])test(name,async()=>{const f=fixture({membership:{...defaults,...m}});assert.equal((await f.request()).status,403);assert.equal(f.calls.length,2);});
for(const session of [{allowed:false,paid:true,code:'SESSION_REPLACED'},{allowed:true,paid:false},{allowed:true,paid:true}])test('session denied: '+JSON.stringify(session),async()=>assert.equal((await fixture({session}).request()).status,403));
test('AIR-X eligible only in existing scheduled exam; list never forwards questions or answers',async()=>{const f=fixture(),r=await f.request('channel=airx&exam_id='+exam);assert.equal(r.status,200);assert.equal((await r.text()).includes('must not leak'),false);assert.equal(f.calls[3].path,'/rest/v1/rpc/airx_student_list');});
for(const e of [{can_start:false},{submitted_at:'2026-12-31T09:30:00Z'},{ends_at:'2026-12-31T09:59:59Z'},{starts_at:'2026-12-31T10:01:00Z'}])test('AIR-X denied: '+JSON.stringify(e),async()=>assert.equal((await fixture({exams:[{...schedule,...e}]}).request('channel=airx&exam_id='+exam)).status,403));
test('unknown exam denied',async()=>assert.equal((await fixture({exams:[]}).request('channel=airx&exam_id='+exam)).status,403));
test('invalid scope or spoofed actor rejected',async()=>{for(const q of ['channel=free','channel=airx','channel=premium&user_id='+id,'channel=premium&channel=airx']){const f=fixture();assert.equal((await f.request(q)).status,400);assert.equal(f.calls.length,0);}});
test('anon key rejected, upstream fails closed',async()=>{assert.equal((await fixture().request('channel=premium','anon')).status,401);assert.equal((await fixture({fail:true}).request()).status,503);});
