import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
const source=await readFile(new URL("./commercial-lead-summary.js",import.meta.url),"utf8");
const {onRequest,handleSummary}=await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
const secret="a".repeat(64);
const base={NOVA_COMMERCIAL_LEAD_DATA_MODE:"live",NOVA_COMMERCIAL_LEAD_READ_ENABLED:"true",NOVA_COMMERCIAL_LEAD_READ_SECRET:secret};
const request=(token=secret,method="GET",query="")=>new Request("https://getamicor.com/api/commercial-lead-summary"+query,{method,headers:token?{Authorization:"Bearer "+token}:{}});
const forbiddenStore={list(){assert.fail("unauthorized storage access")},get(){assert.fail("unauthorized storage access")}};
for(const [name,token,method,patch,query,status] of [
  ["disabled",secret,"GET",{NOVA_COMMERCIAL_LEAD_READ_ENABLED:"false"},"",503],
  ["bad configuration",secret,"GET",{NOVA_COMMERCIAL_LEAD_READ_SECRET:"bad"},"",503],
  ["missing token",null,"GET",{},"",403],
  ["wrong token","b".repeat(64),"GET",{},"",403],
  ["malformed token","bad","GET",{},"",403],
  ["write denied",secret,"POST",{},"",405],
  ["query denied",secret,"GET",{},"?view=raw",400],
]){
  test(name,async()=>{
    const result=await onRequest({request:request(token,method,query),env:{...base,...patch,AMICOR_LEADS:forbiddenStore}});
    assert.equal(result.status,status);
    assert.equal((await result.json()).ok,false);
  });
}
test("consent, deduplication and aggregate-only privacy",async()=>{
  let page=0,reads=0;
  const data={"lead:1":{consent:true,product:"Nova Growth Agent",email:"private@example.org"},
    "lead:2":{consent:false,product:"Nova Growth Agent"},
    "lead:3":{consent:true,product:"private@example.org"}};
  const store={list:async()=>++page===1?{keys:[{name:"lead:1"},{name:"lead:2"}],cursor:"next",list_complete:false}:{keys:[{name:"lead:1"},{name:"lead:3"}],list_complete:true},
    get:async key=>{reads++;return data[key]}};
  const result=await onRequest({request:request(),env:{...base,AMICOR_LEADS:store}});
  assert.equal(result.status,200);
  assert.match(result.headers.get("cache-control"),/no-store/);
  const body=await result.json();
  assert.equal(reads,3);
  assert.equal(body.consented_inquiry_records,2);
  assert.deepEqual(body.product_counts,{"Nova Growth Agent":1,unclassified:1});
  assert.equal(body.coverage_complete,true);
  assert.equal(body.unique_buyers_verified,false);
  assert.equal(body.payment_verified,false);
  assert.equal(body.external_actions_authorized,false);
  assert.ok(!JSON.stringify(body).includes("private@example.org"));
  assert.ok(!JSON.stringify(body).includes("lead:1"));
});
test("bounded partial coverage",async()=>{
  let reads=0;
  const store={list:async()=>({keys:Array.from({length:101},(_,i)=>({name:"lead:"+i})),list_complete:true}),
    get:async()=>{reads++;return {consent:true,product:"Nova Growth Agent"}}};
  const result=await onRequest({request:request(),env:{...base,AMICOR_LEADS:store}});
  const body=await result.json();
  assert.equal(reads,100);
  assert.equal(body.listed_keys,101);
  assert.equal(body.coverage_complete,false);
});
test("storage failure sanitized",async()=>{
  const result=await onRequest({request:request(),env:{...base,AMICOR_LEADS:{list:async()=>{throw Error("private "+secret)}}}});
  assert.equal(result.status,503);
  assert.ok(!(await result.text()).includes(secret));
});

const stagingSecret="c".repeat(64);
const stageBase={...base,NOVA_COMMERCIAL_LEAD_DATA_MODE:"staging",
  NOVA_COMMERCIAL_STAGING_READ_ENABLED:"true",NOVA_COMMERCIAL_STAGING_READ_SECRET:stagingSecret,
  AMICOR_LEADS:forbiddenStore};
const stagingRequest=(token=stagingSecret)=>new Request("https://getamicor.com/api/commercial-lead-summary-staging",{headers:{Authorization:"Bearer "+token}});
for(const [name,token,patch,status] of [
  ["staging rejects live token",secret,{},403],
  ["staging rejects shared credentials",secret,{NOVA_COMMERCIAL_STAGING_READ_SECRET:secret},503],
  ["staging rejects live mode",stagingSecret,{NOVA_COMMERCIAL_LEAD_DATA_MODE:"live"},503],
  ["staging disabled",stagingSecret,{NOVA_COMMERCIAL_STAGING_READ_ENABLED:"false"},503],
  ["staging missing store never falls back",stagingSecret,{NOVA_COMMERCIAL_STAGING_LEADS:undefined},503]
]){
  test(name,async()=>{
    const result=await handleSummary({request:stagingRequest(token),env:{...stageBase,NOVA_COMMERCIAL_STAGING_LEADS:forbiddenStore,...patch}},true);
    assert.equal(result.status,status);
  });
}
test("staging returns isolated aggregate only",async()=>{
  const store={list:async()=>({keys:[{name:"lead:fixture"}],list_complete:true}),
    get:async()=>({consent:true,product:"Nova Growth Agent",email:"fixture@example.org"})};
  const result=await handleSummary({request:stagingRequest(),env:{...stageBase,NOVA_COMMERCIAL_STAGING_LEADS:store}},true);
  assert.equal(result.status,200);
  const body=await result.json();
  assert.equal(body.mode,"staging_machine_aggregate");
  assert.equal(body.consented_inquiry_records,1);
  assert.equal(body.payment_verified,false);
  assert.ok(!JSON.stringify(body).includes("fixture@example.org"));
});
test("live route rejects staging mode",async()=>{
  const result=await onRequest({request:request(),env:stageBase});
  assert.equal(result.status,503);
});
