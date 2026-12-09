import { execSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

const metaUrl = new URL("../lib/deploy-meta.js", import.meta.url);
const metaPath = metaUrl.pathname;

if (process.env.DEPLOY_META_KEEP === "1" && existsSync(metaPath)) {
  console.log("deploy-meta: keeping committed file (DEPLOY_META_KEEP=1)");
  process.exit(0);
}

let sha = (process.env.NOVA_GROWTH_DEPLOY_SHA || "").trim();
if (!sha) {
  try {
    sha = execSync("git rev-parse HEAD", { encoding: "utf8" }).trim();
  } catch {
    if (existsSync(metaPath)) {
      console.log("deploy-meta: keeping committed file (git unavailable)");
      process.exit(0);
    }
    sha = "unknown";
  }
}
const short = sha.slice(0, 12);
const contents = `export const DEPLOY_SHA = ${JSON.stringify(sha)};
export const DEPLOY_SHA_SHORT = ${JSON.stringify(short)};
export const DEPLOY_BUILT_AT = ${JSON.stringify(new Date().toISOString())};
`;
writeFileSync(metaPath, contents);
console.log(`deploy-meta: ${short}`);
