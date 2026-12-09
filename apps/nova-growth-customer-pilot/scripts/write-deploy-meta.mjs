import { execSync } from "node:child_process";
import { existsSync, writeFileSync } from "node:fs";

const metaUrl = new URL("../lib/deploy-meta.js", import.meta.url);
const metaPath = metaUrl.pathname;

let sha = (process.env.NOVA_GROWTH_DEPLOY_SHA || "").trim();
if (!sha) {
  try {
    sha = execSync("git rev-parse HEAD", { encoding: "utf8" }).trim();
  } catch {
    sha = "";
  }
}

// Hosted builds often lack git: keep the committed marker so /api/version stays meaningful.
if (!sha) {
  if (existsSync(metaPath)) {
    console.log("deploy-meta: keeping committed file (no env SHA / git)");
    process.exit(0);
  }
  sha = "unknown";
}

const short = sha.slice(0, 12);
const contents = `export const DEPLOY_SHA = ${JSON.stringify(sha)};
export const DEPLOY_SHA_SHORT = ${JSON.stringify(short)};
export const DEPLOY_BUILT_AT = ${JSON.stringify(new Date().toISOString())};
`;
writeFileSync(metaPath, contents);
console.log(`deploy-meta: ${short}`);
