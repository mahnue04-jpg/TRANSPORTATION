const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(__dirname + '/creative.js', 'utf8');
const parser = source.slice(source.indexOf('  function parseDramaExtraCharacter('), source.indexOf('  function refreshDrama('));
const ctx = vm.createContext({});
vm.runInContext(parser + '\nthis.parseDramaExtraCharacter = parseDramaExtraCharacter;', ctx);

test('complete JSON extras keep pipes inside the description', () => {
  const row = ctx.parseDramaExtraCharacter('{"name":"Nia","description":"Adult neighbor | night shift","voice":"sage"}');
  assert.equal(row.name, 'Nia');
  assert.equal(row.description, 'Adult neighbor | night shift');
  assert.equal(row.voice, 'sage');
});

test('incomplete JSON extras are rejected instead of parsed as pipes', () => {
  assert.equal(ctx.parseDramaExtraCharacter('{"name":"Nia","description":"Adult neighbor | night shift"}'), null);
  assert.equal(ctx.parseDramaExtraCharacter('{not json'), null);
});

test('pipe-delimited extras still parse when the line is not JSON', () => {
  const row = ctx.parseDramaExtraCharacter('Nia|Adult neighbor|sage');
  assert.equal(row.name, 'Nia');
  assert.equal(row.description, 'Adult neighbor');
  assert.equal(row.voice, 'sage');
});

test('drama progress counts only short-drama shots', () => {
  assert.match(source, /transition_note \|\| ""\) !== "movie_studio_import"/);
  assert.match(source, /dramaIndexes\[provider\.brief\.scene_index\]/);
});

test('an incomplete extra-character line blocks the drama save', () => {
  assert.match(source, /Each additional character line must include name, description, and voice/);
  assert.match(source, /dramaExtraCharacters\(\)/);
});
