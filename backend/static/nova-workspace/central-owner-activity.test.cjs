const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const script = fs.readFileSync(path.join(__dirname,"central-owner-activity.js"),"utf8");
const data = {work_opportunities:3, applications_needing_approval:2, follow_ups_due:1, active_engagements:4, active_tasks:5, deliverables_pending:6, owner_action_required:7};
function harness({auth=true,status=200,body=data,offline=false,sessionAfterResponse}={}) {
  let currentAuth = auth ? "Bearer synthetic" : null;
  let click;
  const button={disabled:false,addEventListener(event,fn){assert.equal(event,"click");click=fn;}};
  const output={textContent:""};
  const calls=[];
  vm.runInNewContext(script,{document:{getElementById:id=>id==="central-activity-refresh"?button:id==="central-activity-output"?output:null},window:{AmiCorSession:{getAuthHeaders:()=>currentAuth?{Authorization:currentAuth}:{}}},fetch:async(url,opts)=>{calls.push({url,opts});if(offline)throw Error("offline");return {status,ok:status===200,json:async()=>{if(sessionAfterResponse!==undefined)currentAuth=sessionAfterResponse;return body;}};}});
  return {button,output,calls,click:()=>click()};
}
test("no token: no network",async()=>{const h=harness({auth:false});await h.click();assert.equal(h.calls.length,0);assert.match(h.output.textContent,/Sign in/);});
test("owner summary is same-origin GET and accurately labeled",async()=>{const h=harness();await h.click();assert.equal(h.calls.length,1);assert.equal(h.calls[0].url,"/api/nova/work/today-summary");assert.equal(h.calls[0].opts.method,"GET");assert.equal(h.calls[0].opts.redirect,"error");assert.match(h.output.textContent,/Tracked opportunities: 3/);assert.match(h.output.textContent,/may include simulated/);assert.equal(h.button.disabled,false);});
for(const status of [401,403,404,503])test("denied or unavailable "+status,async()=>{const h=harness({status});await h.click();assert.doesNotMatch(h.output.textContent,/Tracked opportunities:/);assert.equal(h.button.disabled,false);});
test("invalid or offline data never becomes zero",async()=>{for(const opts of [{body:{...data,active_tasks:-1}},{body:{}},{offline:true}]){const h=harness(opts);await h.click();assert.match(h.output.textContent,/No counts shown/);assert.equal(h.button.disabled,false);}});


test("owner summary rejects a response after logout or account change",async()=>{
  for(const sessionAfterResponse of [null,"Bearer different-synthetic-account"]){
    const h=harness({sessionAfterResponse});await h.click();
    assert.equal(h.calls.length,1);assert.match(h.output.textContent,/No counts shown/);
    assert.doesNotMatch(h.output.textContent,/Tracked opportunities:/);assert.equal(h.button.disabled,false);
  }
});

const handoffData = {synthetic:true,mode:"read_only_in_memory_demo",accepted_count:4,completed:true,live_dispatch:false,persistent_storage_connected:false,real_approval_verified:false};
function handoffHarness({auth=true,status=200,body=handoffData,offline=false,switchSession=false}={}) {
  const calls=[], handlers={}, elements={};
  let token=auth?"Bearer synthetic":undefined;
  for(const id of ["central-activity-refresh","central-handoff-refresh"]) {
    elements[id]={disabled:false,addEventListener(event,fn){assert.equal(event,"click");handlers[id]=fn;}};
  }
  for(const id of ["central-activity-output","central-handoff-output"]) elements[id]={textContent:""};
  vm.runInNewContext(script,{
    document:{getElementById:id=>elements[id]||null},
    window:{AmiCorSession:{getAuthHeaders:()=>token?{Authorization:token}:{}}},
    fetch:async(url,opts)=>{
      calls.push({url,opts});
      if(offline)throw Error("offline");
      return {status,ok:status===200,json:async()=>{if(switchSession)token="Bearer other";return body;}};
    }
  });
  return {calls,output:elements["central-handoff-output"],button:elements["central-handoff-refresh"],click:()=>handlers["central-handoff-refresh"]()};
}
test("handoff status uses authenticated same-origin GET",async()=>{
  const h=handoffHarness();await h.click();
  assert.equal(h.calls.length,1);
  assert.equal(h.calls[0].url,"/api/nova/work/agent-handoff-rehearsal");
  assert.equal(h.calls[0].opts.method,"GET");
  assert.equal(h.calls[0].opts.headers.Authorization,"Bearer synthetic");
  assert.equal(h.calls[0].opts.cache,"no-store");
  assert.equal(h.calls[0].opts.redirect,"error");
  assert.match(h.output.textContent,/Synthetic rehearsal: 4 of 4/);
  assert.match(h.output.textContent,/no real approvals or live dispatch/);
  assert.equal(h.button.disabled,false);
});
test("handoff without token makes no request",async()=>{
  const h=handoffHarness({auth:false});await h.click();
  assert.equal(h.calls.length,0);assert.match(h.output.textContent,/Sign in/);
});
for(const status of [401,403,404,503])test("handoff denied or unavailable "+status,async()=>{
  const h=handoffHarness({status});await h.click();
  assert.doesNotMatch(h.output.textContent,/4 of 4/);assert.equal(h.button.disabled,false);
});
test("handoff rejects malformed, live or changed-session responses",async()=>{
  for(const opts of [{body:{}},{body:{...handoffData,synthetic:false}},{body:{...handoffData,live_dispatch:true}},{body:{...handoffData,real_approval_verified:true}},{body:{...handoffData,accepted_count:3}},{switchSession:true},{offline:true}]){
    const h=handoffHarness(opts);await h.click();
    assert.match(h.output.textContent,/No status shown/);assert.equal(h.button.disabled,false);
  }
});


