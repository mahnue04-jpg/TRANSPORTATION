const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(__dirname + '/movie-studio.js', 'utf8');

function element(id, extras) {
  const listeners = {};
  const node = Object.assign({
    id,
    value: '',
    checked: false,
    hidden: false,
    disabled: false,
    textContent: '',
    innerHTML: '',
    files: [],
    dataset: {},
    style: {},
    classList: {remove() {}, toggle() {}},
    addEventListener(event, handler) {
      listeners[event] = handler;
    },
    removeAttribute() {},
    querySelectorAll() { return []; },
    async click() {
      if (listeners.click) await listeners.click();
    },
    change() {
      if (listeners.change) listeners.change();
    },
  }, extras || {});
  return node;
}

function setup(options) {
  const store = {amicor_nova_creative_active_project: options.projectId || 'project-a'};
  const posts = [];
  const ids = [
    'movie-studio-status', 'banner', 'movie-character-library', 'movie-dialogue-list',
    'movie-scene-board', 'movie-missing-assets', 'movie-production-gate', 'movie-production-kind',
    'movie-character-role', 'movie-character-name', 'movie-character-clothing', 'movie-character-file',
    'movie-character-authorized', 'movie-import-character', 'movie-reload-project',
    'movie-import-storyboard', 'movie-import-script', 'movie-import-environment', 'movie-import-voice',
    'movie-import-sfx', 'movie-import-soundtrack', 'movie-import-rig', 'movie-import-movement',
    'movie-save-assignments', 'movie-save-project', 'movie-bind-renderer', 'movie-preview-frame',
    'movie-produce', 'movie-render-plan', 'movie-frame-preview',
  ];
  const elements = {};
  ids.forEach(function (id) { elements[id] = element(id); });
  elements['movie-character-role'].value = 'main';
  elements['movie-character-authorized'].checked = true;
  elements['movie-character-file'].files = [{name: 'crowd.png'}];
  elements['movie-character-name'].value = options.name || 'Library Crowd';

  const pack = {
    production_kind: '',
    characters: [{id: 'mlib_crowd', name: 'Library Crowd', role: 'crowd', clothing: ''}],
    dialogue: [],
    scenes: [],
    environments: [],
    movements: [],
    voices: [],
    soundtracks: [],
    sfx: [],
  };

  class FormData {
    constructor() { this.fields = {}; }
    append(key, value) { this.fields[key] = value; }
  }

  const context = {
    console,
    FormData,
    localStorage: {
      getItem(key) { return store[key] || ''; },
      setItem(key, value) { store[key] = String(value); },
      removeItem(key) { delete store[key]; },
    },
    document: {
      getElementById(id) { return elements[id] || null; },
      querySelectorAll() { return []; },
      querySelector() { return null; },
    },
    fetch: async function (path, init) {
      const method = (init && init.method) || 'GET';
      if (method === 'POST' && String(path).indexOf('/characters/image') >= 0) {
        posts.push({path: String(path), fields: init.body.fields});
        return {
          ok: true,
          json: async () => ({package: pack, missing_assets: []}),
        };
      }
      return {
        ok: true,
        json: async () => ({package: pack, missing_assets: []}),
        blob: async () => ({}),
      };
    },
  };
  context.window = context;
  vm.runInNewContext(source, context);
  return {context, elements, posts, store};
}

test('reload before the first project note still copies the saved character role', async function () {
  const env = setup({projectId: 'project-a'});
  await env.elements['movie-reload-project'].click();
  env.elements['movie-character-name'].change();
  assert.equal(env.elements['movie-character-role'].value, 'crowd');
});

test('reimport before the first project note keeps the saved role', async function () {
  const env = setup({projectId: 'project-a'});
  await env.elements['movie-reload-project'].click();
  await env.elements['movie-import-character'].click();
  assert.equal(env.posts.length, 1);
  assert.equal(env.posts[0].fields.role, 'crowd');
  assert.equal(env.posts[0].fields.name, 'Library Crowd');
});

test('reimport omits the default role when the library has not loaded', async function () {
  const env = setup({projectId: 'project-a'});
  await env.elements['movie-import-character'].click();
  assert.equal(env.posts.length, 1);
  assert.equal(env.posts[0].fields.role, '');
});

test('an explicit role choice is still sent on reimport', async function () {
  const env = setup({projectId: 'project-a'});
  await env.elements['movie-reload-project'].click();
  env.elements['movie-character-role'].value = 'main';
  env.elements['movie-character-role'].change();
  await env.elements['movie-import-character'].click();
  assert.equal(env.posts[0].fields.role, 'main');
});

test('a project switch does not copy the previous library role', async function () {
  const env = setup({projectId: 'project-a'});
  await env.elements['movie-reload-project'].click();
  env.context.noteMovieStudioProject('project-a');
  env.store.amicor_nova_creative_active_project = 'project-b';
  env.context.noteMovieStudioProject('project-b');
  env.elements['movie-character-name'].value = 'Library Crowd';
  env.elements['movie-character-name'].change();
  assert.equal(env.elements['movie-character-role'].value, 'main');
  assert.equal(env.elements['movie-character-role'].dataset.copied || '', '');
});
