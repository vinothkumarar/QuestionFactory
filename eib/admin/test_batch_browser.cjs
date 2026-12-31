// Isolated browser test with synthetic session and intercepted HTTP only.
const {chromium}=require('playwright');const fs=require('node:fs');const assert=require('node:assert/strict');const path=require('node:path');
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
try{
 const origin='https://exam-hub.in',url=origin+'/admin-test/eib-batch-admin.html',html=fs.readFileSync(path.join(__dirname,'eib-batch-admin.html'),'utf8');
 const lib=process.env.EIB_SUPABASE_LIB;if(!lib)throw Error('Pinned browser lib required');
 const ctx=await browser.newContext();let calls=[],blocked=true,sourceState='pending';
 await ctx.route('**/*',async route=>{const u=route.request().url();
 if(u===url)return route.fulfill({status:200,contentType:'text/html',body:html});
 if(u.includes('cdn.jsdelivr.net/npm/@supabase/supabase-js@2.121.0/dist/umd/supabase.js'))return route.fulfill({status:200,contentType:'application/javascript',headers:{'access-control-allow-origin':'*'},body:fs.readFileSync(lib)});
 if(u.includes('/functions/v1/eib-owner-')){const headers={'access-control-allow-origin':origin,'access-control-allow-methods':'POST, OPTIONS','access-control-allow-headers':'authorization, apikey, content-type, x-client-info'};
  if(route.request().method()==='OPTIONS')return route.fulfill({status:204,headers});
  const body=route.request().postDataJSON();calls.push(body);if(body.action==='source_approve')sourceState='approved_internal_only';if(body.action==='source_revoke')sourceState='revoked';
  const result=u.endsWith('eib-owner-pilot')?[]:body.action==='source_list'?[{reference_id:'fixture',paper_label:'Synthetic reference',state:sourceState,policy_note:'Synthetic policy',document_url:'https://example.org/paper',policy_url:'https://example.org/policy'}]:body.action==='source_approve'||body.action==='source_revoke'?{state:sourceState,student_visible:false}:{mode:body.action,rows:[{row:1,state:blocked?'blocked':'ready_for_private_import',blockers:blocked?['source_not_cleared']:[],paths:[],catalog_revision:'fixture-rev'}],ready_count:blocked?0:1,blocked_count:blocked?1:0,already_imported_count:0,imported_count:body.action==='import'?1:0,student_visible:false,publication_authorized:false};
  return route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(result)});}
 return route.abort();});
 await ctx.addInitScript(()=>{const exp=Math.floor(Date.now()/1000)+3600,user={id:'11111111-1111-4111-8111-111111111111',aud:'authenticated',role:'authenticated',email:'mock@example.invalid'};const b64=v=>btoa(JSON.stringify(v)).replace(/=+$/,'');const token=b64({alg:'HS256',typ:'JWT'})+'.'+b64({sub:user.id,exp,aud:'authenticated',role:'authenticated'})+'.synthetic';localStorage.setItem('sb-phevtxnkwgcutokyujsi-auth-token',JSON.stringify({access_token:token,refresh_token:'synthetic',expires_at:exp,expires_in:3600,token_type:'bearer',user}));});
 const page=await ctx.newPage();await page.goto(url);await page.getByRole('button',{name:'Verify owner access'}).click();await page.waitForFunction(()=>document.getElementById('auth').textContent.includes('Owner access verified')&&document.getElementById('source-status').textContent.includes('1 registered references'));
 await page.locator('#file').setInputFiles({name:'fixture.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({reference_id:'fixture',questions:[{draft_id:'Q1',subtopic_code:'P1_CH1_ST1',question_text:'Synthetic question.'}]}))});
 await page.waitForFunction(()=>document.getElementById('loaded').textContent.includes('1 private drafts'));assert.equal(calls.length,2);assert.equal(calls[1].action,'source_list');assert.equal(await page.locator('#source-approve').isEnabled(),false);
 await page.locator('#preview').click();await page.waitForFunction(()=>document.getElementById('summary').textContent.includes('1 blocked'));assert.equal(await page.locator('#import').isEnabled(),false);
 blocked=false;await page.locator('#preview').click();await page.waitForFunction(()=>document.getElementById('summary').textContent.includes('1 ready'));assert.equal(await page.locator('#import').isEnabled(),true);
 page.once('dialog',d=>d.accept());await page.locator('#import').click();await page.waitForFunction(()=>document.getElementById('summary').textContent.includes('1 newly imported'));assert.equal(calls.at(-1).payload.confirm_private_import,true);assert.equal(await page.locator('#import').isEnabled(),false);
 await page.locator('#source-url').fill('https://example.org/evidence');await page.locator('#source-evidence').fill('Synthetic permission basis, strictly for internal abstract pattern analysis.');await page.locator('#source-ack').check();assert.equal(await page.locator('#source-approve').isEnabled(),true);
 page.once('dialog',d=>d.accept());await page.locator('#source-approve').click();await page.waitForFunction(()=>document.getElementById('source-status').textContent.includes('1 internally cleared'));assert.ok(calls.some(x=>x.action==='source_approve'&&x.payload.acknowledge_internal_only===true));
 console.log('Browser: local load, quality preview, explicit private import and internal-only source decision passed.');await ctx.close();
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
