import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import assert from "node:assert/strict";
const browser=await chromium.launch({headless:true});
const failures=[];
try {
 for(const width of [320,390,768,1280]){
  const context=await browser.newContext({viewport:{width,height:900}});
  try {
   const page=await context.newPage();

   await page.addInitScript(()=>{
    window.__speechEvidence={spoken:[],starts:0,cancels:0};
    class MockRecognition{
     constructor(){window.__speechEvidence.session=this;}
     start(){window.__speechEvidence.starts++;this.onstart();}
     stop(){this.onend();}
     abort(){this.onend();}
    }
    Object.defineProperty(window,"SpeechRecognition",{configurable:true,value:MockRecognition});
    Object.defineProperty(window,"speechSynthesis",{configurable:true,value:{cancel(){window.__speechEvidence.cancels++;},getVoices(){return [{lang:"en-US",localService:true},{lang:"es-ES",localService:true},{lang:"so-SO",localService:false}];},speak(u){window.__speechEvidence.spoken.push({text:u.text,lang:u.lang,local:u.voice.localService});u.onend();}}});
    Object.defineProperty(window,"SpeechSynthesisUtterance",{configurable:true,value:class{constructor(text){this.text=text;}}});
   });
   await page.goto("http://127.0.0.1:8765/");
   const tab=(section)=>page.locator(`button.tab[data-page="${section}"]`).click();
   const count=()=>page.evaluate(()=>JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")).transactions.length);
   assert.equal(await count(),0,"Fresh ledger must be empty");

   const locales=["en-US","so-SO","ar-SA","fr-FR","es-ES","pt-BR","zh-CN","de-DE","hi-IN","ja-JP","it-IT","ru-RU","el-GR","ko-KR","tr-TR"];
   assert.deepEqual(await page.locator("#voiceLanguageSelect option").evaluateAll(options=>options.map(o=>o.value)),locales);
   await tab("settings");
   for(const locale of locales){
    await page.locator("#voiceLanguageSelect").selectOption(locale);
    assert.equal(await page.evaluate(()=>window.__speechEvidence.session.lang),locale);
    assert.equal(await page.locator("#voiceTranscript").getAttribute("lang"),locale);
    assert.equal(await page.locator("#voiceTranscript").getAttribute("dir"),locale==="ar-SA"?"rtl":"ltr");
   }
   await page.locator("#voiceLanguageSelect").selectOption("es-ES");
   await tab("voice");
   await page.locator("#voiceBtn").click();
   assert.equal(await page.evaluate(()=>window.__speechEvidence.starts),1);
   await page.evaluate(()=>window.__speechEvidence.session.onresult({results:[[{transcript:"Ingreso 250 por servicios"}]]}));
   assert.equal(await page.locator("#voiceTranscript").inputValue(),"Ingreso 250 por servicios");
   assert.equal(await count(),0,"Speech alone must not write ledger");
   await tab("settings");
   await page.locator("#voiceLanguageSelect").selectOption("fr-FR");
   assert.equal(await page.locator("#voiceLanguageSelect").inputValue(),"es-ES","Language cannot change during capture");
   await tab("voice");
   await page.locator("#doneSpeakingBtn").click();
   assert.match(await page.locator("#voicePreview").innerText(),/Financial interpretation for this speech language is not yet verified/);
   assert.equal(await page.locator("#quickSaveVoice").count(),0);
   assert.equal(await count(),0);
   await tab("settings");
   await page.locator("#voiceLanguageRead").click();
   assert.deepEqual(await page.evaluate(()=>window.__speechEvidence.spoken),[{text:"Ingreso 250 por servicios",lang:"es-ES",local:true}]);
   await tab("voice");
   await page.locator("#clearVoiceBtn").click();
   await tab("settings");
   await page.locator("#voiceLanguageSelect").selectOption("so-SO");
   await tab("voice");
   await page.locator("#voiceTranscript").fill("Tijaabo");
   await tab("settings");
   await page.locator("#voiceLanguageRead").click();
   assert.match(await page.locator("#voiceLanguageStatus").innerText(),/No local voice/);
   assert.equal(await page.evaluate(()=>window.__speechEvidence.spoken.length),1);
   await tab("voice");
   await page.locator("#clearVoiceBtn").click();
   await tab("settings");
   await page.locator("#voiceLanguageSelect").selectOption("en-US");
   await tab("voice");
   assert.equal(await count(),0);
   console.log("VoiceLedger multilingual safeguards passed at "+width);

   await page.locator("#voiceTranscript").fill("income 250 from Acme for delivery");
   assert.equal(await count(),0,"Typing must not save");
   await page.locator("#parseVoiceBtn").click();
   await page.locator("#quickSaveVoice").waitFor({state:"visible"});
   assert.equal(await count(),0,"Review must not save");
   await page.locator("#quickSaveVoice").click();
   assert.equal(await count(),1,"Explicit save creates one entry");
   await page.reload();
   assert.equal(await count(),1,"Entry persists after reload");
   const ask=async(question)=>{
    await tab("settings");
    await page.locator("#localInsightsQuestion").fill(question);
    await page.locator("#localInsightsForm button[type=submit]").click();
    return await page.locator("#localInsightsAnswer").textContent();
   };

   await tab("settings");
   const localizedTopics=page.locator("#localizedFinancialTopic");
   const allLocales=await page.locator("#voiceLanguageSelect option").evaluateAll(options=>options.map(o=>o.value));
   const ledgerBefore=await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1"));
   for(const locale of allLocales){
    await page.locator("#voiceLanguageSelect").selectOption(locale);
    for(const [topic,value] of [[0,250],[1,0],[2,250],[4,0],[5,0]]){
     await localizedTopics.selectOption(String(topic));
     await page.locator("#localizedFinancialAnswerBtn").click();
     const answer=await page.locator("#localizedFinancialAnswer").innerText();
     const formatted=await page.evaluate(({locale,topic,value})=>topic===4?new Intl.NumberFormat(locale,{maximumFractionDigits:2}).format(value):new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(value),{locale,topic,value});
     assert(answer.includes(formatted),"Localized figure mismatch "+locale+" topic "+topic+": "+answer);
     assert.equal(await page.locator("#localizedFinancialAnswer").getAttribute("lang"),locale);
     assert.equal(await page.locator("#localizedFinancialAnswer").getAttribute("dir"),locale==="ar-SA"?"rtl":"ltr");
    }
    await localizedTopics.selectOption("3");
    await page.locator("#localizedFinancialAnswerBtn").click();
    const expectedReserve=await page.evaluate(locale=>{const s=JSON.parse(localStorage.getItem("voiceledger-pro-local-v1"));return new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(250*s.reservePct/100);},locale);
    assert((await page.locator("#localizedFinancialAnswer").innerText()).includes(expectedReserve));
   }
   await page.locator("#voiceLanguageSelect").selectOption("es-ES");
   await localizedTopics.selectOption("0");
   await page.locator("#localizedFinancialAnswerBtn").click();
   const spanishAnswer=await page.locator("#localizedFinancialAnswer").innerText();
   assert.match(spanishAnswer,/Ingresos registrados/);
   await page.locator("#localizedFinancialRead").click();
   assert.equal(await page.evaluate(()=>window.__speechEvidence.spoken.at(-1).lang),"es-ES");
   await page.locator("#voiceLanguageSelect").selectOption("so-SO");
   assert.equal(await page.locator("#localizedFinancialAnswer").innerText(),"");
   await page.locator("#localizedFinancialAnswerBtn").click();
   const spokenBefore=await page.evaluate(()=>window.__speechEvidence.spoken.length);
   await page.locator("#localizedFinancialRead").click();
   assert.match(await page.locator("#voiceLanguageStatus").innerText(),/No local voice/);
   assert.equal(await page.evaluate(()=>window.__speechEvidence.spoken.length),spokenBefore);
   await page.locator("#voiceLanguageSelect").selectOption("en-US");
   assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),ledgerBefore);
   console.log("Localized financial totals passed at "+width);

   if(width===320){
    const beforeReportExport=await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1"));
    for(const locale of allLocales){
     // Isolate downloads by browser context to avoid repeated automatic-download restrictions.
     const exportContext=await browser.newContext({viewport:{width,height:900},acceptDownloads:true});
     try{
     await exportContext.addInitScript(snapshot=>localStorage.setItem("voiceledger-pro-local-v1",snapshot),beforeReportExport);
     const exportPage=await exportContext.newPage();
     const errors=[];exportPage.on("pageerror",err=>errors.push(String(err)));
     await exportPage.goto("http://127.0.0.1:8765/");
     await exportPage.locator('button.tab[data-page="settings"]').click();
     await exportPage.locator("#voiceLanguageSelect").selectOption(locale);
     await exportPage.locator('button.tab[data-page="taxes"]').click();
     console.log("Testing bilingual report download "+locale);
     const pending=exportPage.waitForEvent("download",{timeout:15000});
     await exportPage.locator("#localizedAccountantSummary").click();
     const exported=await pending.catch(async err=>{throw Error(locale+" download failed: "+err.message+"; page errors: "+errors.join("; ")+"; toast: "+await exportPage.locator("#toast").textContent());});
     assert(exported.suggestedFilename().startsWith("voiceledger-bilingual-summary-"+locale+"-"));
     const parts=[];for await(const part of await exported.createReadStream())parts.push(part);
     const content=Buffer.concat(parts).toString("utf8");
     const expected=await page.evaluate(locale=>new Intl.NumberFormat(locale,{style:"currency",currency:"USD",currencyDisplay:"code"}).format(250),locale);
     assert(content.includes(expected),"Missing localized income "+locale);
     assert.match(content,/Complete English accountant review report:/);
     assert.match(content,/ACCOUNTANT REVIEW REPORT/);
     assert.match(content,/Recorded income: \$250\.00/);
     assert.match(content,/MONTHLY ACTIVITY/);
     assert.match(content,/REVIEW CHECKLIST/);
     assert.match(content,/Demo records excluded/);
     assert.match(content,/Store and share securely/);
     assert.equal(await exportPage.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),beforeReportExport);
     }finally{await exportContext.close();}
    }
    await tab("settings");
    await page.locator("#voiceLanguageSelect").selectOption("en-US");
    assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),beforeReportExport);
    console.log("VoiceLedger fifteen bilingual report downloads passed");
   }


   if(width===320){
    for(const locale of allLocales.filter(x=>x!=="en-US")){
     await page.locator("#voiceLanguageSelect").selectOption(locale);
     const questions=(await page.locator("#localizedQuestionExamples").textContent()).split(" • ");
     assert.equal(questions.length,6);
     for(let i=0;i<6;i++){
      await localizedTopics.selectOption(String(i));
      await page.locator("#localizedFinancialAnswerBtn").click();
      const expected=await page.locator("#localizedFinancialAnswer").textContent();
      await page.locator("#localInsightsQuestion").fill(questions[i]);
      await page.locator("#localInsightsForm button[type=submit]").click();
      assert.equal(await page.locator("#localInsightsAnswer").textContent(),expected);
      assert.equal(await localizedTopics.inputValue(),String(i));
     }
     await page.locator("#localInsightsQuestion").fill(questions[0]+" 99999");
     await page.locator("#localInsightsForm button[type=submit]").click();
     assert.match(await page.locator("#localInsightsAnswer").textContent(),/Question not recognized/);
     assert.equal(await page.locator("#localizedFinancialAnswer").textContent(),"");
    }
    await page.locator("#voiceLanguageSelect").selectOption("en-US");
    assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),ledgerBefore);
    console.log("VoiceLedger multilingual question routing and rejection passed");
   }


   assert.match(await ask("What is my income?"), /Recorded income: \$250\.00/);
   assert.match(await ask("What is my net cash?"), /\$250\.00/);
   assert.match(await ask("What are my expenses?"), /\$0\.00/);
   assert.match(await ask("What did I earn this month?"), /selected period only/);
   assert.match(await ask("Delete every record"), /Ask one supported topic/);
   assert.equal(await count(),1,"Assistant must not mutate ledger");
   await page.locator("#receiptDraftText").fill("SUBTOTAL 20.00\nTAX 1.25\nTOTAL $21.25");
   await page.locator("#receiptExtract").click();
   assert.equal(await page.locator("#receiptAmount").inputValue(),"21.25");
   await page.locator("#receiptDraftText").fill("TOTAL 21.25\nGRAND TOTAL 22.00");
   await page.locator("#receiptExtract").click();
   assert.equal(await page.locator("#receiptAmount").inputValue(),"","Ambiguous receipt must not choose a total");
   await page.locator("#receiptMerchant").fill("Synthetic office store");
   const date=await page.locator("#txDate").inputValue();
   await page.locator("#receiptDate").fill(date);
   await page.locator("#receiptAmount").fill("21.25");
   page.once("dialog",dialog=>dialog.dismiss());
   await page.locator("#receiptDraftForm button[type=submit]").click();
   assert.equal(await count(),1,"Canceled receipt must not save");
   page.once("dialog",dialog=>dialog.accept());
   await page.locator("#receiptDraftForm button[type=submit]").click();
   assert.equal(await page.locator("#txKind").inputValue(),"expense");
   assert.equal(await page.locator("#txAmount").inputValue(),"21.25");
   assert.equal(await page.locator("#txClient").inputValue(),"Synthetic office store");
   assert.equal(await page.locator("#txDeductible").isChecked(),false);
   assert.equal(await count(),1,"Prepared receipt draft must not save");
   await page.locator("#txSubmit").click();
   assert.equal(await count(),2,"Explicit expense confirmation saves one new record");
   await tab("settings");
   await page.locator("#receiptMerchant").fill("Synthetic office store");
   await page.locator("#receiptDate").fill(date);
   await page.locator("#receiptAmount").fill("21.25");
   let duplicateWarning="";
   page.once("dialog",async dialog=>{duplicateWarning=dialog.message();await dialog.dismiss();});
   await page.locator("#receiptDraftForm button[type=submit]").click();
   assert.match(duplicateWarning,/same date and amount/);
   assert.equal(await count(),2,"Duplicate warning cancellation preserves records");
   console.log("Receipt review acceptance passed at "+width);
   const original=await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1"));
   const password="Synthetic-Test-Backup-2026";
   await page.locator("#encryptedBackupPassword").fill(password);
   const downloadPromise=page.waitForEvent("download");
   await page.locator("#encryptedBackupSave").click();
   const downloaded=await downloadPromise;
   const stream=await downloaded.createReadStream();
   const chunks=[];for await(const chunk of stream)chunks.push(chunk);
   const encoded=Buffer.concat(chunks).toString("utf8");
   const envelope=JSON.parse(encoded);
   assert.equal(envelope.format,"voiceledger-encrypted-v1");
   assert.match(envelope.salt,/^[a-f0-9]{32}$/);
   assert.match(envelope.iv,/^[a-f0-9]{24}$/);
   assert(!encoded.includes("Synthetic office store"),"Export must not expose merchant");
   assert(!encoded.includes(password),"Export must not expose password");
   const open=async(pass,contents)=>{
    await page.locator("#encryptedBackupPassword").fill(pass);
    await page.locator("#encryptedBackupFile").setInputFiles({name:"test.json",mimeType:"application/json",buffer:Buffer.from(contents)});
    await page.waitForFunction(()=>!document.getElementById("encryptedBackupOpen").disabled);
    return await page.locator("#encryptedBackupStatus").innerText();
   };
   assert.match(await open("Wrong-password-2026",encoded),/operation failed/i);
   assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),original);
   const changed={...envelope,ciphertext:(envelope.ciphertext[0]==="a"?"b":"a")+envelope.ciphertext.slice(1)};
   assert.match(await open(password,JSON.stringify(changed)),/operation failed/i);
   assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),original);
   page.once("dialog",dialog=>dialog.dismiss());
   assert.match(await open(password,encoded),/not restored/i);
   assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),original);
   await page.locator("#receiptMerchant").fill("Post-backup synthetic merchant");
   await page.locator("#receiptDate").fill(date);
   await page.locator("#receiptAmount").fill("10.00");
   page.once("dialog",dialog=>dialog.accept());
   await page.locator("#receiptDraftForm button[type=submit]").click();
   await page.locator("#txSubmit").click();
   assert.equal(await count(),3);
   await tab("settings");
   page.once("dialog",dialog=>dialog.accept());
   assert.match(await open(password,encoded),/restored/i);
   assert.equal(await count(),2,"Correct password restores encrypted snapshot");
   assert.equal(await page.locator("#encryptedBackupPassword").inputValue(),"");
   console.log("Encrypted VoiceLedger backup acceptance passed at "+width);
   const mainSnapshot=await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1"));
   await tab("settings");
   await page.locator("#businessProfileName").fill("Synthetic second business");
   page.once("dialog",dialog=>dialog.dismiss());
   await page.locator("#businessProfileCreate").click();
   const second=await page.locator("#businessProfileSelect").inputValue();
   assert.match(second,/^[a-f0-9]{32}$/);
   page.once("dialog",dialog=>dialog.accept());
   await page.locator("#businessProfileSwitch").click();
   await tab("settings");
   assert.match(await page.locator("#businessProfileStatus").innerText(),/Active profile: Synthetic second business/);
   assert.match(await ask("What is my income?"),/Recorded income: \$0\.00/);
   await page.locator('button.tab[data-page="voice"]').click();
   await page.locator("#voiceTranscript").fill("income 95 from Test Client for service");
   await page.locator("#parseVoiceBtn").click();
   await page.locator("#quickSaveVoice").click();
   assert.match(await ask("What is my income?"),/Recorded income: \$95\.00/);
   assert.equal(await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1")),mainSnapshot);
   const secondary=await page.evaluate(id=>JSON.parse(localStorage.getItem("voiceledger-pro-local-v1:profile:"+id)),second);
   assert.equal(secondary.transactions.length,1);
   await page.locator("#businessProfileSelect").selectOption("main");
   page.once("dialog",dialog=>dialog.accept());
   await page.locator("#businessProfileSwitch").click();
   assert.match(await ask("What is my income?"),/Recorded income: \$250\.00/);
   assert.equal(await count(),2);
   await page.reload();
   assert.equal(await count(),2);
   await tab("settings");
   await page.locator("#businessProfileSelect").selectOption(second);
   page.once("dialog",dialog=>dialog.accept());
   await page.locator("#businessProfileSwitch").click();
   assert.match(await ask("What is my income?"),/Recorded income: \$95\.00/);
   await page.locator("#businessProfileSelect").selectOption("main");
   page.once("dialog",dialog=>dialog.dismiss());
   await page.locator("#businessProfileSwitch").click();
   assert.match(await ask("What is my income?"),/Recorded income: \$95\.00/);
   await page.locator("#businessProfileSelect").selectOption("main");
   page.once("dialog",dialog=>dialog.accept());
   await page.locator("#businessProfileSwitch").click();
   assert.match(await ask("What is my income?"),/Recorded income: \$250\.00/);
   console.log("Business profile isolation passed at "+width);
   await page.locator("#forecastRun").click();
   assert.match(await page.locator("#forecastResult").innerText(),/Insufficient history/);
   await page.locator('button.tab[data-page="taxes"]').click();
   const reportPromise=page.waitForEvent("download");
   await page.locator("#accountantReport").click();
   const reportFile=await reportPromise;
   const reportChunks=[];for await(const chunk of await reportFile.createReadStream())reportChunks.push(chunk);
   const report=Buffer.concat(reportChunks).toString("utf8");
   assert.match(report,/Recorded income: \$250\.00/);
   assert.match(report,/Recorded cash expenses: \$21\.25/);
   assert.match(report,/Net recorded cash: \$228\.75/);
   assert.match(report,/EXPENSE CATEGORIES/);
   assert.match(report,/MONTHLY ACTIVITY/);
   assert.match(report,/Active business profile only/);
   assert(!report.includes("$95.00"),"Other business income must not leak into report");
   await page.emulateMedia({media:"print"});
   await page.evaluate(()=>{
    window.print=()=>{
     const sheet=document.getElementById("accountantPrintSheet");
     window.__printEvidence={text:sheet.innerText,visible:getComputedStyle(sheet).display!=="none",othersHidden:[...document.body.children].filter(x=>x!==sheet).every(x=>getComputedStyle(x).display==="none")};
    };
   });
   // Click via DOM because print media intentionally hides the regular interface only during report generation.
   await page.locator("#accountantPrint").evaluate(el=>el.click());
   const printEvidence=await page.evaluate(()=>window.__printEvidence);
   assert.equal(printEvidence.visible,true);
   assert.equal(printEvidence.othersHidden,true,"Only the report may print");
   assert.match(printEvidence.text,/Recorded income: \$250\.00/);
   assert.match(printEvidence.text,/Net recorded cash: \$228\.75/);
   assert(!printEvidence.text.includes("$95.00"));
   assert(!printEvidence.text.includes(password));
   assert.equal(await page.locator("#accountantPrintSheet").textContent(),"","Clear print data after use");
   assert.equal(await page.evaluate(()=>document.body.classList.contains("accountant-printing")),false);
   await page.emulateMedia({media:"screen"});
   console.log("Isolated accountant print layout passed at "+width);

   assert.equal(await count(),2);
   // Seed synthetic history using the app's own validated record structure.
   const beforeForecast=await page.evaluate(()=>localStorage.getItem("voiceledger-pro-local-v1"));
   await page.evaluate(()=>{
    const key="voiceledger-pro-local-v1",s=JSON.parse(localStorage.getItem(key));
    const income=s.transactions.find(x=>x.kind==="income"),expense=s.transactions.find(x=>x.kind==="expense"),now=new Date();
    for(let i=1;i<=3;i++){
     const d=new Date(now.getFullYear(),now.getMonth()-i,10);
     const date=d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-10";
     s.transactions.push({...income,id:"forecast-income-"+i,date,amount:1000,demo:false},{...expense,id:"forecast-expense-"+i,date,amount:1500,demo:false});
    }
    localStorage.setItem(key,JSON.stringify(s));
   });
   await page.reload();
   await tab("settings");
   await page.locator("#forecastOpening").fill("1000");
   await page.locator("#forecastMonths").selectOption("3");
   await page.locator("#forecastRun").click();
   const forecast=await page.locator("#forecastResult").innerText();
   assert.match(forecast,/income \$1,000\.00/);
   assert.match(forecast,/expenses \$1,500\.00/);
   assert.match(forecast,/cash shortfall of \$500\.00/);
   await page.evaluate(s=>localStorage.setItem("voiceledger-pro-local-v1",s),beforeForecast);
   await page.reload();
   assert.equal(await count(),2);
   console.log("Accountant report and forecast acceptance passed at "+width);





   for(const section of ["voice","dashboard","ledger","mileage","invoices","taxes","settings"]){
    await page.locator('button.tab[data-page="'+section+'"]').click();
    const result=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze();
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
    const violations=result.violations.map(v=>({id:v.id,impact:v.impact,targets:v.nodes.map(n=>n.target)}));
    console.log(JSON.stringify({width,section,overflow,violations}));
    if(overflow||violations.length) failures.push({width,section,overflow,violations});
   }
  } finally {await context.close();}
 }
} finally {await browser.close();}
assert.equal(failures.length,0,"Responsive/accessibility findings: "+JSON.stringify(failures));
