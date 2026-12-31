// Minimal DOM contract test; intentionally not a browser or visual test.
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const html=fs.readFileSync(path.join(__dirname,"index.html"),"utf8");
const script=html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
class E{
 constructor(tag="div"){this.tag=tag;this.children=[];this.events={};this.attrs={};this.dataset={};this._text="";this.value="";this.disabled=false;}
 set textContent(v){this._text=String(v);this.children=[]} get textContent(){return this._text+this.children.map(x=>x.textContent??"").join("")}
 append(...x){this.children.push(...x)} replaceChildren(...x){this.children=x;this._text="";if(this.tag==="select")this.value=x[0]?.value??""}
 setAttribute(k,v){this.attrs[k]=v} addEventListener(k,f){this.events[k]=f} click(){this.events.click?.()} 
}
const ids={};for(const [,id] of html.matchAll(/id="([^"]+)"/g))ids[id]=new E(id==="filter"?"select":"div");
ids.seed.textContent="null";
const tabs=["references","watchlist","observations","intents"].map(t=>{const x=new E("button");x.dataset.tab=t;return x});
const ctx={document:{getElementById:id=>ids[id],querySelectorAll:()=>tabs,createElement:t=>new E(t)},Option:function(text,value){this.textContent=text;this.value=value},URL,Blob,setTimeout,console};
vm.createContext(ctx);vm.runInContext(script,ctx);
const fixture={schema_version:1,report_type:"eib_admin_read_only",dispatch_authorized:false,
 references:[{id:"1",exam:"JEE Main",year:2025,document_status:"official_document_identified",permission_status:"pending_review",archive_url:"https://jeemain.nta.nic.in/2025/"},{id:"2",exam:"JEE Advanced",year:2026,archive_url:"javascript:alert(1)"}],
 watchlist:[{code:"P1_CH1_ST1",catalog_state:"awaiting_cire",tracks:["legacy_reconciliation"]},{code:"P1_CH1_ST2",catalog_state:"catalog_available",tracks:["exam_reference_mapping"]}],
 observations:[{locator:"Q1",abstract_skill:"<img src=x onerror=alert(1)>",state:"review"}],intents:[]};
ctx.fixture=fixture;vm.runInContext("load(fixture)",ctx);
assert.equal(ids.refs.textContent,"2");assert.equal(ids.docs.textContent,"1");assert.equal(ids.available.textContent,"1");assert.equal(ids.waiting.textContent,"1");
ids.filter.value="JEE Main";ids.filter.events.change();assert.equal(ids.count.textContent,"1 / 2 records");
ids.search.value="missing";ids.search.events.input();assert.equal(ids.count.textContent,"0 / 2 records");assert(ids.export.disabled);
tabs[1].click();assert.equal(ids.count.textContent,"2 / 2 records");ids.filter.value="awaiting_cire";ids.filter.events.change();assert.equal(ids.count.textContent,"1 / 2 records");
tabs[2].click();assert(ids.tableWrap.textContent.includes("<img src=x"));tabs[3].click();assert(ids.tableWrap.textContent.includes("No matching"));assert.equal(vm.runInContext("safeLink('javascript:alert(1)')",ctx),null);
assert.throws(()=>vm.runInContext("validate({...fixture,dispatch_authorized:true})",ctx));
assert.equal(vm.runInContext("csv('=SUM(1,2)')",ctx),'"\'=SUM(1,2)"');
console.log("DOM contract checks passed (metrics, filter, search, tabs, literal text, URL safety, CSV escaping, dispatch gate).");