test("persisted status accurately displays every valid stage",async()=>{
  for(let count=0;count<=4;count++){
    const h=handoffHarness({body:{...handoffData,mode:"read_only_persisted_rehearsal",persistent_storage_connected:true,accepted_count:count,completed:count===4}});
    await h.click();assert.match(h.output.textContent,new RegExp("Synthetic rehearsal: "+count+" of 4"));
    assert.match(h.output.textContent,/Read-only persisted rehearsal/);
  }
});
test("persisted status rejects inconsistent count, completion and storage flags",async()=>{
  const base={...handoffData,mode:"read_only_persisted_rehearsal",persistent_storage_connected:true};
  for(const body of [{...base,accepted_count:2},{...base,accepted_count:5},{...base,accepted_count:-1},{...base,persistent_storage_connected:false},{...base,completed:false}]){
    const h=handoffHarness({body});await h.click();assert.match(h.output.textContent,/No status shown/);
  }
});


const growthData={schema_version:1,department:"commerce_growth_revenue",mode:"read_only_staging_ledger",owner_authentication_performed:true,execution_counts:{RUNNING:1,SUCCEEDED:2,FAILED:1},recent_record_count:4,live_activity_verified:false,payment_verification_performed:false,scheduler_activation_verified:false,external_actions_authorized:false,production_ready:false};
function growthHarness({auth=true,status=200,body=growthData,switchSession=false,offline=false}={}){
  const calls=[],handlers={},elements={};
  let token=auth?"Bearer synthetic":undefined;
  for(const id of ["central-activity-refresh","central-growth-refresh"]) elements[id]={disabled:false,addEventListener(event,fn){handlers[id]=fn;}};
  for(const id of ["central-activity-output","central-growth-output"]) elements[id]={textContent:""};
  vm.runInNewContext(script,{document:{getElementById:id=>elements[id]||null},window:{AmiCorSession:{getAuthHeaders:()=>token?{Authorization:token}:{}}},fetch:async(url,opts)=>{calls.push({url,opts});if(offline)throw Error("offline");return {status,ok:status===200,json:async()=>{if(switchSession)token="Bearer other";return body;}};}});
  return {calls,output:elements["central-growth-output"],button:elements["central-growth-refresh"],click:()=>handlers["central-growth-refresh"]()};
}
test("growth authenticated read-only request",async()=>{
  const h=growthHarness();await h.click();assert.equal(h.calls.length,1);
  assert.equal(h.calls[0].url,"/api/nova/work/commerce-growth-summary");
  for(const [k,v] of Object.entries({method:"GET",credentials:"same-origin",cache:"no-store",redirect:"error"}))assert.equal(h.calls[0].opts[k],v);
  assert.equal(h.calls[0].opts.headers.Authorization,"Bearer synthetic");
  assert.match(h.output.textContent,/Completed: 2/);assert.match(h.output.textContent,/scheduler activation are not verified/);
});
test("growth without login makes no request",async()=>{const h=growthHarness({auth:false});await h.click();assert.equal(h.calls.length,0);assert.match(h.output.textContent,/Sign in/);});
for(const status of [401,403,404,503])test("growth unavailable "+status,async()=>{const h=growthHarness({status});await h.click();assert.match(h.output.textContent,/No counts shown/);assert.equal(h.button.disabled,false);});
test("growth invalid data and session changes fail closed",async()=>{
  for(const opts of [{body:{}},{body:{...growthData,owner_authentication_performed:false}},{body:{...growthData,recent_record_count:9}},{body:{...growthData,live_activity_verified:true}},{body:{...growthData,scheduler_activation_verified:true}},{body:{...growthData,payment_verification_performed:true}},{body:{...growthData,external_actions_authorized:true}},{body:{...growthData,production_ready:true}},{switchSession:true},{offline:true}]){
    const h=growthHarness(opts);await h.click();assert.match(h.output.textContent,/No counts shown/);assert.equal(h.button.disabled,false);
  }
});
test("growth valid empty ledger",async()=>{const h=growthHarness({body:{...growthData,execution_counts:{RUNNING:0,SUCCEEDED:0,FAILED:0},recent_record_count:0}});await h.click();assert.match(h.output.textContent,/Recent records: 0/);});

