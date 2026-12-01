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
  const result=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze();
  console.log(JSON.stringify({width,violations:result.violations.map(v=>({id:v.id,impact:v.impact,targets:v.nodes.map(n=>n.target)}))}));
  assert.equal(result.violations.length,0,"Automated accessibility violations at "+width);
  await context.close();
 }
} finally {await browser.close();}
