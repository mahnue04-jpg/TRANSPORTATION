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
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"Horizontal overflow at "+width);
  await page.locator("summary").focus();
  await page.keyboard.press("Enter");
  assert(await page.locator("details").evaluate(el=>el.open),"Keyboard expansion failed");
  await page.locator("#spent").fill("51000");
  await page.locator('button[type="submit"]').click();
  assert.match(await page.locator("#rVariance").innerText(),/-/);
  const result=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze();
  console.log(JSON.stringify({width,violations:result.violations.map(v=>({id:v.id,impact:v.impact,targets:v.nodes.map(n=>n.target)}))}));
  assert.equal(result.violations.length,0,"Automated accessibility violations at "+width);
  await context.close();
 }
} finally {await browser.close();}