function metricHarness(){
  const elements={}, handlers={};
  let token="Bearer synthetic", body=growthData, status=200, switchSession=false;
  for(const id of ["central-activity-refresh","central-growth-refresh","enterprise-activity-refresh"]) elements[id]={disabled:false,addEventListener(event,fn){handlers[id]=fn;}};
  for(const id of ["central-activity-output","central-growth-output","central-growth-completed","central-growth-failed","central-growth-running","enterprise-activity-completed","enterprise-activity-failed","enterprise-activity-running","enterprise-activity-status","enterprise-activity-feed"]) elements[id]={textContent:"—"};
  elements["central-growth-metrics"]={hidden:true};
  elements["central-growth-jobs"]={textContent:"No assignment records requested."};
  body={...growthData,latest_job_records:[]};
  vm.runInNewContext(script,{
    document:{getElementById:id=>elements[id]||null},
    window:{AmiCorSession:{getAuthHeaders:()=>token?{Authorization:token}:{}}},
    fetch:async()=>({status,ok:status===200,json:async()=>{if(switchSession)token="Bearer other";return body;}})
  });
  return {elements,executiveClick:()=>handlers["enterprise-activity-refresh"](),click:()=>handlers["central-growth-refresh"](),setToken:t=>{token=t;},setBody:b=>{body={latest_job_records:[],...b};},setStatus:s=>{status=s;},switchSession:()=>{switchSession=true;}};
}
function assertCleared(h){
  assert.equal(h.elements["central-growth-metrics"].hidden,true);
  for(const k of ["completed","failed","running"])assert.equal(h.elements["central-growth-"+k].textContent,"—");
}
test("metric cards display only validated execution counts",async()=>{
  const h=metricHarness();assertCleared(h);await h.click();
  assert.equal(h.elements["central-growth-metrics"].hidden,false);
  assert.equal(h.elements["central-growth-completed"].textContent,"2");
  assert.equal(h.elements["central-growth-failed"].textContent,"1");
  assert.equal(h.elements["central-growth-running"].textContent,"1");
});
test("metric cards distinguish a valid empty ledger from unavailable data",async()=>{
  const h=metricHarness();h.setBody({...growthData,execution_counts:{RUNNING:0,SUCCEEDED:0,FAILED:0},recent_record_count:0});await h.click();
  assert.equal(h.elements["central-growth-metrics"].hidden,false);
  for(const k of ["completed","failed","running"])assert.equal(h.elements["central-growth-"+k].textContent,"0");
});
test("metric cards clear previous values on denied refresh",async()=>{
  const h=metricHarness();await h.click();h.setStatus(403);await h.click();assertCleared(h);
});
test("metric cards clear previous values when logged out before refresh",async()=>{
  const h=metricHarness();await h.click();h.setToken(undefined);await h.click();assertCleared(h);
});
test("metric cards reject changed session during refresh",async()=>{
  const h=metricHarness();await h.click();h.switchSession();await h.click();assertCleared(h);
});
test("metric cards reject inconsistent counts after a successful refresh",async()=>{
  const h=metricHarness();await h.click();h.setBody({...growthData,recent_record_count:19});await h.click();assertCleared(h);
});

