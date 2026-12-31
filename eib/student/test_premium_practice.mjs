import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createPremiumPracticeClient} from './premium-practice.mjs';
const session='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
function fixture({logged=true,paper={session_id:session,questions:[{id,position:1,question_text:'Synthetic',options:['a','b','c','d']}]},result={session_id:session,answers:[{selected_option:null,correct_option:null,explanation:null}]},fail=false}={}){
 const calls=[];const s={auth:{getSession:async()=>({data:{session:logged?{access_token:'token'}:null}})},rpc:async(name,args)=>{
 calls.push({name,args});return fail?{error:Error('denied')}:{data:name==='eib_premium_paper'?paper:name==='eib_premium_result'?result:{session_id:session,score:4}};}};
 return {calls,api:createPremiumPracticeClient(s,session)};
}
test('paper, submission, review use only the assigned session via existing authenticated client',async()=>{const f=fixture();assert.equal((await f.api.open()).questions.length,1);await f.api.submit([{question_id:id,selected_option:'B'}]);await f.api.result();assert.deepEqual(f.calls.map(c=>c.name),['eib_premium_paper','eib_submit_premium','eib_premium_result']);assert.deepEqual(f.calls[1].args,{p_session_id:session,p_answers:[{question_id:id,selected_option:'B'}]});});
test('reject missing login or denied RPC',async()=>{const a=fixture({logged:false});await assert.rejects(a.api.open());assert.equal(a.calls.length,0);await assert.rejects(fixture({fail:true}).api.open());});
test('reject answer injection, duplicates and client score',async()=>{const f=fixture();for(const a of [[{question_id:id,selected_option:'X'}],[{question_id:id,selected_option:'A',score:4}],[{question_id:id,selected_option:'A'},{question_id:id,selected_option:'B'}]])await assert.rejects(f.api.submit(a));assert.equal(f.calls.length,0);});
test('refuse any answer-bearing open paper or answered text for unanswered result',async()=>{await assert.rejects(fixture({paper:{session_id:session,questions:[{id,question_text:'question',options:['a','b','c','d'],correct_option:'A'}]}}).api.open());await assert.rejects(fixture({result:{session_id:session,answers:[{selected_option:null,explanation:'secret'}]}}).api.result());});
test('reject another session response',async()=>await assert.rejects(fixture({paper:{session_id:id,questions:[]}}).api.open()));
