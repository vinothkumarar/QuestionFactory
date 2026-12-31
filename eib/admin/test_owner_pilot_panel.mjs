import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createOwnerPilotClient} from './owner-pilot-panel.mjs';
test('uses existing session and read-only endpoint',async()=>{let request;const client=createOwnerPilotClient({auth:{getSession:async()=>({data:{session:{access_token:'test-token'}}})},functions:{invoke:async(...args)=>{request=args;return {data:[]};}}});assert.deepEqual(await client(),[]);assert.deepEqual(request,['eib-owner-pilot',{body:{action:'list',payload:{}},headers:{Authorization:'Bearer test-token'}}]);});
test('no session means no backend request',async()=>{const client=createOwnerPilotClient({auth:{getSession:async()=>({data:{session:null}})},functions:{invoke:async()=>{throw Error('unexpected invocation');}}});await assert.rejects(client,/Sign in/);});
test('deny failed or malformed response',async()=>{for(const result of [{error:{message:'denied'}},{data:{error:'not authorized'}}]){const client=createOwnerPilotClient({auth:{getSession:async()=>({data:{session:{access_token:'test-token'}}})},functions:{invoke:async()=>result}});await assert.rejects(client,/Owner verification failed/);}});