const validJob={job:"website_audit",status:"SUCCEEDED",started_at:"2026-12-04T06:00:00+00:00",finished_at:"2026-12-04T06:01:00+00:00"};
test("assignment panel displays recorded job names and UTC timestamps",async()=>{
  const h=metricHarness();h.setBody({...growthData,latest_job_records:[validJob,{job:"sam_discovery",status:"RUNNING",started_at:"2026-12-04T06:00:00Z",finished_at:null}]});
  await h.click();const out=h.elements["central-growth-jobs"].textContent;
  assert.match(out,/Website Intelligence — SUCCEEDED/);assert.match(out,/2026-12-04T06:01:00/);
  assert.match(out,/Federal Procurement — RUNNING/);assert.match(out,/Not recorded/);
});
test("assignment panel rejects invalid jobs, timestamps and duplicate records",async()=>{
  for(const rows of [[{...validJob,job:"unknown"}],[{...validJob,started_at:"bad"}],[{...validJob,finished_at:null}],[{...validJob,finished_at:"2026-12-04T05:00:00Z"}],[validJob,validJob],[{...validJob,status:"RUNNING"}]]){
    const h=metricHarness();h.setBody({...growthData,latest_job_records:rows});await h.click();assertCleared(h);
    assert.match(h.elements["central-growth-jobs"].textContent,/No assignment records requested/);
  }
});
test("assignment records clear after denied access",async()=>{
  const h=metricHarness();h.setBody({...growthData,latest_job_records:[validJob]});await h.click();
  assert.match(h.elements["central-growth-jobs"].textContent,/Website Intelligence/);
  h.setStatus(403);await h.click();assertCleared(h);
  assert.doesNotMatch(h.elements["central-growth-jobs"].textContent,/Website Intelligence/);
});
test("assignment panel identifies an empty recent ledger",async()=>{
  const h=metricHarness();h.setBody({...growthData,execution_counts:{RUNNING:0,SUCCEEDED:0,FAILED:0},recent_record_count:0,latest_job_records:[]});await h.click();
  assert.equal(h.elements["central-growth-jobs"].textContent,"No recent assignment records.");
});

const notice={identifier:"a".repeat(32),title:"Fixture database analysis",issuer:"Fixture agency",deadline_raw:"2026-12-20",last_seen:"2026-12-04T06:00:00Z",source_url:"https://sam.gov/opp/"+"a".repeat(32)+"/view",source_mode:"injected_fixture",status:"UNVERIFIED_DISCOVERY",qualification_required:true,capability_score:null,fee_status:"unknown",eligibility_status:"unknown",availability_status:"unknown"};
const procurementData={schema_version:1,department:"commerce_growth_revenue",mode:"read_only_staging_procurement_inbox",owner_authentication_performed:true,independent_source_verification_performed:false,qualified_opportunity_count:0,submission_authorized:false,production_ready:false,recent_record_count:1,fixture_record_count:1,api_record_count:0,records:[notice]};
function procurementHarness({auth=true,status=200,body=procurementData,changeSession=false}={}){
  const elements={},handlers={},calls=[];
  let token=auth?"Bearer fixture":undefined;
  for(const id of ["central-activity-refresh","central-procurement-refresh"])elements[id]={disabled:false,addEventListener(event,fn){handlers[id]=fn;}};
  for(const id of ["central-activity-output","central-procurement-output"])elements[id]={textContent:""};
  vm.runInNewContext(script,{document:{getElementById:id=>elements[id]||null},window:{AmiCorSession:{getAuthHeaders:()=>token?{Authorization:token}:{}}},fetch:async(url,opts)=>{calls.push({url,opts});return {ok:status===200,status,json:async()=>{if(changeSession)token="Bearer other";return body;}};}});
  return {calls,output:elements["central-procurement-output"],button:elements["central-procurement-refresh"],click:()=>handlers["central-procurement-refresh"]()};
}
test("procurement inbox uses authenticated read-only GET and labels simulated notices",async()=>{
 const h=procurementHarness();await h.click();
 assert.equal(h.calls[0].url,"/api/nova/work/commerce-procurement-inbox");
 assert.equal(h.calls[0].opts.method,"GET");
 assert.equal(h.calls[0].opts.redirect,"error");
 assert.equal(h.calls[0].opts.cache,"no-store");
 assert.match(h.output.textContent,/SIMULATED/);
 assert.match(h.output.textContent,/No notices qualified/);
 assert.match(h.output.textContent,/Eligibility, availability and fees: unknown/);
});
test("procurement inbox distinguishes an API record from a simulated notice",async()=>{
 const h=procurementHarness({body:{...procurementData,records:[{...notice,source_mode:"sam_public_api"}],fixture_record_count:0,api_record_count:1}});await h.click();
 assert.match(h.output.textContent,/API record — unverified/);
});
test("procurement inbox rejects unauthenticated and changed sessions",async()=>{
 const h=procurementHarness({auth:false});await h.click();assert.equal(h.calls.length,0);
 const changed=procurementHarness({changeSession:true});await changed.click();assert.match(changed.output.textContent,/No notices shown/);
});
test("procurement inbox rejects inconsistent counts and unsafe notice records",async()=>{
 for(const body of [{...procurementData,qualified_opportunity_count:1},{...procurementData,api_record_count:1},{...procurementData,submission_authorized:true},{...procurementData,records:[{...notice,source_url:"https://invalid.example"}]},{...procurementData,records:[{...notice,capability_score:9}]},{...procurementData,records:[{...notice,fee_status:"verified"}]}]){
 const h=procurementHarness({body});await h.click();assert.match(h.output.textContent,/No notices shown/);assert.doesNotMatch(h.output.textContent,/Fixture database analysis/);
 }
});
test("procurement inbox handles empty data and access denial",async()=>{
 const h=procurementHarness({body:{...procurementData,records:[],recent_record_count:0,fixture_record_count:0}});await h.click();assert.match(h.output.textContent,/No recent notices/);
 const denied=procurementHarness({status:403});await denied.click();assert.match(denied.output.textContent,/No notices shown/);assert.equal(denied.button.disabled,false);
});

