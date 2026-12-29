const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');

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
