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
  assert.match(js, /setTimeout\(function \(\) \{\s*URL\.revokeObjectURL\(url\);/);
  assert.doesNotMatch(js, /openai/i);
  assert.doesNotMatch(js, /magical forest/i);
});