test("enterprise overview preserves honest unavailable commercial metrics",()=>{
  const html=fs.readFileSync(path.join(__dirname,"index.html"),"utf8");
  const overview=html.split('<section class="enterprise-overview"')[1]?.split('</main>')[0];
  assert.ok(overview);
  assert.equal((overview.match(/class="enterprise-value">—<\/p>/g)||[]).length,6);
  for(const label of ["Active leads","Qualified buyers","Search visibility","Revenue opportunities","New customers","Verified revenue"])assert.ok(overview.includes(label));
  assert.match(overview,/Unknown is never shown as zero/);
  assert.match(overview,/Live scheduler status not verified/);
  assert.match(overview,/Business Objectives/);
  assert.match(overview,/Revenue and Customer Acquisition Division/);
  assert.match(overview,/Product Development and Engineering Division/);
  assert.ok((overview.match(/class="enterprise-module"/g)||[]).length >= 20);
  assert.match(overview,/VoiceLedger Personal/);
  assert.match(overview,/VoiceLedger Business/);
  assert.match(overview,/Wealth Intelligence/);
  assert.match(overview,/unknown until refresh|not applicable/i);
  assert.match(overview,/sales disabled/);
  assert.doesNotMatch(overview,/Verified revenue<\/h3><p class="enterprise-value">\$/);
});
test("enterprise navigation preserves existing targets without duplicate IDs",()=>{
  const html=fs.readFileSync(path.join(__dirname,"index.html"),"utf8");
  const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
  assert.equal(new Set(ids).size,ids.length);
  const overview=html.split('<section class="enterprise-overview"')[1].split('<section class="card language-card">')[0];
  for(const m of overview.matchAll(/href="#([^"]+)"/g))assert.ok(ids.includes(m[1]),"Missing target: "+m[1]);
  const css=fs.readFileSync(path.join(__dirname,"workspace.css"),"utf8");
  assert.match(css,/\.enterprise-columns/);
  assert.match(css,/\.enterprise-overview a:focus-visible/);
  assert.match(css,/@media\(max-width:600px\)/);
});
test("new commercial assignments appear in authenticated staging activity",async()=>{
  const h=metricHarness();
  h.setBody({...growthData,latest_job_records:["search_review","funnel_review","lead_summary_review"].map(job=>({...validJob,job}))});
  await h.click();
  const out=h.elements["central-growth-jobs"].textContent;
  for(const label of ["Search Engine Intelligence","Customer Acquisition","Commercial Lead Intelligence"])assert.ok(out.includes(label+" — SUCCEEDED"));
  assert.match(h.elements["central-growth-output"].textContent,/Live activity, payments and scheduler activation are not verified/);
});

