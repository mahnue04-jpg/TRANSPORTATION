// Separate machine-only aggregate endpoint. No customer contact information.
const respond=(status,data)=>new Response(JSON.stringify(data),{status,headers:{
  "content-type":"application/json; charset=utf-8","cache-control":"private, no-store",
  "x-content-type-options":"nosniff","referrer-policy":"no-referrer",
  "content-security-policy":"default-src 'none'"
}});
const allowed=new Set(["Nova Operations Agent","Autonomous Operations Agent","Nova Growth Agent","Work & Revenue","AMICOR Nova Work & Revenue","VoiceLedger Pro","CFSS Budget Co-Pilot","Business Services","Ask Nova","Nova Creative Studio","Nova Casting & Auditions","Nova Snap","Nova Today","AMICOR Health","AMICOR Delivery","Lifesaver AI Care Cloud","Home Hub","AMICOR Farm App","Partnership","Other","AMICOR Nova Today","AMICOR Nova Create","AMICOR Deliver"]);
const validSecret=v=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
async function authorized(request,env){
  if(!validSecret(env.NOVA_COMMERCIAL_LEAD_READ_SECRET))return false;
  const h=request.headers.get("Authorization")||"";
  const supplied=h.startsWith("Bearer ")?h.slice(7):"";
  if(!validSecret(supplied))return false;
  // Verify a fixed-length MAC instead of comparing plaintext credentials.
  const enc=new TextEncoder();
  const key=await crypto.subtle.importKey("raw",enc.encode(env.NOVA_COMMERCIAL_LEAD_READ_SECRET),{name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
  const challenge=enc.encode("nova-commercial-lead-summary-v1");
  const candidate=await crypto.subtle.importKey("raw",enc.encode(supplied),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
  return crypto.subtle.verify("HMAC",key,await crypto.subtle.sign("HMAC",candidate,challenge),challenge);
}
export async function handleSummary({request,env}, staging=false){
  const enabled=staging?env.NOVA_COMMERCIAL_STAGING_READ_ENABLED:env.NOVA_COMMERCIAL_LEAD_READ_ENABLED;
  const secret=staging?env.NOVA_COMMERCIAL_STAGING_READ_SECRET:env.NOVA_COMMERCIAL_LEAD_READ_SECRET;
  if(staging&&secret===env.NOVA_COMMERCIAL_LEAD_READ_SECRET)return respond(503,{ok:false,error:"credential_isolation_required"});
  if(request.method!=="GET")return respond(405,{ok:false,error:"method_not_allowed"});
  if(enabled!=="true"||!validSecret(secret))return respond(503,{ok:false,error:"not_configured"});
  try{
    if(!await authorized(request,{NOVA_COMMERCIAL_LEAD_READ_SECRET:secret}))return respond(403,{ok:false,error:"access_denied"});
    if(new URL(request.url).search)return respond(400,{ok:false,error:"query_not_supported"});
    if(env.NOVA_COMMERCIAL_LEAD_DATA_MODE!==(staging?"staging":"live"))return respond(503,{ok:false,error:"data_mode_not_configured"});
    // Staging never falls back to the production binding.
    const store=staging?env.NOVA_COMMERCIAL_STAGING_LEADS:env.AMICOR_LEADS;
    if(!store)return respond(503,{ok:false,error:"lead_store_unavailable"});
    let cursor,complete=false;
    const names=new Set();
    for(let i=0;i<5;i++){
      const opts={prefix:"lead:",limit:1000};
      if(cursor)opts.cursor=cursor;
      const page=await store.list(opts);
      if(!Array.isArray(page.keys)||page.keys.length>1000)throw new Error("invalid page");
      for(const k of page.keys)if(typeof k.name==="string"&&k.name.startsWith("lead:"))names.add(k.name);
      if(page.list_complete===true){complete=true;break;}
      if(typeof page.cursor!=="string"||!page.cursor||page.cursor===cursor)break;
      cursor=page.cursor;
    }
    const selected=[...names].sort().reverse().slice(0,100);
    const counts=Object.create(null);
    let unreadable=0,consented=0;
    for(let i=0;i<selected.length;i+=10){
      const batch=await Promise.all(selected.slice(i,i+10).map(async k=>{
        try{return await store.get(k,{type:"json"});}catch{return null;}
      }));
      for(const value of batch){
        if(!value||typeof value!=="object"||Array.isArray(value)){unreadable++;continue;}
        if(value.consent!==true)continue;
        consented++;
        const product=allowed.has(value.product)?value.product:"unclassified";
        counts[product]=(counts[product]||0)+1;
      }
    }
    return respond(200,{ok:true,source:"AMICOR_LEADS",mode:staging?"staging_machine_aggregate":"machine_authenticated_aggregate",
      listed_keys:names.size,selected_keys:selected.length,unreadable_records:unreadable,
      consented_inquiry_records:consented,product_counts:counts,
      coverage_complete:complete&&names.size<=100&&unreadable===0,
      unique_buyers_verified:false,payment_verified:false,external_actions_authorized:false});
  }catch{return respond(503,{ok:false,error:"lead_store_unavailable"});}
}

export async function onRequest(context){return handleSummary(context,false);}
