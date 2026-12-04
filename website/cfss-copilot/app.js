(function(){
"use strict";
var form=document.getElementById("budgetForm");
var el=function(id){return document.getElementById(id);};
var current=null;
var exampleActive=false;
var appliedAuthorization=null;
var money=function(n){return new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",minimumFractionDigits:2,maximumFractionDigits:2}).format(n);};
var round=function(n){return Math.round((n+Number.EPSILON)*100)/100;};
var read=function(id,mandatory){var f=el(id),str=f.value.trim();if(!str){if(mandatory)throw new Error("Enter "+f.closest("label").textContent.trim().replace(/\s+/g," ")+".");return null;}var v=Number(str);if(!Number.isFinite(v)||v<Number(f.min||0)||(f.max&&v>Number(f.max))||(f.step==="1"&&!Number.isInteger(v)))throw new Error("Check the value for "+f.closest("label").textContent.trim().replace(/\s+/g," ")+".");return v;};
var s=function(id,value){el(id).textContent=value;};
function calculate(values){
 var monthsLeft=values.months-values.elapsed;
 if(monthsLeft<0)throw new Error("Elapsed months cannot exceed plan months.");
 var baselineWages=values.wage*values.hours*52/12;
 var employer=baselineWages*values.burden/100;
 var monthly=baselineWages+employer+values.other;
 var future=monthly*monthsLeft+values.onetime;
 var projected=values.spent+future;
 var variance=values.budget-projected;
 // This is a budgeting comparison, NOT a CFSS authorization or a promise
 // that service units and worker hours have been approved.
 var leftoverForWages=values.budget-values.spent-values.onetime-values.other*monthsLeft;
 var hourlyCost=values.wage*(1+values.burden/100);
 var maxHours=null;
 if(monthsLeft>0&&hourlyCost>0){
   maxHours=Math.max(0,Math.min(168,Math.floor(Math.max(0,leftoverForWages)/(hourlyCost*(52/12)*monthsLeft)*4)/4));
 }
 var monthlyEntries=Array.isArray(values.fmsMonths)?values.fmsMonths:[];
 var recordedCount=0,recordedTotal=0,unexpectedCount=0;
 for(var m=0;m<monthlyEntries.length;m++){
  if(monthlyEntries[m]!==null&&monthlyEntries[m]!==undefined){
   if(m>=values.elapsed)unexpectedCount++;
   else{recordedCount++;recordedTotal+=monthlyEntries[m];}
  }
 }
 var allExpectedReported=values.elapsed>0&&recordedCount===values.elapsed&&unexpectedCount===0;
 var fmsDiff=allExpectedReported?Math.round((recordedTotal-values.spent)*100)/100:null;
 var fmsReconciliation={count:recordedCount,expected:values.elapsed,total:recordedTotal,unexpected:unexpectedCount,complete:allExpectedReported,difference:fmsDiff};
 var alternative=null;
 if(values.altWage!==null||values.altHours!==null){
   var altWage=values.altWage===null?values.wage:values.altWage;
   var altHours=values.altHours===null?values.hours:values.altHours;
   var altMonthly=altWage*altHours*52/12*(1+values.burden/100)+values.other;
   var altProjected=values.spent+altMonthly*monthsLeft+values.onetime;
   alternative={monthly:altMonthly,projected:altProjected,difference:altProjected-projected,variance:values.budget-altProjected};
 }
 return {monthsLeft:monthsLeft,wages:baselineWages,employer:employer,monthly:monthly,future:future,projected:projected,variance:variance,remaining:values.budget-values.spent,average:values.budget/values.months,maxHours:maxHours,alternative:alternative,fmsReconciliation:fmsReconciliation};
}
function collect(){
 var v={budget:read("budget",true),months:read("months",true),elapsed:read("elapsed",true),spent:read("spent",true),wage:read("wage",true),hours:read("hours",true),burden:read("burden",true),other:read("other",true),onetime:read("onetime",true),altWage:read("altWage",false),altHours:read("altHours",false)};
 v.fmsMonths=Array.from({length:12},function(_,idx){return read("fms"+(idx+1),false);});
 if(v.elapsed>v.months)throw new Error("Elapsed months cannot exceed plan months.");
 // Allow actual FMS spending above the entered authorization so the app
 // displays an overspending warning instead of refusing to calculate.
 return v;
}
function report(v,r){
 current={v:v,r:r};
 var localizedPanel=el("cfssLocalizedPanel");if(localizedPanel&&localizedPanel.clearLocalizedBudget)localizedPanel.clearLocalizedBudget();
 if(el("budgetAssistantAnswer"))s("budgetAssistantAnswer","Select a topic to explain your current calculation.");
 el("error").textContent="";
 el("results").hidden=false;
 el("demoTag").hidden=!exampleActive;
 s("rBudget",money(v.budget));
 s("rRemaining",money(r.remaining));
 s("rProjected",money(r.projected));
 s("rVariance",money(r.variance));
 s("rMaxHours",r.maxHours===null?"Not estimated":r.maxHours.toLocaleString("en-US",{maximumFractionDigits:2})+" hrs/week");
 var rec=r.fmsReconciliation,recText="";
 if(rec.expected===0)recText="No completed plan months entered. Monthly FMS reconciliation is not needed yet.";
 else if(rec.unexpected>0)recText="Monthly report figures were entered for months after the elapsed plan period. Check the month positions; no reconciliation is confirmed.";
 else if(!rec.complete)recText="FMS report comparison incomplete: "+rec.count+" of "+rec.expected+" elapsed months entered. Blank months are treated as unknown, not as $0.";
 else if(Math.abs(rec.difference)<=0.01)recText="FMS monthly amounts match the entered spent-to-date total ("+money(rec.total)+") to the nearest cent. Confirm against the original FMS statement.";
 else recText="FMS reconciliation difference: monthly entries total "+money(rec.total)+", versus entered spent-to-date "+money(v.spent)+" (difference "+money(rec.difference)+"). Review the FMS reports before using this forecast.";
 el("fmsReconcile").textContent=recText;
 s("rVarianceLabel",r.variance<0?"Estimated amount over entered budget":"Estimated amount left after forecast");
 el("varianceTile").className="metric "+(r.variance<0?"red":"green");
 s("rMonths",String(r.monthsLeft));
 s("rAverage",money(r.average));
 s("rWages",money(r.wages));
 s("rEmployer",money(r.employer));
 s("rOther",money(v.other));
 s("rMonthly",money(r.monthly));
 s("rOneTime",money(v.onetime));
 s("rFuture",money(r.future));
 el("comparison").hidden=!r.alternative;
 if(r.alternative){
  s("rAltMonthly",money(r.alternative.monthly));
  s("rAltProjected",money(r.alternative.projected));
  s("rAltDifference",(r.alternative.difference>=0?"+":"")+money(r.alternative.difference));
  s("rAltVariance",money(r.alternative.variance));
 }
 var summary;
 if(r.monthsLeft===0&&v.onetime>0){summary="No months remain, but one-time future purchases are entered. Confirm timing and authorization with your FMS and consultation services provider.";}
 else if(r.variance<0){summary="This scenario projects spending above the amount you entered by "+money(-r.variance)+". Review the budget and options with your FMS and consultation services provider before committing funds.";}
 else {summary="Based on these assumptions, estimated spending would leave "+money(r.variance)+" unallocated. This is not confirmation that funds or purchases are available or approved.";}
 if(r.remaining<0)summary="FMS-reported spending already exceeds the entered authorization by "+money(-r.remaining)+". Review official FMS records and contact the consultation services provider immediately; this estimate cannot authorize additional spending.";
 else if(r.maxHours!==null&&v.hours>r.maxHours&&r.monthsLeft>0)summary+=" The illustrative weekly-hour upper bound at these entered costs is "+r.maxHours+" hours; this is NOT your authorized service-hours limit. Confirm any schedule change with your FMS and consultation services provider.";
 el("interpretation").textContent=summary;
 // Local planning insights use the exact same calculated scenario; no external AI.
 var insights=[];
 if(r.remaining<0)insights.push("Reported spending already exceeds the entered budget by "+money(-r.remaining)+".");
 if(r.variance<0)insights.push("Projected shortfall: "+money(-r.variance)+". Review the assumptions with your FMS and consultation services provider.");
 else insights.push("Projected unallocated amount: "+money(r.variance)+". This is not permission to spend.");
 if(r.monthsLeft>0){
   insights.push("Estimated recurring monthly cost: "+money(r.monthly)+". One-time purchases are excluded from this monthly figure.");
   if(r.remaining>=0&&r.monthly>0){
     var recurringFunds=Math.max(0,r.remaining-v.onetime);
     var covered=Math.min(r.monthsLeft,Math.floor(recurringFunds/r.monthly));
     insights.push("At the entered assumptions, the remaining budget after planned one-time purchases covers "+covered+" full recurring-cost months out of "+r.monthsLeft+". Timing of actual expenses may differ.");
   }
 }
 if(r.alternative)insights.push("Alternative scenario changes projected costs by "+money(r.alternative.difference)+". Its projected budget difference is "+money(r.alternative.variance)+".");
 if(rec.unexpected>0||(!rec.complete&&rec.expected>0))insights.push("FMS reconciliation is incomplete or contains misplaced month entries; verify source reports.");
 else if(rec.complete&&Math.abs(rec.difference)>0.01)insights.push("FMS totals differ from entered spending by "+money(rec.difference)+"; verify the source figures.");
 var local=el("localBudgetInsights");
 if(!local){
   local=document.createElement("div");local.id="localBudgetInsights";local.className="summary";local.setAttribute("role","status");
   el("interpretation").insertAdjacentElement("afterend",local);
 }
 local.textContent="Budget planning assistant (fictional evaluation): "+insights.join(" ")+" Estimates only; not service or purchase authorization.";

 el("status").textContent="Calculated from the values entered in this browser. Nothing was submitted to AMICOR or DHS.";
 var note=el("authForecast");
 if(note){
  var applied=appliedAuthorization;
  var monthsMatch=applied&&Number(el("months").value)===applied.months&&Number(el("elapsed").value)===applied.elapsed;
  if(monthsMatch){
   note.hidden=false;
   note.textContent="Authorization start "+applied.start+", end "+applied.end+", as-of "+applied.asOf+". Months left: "+r.monthsLeft+". This forecast uses whole months through the entered end date and is not an official authorization balance.";
  }else{note.hidden=true;note.textContent="";}
 }
}

 // Optional daily schedule worksheet: apply only on explicit confirmation.
 var schedule=document.createElement("fieldset");
 schedule.className="section";
 var legend=document.createElement("legend");legend.textContent="Optional: daily staffing schedule simulator";schedule.appendChild(legend);
 var hint=document.createElement("p");hint.className="help";hint.textContent="Fictional planning only. Enter total worker-hours per day (one illustrative schedule). This does not establish approved service hours, overtime rules or worker availability.";schedule.appendChild(hint);
 var days=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
 var grid=document.createElement("div");grid.className="fieldgrid";schedule.appendChild(grid);
 var inputs=days.map(function(day,i){
   var label=document.createElement("label");label.textContent=day+" worker-hours";
   var input=document.createElement("input");input.id="scheduleDay"+i;input.type="number";input.min="0";input.max="24";input.step="0.25";input.value="0";
   label.appendChild(input);grid.appendChild(label);return input;
 });
 var actions=document.createElement("div");actions.className="actions";schedule.appendChild(actions);
 var apply=document.createElement("button");apply.type="button";apply.textContent="Apply weekly schedule to forecast";actions.appendChild(apply);
 var result=document.createElement("p");result.className="summary";result.setAttribute("role","status");schedule.appendChild(result);
 function scheduleTotal(){
   var total=0;
   inputs.forEach(function(input){var n=Number(input.value);if(input.value.trim()===""||!Number.isFinite(n)||n<0||n>24||!Number.isInteger(n*4))throw Error("Enter 0 to 24 hours per day in quarter-hour increments.");total+=n;});
   return total;
 }
 function updateSchedule(){try{result.textContent="Draft schedule: "+scheduleTotal()+" worker-hours per week. Apply to update the budget forecast.";}catch(e){result.textContent=e.message;}}
 inputs.forEach(function(input){input.addEventListener("input",function(e){e.stopPropagation();updateSchedule();});});
 apply.addEventListener("click",function(){
   try{el("hours").value=String(scheduleTotal());form.dispatchEvent(new Event("input"));form.requestSubmit();updateSchedule();}
   catch(e){result.textContent=e.message;}
 });
 el("reset").addEventListener("click",function(){inputs.forEach(function(input){input.value="0";});updateSchedule();});
 form.insertBefore(schedule,el("error"));updateSchedule();

form.addEventListener("submit",function(event){
 event.preventDefault();
 try{
  var v=collect(),r=calculate(v);report(v,r);
  // Bring the result into view on narrow screens and provide focus for
  // keyboard/screen-reader users after the explicit Calculate action.
  var target=el("resultTitle");
  if(target&&typeof target.focus==="function")target.focus({preventScroll:true});
  if(target&&typeof target.scrollIntoView==="function"){
   var reduced=typeof window.matchMedia==="function"&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
   target.scrollIntoView({behavior:reduced?"auto":"smooth",block:"start"});
  }
 }
 catch(error){el("error").textContent=error.message;el("results").hidden=true;current=null;}
});
form.addEventListener("input",function(event){
 var id=event&&event.target&&event.target.id;
 if(id==="months"||id==="elapsed"||id==="authStart"||id==="authEnd"||id==="authAsOf")appliedAuthorization=null;
 if(current){current=null;el("results").hidden=true;el("status").textContent="Values changed. Recalculate to update the outlook.";}
 el("error").textContent="";
 exampleActive=false;
});
el("example").addEventListener("click",function(){
 var sample={budget:48000,months:12,elapsed:3,spent:9500,wage:20,hours:30,burden:17,other:200,onetime:450,altWage:22,altHours:28,fms1:3200,fms2:3100,fms3:3200};
 // Clear any previous monthly report inputs so the fictional illustration
 // cannot accidentally reuse real/previous values from the form.
 for(var n=1;n<=12;n++)el("fms"+n).value="";
 Object.keys(sample).forEach(function(k){el(k).value=sample[k];});
 exampleActive=true;
 form.requestSubmit();
});
el("reset").addEventListener("click",function(){
 // The reset button ID shadows the native form.reset method in real browsers.
 if(typeof form.reset==="function")form.reset();else HTMLFormElement.prototype.reset.call(form);
 Array.from({length:12},function(_,idx){el("fms"+(idx+1)).value="";});el("budget").value="";el("wage").value="";el("hours").value="";el("burden").value="";el("results").hidden=true;el("error").textContent="";el("status").textContent="Form reset. Enter an authorized budget and planned costs to begin.";current=null;exampleActive=false;appliedAuthorization=null;
 var authErr=el("authDateError");if(authErr)authErr.textContent="";
 var splitErr=el("expenseSplitError");if(splitErr)splitErr.textContent="";
 var forecast=el("authForecast");if(forecast){forecast.hidden=true;forecast.textContent="";}
});
var assistantButton=el("budgetAssistantAsk");
if(assistantButton)assistantButton.addEventListener("click",function(){
 if(!current)return;
 var r=current.r,v=current.v,topic=el("budgetAssistantTopic").value,answer;
 if(topic==="outlook")answer="Entered budget "+money(v.budget)+", projected total spending "+money(r.projected)+". "+(r.variance<0?"Projected shortfall "+money(-r.variance):"Projected unallocated amount "+money(r.variance))+".";
 else if(topic==="cost")answer="Estimated monthly cost "+money(r.monthly)+", over "+r.monthsLeft+" remaining months, plus "+money(v.onetime)+" one-time costs, gives "+money(r.future)+" estimated future costs.";
 else if(topic==="comparison")answer=r.alternative?"Scenario B projects "+money(r.alternative.projected)+" total spending, "+money(Math.abs(r.alternative.difference))+(r.alternative.difference<0?" less than":r.alternative.difference>0?" more than":" difference from")+" scenario A.":"Enter an alternative wage or hours and recalculate to compare.";
 else if(topic==="reconcile")answer=el("fmsReconcile").textContent;
 else if(topic==="hours")answer=r.maxHours===null?"No weekly-hour estimate is available for these inputs.":"Illustrative budget-based weekly hours: "+r.maxHours+". This is not an authorized schedule or a recommendation to reduce services.";
 else answer="Choose a supported topic.";
 s("budgetAssistantAnswer",answer+" Fictional planning estimate only. Confirm actual authorization, wages, expenses and schedules with your FMS and consultation services provider.");
});
el("print").addEventListener("click",function(){if(current)window.print();});
function fileDownload(filename,contents,contentType){
 var blob=new Blob([contents],{type:contentType});
 var url=URL.createObjectURL(blob),link=document.createElement("a");
 link.href=url;link.download=filename;document.body.appendChild(link);link.click();link.remove();
 setTimeout(function(){URL.revokeObjectURL(url);},1000);
}
var fields=["budget","months","elapsed","spent","wage","hours","burden","other","onetime","altWage","altHours"];
function planSnapshot(){
 if(!current)throw Error("Calculate a fictional plan first.");
 var data={kind:"amicor-cfss-plan",version:1,savedAt:new Date().toISOString(),fictionalExample:exampleActive,fields:{}};
 fields.forEach(function(id){data.fields[id]=current.v[id];});
 for(var j=1;j<=12;j++)data.fields["fms"+j]=current.v.fmsMonths[j-1];
 return data;
}
el("savePlan").addEventListener("click",function(){
 if(!current)return;
 fileDownload("cfss-private-budget-plan.json",JSON.stringify(planSnapshot(),null,2),"application/json;charset=utf-8");
});
function restorePlanData(data){
  if(!data||data.kind!=="amicor-cfss-plan"||data.version!==1||!data.fields||typeof data.fields!=="object")throw Error("This is not a supported CFSS plan file.");
  var parsed={},idlist=fields.concat(Array.from({length:12},function(_,i){return "fms"+(i+1);}));
  idlist.forEach(function(id){
   var val=data.fields[id],optional=id==="altWage"||id==="altHours"||id.slice(0,3)==="fms";
   if(val===null&&optional){parsed[id]="";return;}
   var input=el(id);
   if(typeof val!=="number"||!Number.isFinite(val)||val<Number(input.min||0)||(input.max&&val>Number(input.max))||(input.step==="1"&&!Number.isInteger(val)))throw Error("Saved file contains an invalid "+id+" amount.");
   parsed[id]=String(val);
  });
  if(Number(parsed.elapsed)>Number(parsed.months))throw Error("Elapsed months exceed the plan period.");
  // All values were validated above; restore them together only after the
  // entire file has passed validation, leaving previous inputs unchanged on errors.
  idlist.forEach(function(id){el(id).value=parsed[id];});
  exampleActive=data.fictionalExample===true;
  form.requestSubmit();
  if(current)el("status").textContent="Saved planning figures restored locally from your selected file; check them against your current FMS reports.";
}
el("restoreBtn").addEventListener("click",function(){el("restoreFile").click();});
el("restoreFile").addEventListener("change",async function(){
 var f=this.files&&this.files[0];if(!f)return;
 try{
  if(f.size>50000)throw Error("Saved plan file is too large.");
  restorePlanData(JSON.parse(await f.text()));
 }catch(err){el("error").textContent="Could not restore plan: "+err.message;}
 finally{this.value="";}
});

 // Password-protected exported copy; existing plaintext exports are unchanged.
 
 // Fictional session profiles deliberately never persist to browser storage.
 
 // Fictional receipt worksheet. No upload, persistent storage, or automatic FMS adjustment.
 var receiptRows=[];
 function mountReceiptReview(){
  var panel=el("cfssReceiptPanel");
  if(!panel||!panel.querySelector)return;
  var text=el("cfssReceiptText"),date=el("cfssReceiptDate"),amount=el("cfssReceiptAmount"),status=el("cfssReceiptStatus"),list=el("cfssReceiptList");

  var photo=el("cfssReceiptPhoto"),scan=el("cfssReceiptPhotoScan"),photoStatus=el("cfssReceiptPhotoStatus"),photoGeneration=0;
  function clearPhoto(){
   photoGeneration++;photo.value="";scan.disabled=false;
   photoStatus.textContent="Select a fictional receipt photograph or enter invented text manually.";
  }
  photo.addEventListener("change",function(){
   photoGeneration++;scan.disabled=false;photoStatus.textContent="Photograph selected. Recognition has not started.";
  });
  scan.addEventListener("click",async function(){
   if(typeof window.TextDetector!=="function"||typeof window.createImageBitmap!=="function"){
    photoStatus.textContent="Photo recognition is unavailable in this browser. Use invented receipt text or manual entry.";return;
   }
   var f=photo.files&&photo.files[0];
   if(!f||!["image/jpeg","image/png"].includes(f.type)||f.size>8*1024*1024){photoStatus.textContent="Choose a fictional JPEG or PNG receipt up to 8 MB.";return;}
   var generation=++photoGeneration,bitmap;
   scan.disabled=true;photoStatus.textContent="Recognizing fictional receipt using the browser text detector…";
   try{
    bitmap=await createImageBitmap(f);
    if(bitmap.width*bitmap.height>24000000)throw Error("Image dimensions too large");
    var blocks=await new window.TextDetector().detect(bitmap);
    if(generation!==photoGeneration)return;
    var recognized=blocks.map(function(b){return String(b.rawValue||"");}).join("\n").trim();
    if(!recognized||recognized.length>4000){photoStatus.textContent="No usable text found. Enter invented receipt details manually.";return;}
    if(text.value&&!window.confirm("Replace the existing fictional receipt text?")){photoStatus.textContent="Recognition canceled; previous text retained.";return;}
    text.value=recognized;amount.value="";
    photoStatus.textContent="Review the extracted text, then find the labeled total. No receipt or budget change has been recorded.";
   }catch(err){if(generation===photoGeneration)photoStatus.textContent="Recognition failed. Try a smaller clear fictional receipt or enter text manually.";}
   finally{if(bitmap)bitmap.close();if(generation===photoGeneration){scan.disabled=false;photo.value="";}}
  });

  function renderReceipts(){
   list.replaceChildren();
   receiptRows.forEach(function(row,i){
    var item=document.createElement("li");
    item.textContent=row.date+" — "+money(row.cents/100)+" — fictional receipt, not FMS verified";
    var button=document.createElement("button");button.type="button";button.className="secondary";button.textContent="Remove receipt "+(i+1);
    button.addEventListener("click",function(){if(!window.confirm("Remove this fictional receipt from the comparison worksheet?"))return;receiptRows.splice(i,1);renderReceipts();});
    item.appendChild(button);list.appendChild(item);
   });
   var total=receiptRows.reduce(function(sum,row){return sum+row.cents;},0);
   status.textContent=receiptRows.length+" fictional receipt(s), comparison total "+money(total/100)+". No budget or FMS figures have been changed.";
  }
  el("cfssReceiptExtract").addEventListener("click",function(){
   var matches=new Set();
   text.value.split(/\r?\n/).forEach(function(line){
    var match=line.trim().match(/^(?:GRAND TOTAL|TOTAL PAID|AMOUNT PAID|TOTAL)\s*:?\s*\$?\s*([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{2}))\s*$/i);
    if(match){var cents=Math.round(Number(match[1].replace(/,/g,""))*100);if(Number.isSafeInteger(cents)&&cents>0&&cents<=100000000)matches.add(cents);}
   });
   amount.value="";
   if(matches.size!==1){status.textContent="No unique explicitly labeled total found. Review the fictional receipt and enter the amount manually.";return;}
   amount.value=(Array.from(matches)[0]/100).toFixed(2);
   status.textContent="Possible total extracted. Verify the date and amount before adding to the worksheet.";
  });
  el("cfssReceiptAdd").addEventListener("click",function(){
   var raw=amount.value.trim(),cents=Math.round(Number(raw)*100),day=date.value;
   var d=new Date(day+"T00:00:00Z");
   if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||!Number.isFinite(d.getTime())||d.toISOString().slice(0,10)!==day||! /^\d+(?:\.\d{1,2})?$/.test(raw)||!Number.isSafeInteger(cents)||cents<=0||cents>100000000){status.textContent="Enter a valid fictional receipt date and positive amount up to $1,000,000.";return;}
   if(receiptRows.length>=100){status.textContent="Maximum 100 fictional receipts per profile.";return;}
   if(receiptRows.some(function(row){return row.date===day&&row.cents===cents;})){
    status.textContent="Possible duplicate: a receipt with this date and amount already exists. It was not added. Review the worksheet.";return;
   }
   if(!window.confirm("Add this fictional receipt to the comparison worksheet only? This does not approve a purchase or change FMS spending."))return;
   receiptRows.push({date:day,cents:cents});clearPhoto();text.value="";date.value="";amount.value="";renderReceipts();
  });
  el("reset").addEventListener("click",function(){receiptRows=[];clearPhoto();text.value="";date.value="";amount.value="";renderReceipts();});
  panel.refreshReceipts=function(){clearPhoto();text.value="";date.value="";amount.value="";renderReceipts();};
  renderReceipts();
 }
 mountReceiptReview();


 function mountLocalSpeech(){
  var panel=el("cfssSpeechPanel");
  if(!panel||!panel.querySelector)return;
  var language=el("cfssSpeechLanguage"),words=el("cfssSpeechText"),start=el("cfssSpeechStart"),finish=el("cfssSpeechFinish"),status=el("cfssSpeechStatus"),recognizer=null,generation=0,busy=false,base="",speechFailed=false;
  function cancelPlayback(){if(window.speechSynthesis)window.speechSynthesis.cancel();}
  function idle(){busy=false;recognizer=null;start.disabled=false;finish.disabled=true;language.disabled=false;words.readOnly=false;}
  function clear(){
   generation++;
   if(recognizer)try{recognizer.abort();}catch(_){}
   idle();cancelPlayback();words.value="";
   status.textContent="Practice text cleared. No budget figures changed.";
  }
  language.addEventListener("change",function(){
   cancelPlayback();words.lang=language.value;words.dir=language.value==="ar-SA"?"rtl":"ltr";
   status.textContent="Speech language selected. Local voice availability depends on this device.";
  });
  start.addEventListener("click",async function(){
   if(busy)return;
   var Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
   if(!Speech||typeof Speech.available!=="function"||!("processLocally" in Speech.prototype)){
    status.textContent="On-device speech recognition cannot be verified in this browser. Type invented practice text instead. No cloud fallback.";return;
   }
   var locale=language.value,ticket=++generation;
   busy=true;language.disabled=true;start.disabled=true;words.readOnly=true;
   status.textContent="Checking installed on-device speech language…";
   try{
    var available=await Speech.available({langs:[locale],processLocally:true});
    if(ticket!==generation)return;
    if(available!=="available"){idle();status.textContent="The selected local speech language is not installed or available. Type invented text instead.";return;}
    var session=new Speech();
    session.processLocally=true;
    if(session.processLocally!==true)throw Error("Local processing not confirmed");
    session.lang=locale;session.continuous=true;session.interimResults=true;session.maxAlternatives=1;
    recognizer=session;base=words.value.trim();speechFailed=false;
    session.onstart=function(){if(ticket!==generation)return;finish.disabled=false;status.textContent="Listening locally. Keep speaking, then select Finish speaking. No financial calculations are performed.";};
    session.onresult=function(event){
     if(ticket!==generation)return;
     var parts=[];
     for(var i=0;i<event.results.length;i++){var item=event.results[i];if(item&&item[0]&&item[0].transcript)parts.push(item[0].transcript);}
     words.value=[base,parts.join(" ")].filter(Boolean).join(" ").slice(0,2000);
    };
    session.onerror=function(){if(ticket!==generation)return;speechFailed=true;status.textContent="Local speech recognition stopped. Review existing text or type manually. No cloud fallback.";};
    session.onend=function(){if(ticket!==generation)return;idle();if(!speechFailed)status.textContent="Recording ended. Review the fictional transcript. No financial fields were changed.";};
    session.start();
   }catch(err){if(ticket===generation){idle();status.textContent="Local recognition could not start. Type invented practice text manually.";}}
  });
  finish.addEventListener("click",function(){if(!recognizer)return;finish.disabled=true;try{recognizer.stop();}catch(_){clear();}});
  el("cfssSpeechRead").addEventListener("click",function(){
   if(busy||!words.value.trim()){status.textContent="Finish recording and review fictional practice text before playback.";return;}
   if(!window.speechSynthesis||!window.SpeechSynthesisUtterance){status.textContent="Local speech playback is unavailable.";return;}
   var locale=language.value,baseCode=locale.split("-")[0].toLowerCase(),voices=window.speechSynthesis.getVoices();
   var voice=voices.find(function(v){return v.localService===true&&v.lang.toLowerCase()===locale.toLowerCase();})||voices.find(function(v){return v.localService===true&&v.lang.toLowerCase().split("-")[0]===baseCode;});
   if(!voice){status.textContent="No local voice for the selected language. No English or cloud fallback was used.";return;}
   cancelPlayback();
   var utterance=new SpeechSynthesisUtterance(words.value.trim());
   utterance.lang=voice.lang;utterance.voice=voice;
   var ticket=generation;
   utterance.onend=function(){if(ticket===generation)status.textContent="Playback finished.";};
   utterance.onerror=function(){if(ticket===generation)status.textContent="Local playback stopped or unavailable.";};
   status.textContent="Reading reviewed fictional text using a local voice.";
   window.speechSynthesis.speak(utterance);
  });
  el("cfssSpeechStop").addEventListener("click",function(){cancelPlayback();status.textContent="Playback stopped.";});
  el("cfssSpeechClear").addEventListener("click",clear);
  el("reset").addEventListener("click",clear);
  window.addEventListener("pagehide",clear);
 }
 mountLocalSpeech();

 var budgetLanguageCopy={"en-US":["Budget topic","Calculate answer","Read answer aloud","Entered budget","Remaining entered budget","Estimated monthly cost","Projected total spending","Estimated budget difference (negative means shortfall)","Estimated future costs","Fictional planning estimate only. Not service or purchase authorization. Confirm official figures with your FMS and consultation services provider."],"so-SO":["Mawduuca miisaaniyadda","Xisaabi jawaabta","Kor u akhri jawaabta","Miisaaniyadda la geliyey","Inta ka hartay miisaaniyadda la geliyey","Kharashka bishii ee la qiyaasay","Wadarta kharashka la saadaaliyey","Farqiga miisaaniyadda ee la qiyaasay (tiro taban waa nusqaan)","Kharashaadka mustaqbalka ee la qiyaasay","Qiyaas qorshe oo mala-awaal ah oo keliya. Ma aha oggolaansho adeeg ama iibsi. Xaqiiji tirooyinka rasmiga ah bixiyeyaasha FMS iyo adeegyada la-talinta."],"ar-SA":["موضوع الميزانية","احسب الإجابة","اقرأ الإجابة بصوت عالٍ","الميزانية المدخلة","المتبقي من الميزانية المدخلة","التكلفة الشهرية المقدرة","إجمالي الإنفاق المتوقع","فرق الميزانية المقدر (القيمة السالبة تعني عجزاً)","التكاليف المستقبلية المقدرة","تقدير تخطيط افتراضي فقط. ليس تصريحاً بالخدمات أو المشتريات. تحقق من الأرقام الرسمية مع مقدمي خدمات FMS والاستشارات."],"fr-FR":["Sujet budgétaire","Calculer la réponse","Lire la réponse","Budget saisi","Solde du budget saisi","Coût mensuel estimé","Dépenses totales prévues","Écart budgétaire estimé (négatif : déficit)","Coûts futurs estimés","Estimation de planification fictive uniquement. Aucune autorisation de service ou d'achat. Vérifiez les chiffres officiels auprès de vos prestataires FMS et de consultation."],"es-ES":["Tema presupuestario","Calcular respuesta","Leer respuesta en voz alta","Presupuesto introducido","Saldo del presupuesto introducido","Costo mensual estimado","Gasto total proyectado","Diferencia presupuestaria estimada (negativa: déficit)","Costos futuros estimados","Solo estimación de planificación ficticia. No autoriza servicios ni compras. Confirme las cifras oficiales con sus proveedores de FMS y de consulta."],"pt-BR":["Tema orçamentário","Calcular resposta","Ler resposta em voz alta","Orçamento informado","Saldo do orçamento informado","Custo mensal estimado","Gasto total projetado","Diferença orçamentária estimada (negativa: déficit)","Custos futuros estimados","Apenas estimativa fictícia de planejamento. Não autoriza serviços ou compras. Confirme os valores oficiais com seus prestadores de FMS e de consultoria."],"zh-CN":["预算主题","计算答案","朗读答案","输入的预算","输入预算的剩余金额","预计月度费用","预计总支出","预计预算差额（负值表示短缺）","预计未来费用","仅为虚构的规划估算，不构成服务或购买授权。请向 FMS 和咨询服务提供方核实正式数据。"],"de-DE":["Budgetthema","Antwort berechnen","Antwort vorlesen","Eingegebenes Budget","Verbleibendes eingegebenes Budget","Geschätzte Monatskosten","Voraussichtliche Gesamtausgaben","Geschätzte Budgetdifferenz (negativ: Fehlbetrag)","Geschätzte zukünftige Kosten","Nur fiktive Planungsschätzung. Keine Genehmigung von Leistungen oder Käufen. Offizielle Zahlen mit FMS- und Beratungsanbietern prüfen."],"hi-IN":["बजट विषय","उत्तर की गणना करें","उत्तर सुनें","दर्ज बजट","दर्ज बजट की शेष राशि","अनुमानित मासिक लागत","अनुमानित कुल खर्च","अनुमानित बजट अंतर (ऋणात्मक राशि का अर्थ कमी है)","अनुमानित भविष्य की लागत","केवल काल्पनिक योजना का अनुमान। सेवा या खरीद की अनुमति नहीं। आधिकारिक आंकड़ों की पुष्टि FMS और परामर्श सेवा प्रदाताओं से करें।"],"ja-JP":["予算項目","回答を計算","回答を読み上げる","入力済み予算","入力済み予算の残額","推定月額費用","予測総支出","推定予算差額（負の値は不足）","推定将来費用","架空の計画用試算のみ。サービスや購入の承認ではありません。正式な数値はFMSおよび相談サービス提供者に確認してください。"],"it-IT":["Argomento di bilancio","Calcola risposta","Leggi risposta","Budget inserito","Saldo del budget inserito","Costo mensile stimato","Spesa totale prevista","Differenza di budget stimata (negativa: deficit)","Costi futuri stimati","Solo stima di pianificazione fittizia. Non autorizza servizi o acquisti. Verificare i dati ufficiali con i fornitori FMS e di consulenza."],"ru-RU":["Тема бюджета","Рассчитать ответ","Прочитать ответ вслух","Введённый бюджет","Остаток введённого бюджета","Расчётные ежемесячные расходы","Прогноз общих расходов","Расчётная разница бюджета (отрицательная: дефицит)","Расчётные будущие расходы","Только условная плановая оценка. Не является разрешением на услуги или покупки. Подтвердите официальные данные у поставщиков FMS и консультационных услуг."],"el-GR":["Θέμα προϋπολογισμού","Υπολογισμός απάντησης","Ανάγνωση απάντησης","Εισαχθείς προϋπολογισμός","Υπόλοιπο εισαχθέντος προϋπολογισμού","Εκτιμώμενο μηνιαίο κόστος","Προβλεπόμενη συνολική δαπάνη","Εκτιμώμενη διαφορά προϋπολογισμού (αρνητική: έλλειμμα)","Εκτιμώμενες μελλοντικές δαπάνες","Μόνο υποθετική εκτίμηση σχεδιασμού. Δεν αποτελεί έγκριση υπηρεσιών ή αγορών. Επιβεβαιώστε τα επίσημα στοιχεία με τους παρόχους FMS και συμβουλευτικών υπηρεσιών."],"ko-KR":["예산 주제","답변 계산","답변 읽기","입력한 예산","입력한 예산의 잔액","예상 월간 비용","예상 총지출","예상 예산 차액 (음수는 부족액)","예상 향후 비용","가상 계획 추정치일 뿐입니다. 서비스 또는 구매 승인이 아닙니다. 공식 수치는 FMS 및 상담 서비스 제공자에게 확인하십시오."],"tr-TR":["Bütçe konusu","Yanıtı hesapla","Yanıtı sesli oku","Girilen bütçe","Girilen bütçenin kalanı","Tahmini aylık maliyet","Öngörülen toplam harcama","Tahmini bütçe farkı (negatif değer açık demektir)","Tahmini gelecek maliyetleri","Yalnızca kurgusal planlama tahmini. Hizmet veya satın alma onayı değildir. Resmî rakamları FMS ve danışmanlık hizmeti sağlayıcılarıyla doğrulayın."]};

 var budgetQuestionPhrases={"en-US":["What is my entered budget?","How much budget remains?","What is my estimated monthly cost?","What is my projected total spending?","What is my estimated budget difference?","What are my estimated future costs?"],"so-SO":["Waa imisa miisaaniyadda aan geliyey?","Waa imisa miisaaniyadda ii hartay?","Waa imisa kharashka bishii ee la qiyaasay?","Waa imisa wadarta kharashka la saadaaliyey?","Waa imisa farqiga miisaaniyadda ee la qiyaasay?","Waa imisa kharashaadka mustaqbalka ee la qiyaasay?"],"ar-SA":["كم الميزانية المدخلة؟","كم تبقى من الميزانية؟","كم التكلفة الشهرية المقدرة؟","كم إجمالي الإنفاق المتوقع؟","كم فرق الميزانية المقدر؟","كم التكاليف المستقبلية المقدرة؟"],"fr-FR":["Quel est mon budget saisi ?","Quel budget reste-t-il ?","Quel est le coût mensuel estimé ?","Quelles sont les dépenses totales prévues ?","Quel est l'écart budgétaire estimé ?","Quels sont les coûts futurs estimés ?"],"es-ES":["¿Cuál es mi presupuesto introducido?","¿Cuánto presupuesto queda?","¿Cuál es el costo mensual estimado?","¿Cuál es el gasto total proyectado?","¿Cuál es la diferencia presupuestaria estimada?","¿Cuáles son los costos futuros estimados?"],"pt-BR":["Qual é o orçamento informado?","Quanto resta do orçamento?","Qual é o custo mensal estimado?","Qual é o gasto total projetado?","Qual é a diferença orçamentária estimada?","Quais são os custos futuros estimados?"],"zh-CN":["输入的预算是多少？","剩余预算是多少？","预计月度费用是多少？","预计总支出是多少？","预计预算差额是多少？","预计未来费用是多少？"],"de-DE":["Wie hoch ist mein eingegebenes Budget?","Wie viel Budget bleibt übrig?","Wie hoch sind die geschätzten Monatskosten?","Wie hoch sind die voraussichtlichen Gesamtausgaben?","Wie hoch ist die geschätzte Budgetdifferenz?","Wie hoch sind die geschätzten zukünftigen Kosten?"],"hi-IN":["दर्ज बजट कितना है?","कितना बजट शेष है?","अनुमानित मासिक लागत कितनी है?","अनुमानित कुल खर्च कितना है?","अनुमानित बजट अंतर कितना है?","अनुमानित भविष्य की लागत कितनी है?"],"ja-JP":["入力した予算はいくらですか？","残りの予算はいくらですか？","推定月額費用はいくらですか？","予測総支出はいくらですか？","推定予算差額はいくらですか？","推定将来費用はいくらですか？"],"it-IT":["Qual è il budget inserito?","Quanto budget rimane?","Qual è il costo mensile stimato?","Qual è la spesa totale prevista?","Qual è la differenza di budget stimata?","Quali sono i costi futuri stimati?"],"ru-RU":["Каков введённый бюджет?","Сколько бюджета осталось?","Каковы расчётные ежемесячные расходы?","Каков прогноз общих расходов?","Какова расчётная разница бюджета?","Каковы расчётные будущие расходы?"],"el-GR":["Ποιος είναι ο εισαχθείς προϋπολογισμός;","Πόσος προϋπολογισμός απομένει;","Ποιο είναι το εκτιμώμενο μηνιαίο κόστος;","Ποια είναι η προβλεπόμενη συνολική δαπάνη;","Ποια είναι η εκτιμώμενη διαφορά προϋπολογισμού;","Ποιες είναι οι εκτιμώμενες μελλοντικές δαπάνες;"],"ko-KR":["입력한 예산은 얼마인가요?","남은 예산은 얼마인가요?","예상 월간 비용은 얼마인가요?","예상 총지출은 얼마인가요?","예상 예산 차액은 얼마인가요?","예상 향후 비용은 얼마인가요?"],"tr-TR":["Girilen bütçe ne kadar?","Kalan bütçe ne kadar?","Tahmini aylık maliyet ne kadar?","Öngörülen toplam harcama ne kadar?","Tahmini bütçe farkı ne kadar?","Tahmini gelecek maliyetleri ne kadar?"]};
 var budgetQuestionAliases={"en-US":["How much was entered for the budget?","How much do I have left?","How much will it cost per month?","How much will I spend in total?","What is the projected surplus or shortfall?","How much will the remaining plan cost?"],"so-SO":["Immisa ayaa miisaaniyadda lagu qoray?","Immisa ayaa ii hartay?","Immisa ayay bishii ku kacaysaa?","Wadar ahaan immisa ayaan kharash garayn doonaa?","Waa imisa farqiga la saadaaliyey?","Immisa ayuu qorshaha haray ku kacayaa?"],"ar-SA":["ما قيمة الميزانية المدخلة؟","كم بقي لدي؟","كم ستبلغ التكلفة شهريا؟","كم سأنفق إجمالا؟","ما الفائض أو العجز المتوقع؟","كم ستكلف بقية الخطة؟"],"fr-FR":["Quel montant a été saisi pour le budget ?","Combien me reste-t-il ?","Combien cela coûtera-t-il par mois ?","Combien vais-je dépenser au total ?","Quel est le surplus ou déficit prévu ?","Combien coûtera le reste du plan ?"],"es-ES":["¿Qué importe se introdujo como presupuesto?","¿Cuánto me queda?","¿Cuánto costará al mes?","¿Cuánto gastaré en total?","¿Cuál es el superávit o déficit previsto?","¿Cuánto costará el resto del plan?"],"pt-BR":["Qual valor foi informado no orçamento?","Quanto me resta?","Quanto custará por mês?","Quanto gastarei no total?","Qual é o superávit ou déficit previsto?","Quanto custará o restante do plano?"],"zh-CN":["录入了多少预算？","我还剩多少钱？","每个月预计花多少钱？","总共预计花多少钱？","预计结余或缺口是多少？","剩余计划预计花多少钱？"],"de-DE":["Welcher Budgetbetrag wurde eingegeben?","Wie viel habe ich noch übrig?","Wie viel kostet es pro Monat?","Wie viel werde ich insgesamt ausgeben?","Wie hoch ist der erwartete Überschuss oder Fehlbetrag?","Wie viel kostet der restliche Plan?"],"hi-IN":["बजट में कितनी राशि दर्ज की गई है?","मेरे पास कितना बजट बचा है?","हर महीने कितना खर्च होगा?","कुल कितना खर्च होगा?","अनुमानित बचत या कमी कितनी है?","बाकी योजना पर कितना खर्च होगा?"],"ja-JP":["予算としていくら入力しましたか？","あといくら残っていますか？","毎月いくらかかりますか？","合計でいくら使う見込みですか？","予想される余剰または不足はいくらですか？","残りの計画にいくらかかりますか？"],"it-IT":["Quale importo è stato inserito come budget?","Quanto mi rimane?","Quanto costerà al mese?","Quanto spenderò in totale?","Qual è l'avanzo o il deficit previsto?","Quanto costerà il resto del piano?"],"ru-RU":["Какая сумма введена в бюджет?","Сколько у меня осталось?","Сколько это будет стоить в месяц?","Сколько я потрачу всего?","Каков ожидаемый профицит или дефицит?","Сколько будет стоить оставшаяся часть плана?"],"el-GR":["Ποιο ποσό καταχωρίστηκε ως προϋπολογισμός;","Πόσα μου απομένουν;","Πόσο θα κοστίζει κάθε μήνα;","Πόσα θα δαπανήσω συνολικά;","Ποιο είναι το προβλεπόμενο πλεόνασμα ή έλλειμμα;","Πόσο θα κοστίσει το υπόλοιπο σχέδιο;"],"ko-KR":["예산에 얼마를 입력했나요?","얼마나 남았나요?","한 달에 얼마가 들까요?","총 얼마를 지출할 예정인가요?","예상 잉여액 또는 부족액은 얼마인가요?","남은 계획에 얼마가 들까요?"],"tr-TR":["Bütçeye ne kadar girildi?","Ne kadar bütçem kaldı?","Aylık ne kadara mal olacak?","Toplam ne kadar harcayacağım?","Öngörülen fazla veya açık ne kadar?","Planın geri kalanı ne kadara mal olacak?"]};
 function mountLocalizedBudget(){
  var panel=el("cfssLocalizedPanel");
  if(!panel||!panel.querySelector)return;
  var language=el("cfssSpeechLanguage"),topic=el("cfssLocalizedTopic"),answer=el("cfssLocalizedAnswer"),status=el("cfssSpeechStatus"),answerPlan=null,answerLocale=null;
  var question=el("cfssBudgetQuestion"),questionStatus=el("cfssBudgetQuestionStatus");
  function clear(){
   answer.textContent="";answerPlan=null;answerLocale=null;
   question.value="";questionStatus.textContent="";
   if(window.speechSynthesis)window.speechSynthesis.cancel();
  }
  function refresh(){
   var locale=language.value,copy=budgetLanguageCopy[locale];
   if(!copy)return;
   el("cfssLocalizedLabel").textContent=copy[0];
   el("cfssLocalizedCalculate").textContent=copy[1];
   el("cfssLocalizedRead").textContent=copy[2];
   Array.from(topic.options).forEach(function(o,i){o.textContent=copy[i+3];});
   panel.lang=locale;panel.dir=locale==="ar-SA"?"rtl":"ltr";
   question.placeholder=budgetQuestionPhrases[locale][0];
   el("cfssBudgetQuestionExamples").textContent=budgetQuestionPhrases[locale].join(" • ");
   el("cfssBudgetQuestionExamples").dataset.alternatives=JSON.stringify(budgetQuestionAliases[locale]);
   question.title=budgetQuestionAliases[locale].join(" • ");
   clear();
  }
  panel.clearLocalizedBudget=clear;
  language.addEventListener("change",refresh);
  topic.addEventListener("change",clear);
  form.addEventListener("input",clear);
  el("reset").addEventListener("click",clear);
  el("cfssLocalizedCalculate").addEventListener("click",function(){
   clear();
   if(!current)return;
   var i=Number(topic.value),locale=language.value,copy=budgetLanguageCopy[locale],v=current.v,r=current.r;
   if(!copy||!Number.isInteger(i)||i<0||i>5)return;
   var n=[v.budget,r.remaining,r.monthly,r.projected,r.variance,r.future][i];
   answer.textContent=copy[i+3]+": "+new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(n)+". "+copy[9];
   answerPlan=current;answerLocale=locale;
  });

  function normalizeBudgetQuestion(value,locale){
   return String(value).normalize("NFKC").toLocaleLowerCase(locale).replace(/[\p{P}\p{Z}\s]+/gu," ").trim();
  }
  el("cfssBudgetQuestionAsk").addEventListener("click",function(){
   var locale=language.value,copy=budgetLanguageCopy[locale],raw=question.value,q=normalizeBudgetQuestion(raw,locale);
   var matches=budgetQuestionPhrases[locale].map(function(p,i){return [p,budgetQuestionAliases[locale][i],copy[i+3]].some(function(x){return normalizeBudgetQuestion(x,locale)===q;})?i:-1;}).filter(function(i){return i>=0;});
   clear();
   if(!current||matches.length!==1){questionStatus.textContent="Question not recognized or no current calculation. Use a displayed fictional question or select a topic. No budget changes were made.";return;}
   topic.value=String(matches[0]);
   el("cfssLocalizedCalculate").click();
   question.value=raw;
  });
  question.addEventListener("keydown",function(event){if(event.key==="Enter"){event.preventDefault();el("cfssBudgetQuestionAsk").click();}});
  el("cfssLocalizedRead").addEventListener("click",function(){
   if(!current||answerPlan!==current||answerLocale!==language.value||!answer.textContent||language.disabled){status.textContent="Calculate the current fictional answer and finish recording before playback.";return;}
   if(!window.speechSynthesis||!window.SpeechSynthesisUtterance){status.textContent="Local playback unavailable.";return;}
   var locale=answerLocale,base=locale.split("-")[0].toLowerCase(),voices=window.speechSynthesis.getVoices();
   var voice=voices.find(function(v){return v.localService===true&&v.lang.toLowerCase()===locale.toLowerCase();})||voices.find(function(v){return v.localService===true&&v.lang.toLowerCase().split("-")[0]===base;});
   if(!voice){status.textContent="No local voice for the selected answer language. No cloud or English fallback.";return;}
   window.speechSynthesis.cancel();
   var u=new SpeechSynthesisUtterance(answer.textContent);u.lang=voice.lang;u.voice=voice;
   status.textContent="Reading fictional calculated answer using a local voice.";
   u.onend=function(){status.textContent="Playback finished.";};
   u.onerror=function(){status.textContent="Local playback stopped or unavailable.";};
   window.speechSynthesis.speak(u);
  });
  refresh();
 }
 mountLocalizedBudget();


function mountPlanningProfiles(){
  var panel=el("fictionalProfiles");
  if(!panel||!panel.querySelector)return;
  var profiles=[{id:1,snapshot:null,receipts:[]}],active=1,nextId=2;
  var select=el("fictionalProfileSelect"),status=el("fictionalProfileStatus");
  function refresh(){
   select.replaceChildren();
   profiles.forEach(function(p){var option=document.createElement("option");option.value=String(p.id);option.textContent="Fictional profile "+p.id+(p.id===active?" (active)":"");select.appendChild(option);});
   select.value=String(active);
   status.textContent="Active: fictional profile "+active+". Session only; refreshing clears all profiles.";
  }
  function switchTo(id){
   if(id===active)return;
   var target=profiles.find(function(p){return p.id===id;});
   if(!target)return;
   if(!window.confirm("Switch fictional profile? Only the last valid calculated plan is retained; uncalculated edits and schedule drafts are discarded.")){select.value=String(active);return;}
   var previous=profiles.find(function(p){return p.id===active;});
   previous.snapshot=current?planSnapshot():null;
   previous.receipts=receiptRows.slice();
   el("reset").click();
   el("encryptedPlanPassword").value="";
   el("encryptedPlanStatus").textContent="No encrypted backup operation started.";
   active=id;
   receiptRows=(target.receipts||[]).slice();
   if(el("cfssReceiptPanel")&&el("cfssReceiptPanel").refreshReceipts)el("cfssReceiptPanel").refreshReceipts();
   if(target.snapshot)restorePlanData(target.snapshot);
   refresh();
  }
  el("fictionalProfileCreate").addEventListener("click",function(){
   if(profiles.length>=10){status.textContent="Maximum 10 fictional profiles per session.";return;}
   var id=nextId++;profiles.push({id:id,snapshot:null,receipts:[]});refresh();select.value=String(id);
   status.textContent="Created empty fictional profile "+id+". Choose Switch profile to open it.";
  });
  el("fictionalProfileSwitch").addEventListener("click",function(){switchTo(Number(select.value));});
  refresh();
 }
 mountPlanningProfiles();

function mountEncryptedPlan(){
  var panel=el("encryptedPlanPanel");
  // The panel is static HTML, so the minimal DOM fixture need not emulate it.
  if(!panel||!panel.querySelector)return;
  var password=el("encryptedPlanPassword"),save=el("encryptedPlanSave"),open=el("encryptedPlanOpen"),file=el("encryptedPlanFile"),status=el("encryptedPlanStatus"),busy=false;
  var iterations=600000,aad=new TextEncoder().encode("AMICOR CFSS encrypted plan v1");
  function hex(bytes){return Array.from(bytes,function(b){return b.toString(16).padStart(2,"0");}).join("");}
  function unhex(s,n){if(typeof s!=="string"||s.length!==n*2||!/^[0-9a-f]+$/.test(s))throw Error("Invalid encrypted plan.");return Uint8Array.from(s.match(/../g),function(v){return parseInt(v,16);});}
  async function key(pass,salt){
   var material=await crypto.subtle.importKey("raw",new TextEncoder().encode(pass),"PBKDF2",false,["deriveKey"]);
   return crypto.subtle.deriveKey({name:"PBKDF2",salt:salt,iterations:iterations,hash:"SHA-256"},material,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  }
  async function operate(action){
   if(busy)return;
   var pass=password.value;password.value="";
   busy=true;save.disabled=true;open.disabled=true;
   try{
    if(!window.isSecureContext||!window.crypto||!crypto.subtle)throw Error("Secure browser required.");
    if(pass.length<12||pass.length>256)throw Error("Password length must be 12 to 256 characters.");
    status.textContent="Processing locally…";await action(pass);
   }catch(e){status.textContent="Operation failed. Check the password, file and secure browser context. No automatic restore was performed.";}
   finally{busy=false;save.disabled=false;open.disabled=false;}
  }
  save.addEventListener("click",function(){operate(async function(pass){
   var plain=new TextEncoder().encode(JSON.stringify(planSnapshot()));
   if(plain.length>50000)throw Error("Plan too large.");
   var salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
   var cipher=new Uint8Array(await crypto.subtle.encrypt({name:"AES-GCM",iv:iv,additionalData:aad},await key(pass,salt),plain));
   fileDownload("cfss-encrypted-plan.json",JSON.stringify({format:"cfss-encrypted-v1",salt:hex(salt),iv:hex(iv),ciphertext:hex(cipher)}),"application/json");
   status.textContent="Encrypted download requested. Keep the password separately.";
  });});
  open.addEventListener("click",function(){file.click();});
  file.addEventListener("change",function(){
   var f=file.files&&file.files[0];file.value="";if(!f)return;
   operate(async function(pass){
    if(f.size>101000)throw Error("File too large.");
    var envelope=JSON.parse(await f.text());
    if(!envelope||envelope.format!=="cfss-encrypted-v1"||typeof envelope.ciphertext!=="string"||envelope.ciphertext.length<32||envelope.ciphertext.length>100032||envelope.ciphertext.length%2)throw Error("Invalid backup.");
    var salt=unhex(envelope.salt,16),iv=unhex(envelope.iv,12),cipher=unhex(envelope.ciphertext,envelope.ciphertext.length/2);
    var plain=await crypto.subtle.decrypt({name:"AES-GCM",iv:iv,additionalData:aad},await key(pass,salt),cipher);
    var data=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(plain));
    if(!window.confirm("Replace the current planning figures with this decrypted plan?")){status.textContent="Restore canceled.";return;}
    restorePlanData(data);status.textContent=current?"Encrypted plan restored. Verify the figures.":"Plan not restored; check the validation message.";
   });
  });
 }
 mountEncryptedPlan();


function professionalPlanLines(){
 if(!current)return;
 var v=current.v,r=current.r,rec=r.fmsReconciliation;
 var lines=["AMICOR NOVA | CFSS BUDGET CO-PILOT","FICTIONAL EVALUATION — PLANNING ESTIMATE ONLY","Prepared locally: "+new Date().toISOString(),"","EXECUTIVE SUMMARY",
 "Entered budget: "+money(v.budget),"Reported spending: "+money(v.spent),"Unspent before future estimates: "+money(r.remaining),"Projected future spending: "+money(r.future),"Projected period-end spending: "+money(r.projected),"Projected budget difference: "+money(r.variance),"",
 "FORECAST ASSUMPTIONS","Plan months: "+v.months+"; elapsed: "+v.elapsed+"; remaining: "+r.monthsLeft,"Weekly worker-hours: "+v.hours,"Hourly wage: "+money(v.wage),"Employer costs: "+v.burden+"%","Other monthly costs: "+money(v.other),"One-time costs (timing unspecified): "+money(v.onetime),"Monthly recurring estimate: "+money(r.monthly),"Method: 52 weeks / 12 months; constant wage and schedule.","",
 "MONTHLY PLANNING OUTLOOK","Month | Reported monthly cost or projected recurring cost | Illustrative balance"];
 var cumulative=v.spent;
 for(var i=1;i<=v.months;i++){
  if(i<=v.elapsed){var reported=v.fmsMonths[i-1];lines.push(i+" | Reported: "+(reported===null||reported===undefined?"Unknown":money(reported))+" | Not estimated from incomplete history");}
  else{cumulative+=r.monthly;lines.push(i+" | Forecast: "+money(r.monthly)+" | "+money(v.budget-cumulative));}
 }
 if(appliedAuthorization)lines.push("AUTHORIZATION DATES USED FOR PLAN MONTHS","Start: "+appliedAuthorization.start,"End: "+appliedAuthorization.end,"As-of: "+appliedAuthorization.asOf,"Months left: "+r.monthsLeft,"This forecast uses whole months through the entered end date and is not an official authorization balance.");
 lines.push("Monthly balances exclude the separate one-time costs because their dates are unknown.","Final projected difference including one-time costs: "+money(r.variance),"","FMS RECONCILIATION",el("fmsReconcile").textContent,"","ALTERNATIVE SCENARIO");
 if(r.alternative)lines.push("Monthly estimate: "+money(r.alternative.monthly),"Period-end estimate: "+money(r.alternative.projected),"Difference from baseline: "+money(r.alternative.difference),"Remaining budget estimate: "+money(r.alternative.variance));
 else lines.push("No alternative scenario entered.");
 lines.push("","REVIEW FLAGS",el("interpretation").textContent,"","PROFESSIONAL REVIEW CHECKLIST","Verify entered authorization and FMS statements.","Verify wage floors, overtime obligations, employer costs and separately authorized fees.","Verify approved service schedule and purchases with the consultation services and FMS providers.","No approval, eligibility decision, payroll or service authorization is issued by this report.","Independent program review pending. Fictional figures only.");
 return lines;
}
function professionalPlanReport(){
 if(!current)return;
 fileDownload("cfss-fictional-planning-review.txt",professionalPlanLines().join("\n"),"text/plain;charset=utf-8");
}
var professionalReportButton=el("professionalPlanReport");
if(professionalReportButton)professionalReportButton.addEventListener("click",professionalPlanReport);

var localizedPlanSummaryButton=el("localizedPlanSummary");
if(localizedPlanSummaryButton)localizedPlanSummaryButton.addEventListener("click",function(){
 if(!current)return;
 var locale=el("cfssSpeechLanguage").value,copy=budgetLanguageCopy[locale];
 if(!copy)return;
 var v=current.v,r=current.r,formatter=new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"});
 var titles={"en-US":"Budget summary","so-SO":"Soo koobidda miisaaniyadda","ar-SA":"ملخص الميزانية","fr-FR":"Synthèse budgétaire","es-ES":"Resumen presupuestario","pt-BR":"Resumo orçamentário","zh-CN":"预算摘要","de-DE":"Budgetübersicht","hi-IN":"बजट सारांश","ja-JP":"予算概要","it-IT":"Riepilogo del budget","ru-RU":"Сводка бюджета","el-GR":"Σύνοψη προϋπολογισμού","ko-KR":"예산 요약","tr-TR":"Bütçe özeti"};
 var lines=["AMICOR NOVA | CFSS BUDGET CO-PILOT",titles[locale]+" / Budget summary","Experimental translated summary — full English fictional planning review follows.",""];
 [v.budget,r.remaining,r.monthly,r.projected,r.variance,r.future].forEach(function(n,i){lines.push(copy[i+3]+": "+formatter.format(n));});
 lines.push("",copy[9],"","Complete English fictional planning review:");
 lines=lines.concat(professionalPlanLines());
 fileDownload("cfss-fictional-bilingual-summary-"+locale+".txt",lines.join("\n"),"text/plain;charset=utf-8");
});


el("download").addEventListener("click",function(){
 if(!current)return;
 var v=current.v,r=current.r;
 var lines=[["CFSS Budget Co-Pilot","Planning estimate - not an official DHS/FMS statement"],
 ["Fictional example",exampleActive?"Yes":"No"],
 ["Approved budget entered",money(v.budget)],["Plan months",v.months],["Months elapsed",v.elapsed],
 ["Reported spent to date",money(v.spent)],["Hourly wage entered",money(v.wage)],
 ["Weekly worker hours",v.hours],["Employer cost percentage entered",v.burden],
 ["Other monthly expenses",money(v.other)],["One-time planned purchases",money(v.onetime)],
 ["Months remaining",r.monthsLeft],["Average monthly authorized budget",money(r.average)],
 ["Monthly worker wages estimate",money(r.wages)],["Monthly employer cost estimate",money(r.employer)],
 ["Monthly total estimate",money(r.monthly)],["Future planned costs",money(r.future)],
 ["Projected total period spending",money(r.projected)],["Budget difference",money(r.variance)],["Illustrative weekly hours budget may cover",r.maxHours===null?"Not estimated":r.maxHours],["Weekly hours estimate status","Not authorization; verify with consultation and FMS provider"],["Monthly FMS report entries received",r.fmsReconciliation.count],["Monthly FMS report entries expected",r.fmsReconciliation.expected],["FMS monthly sum comparison",r.fmsReconciliation.complete?money(r.fmsReconciliation.difference):"Incomplete"]];
 if(r.alternative)lines.push(["Alternative hourly wage",v.altWage===null?money(v.wage):money(v.altWage)],["Alternative hours per week",v.altHours===null?v.hours:v.altHours],["Alternative monthly estimate",money(r.alternative.monthly)],["Alternative projected period spending",money(r.alternative.projected)],["Alternative budget difference",money(r.alternative.variance)]);
 lines.push(["Notice","Planning estimates only; confirm spending and allowable expenses with your FMS provider."]);
 v.fmsMonths.forEach(function(amount,idx){if(amount!==null)lines.push(["FMS reported month "+(idx+1),money(amount)]);});
 var csv=lines.map(function(row){return row.map(function(item){return '"'+String(item).replace(/"/g,'""')+'"';}).join(",");}).join("\r\n");
 var blob=new Blob([csv],{type:"text/csv;charset=utf-8"});var url=URL.createObjectURL(blob);var link=document.createElement("a");link.href=url;link.download="cfss-budget-planning-scenario.csv";document.body.appendChild(link);link.click();link.remove(); setTimeout(function(){URL.revokeObjectURL(url);},1000);
});

function mountPlanningWorksheets(){
 var panel=el("authDates");
 if(!panel||!panel.querySelector)return;
 if(typeof globalThis.authorizationSpan!=="function"||typeof globalThis.expenseSplitTotal!=="function"){
  var missing=el("authDateError");
  if(missing)missing.textContent="Planning worksheets did not load. Month and expense fields were not changed.";
  return;
 }
 ["authStart","authEnd","authAsOf"].forEach(function(id){
  el(id).addEventListener("input",function(){el("authDateError").textContent="";});
 });
 el("applyAuthDates").addEventListener("click",function(){
  var beforeMonths=el("months").value,beforeElapsed=el("elapsed").value;
  var span=globalThis.authorizationSpan(el("authStart").value,el("authEnd").value,el("authAsOf").value);
  if(!span||span.ok!==true){
   el("months").value=beforeMonths;
   el("elapsed").value=beforeElapsed;
   el("authDateError").textContent=(span&&span.error)?span.error:"Enter a valid authorization start, end, and as-of date. Plan months were not changed.";
   return;
  }
  el("authDateError").textContent="";
  el("months").value=String(span.months);
  el("elapsed").value=String(span.elapsed);
  appliedAuthorization={start:span.start,end:span.end,asOf:span.asOf,months:span.months,elapsed:span.elapsed};
  exampleActive=false;
  if(current){current=null;el("results").hidden=true;}
  el("status").textContent="Authorization dates applied to plan months. Choose Calculate scenarios. This is not an official authorization balance.";
 });
 function bucket(id){
  var raw=el(id).value.trim();
  if(!raw)return 0;
  if(!/^\d+(?:\.\d{1,2})?$/.test(raw))throw new Error("Enter fictional amounts in dollars and cents, from 0 to 1,000,000.");
  var n=Number(raw);
  if(!Number.isFinite(n)||n<0||n>1000000)throw new Error("Enter fictional amounts from 0 to 1,000,000.");
  return n;
 }
 function splitAmounts(){
  var goods=bucket("splitGoods"),mileage=bucket("splitMileage"),provider=bucket("splitProvider"),other=bucket("splitOther"),onetime=bucket("splitOnetime");
  var monthly=globalThis.expenseSplitTotal(goods,mileage,provider,other,onetime);
  return {monthly:monthly,onetime:onetime};
 }
 function refreshSplitPreview(){
  try{
   var parts=splitAmounts();
   el("expenseSplitError").textContent="";
   el("expenseSplitPreview").textContent="Monthly planning buckets total "+money(parts.monthly)+" before apply. One-time purchases "+money(parts.onetime)+" are not included in that monthly total. These are planning buckets inside the same entered budget and must not be double-counted or treated as approved purchases.";
   return parts;
  }catch(err){
   el("expenseSplitPreview").textContent="Monthly total is not ready to apply. One-time purchases are not included in the monthly total. These are planning buckets inside the same entered budget and must not be double-counted or treated as approved purchases.";
   el("expenseSplitError").textContent=err.message+" Other recurring and one-time fields were not changed.";
   return null;
  }
 }
 ["splitGoods","splitMileage","splitProvider","splitOther","splitOnetime"].forEach(function(id){
  el(id).addEventListener("input",function(){refreshSplitPreview();});
 });
 refreshSplitPreview();
 el("applyExpenseSplit").addEventListener("click",function(){
  var beforeOther=el("other").value,beforeOnce=el("onetime").value;
  var parts=refreshSplitPreview();
  if(!parts){
   el("other").value=beforeOther;
   el("onetime").value=beforeOnce;
   return;
  }
  var prompt="Apply monthly planning buckets of "+money(parts.monthly)+" to other recurring expenses, and copy one-time purchases of "+money(parts.onetime)+"? These stay inside the same entered budget. Do not double-count them or treat them as approved purchases.";
  if(typeof window.confirm!=="function"||window.confirm(prompt)!==true){
   el("other").value=beforeOther;
   el("onetime").value=beforeOnce;
   el("expenseSplitError").textContent="Apply was not confirmed. Other recurring and one-time fields were not changed.";
   return;
  }
  el("expenseSplitError").textContent="";
  el("other").value=parts.monthly.toFixed(2);
  el("onetime").value=parts.onetime.toFixed(2);
  exampleActive=false;
  if(typeof form.requestSubmit==="function")form.requestSubmit();
 });
}
mountPlanningWorksheets();
})();