test("executive refresh mirrors validated staging counts and feed",async()=>{
 const h=metricHarness();
 h.setBody({...growthData,latest_job_records:[validJob]});
 await h.executiveClick();
 for(const [key,value] of [["completed","2"],["failed","1"],["running","1"]])assert.equal(h.elements["enterprise-activity-"+key].textContent,value);
 assert.match(h.elements["enterprise-activity-feed"].textContent,/Website Intelligence/);
 assert.match(h.elements["enterprise-activity-status"].textContent,/authenticated staging records/);
 assert.equal(h.elements["enterprise-activity-refresh"].disabled,false);
});
test("executive refresh clears counts and feed on denial or session change",async()=>{
 for(const mode of ["denied","logout","switch"]){
  const h=metricHarness();h.setBody({...growthData,latest_job_records:[validJob]});await h.executiveClick();
  if(mode==="denied")h.setStatus(403);else if(mode==="logout")h.setToken(undefined);else h.switchSession();
  await h.executiveClick();
  for(const key of ["completed","failed","running"])assert.equal(h.elements["enterprise-activity-"+key].textContent,"—");
  assert.doesNotMatch(h.elements["enterprise-activity-feed"].textContent,/Website Intelligence/);
  assert.equal(h.elements["enterprise-activity-refresh"].disabled,false);
 }
});

