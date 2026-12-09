import { execSync } from "node:child_process";
import { writeFileSync } from "node:fs";

let sha = (process.env.NOVA_GROWTH_DEPLOY_SHA || "").trim();
if (!sha) {
  try {
    sha = execSync("git rev-parse HEAD", { encoding: "utf8" }).trim();
  } catch {
    sha = "unknown";
  }
}
const short = sha.slice(0, 12);
const contents = `export const DEPLOY_SHA = ${JSON.stringify(sha)};
export const DEPLOY_SHA_SHORT = ${JSON.stringify(short)};
export const DEPLOY_BUILT_AT = ${JSON.stringify(new Date().toISOString())};
`;
writeFileSync(new URL("../lib/deploy-meta.js", import.meta.url), contents);
console.log(`deploy-meta: ${short}`);
