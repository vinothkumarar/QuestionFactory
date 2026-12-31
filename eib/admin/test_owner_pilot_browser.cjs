// Browser integration smoke using a synthetic session and intercepted HTTP only.
const {chromium}=require('playwright');const fs=require('node:fs');const assert=require('node:assert/strict');const path=require('node:path');
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
try{
 const pageHtml=fs.readFileSync(path.join(__dirname,'eib-owner-pilot.html'),'utf8');
 const lib=process.env.EIB_SUPABASE_LIB;if(!lib)throw Error('Provide exact pinned Supabase UMD file');
 const origin='https://exam-hub.in',url=origin+'/admin-test/eib-owner-pilot.html';
 const anon=await browser.newContext();let calls=0;
 const route=async context=>context.route('**/*',async r=>{const u=r.request().url();
 if(u===url)return r.fulfill({status:200,contentType:'text/html',body:pageHtml});
 if(u.includes('cdn.jsdelivr.net/npm/@supabase/supabase-js@2.121.0/dist/umd/supabase.js'))return r.fulfill({status:200,contentType:'application/javascript',headers:{'access-control-allow-origin':'*'},body:fs.readFileSync(lib)});
 if(u.includes('/functions/v1/eib-owner-pilot')){if(r.request().method()==='OPTIONS')return r.fulfill({status:204,headers:{'access-control-allow-origin':origin,'access-control-allow-methods':'POST, OPTIONS','access-control-allow-headers':'authorization, apikey, content-type, x-client-info'}});calls++;assert.deepEqual(r.request().postDataJSON(),{action:'list',payload:{}});return r.fulfill({status:200,contentType:'application/json',headers:{'access-control-allow-origin':origin},body:'[]'});}
 return r.abort();});
 await route(anon);let page=await anon.newPage();await page.goto(url);await page.getByRole('button',{name:'Verify owner access'}).click();await page.waitForFunction(()=>document.getElementById('status').textContent.includes('Sign in'));assert.equal(calls,0);assert.equal(await page.locator('#drafts').isVisible(),false);await anon.close();
 const ctx=await browser.newContext();await route(ctx);
 await ctx.addInitScript(()=>{const exp=Math.floor(Date.now()/1000)+3600;const user={id:'11111111-1111-4111-8111-111111111111',aud:'authenticated',role:'authenticated',email:'mock@example.invalid'};const b64=v=>btoa(JSON.stringify(v)).replace(/=+$/,'');const token=b64({alg:'HS256',typ:'JWT'})+'.'+b64({sub:user.id,exp,aud:'authenticated',role:'authenticated'})+'.synthetic';
 localStorage.setItem('sb-phevtxnkwgcutokyujsi-auth-token',JSON.stringify({access_token:token,refresh_token:'synthetic-only',expires_at:exp,expires_in:3600,token_type:'bearer',user}));});
 page=await ctx.newPage();await page.goto(url);await page.getByRole('button',{name:'Verify owner access'}).click();await page.waitForFunction(()=>document.getElementById('status').textContent.includes('Owner access verified'));assert.equal(calls,1);assert.equal(await page.locator('#drafts').isVisible(),true);
 await page.locator('#file').setInputFiles({name:'mock.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({reference_id:'test',questions:[{draft_id:'Q1',subtopic_code:'P1_CH1_ST3',target_difficulty:'S2',question_type:'MCQ',question_text:'Choose the right dimension.',option_a:'A1',option_b:'B2',option_c:'C3',option_d:'D4',correct_option:'B',answer:'B2',explanation:'Reasoning demonstrates the correct dimension.'}]}))});
 await page.waitForFunction(()=>document.getElementById('summary').textContent.includes('0 authorized'));assert.equal(calls,1);console.log('Browser smoke: no session blocked; synthetic owner list works; local preflight does not upload.');
 await ctx.close();
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
