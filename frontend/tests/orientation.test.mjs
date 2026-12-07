import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const source = readFileSync(new URL('../src/static/orientation.js', import.meta.url));
const { orientationDialog, orientationFilters, orientationSummary, readOrientation, writeOrientation } =
  await import('data:text/javascript;base64,' + source.toString('base64'));

function memoryStorage() {
  const data = new Map();
  return { getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) };
}

function testDialog() {
  const handlers = new Map();
  return {
    open: false,
    innerHTML: '',
    addEventListener(type, handler) { handlers.set(type, handler); },
    showModal() { this.open = true; },
    close() { this.open = false; },
    querySelector() { return { focus() {} }; },
    send(type, target) { handlers.get(type)({ target, preventDefault() {} }); },
  };
}

test('une visite sans préférence est distincte d’un parcours passé', () => {
  const storage = memoryStorage();
  assert.equal(readOrientation(storage), null);
  const dialog = testDialog();
  const view = orientationDialog(dialog, value => writeOrientation(storage, value));
  view.open(null);
  assert.match(dialog.innerHTML, /Étape 1 sur 3/);
  dialog.send('cancel', {});
  assert.equal(dialog.open, false);
  assert.deepEqual(readOrientation(storage), { country: '', kind: '', specialty: '', priority: '' });
});

test('les choix survivent à un retour et sont appliqués à la validation', t => {
  const storage = memoryStorage();
  const dialog = testDialog();
  const view = orientationDialog(dialog, value => writeOrientation(storage, value));
  const original = Object.getOwnPropertyDescriptor(globalThis, 'FormData');
  Object.defineProperty(globalThis, 'FormData', { configurable: true, value: function FormData(form) {
    return Object.entries(form);
  } });
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'FormData', original);
    else delete globalThis.FormData;
  });
  view.open(null);
  dialog.send('submit', { specialty: 'Imagerie médicale' });
  assert.match(dialog.innerHTML, /Étape 2 sur 3/);
  dialog.send('change', { name: 'country', value: 'FR' });
  dialog.send('click', { closest: selector => selector === '[data-orientation-back]' });
  assert.match(dialog.innerHTML, /value="Imagerie médicale" checked/);
  dialog.send('submit', { specialty: 'Imagerie médicale' });
  assert.match(dialog.innerHTML, /value="FR" checked/);
  dialog.send('submit', { kind: 'pfe', country: 'FR' });
  assert.match(dialog.innerHTML, /Étape 3 sur 3/);
  dialog.send('submit', { priority: 'supervision' });
  assert.equal(dialog.open, false);
  const saved = readOrientation(storage);
  assert.deepEqual(orientationFilters(saved), { country: 'FR', kind: 'pfe', specialty: 'Imagerie médicale' });
  assert.deepEqual(orientationSummary(saved), ['Imagerie médicale', 'France', 'PFE', 'Qualité de l’encadrement']);
  view.open(saved);
  assert.match(dialog.innerHTML, /data-orientation-dismiss>Fermer/);
  dialog.send('change', { name: 'specialty', value: 'Santé numérique' });
  dialog.send('cancel', {});
  assert.deepEqual(readOrientation(storage), saved);
});

test('le texte du CV reste temporaire et seuls les filtres validés sont enregistrés', async t => {
  const resumeSource = readFileSync(new URL('../src/static/resume.js', import.meta.url));
  const { resumeSetup } = await import('data:text/javascript;base64,' + resumeSource.toString('base64'));
  const storage = memoryStorage();
  const dialog = testDialog();
  const focus = { focus() {} };
  dialog.querySelector = selector => selector === '#resume-skill' ? { value: 'IRM' } : focus;
  dialog.replaceChildren = () => { dialog.innerHTML = ''; };
  const api = {
    async read() { return { text: 'Projet en imagerie médicale avec IRM <exemple>' }; },
    async recommend(text, profile) {
      assert.match(text, /avec IRM/);
      assert.equal(profile.country, 'FR');
      return { specialty: 'Imagerie médicale', skills: [{ label: 'IRM', count: 1 }], count: 7, mode: 'gemini' };
    },
  };
  const original = Object.getOwnPropertyDescriptor(globalThis, 'FormData');
  Object.defineProperty(globalThis, 'FormData', { configurable: true, value: function FormData(form) {
    return Object.entries(form);
  } });
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'FormData', original);
    else delete globalThis.FormData;
  });
  const view = orientationDialog(dialog, value => writeOrientation(storage, value),
    (element, update, render, finish) => resumeSetup(element, api, update, render, finish));
  const button = resume => ({ closest: selector => selector === '[data-resume]' ? { dataset: { resume } } : null });
  view.open(null);
  dialog.send('submit', { specialty: '' });
  dialog.send('submit', { country: 'FR' });
  dialog.send('change', { id: 'resume-file', files: [{ name: 'cv.pdf', size: 800 }] });
  await Promise.resolve();
  assert.match(dialog.innerHTML, /IRM &lt;exemple&gt;/);
  assert.equal(readOrientation(storage), null);
  dialog.send('click', button('recommend'));
  await Promise.resolve();
  assert.match(dialog.innerHTML, /Suggestion Gemini/);
  assert.match(dialog.innerHTML, /value="IRM" selected/);
  assert.doesNotMatch(dialog.innerHTML, /&lt;exemple&gt;/);
  dialog.send('click', button('apply'));
  assert.equal(dialog.open, false);
  assert.deepEqual(orientationFilters(readOrientation(storage)), {
    country: 'FR', kind: '', specialty: 'Imagerie médicale', skill: 'IRM',
  });
  assert.equal(dialog.innerHTML, '');
});