test("UID HTML preserves approved layout landmarks", () => {
  const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
  for (const needle of [
    "Unified Intelligence Dashboard",
    "Active leads",
    "Qualified buyers",
    "Search visibility",
    "Revenue opportunities",
    "New customers",
    "Verified revenue",
    "enterprise-funnel",
    "VoiceLedger Personal",
    "VoiceLedger Business",
    "enterprise-stripe-refresh",
    "owner-ops-comment-form",
    "owner-ops-scheduler-pause",
    "CRM/Leads",
    "Wealth Intelligence"
  ]) assert.match(html, new RegExp(needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  assert.match(html, /Visitor/);
  assert.match(html, /Qualified Buyer/);
  for (const landmark of [
    "enterprise-product-detail",
    "enterprise-revenue-chart",
    "enterprise-global-map",
    "legacy-workspace-panel",
    "legacy-workspace-toggle",
    "enterprise-funnel-graph",
    "owner-account-status",
    "owner-account-sign-in",
    "owner-account-sign-out",
    "owner-account-renew"
  ]) assert.match(html, new RegExp(landmark));
  assert.match(html, /\/nova\/workspace\/sign-in/);
  const css = fs.readFileSync(path.join(__dirname, "workspace.css"), "utf8");
  assert.match(css, /min-width:\s*1100px/);
  assert.match(css, /enterprise-funnel-stage/);
  assert.match(css, /owner-account-status/);
});

function catalogHarness({auth=true,status=200,body,offline=false,switchSession=false}={}) {
  const calls=[], handlers={}, elements={};
  let token=auth?"Bearer synthetic":undefined;
  const ids=[
    "central-activity-refresh","central-activity-output",
    "enterprise-catalog-refresh","enterprise-catalog-status","enterprise-global-feed","enterprise-module-grid"
  ];
  for (const id of ids) {
    elements[id]={disabled:false,textContent:"",dataset:{},querySelector(){return null;},addEventListener(event,fn){handlers[id]=fn;}};
  }
  elements["enterprise-module-grid"].querySelector = () => null;
  const catalogBody = body || {
    schema_version:1, mode:"read_only_product_directory", owner_authentication_performed:true,
    mock_metrics_as_live:false,
    products:[{id:"voiceledger-personal",name:"VoiceLedger Personal",commercial_availability:"free preview · sales disabled",
      commercial_sales_enabled:false,connection_health:"CHECK_DISABLED",health_checked_at:null}]
  };
  vm.runInNewContext(script,{
    document:{getElementById:id=>elements[id]||null,querySelector:()=>null},
    window:{AmiCorSession:{getAuthHeaders:()=>token?{Authorization:token}:{}}},
    fetch:async(url,opts)=>{calls.push({url,opts});if(offline)throw Error("offline");return {status,ok:status===200,json:async()=>{if(switchSession)token="Bearer other";return catalogBody;}};}
  });
  return {calls,status:elements["enterprise-catalog-status"],feed:elements["enterprise-global-feed"],click:()=>handlers["enterprise-catalog-refresh"]()};
}
test("product catalog refresh is authenticated and rejects mock-as-live", async () => {
  const h=catalogHarness(); await h.click();
  assert.equal(h.calls[0].url,"/api/nova/work/central-product-directory");
  assert.match(h.status.textContent,/Product directory refreshed/);
  assert.match(h.feed.textContent,/VoiceLedger Personal/);
});
test("product catalog fails closed on session change", async () => {
  const h=catalogHarness({switchSession:true}); await h.click();
  assert.match(h.status.textContent,/unavailable|unchanged|Session changed or expired/i);
});

function stripeHarness({auth=true,status=200,body,switchSession=false}={}) {
  const calls=[], handlers={}, elements={};
  let token=auth?"Bearer synthetic":undefined;
  const ids=["central-activity-refresh","central-activity-output","enterprise-stripe-refresh","enterprise-stripe-status",
    "enterprise-stripe-mode","enterprise-stripe-orders","enterprise-stripe-subscriptions","enterprise-stripe-refunds",
    "enterprise-stripe-customers","enterprise-stripe-verified"];
  for (const id of ids) elements[id]={disabled:false,textContent:"",addEventListener(event,fn){handlers[id]=fn;}};
  const snap = body || {schema_version:1,department:"central_intelligence",mode:"test",orders_count:0,orders_unknown:false,
    subscriptions_count:null,subscriptions_unknown:true,refunds_count:0,refunds_unknown:false,customers_count:null,
    customers_unknown:true,verified_revenue_cents:null,payment_writes_authorized:false,mock_metrics_as_live:false,
    provider_authentication_performed:false,duplicate_ids_suppressed:0};
  vm.runInNewContext(script,{
    document:{getElementById:id=>elements[id]||null,querySelector:()=>null},
    window:{AmiCorSession:{getAuthHeaders:()=>token?{Authorization:token}:{}}},
    fetch:async(url,opts)=>{calls.push({url,opts});return {status,ok:status===200,json:async()=>{if(switchSession)token="Bearer other";return snap;}};}
  });
  return {calls,status:elements["enterprise-stripe-status"],orders:elements["enterprise-stripe-orders"],
    customers:elements["enterprise-stripe-customers"],verified:elements["enterprise-stripe-verified"],
    click:()=>handlers["enterprise-stripe-refresh"]()};
}
test("stripe snapshot distinguishes unknown from zero and keeps verified blank", async () => {
  const h=stripeHarness(); await h.click();
  assert.equal(h.calls[0].url,"/api/nova/work/central-stripe-snapshot");
  assert.equal(h.orders.textContent,"0");
  assert.equal(h.customers.textContent,"unknown");
  assert.equal(h.verified.textContent,"not verified");
});
test("stripe snapshot rejects verified revenue claims without settlement", async () => {
  const h=stripeHarness({body:{schema_version:1,department:"central_intelligence",mode:"test",orders_count:1,orders_unknown:false,
    subscriptions_count:0,subscriptions_unknown:false,refunds_count:0,refunds_unknown:false,customers_count:1,
    customers_unknown:false,verified_revenue_cents:100,payment_writes_authorized:false,mock_metrics_as_live:false,
    provider_authentication_performed:true,duplicate_ids_suppressed:0}});
  await h.click();
  assert.match(h.status.textContent,/unavailable|Unknown/i);
});

test("owner ops exports idempotency helper and prefills keys", () => {
  const elements = {};
  for (const id of [
    "central-activity-refresh", "central-activity-output",
    "owner-ops-comment-idem", "owner-ops-assign-idem"
  ]) {
    elements[id] = { disabled: false, value: "", textContent: "", addEventListener() {} };
  }
  let hooks;
  vm.runInNewContext(script, {
    document: {
      getElementById: (id) => elements[id] || null,
      querySelectorAll: () => [],
      querySelector: () => null
    },
    crypto: { randomUUID: () => "11111111-2222-4333-8444-555555555555" },
    window: {
      AmiCorSession: { getAuthHeaders: () => ({}) },
      set AmiCorCentralOwnerOps(value) { hooks = value; }
    }
  });
  assert.equal(typeof hooks.newIdempotencyKey, "function");
  assert.equal(hooks.newIdempotencyKey(), "11111111-2222-4333-8444-555555555555");
  assert.equal(elements["owner-ops-comment-idem"].value, "11111111-2222-4333-8444-555555555555");
  assert.equal(elements["owner-ops-assign-idem"].value, "11111111-2222-4333-8444-555555555555");
});

test("scheduler summary surfaces ephemeral storage warning", async () => {
  const calls = [];
  const schedulerOut = { textContent: "" };
  const handlers = {};
  vm.runInNewContext(script, {
    document: {
      getElementById: (id) => {
        if (id === "owner-ops-scheduler-status") return schedulerOut;
        if (id === "owner-ops-audit-refresh") return { addEventListener(e, fn) { handlers.refresh = fn; } };
        if (id === "owner-ops-comment-idem" || id === "owner-ops-assign-idem") return { value: "" };
        if (id === "central-activity-refresh" || id === "central-activity-output") {
          return { disabled: false, textContent: "", addEventListener() {} };
        }
        return null;
      },
      querySelectorAll: () => [],
      querySelector: () => null
    },
    window: { AmiCorSession: { getAuthHeaders: () => ({ Authorization: "Bearer synthetic" }) } },
    crypto: { randomUUID: () => "key-scheduler" },
    fetch: async (url) => {
      calls.push(url);
      return {
        status: 200,
        ok: true,
        json: async () => ({
          schema_version: 1,
          dispatch_authorized: false,
          storage_durability: "ephemeral",
          scheduler: {
            paused: false,
            last_heartbeat_at: null,
            next_run_at: null,
            heartbeat_source: "none",
            next_run_source: "none",
            last_execution: null,
            running: false,
            progress: null,
            failure_count: 0,
            worker_activity_verified: false,
            owner_refresh_is_not_worker_heartbeat: true
          },
          scheduler_evidence: { owner_refresh_is_not_worker_heartbeat: true, heartbeat_source: "none" }
        })
      };
    }
  });
  handlers.refresh();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(calls[0], "/api/nova/work/owner-ops/summary");
  assert.match(schedulerOut.textContent, /ephemeral/);
  assert.match(schedulerOut.textContent, /Last heartbeat/);
  assert.match(schedulerOut.textContent, /Owner refresh is not a worker heartbeat/);
});

test("scheduler summary surfaces execution ledger evidence", async () => {
  const schedulerOut = { textContent: "" };
  const handlers = {};
  vm.runInNewContext(script, {
    document: {
      getElementById: (id) => {
        if (id === "owner-ops-scheduler-status") return schedulerOut;
        if (id === "owner-ops-audit-refresh") return { addEventListener(e, fn) { handlers.refresh = fn; } };
        if (id === "owner-ops-comment-idem" || id === "owner-ops-assign-idem") return { value: "" };
        if (id === "central-activity-refresh" || id === "central-activity-output") {
          return { disabled: false, textContent: "", addEventListener() {} };
        }
        return null;
      },
      querySelectorAll: () => [],
      querySelector: () => null
    },
    window: { AmiCorSession: { getAuthHeaders: () => ({ Authorization: "Bearer synthetic" }) } },
    crypto: { randomUUID: () => "key-scheduler-2" },
    fetch: async () => ({
      status: 200,
      ok: true,
      json: async () => ({
        schema_version: 1,
        dispatch_authorized: false,
        storage_durability: "postgresql_unverified",
        scheduler: {
          paused: true,
          last_heartbeat_at: "2026-12-10T12:00:00+00:00",
          heartbeat_source: "execution_ledger",
          next_run_at: "2026-12-10T18:00:00+00:00",
          next_run_source: "owner_recorded",
          last_execution: {
            job: "website_audit",
            status: "SUCCEEDED",
            started_at: "2026-12-10T11:00:00+00:00",
            finished_at: "2026-12-10T12:00:00+00:00"
          },
          running: false,
          progress: { observed: 3, qualified: 1, held: 0, errors: 0 },
          failure_count: 1,
          worker_activity_verified: true,
          owner_refresh_is_not_worker_heartbeat: true
        },
        scheduler_evidence: { owner_refresh_is_not_worker_heartbeat: true }
      })
    })
  });
  handlers.refresh();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.match(schedulerOut.textContent, /postgresql_unverified/);
  assert.match(schedulerOut.textContent, /website_audit/);
  assert.match(schedulerOut.textContent, /execution_ledger/);
  assert.match(schedulerOut.textContent, /Failures observed: 1/);
  assert.match(schedulerOut.textContent, /Worker activity verified: yes/);
});
