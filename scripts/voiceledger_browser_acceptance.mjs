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
   await page.goto("http://127.0.0.1:8765/");
   const count=()=>page.evaluate(()=>JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")).transactions.length);
   assert.equal(await count(),0,"Fresh ledger must be empty");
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
    await page.locator("#localInsightsQuestion").fill(question);
    await page.locator("#localInsightsForm button[type=submit]").click();
    return await page.locator("#localInsightsAnswer").textContent();
   };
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
   page.once("dialog",dialog=>dialog.accept());
   assert.match(await open(password,encoded),/restored/i);
   assert.equal(await count(),2,"Correct password restores encrypted snapshot");
   assert.equal(await page.locator("#encryptedBackupPassword").inputValue(),"");
   console.log("Encrypted VoiceLedger backup acceptance passed at "+width);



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
