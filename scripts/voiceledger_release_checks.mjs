import { chromium } from "playwright";
import assert from "node:assert/strict";

const browser = await chromium.launch({ headless: true });
const base = "http://127.0.0.1:8765/";
const results = [];

function pass(name) {
  results.push(name);
  console.log("PASS " + name);
}

async function openPage() {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  await page.goto(base);
  return { context, page };
}

async function saveTyped(page, kind, amount, description) {
  await page.locator('button.tab[data-page="ledger"]').click();
  await page.locator("#txKind").selectOption(kind);
  await page.locator("#txAmount").fill(String(amount));
  await page.locator("#txDescription").fill(description);
  await page.locator("#txSubmit").click();
}

try {
  {
    const { context, page } = await openPage();
    try {
      await saveTyped(page, "income", "100", "Period income");
      await saveTyped(page, "expense", "40", "Period expense");
      await page.locator('button.tab[data-page="taxes"]').click();
      const daily = await page.locator("#periodReportResult").innerText();
      assert.match(daily, /Daily /);
      assert.match(daily, /Income \$100\.00/);
      assert.match(daily, /Expenses \$40\.00/);
      assert.match(daily, /Net \$60\.00/);
      assert.match(daily, /Demo records excluded/);
      for (const span of ["weekly", "monthly", "yearly"]) {
        await page.locator("#periodReportSpan").selectOption(span);
        const text = await page.locator("#periodReportResult").innerText();
        assert.match(text, /Income \$100\.00/);
        assert.match(text, /Expenses \$40\.00/);
        assert.match(text, /Net \$60\.00/);
      }
      await page.locator('button.tab[data-page="settings"]').click();
      const realBefore = await page.evaluate(() => JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")).transactions.filter(t => !t.demo).length);
      assert.equal(realBefore, 2);
      assert.equal(await page.locator("#k-income").textContent(), "$100.00");
      page.once("dialog", dialog => dialog.dismiss());
      await page.locator("#loadSampleEvaluation").click();
      assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")).transactions.filter(t => !t.demo).length), 2);
      page.once("dialog", dialog => dialog.accept());
      await page.locator("#loadSampleEvaluation").click();
      const after = await page.evaluate(() => JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")));
      assert.equal(after.transactions.filter(t => !t.demo).length, 2, "Sample data must not change the real transaction count");
      assert.equal(after.transactions.filter(t => t.demo).length, 2);
      assert.equal(after.trips.filter(t => t.demo).length, 1);
      assert.ok(after.transactions.filter(t => t.demo).every(t => t.demo === true));
      assert.equal(await page.locator("#k-income").textContent(), "$100.00");
      const report = await page.locator("#periodReportResult").textContent();
      assert.match(report, /Income \$100\.00/);
      assert.match(report, /Net \$60\.00/);
      pass("period report math and sample data exclusion");
    } finally { await context.close(); }
  }

  {
    const { context, page } = await openPage();
    try {
      await page.locator('button.tab[data-page="settings"]').click();
      await page.locator("#voiceLanguageSelect").selectOption("es-ES");
      await page.locator('button.tab[data-page="voice"]').click();
      await page.locator("#voiceTranscript").fill("Ingreso 250 por servicios");
      await page.locator("#parseVoiceBtn").click();
      assert.match(await page.locator("#voicePreview").innerText(), /Financial interpretation for this speech language is not yet verified/);
      assert.equal(await page.locator("#quickSaveVoice").count(), 0);
      assert.equal(await page.locator("#voiceConfirmAmount").inputValue(), "");
      const count = () => page.evaluate(() => JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")).transactions.length);
      assert.equal(await count(), 0);
      for (const bad of ["", "0", "0.00", "abc", "-4"]) {
        await page.locator("#voiceConfirmAmount").fill(bad);
        await page.locator("#voiceConfirmSave").click();
        assert.equal(await count(), 0, "Rejected amount must not save: " + JSON.stringify(bad));
      }
      await page.locator("#voiceConfirmKind").selectOption("income");
      await page.locator("#voiceConfirmAmount").fill("250");
      page.once("dialog", dialog => dialog.dismiss());
      await page.locator("#voiceConfirmSave").click();
      assert.equal(await count(), 0, "Dismissed confirmation must not save");
      await page.locator("#voiceConfirmAmount").fill("250.00");
      const accepted = new Promise(resolve => page.once("dialog", async dialog => { resolve(dialog.message()); await dialog.accept(); }));
      await page.locator("#voiceConfirmSave").click();
      assert.match(await accepted, /Save this income/);
      assert.equal(await count(), 1);
      await page.locator('button.tab[data-page="settings"]').click();
      await page.locator("#voiceLanguageSelect").selectOption("es-ES");
      await page.locator('button.tab[data-page="voice"]').click();
      await page.locator("#voiceTranscript").fill("Ingreso 250 por servicios");
      await page.locator("#parseVoiceBtn").click();
      await page.locator("#voiceConfirmAmount").fill("250");
      const duplicate = new Promise(resolve => page.once("dialog", async dialog => { resolve(dialog.message()); await dialog.dismiss(); }));
      await page.locator("#voiceConfirmSave").click();
      assert.match(await duplicate, /same date and amount/);
      assert.equal(await count(), 1, "Duplicate warning cancellation keeps the ledger");
      pass("non-English confirmation worksheet");
    } finally { await context.close(); }
  }

  {
    const { context, page } = await openPage();
    try {
      const password = "Release-Check-Lock-1";
      await saveTyped(page, "income", "80", "Lock check income");
      const before = await page.evaluate(() => localStorage.getItem("voiceledger-pro-local-v1"));
      assert.equal(JSON.parse(before).transactions.length, 1);
      await page.locator('button.tab[data-page="settings"]').click();
      await page.locator("#appLockNewPassword").fill(password);
      await page.locator("#appLockSet").click();
      await page.waitForFunction(() => /saved on this browser/i.test(document.getElementById("appLockStatus").textContent), null, { timeout: 60000 });
      const lockRaw = await page.evaluate(() => localStorage.getItem("voiceledger-pro-lock-v1"));
      assert.ok(lockRaw, "Lock record stored");
      assert.equal(lockRaw.includes(password), false, "Password must not be stored");
      const lock = JSON.parse(lockRaw);
      assert.equal(lock.format, "voiceledger-lock-v1");
      assert.match(lock.salt, /^[a-f0-9]{32}$/);
      assert.match(lock.hash, /^[a-f0-9]{64}$/);
      assert.equal(await page.evaluate(() => localStorage.getItem("voiceledger-pro-local-v1")), before);
      const locked = await context.newPage();
      await locked.goto(base);
      await locked.locator("#appLockUnlock").waitFor({ state: "visible" });
      assert.equal(await locked.locator("body").innerText().then(t => t.includes("Lock check income")), false);
      await locked.locator("#appLockUnlockPassword").fill("wrong-password-value");
      await locked.locator("#appLockUnlock").click();
      await locked.waitForFunction(() => /Wrong password/i.test(document.getElementById("appLockGateStatus").textContent), null, { timeout: 60000 });
      assert.equal(await locked.evaluate(() => localStorage.getItem("voiceledger-pro-local-v1")), before);
      assert.equal(await locked.locator("body").innerText().then(t => t.includes("Lock check income")), false);
      await locked.locator("#appLockUnlockPassword").fill(password);
      await locked.locator("#appLockUnlock").click();
      await locked.locator("#appLockGate").waitFor({ state: "hidden", timeout: 60000 });
      await locked.locator('button.tab[data-page="ledger"]').click();
      assert.match(await locked.locator("#txRows").innerText(), /Lock check income/);
      assert.equal(await locked.evaluate(() => JSON.parse(localStorage.getItem("voiceledger-pro-local-v1")).transactions.length), 1);
      assert.equal(await locked.evaluate(() => localStorage.getItem("voiceledger-pro-local-v1")), before);
      pass("optional app password");
    } finally { await context.close(); }
  }

  {
    const { context, page } = await openPage();
    try {
      await saveTyped(page, "income", "15", "Guidance keep income");
      const before = await page.evaluate(() => localStorage.getItem("voiceledger-pro-local-v1"));
      await page.locator('button.tab[data-page="voice"]').click();
      await page.locator("#dismissGuidance").click();
      assert.equal(await page.evaluate(() => localStorage.getItem("voiceledger-pro-guidance-dismissed")), "1");
      assert.equal(await page.evaluate(() => localStorage.getItem("voiceledger-pro-local-v1")), before);
      assert.equal(JSON.parse(before).transactions.length, 1);
      pass("dismiss guidance keeps data");
    } finally { await context.close(); }
  }
} finally {
  await browser.close();
}

assert.equal(results.length, 4, "Expected 4 release checks, saw " + results.join(", "));
console.log("VoiceLedger release checks passed: " + results.length);
