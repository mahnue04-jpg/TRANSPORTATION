import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import assert from "node:assert/strict";
const browser=await chromium.launch({headless:true});
try {
 for(const width of [320,390,768,1280]){
  const context=await browser.newContext({viewport:{width,height:900}});
  const page=await context.newPage();
  await page.goto("http://127.0.0.1:8765/");
  await page.locator("#example").click();
  await page.locator("#results").waitFor({state:"visible"});
  assert.match(await page.locator("#rVariance").innerText(),/8,872/);
  const insights=page.locator("#localBudgetInsights");
  assert.match(await insights.innerText(),/Projected unallocated amount: \$8,872\.00/);
  assert.match(await insights.innerText(),/9 full recurring-cost months out of 9/);
  assert.match(await insights.innerText(),/Alternative scenario changes projected costs/);
  assert.match(await insights.innerText(),/not service or purchase authorization/);
  assert.equal(await insights.count(),1);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"Horizontal overflow at "+width);
  await page.locator("summary").focus();
  await page.keyboard.press("Enter");
  assert(await page.locator("details").evaluate(el=>el.open),"Keyboard expansion failed");
  await page.locator("#spent").fill("51000");
  await page.locator('button[type="submit"]').click();
  assert.match(await page.locator("#rVariance").innerText(),/-/);
  assert.match(await insights.innerText(),/Reported spending already exceeds the entered budget by \$3,000\.00/);
  assert.match(await insights.innerText(),/Projected shortfall:/);
  assert.match(await insights.innerText(),/FMS totals differ/);
  assert.equal(await insights.count(),1);
  await page.locator("#spent").fill("9500");
  assert.equal(await insights.isVisible(),false,"Stale assistant results must be hidden after edits");
  await page.locator("#example").click();
  assert.match(await insights.innerText(),/Projected unallocated amount: \$8,872\.00/);
  for(let day=0;day<7;day++)await page.locator("#scheduleDay"+day).fill(day<5?"8":"0");
  assert.equal(await page.locator("#hours").inputValue(),"30","Draft schedule must not overwrite forecast");
  await page.getByRole("button",{name:"Apply weekly schedule to forecast"}).click();
  assert.equal(await page.locator("#hours").inputValue(),"40");
  assert.match(await page.locator("#rMonthly").innerText(),/4,256/);
  assert.equal((await page.locator("#rVariance").innerText()).trim(),"-$254.00");
  await page.locator("#scheduleDay0").fill("25");
  await page.getByRole("button",{name:"Apply weekly schedule to forecast"}).click();
  assert.equal(await page.locator("#hours").inputValue(),"40","Invalid schedule must not replace prior forecast");
  await page.locator("#scheduleDay0").fill("8");
  console.log("Daily schedule simulation passed at "+width);
  await page.locator("#example").click();
  const password="Synthetic-Test-Backup-2026";
  await page.locator("#encryptedPlanPassword").fill(password);
  const downloadPromise=page.waitForEvent("download");
  await page.locator("#encryptedPlanSave").click();
  const downloaded=await downloadPromise;
  const chunks=[];for await(const chunk of await downloaded.createReadStream())chunks.push(chunk);
  const encoded=Buffer.concat(chunks).toString("utf8");
  const envelope=JSON.parse(encoded);
  assert.equal(envelope.format,"cfss-encrypted-v1");
  assert.match(envelope.salt,/^[a-f0-9]{32}$/);
  assert.match(envelope.iv,/^[a-f0-9]{24}$/);
  assert(!encoded.includes('"fields"'));
  assert(!encoded.includes(password));
  await page.locator("#spent").fill("10000");
  await page.locator('button[type="submit"]').click();
  const previous=await page.locator("#rVariance").innerText();
  const open=async(pass,contents)=>{
    await page.locator("#encryptedPlanPassword").fill(pass);
    await page.locator("#encryptedPlanFile").setInputFiles({name:"test.json",mimeType:"application/json",buffer:Buffer.from(contents)});
    await page.waitForFunction(()=>!document.getElementById("encryptedPlanOpen").disabled);
    return await page.locator("#encryptedPlanStatus").innerText();
  };
  assert.match(await open("Wrong-password-2026",encoded),/operation failed/i);
  assert.equal(await page.locator("#spent").inputValue(),"10000");
  assert.equal(await page.locator("#rVariance").innerText(),previous);
  const changed={...envelope,ciphertext:(envelope.ciphertext[0]==="a"?"b":"a")+envelope.ciphertext.slice(1)};
  assert.match(await open(password,JSON.stringify(changed)),/operation failed/i);
  assert.equal(await page.locator("#spent").inputValue(),"10000");
  page.once("dialog",dialog=>dialog.dismiss());
  assert.match(await open(password,encoded),/canceled/i);
  assert.equal(await page.locator("#spent").inputValue(),"10000");
  page.once("dialog",dialog=>dialog.accept());
  assert.match(await open(password,encoded),/restored/i);
  assert.equal(await page.locator("#spent").inputValue(),"9500");
  assert.equal((await page.locator("#rVariance").innerText()).trim(),"$8,872.00");
  assert.equal(await page.locator("#encryptedPlanPassword").inputValue(),"");
  console.log("Encrypted CFSS plan acceptance passed at "+width);
  const reportPromise=page.waitForEvent("download");
  await page.locator("#professionalPlanReport").click();
  const reportFile=await reportPromise;
  const reportChunks=[];for await(const chunk of await reportFile.createReadStream())reportChunks.push(chunk);
  const report=Buffer.concat(reportChunks).toString("utf8");
  assert.match(report,/FICTIONAL EVALUATION/);
  assert.match(report,/Entered budget: \$48,000\.00/);
  assert.match(report,/Reported spending: \$9,500\.00/);
  assert.match(report,/Projected period-end spending: \$39,128\.00/);
  assert.match(report,/Projected budget difference: \$8,872\.00/);
  assert.match(report,/Monthly recurring estimate: \$3,242\.00/);
  assert.match(report,/12 \| Forecast: \$3,242\.00 \| \$9,322\.00/);
  assert.match(report,/Final projected difference including one-time costs: \$8,872\.00/);
  assert.match(report,/FMS RECONCILIATION/);
  assert.match(report,/ALTERNATIVE SCENARIO/);
  assert.match(report,/Independent program review pending/);
  assert.match(report,/No approval, eligibility decision, payroll or service authorization/);
  await page.locator("#spent").fill("51000");
  await page.locator('button[type="submit"]').click();
  const riskPromise=page.waitForEvent("download");
  await page.locator("#professionalPlanReport").click();
  const riskFile=await riskPromise;
  const riskChunks=[];for await(const chunk of await riskFile.createReadStream())riskChunks.push(chunk);
  const risk=Buffer.concat(riskChunks).toString("utf8");
  assert.match(risk,/Reported spending: \$51,000\.00/);
  assert.match(risk,/FMS-reported spending already exceeds the entered authorization by \$3,000\.00/);
  assert(!risk.includes("Projected budget difference: $8,872.00"),"Report must not retain stale example");
  await page.locator("#example").click();
  console.log("Professional CFSS report acceptance passed at "+width);
  await page.locator("#cfssReceiptText").fill("SUBTOTAL 20.00\nTAX 1.25\nTOTAL $21.25");
  await page.locator("#cfssReceiptExtract").click();
  assert.equal(await page.locator("#cfssReceiptAmount").inputValue(),"21.25");
  await page.locator("#cfssReceiptText").fill("TOTAL 21.25\nGRAND TOTAL 22.00");
  await page.locator("#cfssReceiptExtract").click();
  assert.equal(await page.locator("#cfssReceiptAmount").inputValue(),"");
  await page.locator("#cfssReceiptDate").fill("2026-11-10");
  await page.locator("#cfssReceiptAmount").fill("21.25");
  page.once("dialog",dialog=>dialog.dismiss());
  await page.locator("#cfssReceiptAdd").click();
  assert.equal(await page.locator("#cfssReceiptList li").count(),0);
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#cfssReceiptAdd").click();
  assert.equal(await page.locator("#cfssReceiptList li").count(),1);
  assert.match(await page.locator("#cfssReceiptStatus").innerText(),/\$21\.25/);
  await page.locator("#cfssReceiptDate").fill("2026-11-10");
  await page.locator("#cfssReceiptAmount").fill("21.25");
  await page.locator("#cfssReceiptAdd").click();
  assert.match(await page.locator("#cfssReceiptStatus").innerText(),/Possible duplicate/);
  assert.equal(await page.locator("#cfssReceiptList li").count(),1);
  assert.equal(await page.locator("#spent").inputValue(),"9500");
  assert.equal((await page.locator("#rVariance").innerText()).trim(),"$8,872.00");
  await page.locator("#fictionalProfileCreate").click();
  assert.equal(await page.locator("#fictionalProfileSelect").inputValue(),"2");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#cfssReceiptList li").count(),0);
  assert.equal(await page.locator("#results").isVisible(),false);
  await page.locator("#example").click();
  await page.locator("#spent").fill("12000");
  await page.locator('button[type="submit"]').click();
  await page.locator("#cfssReceiptDate").fill("2026-11-10");
  await page.locator("#cfssReceiptAmount").fill("21.25");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#cfssReceiptAdd").click();
  assert.equal(await page.locator("#cfssReceiptList li").count(),1);
  await page.locator("#fictionalProfileSelect").selectOption("1");
  page.once("dialog",dialog=>dialog.dismiss());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#spent").inputValue(),"12000");
  await page.locator("#fictionalProfileSelect").selectOption("1");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#spent").inputValue(),"9500");
  assert.equal(await page.locator("#cfssReceiptList li").count(),1);
  assert.equal((await page.locator("#rVariance").innerText()).trim(),"$8,872.00");
  await page.locator("#fictionalProfileSelect").selectOption("2");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#spent").inputValue(),"12000");
  assert.equal(await page.locator("#cfssReceiptList li").count(),1);
  await page.reload();
  assert.equal(await page.locator("#fictionalProfileSelect option").count(),1);
  assert.equal(await page.locator("#cfssReceiptList li").count(),0);
  await page.locator("#example").click();
  console.log("CFSS receipt and session profile isolation passed at "+width);

  const speechLocales=["en-US","so-SO","ar-SA","fr-FR","es-ES","pt-BR","zh-CN","de-DE","hi-IN","ja-JP","it-IT","ru-RU","el-GR","ko-KR","tr-TR"];
  assert.deepEqual(await page.locator("#cfssSpeechLanguage option").evaluateAll(options=>options.map(o=>o.value)),speechLocales);
  // Simulated browser capabilities exercise routing and privacy, not acoustic accuracy.
  await page.evaluate(()=>{
   window.__speechEvidence={starts:0,checks:[],spoken:[],localAvailable:true};
   class LocalRecognition{
    static async available(options){window.__speechEvidence.checks.push(options);return window.__speechEvidence.localAvailable?"available":"unavailable";}
    get processLocally(){return this._local===true;}
    set processLocally(value){this._local=value;}
    start(){window.__speechEvidence.starts++;window.__speechEvidence.session=this;this.onstart();}
    stop(){this.onend();}
    abort(){this.onend();}
   }
   Object.defineProperty(window,"SpeechRecognition",{configurable:true,value:LocalRecognition});
   Object.defineProperty(window,"speechSynthesis",{configurable:true,value:{cancel(){},getVoices(){return [{lang:"en-US",localService:true},{lang:"es-ES",localService:true},{lang:"so-SO",localService:false}];},speak(u){window.__speechEvidence.spoken.push({text:u.text,lang:u.lang,local:u.voice.localService});u.onend();}}});
   Object.defineProperty(window,"SpeechSynthesisUtterance",{configurable:true,value:class{constructor(text){this.text=text;}}});
  });
  const varianceBeforeSpeech=await page.locator("#rVariance").innerText();
  for(const locale of speechLocales){
   await page.locator("#cfssSpeechLanguage").selectOption(locale);
   assert.equal(await page.locator("#cfssSpeechText").getAttribute("lang"),locale);
   assert.equal(await page.locator("#cfssSpeechText").getAttribute("dir"),locale==="ar-SA"?"rtl":"ltr");
  }
  await page.locator("#cfssSpeechLanguage").selectOption("es-ES");
  await page.locator("#cfssSpeechStart").click();
  await page.locator("#cfssSpeechFinish").waitFor({state:"visible"});
  await page.waitForFunction(()=>!document.getElementById("cfssSpeechFinish").disabled);
  assert.equal(await page.evaluate(()=>window.__speechEvidence.session.lang),"es-ES");
  assert.equal(await page.evaluate(()=>window.__speechEvidence.session.processLocally),true);
  assert.equal(await page.locator("#cfssSpeechLanguage").isDisabled(),true);
  await page.evaluate(()=>window.__speechEvidence.session.onresult({results:[[{transcript:"Presupuesto ficticio 200"}]]}));
  assert.equal(await page.locator("#cfssSpeechText").inputValue(),"Presupuesto ficticio 200");
  await page.locator("#cfssSpeechFinish").click();
  await page.locator("#cfssSpeechRead").click();
  assert.deepEqual(await page.evaluate(()=>window.__speechEvidence.spoken),[{text:"Presupuesto ficticio 200",lang:"es-ES",local:true}]);
  await page.locator("#cfssSpeechLanguage").selectOption("so-SO");
  await page.locator("#cfssSpeechRead").click();
  assert.match(await page.locator("#cfssSpeechStatus").innerText(),/No local voice/);
  assert.equal(await page.evaluate(()=>window.__speechEvidence.spoken.length),1);
  await page.evaluate(()=>window.__speechEvidence.localAvailable=false);
  await page.locator("#cfssSpeechStart").click();
  await page.waitForFunction(()=>!document.getElementById("cfssSpeechStart").disabled);
  assert.match(await page.locator("#cfssSpeechStatus").innerText(),/not installed or available/);
  assert.equal(await page.evaluate(()=>window.__speechEvidence.starts),1);
  assert(await page.evaluate(()=>window.__speechEvidence.checks.every(c=>c.processLocally===true)));
  assert.equal(await page.locator("#rVariance").innerText(),varianceBeforeSpeech);
  assert.equal(await page.locator("#spent").inputValue(),"9500");
  await page.locator("#fictionalProfileCreate").click();
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#cfssSpeechText").inputValue(),"");
  await page.evaluate(()=>window.__speechEvidence.session.onresult({results:[[{transcript:"stale transcript"}]]}));
  assert.equal(await page.locator("#cfssSpeechText").inputValue(),"","Old speech callbacks must not leak into another profile");
  await page.locator("#fictionalProfileSelect").selectOption("1");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#rVariance").innerText(),varianceBeforeSpeech);
  assert.equal(await page.locator("#cfssSpeechText").inputValue(),"");
  await page.locator("#cfssSpeechLanguage").selectOption("en-US");
  console.log("CFSS multilingual safeguards passed at "+width);

  const localizedTopic=page.locator("#cfssLocalizedTopic");
  const beforeFields=await page.locator("form input").evaluateAll(nodes=>nodes.map(n=>n.value));
  for(const locale of speechLocales){
   await page.locator("#cfssSpeechLanguage").selectOption(locale);
   for(const [topic,value] of [[0,48000],[1,38500],[2,3242],[3,39128],[4,8872],[5,29628]]){
    await localizedTopic.selectOption(String(topic));
    await page.locator("#cfssLocalizedCalculate").click();
    const expected=await page.evaluate(({locale,value})=>new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(value),{locale,value});
    const answer=await page.locator("#cfssLocalizedAnswer").textContent();
    assert(answer.includes(expected),"Localized CFSS figure mismatch "+locale+" topic "+topic+": "+answer);
    assert.equal(await page.locator("#cfssLocalizedPanel").getAttribute("lang"),locale);
    assert.equal(await page.locator("#cfssLocalizedPanel").getAttribute("dir"),locale==="ar-SA"?"rtl":"ltr");
    assert(answer.length>expected.length+20,"Translated safety context must accompany estimates");
   }
  }
  await page.locator("#cfssSpeechLanguage").selectOption("es-ES");
  await localizedTopic.selectOption("4");
  await page.locator("#cfssLocalizedCalculate").click();
  const localizedSpanish=await page.locator("#cfssLocalizedAnswer").textContent();
  assert.match(localizedSpanish,/Diferencia presupuestaria estimada/);
  assert.match(localizedSpanish,/No autoriza servicios ni compras/);
  await page.locator("#cfssLocalizedRead").click();
  assert.equal(await page.evaluate(()=>window.__speechEvidence.spoken.at(-1).lang),"es-ES");
  await page.locator("#cfssSpeechLanguage").selectOption("so-SO");
  assert.equal(await page.locator("#cfssLocalizedAnswer").textContent(),"");
  await page.locator("#cfssLocalizedCalculate").click();
  const answerSpokenCount=await page.evaluate(()=>window.__speechEvidence.spoken.length);
  await page.locator("#cfssLocalizedRead").click();
  assert.match(await page.locator("#cfssSpeechStatus").textContent(),/No local voice/);
  assert.equal(await page.evaluate(()=>window.__speechEvidence.spoken.length),answerSpokenCount);
  await page.locator("#cfssSpeechLanguage").selectOption("en-US");
  assert.deepEqual(await page.locator("form input").evaluateAll(nodes=>nodes.map(n=>n.value)),beforeFields);
  assert.equal(await page.locator("#rVariance").innerText(),varianceBeforeSpeech);
  await page.locator("#cfssLocalizedCalculate").click();
  await page.locator("#spent").fill("9501");
  assert.equal(await page.locator("#cfssLocalizedAnswer").textContent(),"");
  await page.locator("#spent").fill("9500");
  await page.locator('button[type="submit"]').click();
  await page.locator("#cfssLocalizedCalculate").click();
  await page.locator("#fictionalProfileSelect").selectOption("2");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#cfssLocalizedAnswer").textContent(),"");
  await page.locator("#fictionalProfileSelect").selectOption("1");
  page.once("dialog",dialog=>dialog.accept());
  await page.locator("#fictionalProfileSwitch").click();
  assert.equal(await page.locator("#rVariance").innerText(),varianceBeforeSpeech);
  console.log("Localized CFSS financial totals passed at "+width);

  if(width===320){
   for(const locale of speechLocales){
    await page.locator("#cfssSpeechLanguage").selectOption(locale);
    const pending=page.waitForEvent("download");
    await page.locator("#localizedPlanSummary").click();
    const exported=await pending;
    assert.equal(exported.suggestedFilename(),"cfss-fictional-bilingual-summary-"+locale+".txt");
    const parts=[];for await(const part of await exported.createReadStream())parts.push(part);
    const content=Buffer.concat(parts).toString("utf8");
    for(const value of [48000,38500,3242,39128,8872,29628]){
     const expected=await page.evaluate(({locale,value})=>new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(value),{locale,value});
     assert(content.includes(expected),"Missing localized figure "+locale+" "+value);
    }
    assert.match(content,/Complete English fictional planning review:/);
    assert.match(content,/FICTIONAL EVALUATION/);
    assert.match(content,/FMS RECONCILIATION/);
    assert.match(content,/PROFESSIONAL REVIEW CHECKLIST/);
    assert.match(content,/Independent program review pending/);
   }
   await page.locator("#cfssSpeechLanguage").selectOption("en-US");
   assert.equal(await page.locator("#rVariance").innerText(),varianceBeforeSpeech);
   console.log("CFSS fifteen bilingual report downloads passed");
  }


  if(width===320){
   const expectedValues=[48000,38500,3242,39128,8872,29628];
   for(const locale of speechLocales){
    await page.locator("#cfssSpeechLanguage").selectOption(locale);
    const questions=(await page.locator("#cfssBudgetQuestionExamples").textContent()).split(" • ");
    assert.equal(questions.length,6);
    for(let i=0;i<6;i++){
     await page.locator("#cfssBudgetQuestion").fill(questions[i]);
     await page.locator("#cfssBudgetQuestionAsk").click();
     assert.equal(await localizedTopic.inputValue(),String(i));
     const amount=await page.evaluate(({locale,value})=>new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(value),{locale,value:expectedValues[i]});
     assert((await page.locator("#cfssLocalizedAnswer").textContent()).includes(amount));
    }
    await page.locator("#cfssBudgetQuestion").fill(questions[0]+" 99999");
    await page.locator("#cfssBudgetQuestionAsk").click();
    assert.equal(await page.locator("#cfssLocalizedAnswer").textContent(),"");
    assert.match(await page.locator("#cfssBudgetQuestionStatus").textContent(),/Question not recognized/);
   }
   await page.locator("#cfssSpeechLanguage").selectOption("en-US");
   assert.equal(await page.locator("#rVariance").innerText(),varianceBeforeSpeech);
   console.log("CFSS multilingual question routing and rejection passed");
  }





  const result=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze();
  console.log(JSON.stringify({width,violations:result.violations.map(v=>({id:v.id,impact:v.impact,targets:v.nodes.map(n=>n.target)}))}));
  assert.equal(result.violations.length,0,"Automated accessibility violations at "+width);
  await context.close();
 }
} finally {await browser.close();}
