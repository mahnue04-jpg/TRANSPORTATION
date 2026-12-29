const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(__dirname + '/movie-studio.js', 'utf8');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
const css = fs.readFileSync(__dirname + '/creative.css', 'utf8');

test('character cards expose edit, replace, preview, download, and recoverable removal', () => {
  assert.match(html, /id="movie-character-profile"/);
  assert.match(html, /id="movie-removed-characters"/);
  assert.match(source, /movie-character-preview/);
  assert.match(source, /movie-character-download/);
  assert.match(source, /movie-character-save/);
  assert.match(source, /movie-character-replace/);
  assert.match(source, /movie-character-remove-confirm/);
  assert.match(source, /movie-character-restore/);
  assert.match(source, /acknowledge_scene_usage/);
  assert.match(source, /\/movie-studio\/characters\//);
  assert.match(source, /assets\/" \+ encodeURIComponent\(assetId\) \+ "\/file/);
});

test('character management stays on the signed-in owner file route', () => {
  assert.match(source, /Reference image preview requires the signed-in owner session/);
  assert.doesNotMatch(source, /img alt=.*src="\/private\/nova-creative/);
  assert.match(css, /\.movie-library-edit\[hidden\]/);
  assert.match(css, /\.movie-library-remove\[hidden\]/);
});

test('preview reports failure when the owner file request fails, even with an older image showing', async () => {
  const ctx = vm.createContext({ cachedImage: async () => '', token: () => 't', activeProjectId: () => 'p' });
  vm.runInContext(source.slice(source.indexOf('  async function showImage('), source.indexOf('  function renderMovieStudio(')), ctx);
  const img = { src: 'data:old', style: {}, isConnected: true };
  assert.equal(await ctx.showImage(img, 'p', 'a'), false);
  ctx.cachedImage = async () => 'data:new';
  assert.equal(await ctx.showImage(img, 'p', 'a'), true);
  assert.equal(img.src, 'data:new');
  assert.match(source, /if \(!opened\) throw/);
});

test('a scene left without a speaker is not shown as spoken by its first character', () => {
  assert.match(source, /scene\.speaker_id \|\| \(scene\.assignment_locked \? "" : scene\.character_id\)/);
});

test('replacing an image warns only when a selected pose belonged to the old image', () => {
  const ctx = vm.createContext({});
  vm.runInContext(source.slice(source.indexOf('  function poseNeedsReselection('), source.indexOf('  function bindCharacterLibraryActions(')), ctx);
  const state = (manifest) => ({ package: { characters: [{ id: 'c', rig_id: 'r', image_asset_id: 'new' }], rigs: [{ id: 'r', manifest }] } });
  assert.equal(ctx.poseNeedsReselection(state({ source_crop: {}, source_image_asset_id: 'old' }), 'c'), true);
  assert.equal(ctx.poseNeedsReselection(state({ source_crop: {}, source_image_asset_id: 'new' }), 'c'), false);
  assert.equal(ctx.poseNeedsReselection(state({ parts: [] }), 'c'), false);
});

test('a line recording import clears its line so the next default voice cannot replace it', async () => {
  const start = source.indexOf('  bind("movie-import-voice"');
  const fields = { 'movie-voice-authorized': { checked: true }, 'movie-voice-name': { value: 'A' }, 'movie-voice-line': { value: '3' }, 'movie-voice-duration': { value: '2' }, 'movie-voice-file': { value: 'a.wav' }, 'movie-voice-offscreen': { checked: true } };
  let click; let result = {}; const sent = []; const banners = [];
  const ctx = vm.createContext({ $: (id) => fields[id], bind: (id, fn) => { click = fn; }, fileOf: () => ({}), showBanner: (text) => banners.push(text), importFile: async (path, file, extra) => { sent.push(extra.dialogue_line); return result; } });
  vm.runInContext(source.slice(start, source.indexOf('  bind("movie-import-sfx"')), ctx);
  await click();
  assert.match(banners[0], /dialogue line 3/);
  assert.deepEqual(['line', 'duration', 'file'].map((name) => fields['movie-voice-' + name].value), ['', '', '']);
  result = undefined;
  await click();
  assert.deepEqual(sent, ['3', '0']);
  assert.equal(banners.length, 1, 'no success message when nothing was imported');
});
