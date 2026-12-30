const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const js = fs.readFileSync(path.join(__dirname, "director-v2.js"), "utf8");

test("director panel is hidden until the V2 flag enables it", () => {
  assert.match(html, /id="director-v2-panel"/);
  assert.match(html, /id="director-v2-start"/);
  assert.match(html, /Start a project/);
  assert.match(html, /Guided \(default\)/);
  const tag = html.split('id="director-v2-panel"')[1].split(">")[0];
  assert.match(tag, /hidden/);
});

test("seven workspaces remain after director markup", () => {
  for (const name of ["dashboard", "movie", "commercial", "music", "image", "media", "production"]) {
    assert.match(html, new RegExp(`data-workspace-link="${name}"`));
  }
  assert.match(html, /id="movie-studio"/);
  assert.match(html, /id="project-create-btn"/);
});

test("director script talks only to the flagged v2 API", () => {
  assert.match(js, /\/api\/nova\/creative\/director\/v2\/status/);
  assert.match(js, /Live AI /);
  assert.match(html, /id="director-v2-artifacts"/);
  assert.match(js, /\/artifacts\//);
  assert.match(js, /downloadArtifact/);
  assert.match(js, /revokeObjectUrls/);
  assert.match(js, /replaceVideoPlayer/);
  assert.match(js, /fileArtifactName/);
  assert.doesNotMatch(js, /60 \* 1000/);
  assert.doesNotMatch(js, /openai/i);
  assert.doesNotMatch(js, /magical forest/i);
});

test("director remounts after in-place auth and ignores stale responses", () => {
  assert.match(js, /amicor:session-recovered/);
  assert.match(js, /amicor:session-invalid/);
  assert.match(js, /requestGeneration/);
  assert.match(js, /AbortController/);
  assert.match(js, /__stale/);
  assert.match(js, /AmiCorDirectorV2/);
  assert.match(html, /id="director-v2-back"/);
  assert.match(html, /id="director-v2-retry"/);
  assert.match(html, /id="director-v2-cancel"/);
  assert.match(html, /id="director-v2-next-action"/);
  assert.match(js, /Download your private file/);
  assert.match(js, /setupSpeech/);
  assert.match(js, /chooseCategory/);
  assert.match(js, /inFlightCount/);
  assert.match(js, /authFetch/);
  assert.match(js, /data-director-files/);
  assert.match(js, /That would restart the plan/);
  assert.match(js, /forced_refresh/);
  assert.match(js, /res\.status === 401/);
  assert.match(js, /action === "resume_or_export"/);
  assert.match(js, /action === "resume" \|\| action === "poll_status"/);
  assert.doesNotMatch(js, /action === "resume_or_export" \|\| action === "resume"/);
  assert.match(js, /lastState && lastState\.stage\) === "approved_render"/);
  assert.match(html, /id="director-v2-library"/);
  assert.match(js, /uploadLibrary/);
  assert.match(js, /FormData/);
  assert.match(js, /\/library/);
  assert.match(js, /action === "revise_scene"/);
  assert.match(js, /full_length/);
  assert.match(js, /category === "movie"/);
  assert.match(js, /pendingFullLength/);
  assert.match(js, /payload\.full_length = true/);
  assert.match(js, /movieFullLengthPayload/);
  assert.match(js, /Continue or Retry retries it/);
  assert.match(js, /is still requested/);
  assert.match(js, /if \(pendingFullLength\) return runAction\("export_deliverable", movieFullLengthPayload\(\)\)/);
  assert.match(js, /pendingFullLength \|\| \(state && \(state\.status === "failed"/);
  assert.match(js, /state\.pending_full_length/);
  assert.match(js, /state\.category === "movie" && state\.pending_full_length/);
  assert.match(js, /action_result\.full_length === true/);
  assert.match(js, /inFlightCount = 0/);
  assert.match(js, /if \(isCurrent\(generation\)\) \{\n        inFlightCount = Math.max\(0, inFlightCount - 1\)/);
  assert.match(js, /director-v2-back"\)\) \$\("director-v2-back"\)\.addEventListener/);
  assert.match(js, /bumpGeneration\(\);\n      inFlightCount = 0;\n      withStatus\(function \(\) \{ return runAction\("back"/);
  assert.match(js, /action !== "export_deliverable"\) pendingFullLength = false/);
  assert.match(js, /action === "cancel" \|\| action === "pause" \|\| action === "back" \|\| action === "start_local_preview"/);
  assert.match(js, /return runAction\("export_deliverable", \{\}\)/);
  assert.match(js, /action_result\.full_length === true/);
  assert.doesNotMatch(js, /restoreProductionComposer/);
  assert.doesNotMatch(js, /Object\.assign\(\{\}, payload, \{ full_length: true \}\)/);
  assert.match(js, /movieInput\.value = ""/);
  assert.match(js, /\$\("director-v2-input"\)\.value = ""/);
  assert.match(js, /Edit this scene/);
  assert.match(js, /Type a scene heading/);
  assert.match(js, /scene\\s\+/);
  assert.doesNotMatch(js, /\?:scene\\s\*/);
  assert.doesNotMatch(js, /payload\.dialogue = draft\.slice/);
});
