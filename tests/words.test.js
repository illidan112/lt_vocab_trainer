import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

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
