import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createPremiumHubClient} from './premium-hub.mjs';
const id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const fake=(value,logged=true)=>{const calls=[];return {calls,api:createPremiumHubClient({auth:{getSession:async()=>({data:{session:logged?{access_token:'token'}:null}})},rpc:async(name,args)=>{calls.push({name,args});return {data:value};}})}};
test('automatic start sends only safe scope and count, not actor or candidate selection',async()=>{const f=fake({session_id:id,questions:[{id}],resumed:true});assert.deepEqual(await f.api.start('P1_CH1_ST1',20),{available:true,session_id:id,resumed:true,question_count:1});assert.deepEqual(f.calls,[{name:'eib_start_premium',args:{p_subtopic_code:'P1_CH1_ST1',p_question_count:20}}]);});
test('no available content is a normal result',async()=>assert.deepEqual(await fake({available:false,reason:'no_eligible_questions'}).api.start(),{available:false}));
test('unsafe paper, invalid code/count, and unauthenticated requests rejected',async()=>{await assert.rejects(fake({session_id:id,questions:[{correct_option:'A'}]}).api.start());const f=fake({});await assert.rejects(f.api.start('bad',20));await assert.rejects(f.api.start(null,21));assert.equal(f.calls.length,0);await assert.rejects(fake({},false).api.start());});
test('history is summary-only and correctly scoped to existing identity',async()=>{const f=fake([{session_id:id,status:'submitted',score:4}]);assert.equal((await f.api.history(20,0)).length,1);assert.deepEqual(f.calls,[{name:'eib_premium_history',args:{p_limit:20,p_offset:0}}]);await assert.rejects(fake([{session_id:id,status:'submitted',answers:[]}]).api.history());});
