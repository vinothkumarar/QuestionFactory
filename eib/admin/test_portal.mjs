import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createExamFitClient} from './portal.mjs';
const id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const fixture=(r)=>{const calls=[];return {calls,api:createExamFitClient({auth:{getSession:async()=>({data:{session:{access_token:'token'}}})},functions:{invoke:async(name,args)=>{calls.push({name,args});return {data:r};}}})};};
test('fit reviews and preflight route only through fixed authenticated staging function',async()=>{const f=fixture({pattern:'JEE_MAIN',preflight_passed:true,publish_authorized:false,student_visible:false});await f.api.review(id,'Independent reviewed mapping evidence.');await f.api.revoke(id);await f.api.preflight(id);assert.deepEqual(f.calls.map(c=>c.args.body.action),['review_exam_fit','revoke_exam_fit','jee_preflight']);assert.ok(f.calls.every(c=>c.name==='eib-admin-staging'));});
test('reject invalid evidence and unsafe publish claim',async()=>{const f=fixture({pattern:'JEE_MAIN',preflight_passed:true,publish_authorized:true,student_visible:false});await assert.rejects(f.api.review(id,'too short'));assert.equal(f.calls.length,0);await assert.rejects(f.api.preflight(id));});
