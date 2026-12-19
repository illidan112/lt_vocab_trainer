import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

test('paired nouns share one accented heading and have separate case forms', () => {
  const words = JSON.parse(readFileSync(new URL('../data/words.json', import.meta.url), 'utf8'));
  const nouns = words.filter((word) => word.partOfSpeech === 'noun');
  const pairs = nouns.filter(({ forms }) => forms.m || forms.f);
  const byId = new Map(pairs.map((entry) => [entry.id, entry]));
  for (const id of [
    'darbuotojas',
    'draugas',
    'gidas',
    'gydytojas',
    'kaimynas',
    'ligonis',
    'mokinys',
    'mokytojas',
    'pacientas',
    'padavėjas',
    'pardavėjas',
    'pažįstamas',
    'pirkėjas',
    'policininkas',
    'senelis',
    'studentas',
    'turistas',
    'vadovas',
    'vairuotojas',
  ]) {
    assert.ok(byId.has(id), id);
  }
  assert.deepEqual(byId.get('senelis').forms, {
    m: { nominative: 'senelis', genitive: 'senelio' },
    f: { nominative: 'senelė', genitive: 'senelės' },
  });
  for (const { id, displayWord, forms } of pairs) {
    if ('number' in forms) assert.equal(forms.number, 'plural', id);
    const headings = displayWord.split(', ');
    assert.equal(headings.length, 2, id);
    for (const [index, gender] of ['m', 'f'].entries()) {
      const group = forms[gender];
      assert.deepEqual(Object.keys(group).sort(), ['genitive', 'nominative'], id);
      assert.ok(group.genitive.trim(), id);
      const accented = headings[index].normalize('NFD');
      assert.match(accented, /[\u0300\u0301\u0303]/u, id);
      assert.equal(
        accented.replace(/[\u0300\u0301\u0303]/gu, '').normalize('NFC'),
        group.nominative,
        id,
      );
    }
    assert.ok(!nouns.some((entry) => entry.word === forms.f.nominative), id);
  }
  assert.equal(nouns.find(({ id }) => id === 'namas').forms.number, 'singular');
  assert.equal(nouns.find(({ id }) => id === 'durys').forms.number, 'plural');
  assert.equal(nouns.find(({ id }) => id === 'kinas').forms.nominative, 'kinas');
});

test('verb headings match the three principal forms except for norėčiau', () => {
  const words = JSON.parse(readFileSync(new URL('../data/words.json', import.meta.url), 'utf8'));
  const verbs = words.filter((word) => word.partOfSpeech === 'verb');
  assert.equal(verbs.find((word) => word.id === 'norėčiau')?.displayWord, 'Norė́čiau…');
  for (const { id, displayWord, forms } of verbs) {
    if (id === 'norėčiau') continue;
    // Remove stress marks while preserving Lithuanian letters.
    const heading = displayWord
      .normalize('NFD')
      .replace(/[\u0300\u0301\u0303]/g, '')
      .normalize('NFC');
    assert.deepEqual(heading.split(', '), [forms.infinitive, forms.present3, forms.past3], id);
  }
});
