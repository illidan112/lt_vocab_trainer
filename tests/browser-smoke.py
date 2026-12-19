"""Run UI smoke checks in an installed Chromium browser with an isolated profile."""
import functools
import http.server
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
APP_VERSION = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))['version']
BROWSER = next((Path(path) for path in (
    os.environ.get('BROWSER', ''),
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
) if path and Path(path).is_file()), None)
if BROWSER is None:
    raise SystemExit('Set BROWSER to the path of a Chromium browser.')

PAGE = '''<!doctype html><meta charset="utf-8"><body>
<pre id="result">RUNNING</pre><iframe id="app" src="/"></iframe>
<script type="module">
import { STORAGE_KEY } from '/js/core.js';
const expectedVersion = __APP_VERSION__;
const frame = document.getElementById('app');
const result = document.getElementById('result');
const assert = (condition, message) => { if (!condition) throw Error(message); };
const pause = () => new Promise(resolve => setTimeout(resolve, 50));
const ready = async (selector = '[data-action="add"]') => {
  for (let i = 0; i < 100; i++) {
    if (frame.contentDocument.querySelector(selector)) return;
    await pause();
  }
  throw Error('App did not render');
};
const reload = async selector => {
  await new Promise(resolve => {
    frame.onload = resolve;
    frame.contentWindow.location.reload();
  });
  await ready(selector);
};
const state = () => JSON.parse(localStorage.getItem(STORAGE_KEY));
const click = action => frame.contentDocument.querySelector(`[data-action="${action}"]`).click();
const counter = () => frame.contentDocument.querySelector('.navigation span').textContent;
const pressListen = () => {
  const doc = frame.contentDocument;
  const button = doc.querySelector('[data-action="speak"]');
  button.scrollIntoView({ block: 'center' });
  const rect = button.getBoundingClientRect();
  assert(rect.height >= 44 && button.contains(doc.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)), 'Listen button is unreachable');
  button.focus();
  button.click();
  assert(doc.activeElement === button, 'Listening lost focus');
};
const checkPlayback = async word => {
  const saved = localStorage.getItem(STORAGE_KEY);
  const media = frame.contentWindow.HTMLMediaElement.prototype;
  const play = media.play;
  let audio, started;
  // Exercise the real MP3 decoder without sending sound to the user's speakers.
  media.play = function () {
    audio = this;
    audio.muted = true;
    started = play.call(audio);
    return started;
  };
  try {
    pressListen();
    assert(audio && word.audio && new URL(audio.src).pathname === word.audio, 'Incorrect recording');
    try {
      await started;
    } catch (error) {
      throw Error('Playback failed for ' + word.id + ': ' + error + ' (media error ' + audio.error?.message + ')');
    }
    assert(!audio.paused && audio.duration > 0, 'Recording did not start');
    assert(frame.contentDocument.getElementById('notice').hidden, 'Unexpected playback warning');
    assert(localStorage.getItem(STORAGE_KEY) === saved, 'Listening changed progress');
    return audio;
  } finally {
    media.play = play;
  }
};
const checkExample = word => {
  const doc = frame.contentDocument;
  const button = doc.querySelector('.example-toggle');
  const translation = doc.getElementById('example-translation');
  const saved = localStorage.getItem(STORAGE_KEY);
  assert(button?.textContent.trim() === word.example, 'Example sentence is not the toggle');
  assert(button.tagName === 'BUTTON' && button.type === 'button', 'Example needs native keyboard support');
  assert(button.getAttribute('aria-controls') === translation.id, 'Example does not identify its translation');
  assert(translation.hidden && button.getAttribute('aria-expanded') === 'false', 'Example translation must start hidden');
  assert(translation.getBoundingClientRect().height === 0, 'Hidden translation occupies space');
  const style = frame.contentWindow.getComputedStyle(button);
  assert(style.backgroundColor === 'rgba(0, 0, 0, 0)' && style.borderTopWidth === '0px', 'Example looks like a filled or bordered button');
  assert(button.getBoundingClientRect().height >= 44, 'Example touch target is too small');
  button.scrollIntoView({ block: 'center' });
  const rect = button.getBoundingClientRect();
  assert(button.contains(doc.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)), 'Example cannot be reached by pointer');
  button.focus();
  button.click();
  assert(!translation.hidden && button.getAttribute('aria-expanded') === 'true', 'Example did not expand');
  assert(translation.textContent.trim() === word.exampleTranslation, 'Wrong example translation');
  assert(translation.getBoundingClientRect().top >= button.getBoundingClientRect().bottom, 'Translation is not below the example');
  assert(doc.documentElement.scrollWidth <= doc.documentElement.clientWidth, 'Example or translation overflows the viewport');
  assert(doc.activeElement === button, 'Toggling example lost keyboard focus');
  button.click();
  assert(translation.hidden && button.getAttribute('aria-expanded') === 'false', 'Example did not collapse');
  assert(localStorage.getItem(STORAGE_KEY) === saved, 'Toggling example changed progress');
};
const checkCard = (word, headingSelector = '.card h1', hasTranslation = true) => {
  const doc = frame.contentDocument;
  const heading = doc.querySelector(headingSelector);
  assert(heading?.textContent === (word.displayWord || word.word), 'Word heading changed');
  const forms = doc.querySelector('.word-forms');
  const values = Object.values(word.forms || {});
  if (!values.length) {
    assert(forms?.textContent === word.grammarNote, 'Grammar note not displayed for empty forms');
    assert(forms.getAttribute('lang') !== 'lt', 'Grammar note is incorrectly marked as Lithuanian');
  } else if (word.forms.m && word.forms.f) {
    const { m, f } = word.forms;
    const lines = forms.innerText.split(String.fromCharCode(10));
    assert(lines.length === 2, 'Paired nouns must show two lines');
    assert(lines[0] === 'm: ' + m.nominative + ', ' + m.genitive, 'Wrong masculine forms');
    assert(lines[1] === 'f: ' + f.nominative + ', ' + f.genitive, 'Wrong feminine forms');
  } else {
    assert(forms?.textContent === values.join(', '), 'Not all forms are displayed');
  }
  assert(heading.nextElementSibling === forms, 'Forms must follow displayWord');
  const style = frame.contentWindow.getComputedStyle(forms);
  assert(style.display !== 'none' && style.visibility === 'visible', 'Forms are hidden');
  assert(parseFloat(style.fontSize) < parseFloat(frame.contentWindow.getComputedStyle(heading).fontSize), 'Forms font is not smaller');
  assert(style.whiteSpace === (values.length ? 'nowrap' : 'normal'), 'Forms or grammar note have incorrect wrapping');
  assert(forms.getBoundingClientRect().height > 0, 'Forms line has no height');
  assert(forms.getBoundingClientRect().top >= heading.getBoundingClientRect().bottom - 1, 'Forms overlap the heading');
  const partOfSpeech = doc.querySelector('.word-part-of-speech');
  if (word.partOfSpeech) {
    assert(partOfSpeech?.textContent.trim() === word.partOfSpeech, 'Part of speech not displayed');
    assert(forms.nextElementSibling === partOfSpeech, 'Part of speech must follow forms');
    const partOfSpeechStyle = frame.contentWindow.getComputedStyle(partOfSpeech);
    assert(partOfSpeechStyle.fontSize === style.fontSize && partOfSpeechStyle.color === style.color, 'Part of speech must use forms styling');
    assert(partOfSpeech.getBoundingClientRect().height > 0, 'Part of speech line has no height');
    assert(partOfSpeech.getBoundingClientRect().top >= forms.getBoundingClientRect().bottom - 1, 'Part of speech overlaps forms');
  }
  if (hasTranslation) {
    const translation = doc.querySelector('.translation');
    const previousLine = partOfSpeech || forms;
    assert(previousLine.nextElementSibling === translation, 'Translation must follow word details');
    assert(translation.getBoundingClientRect().top >= previousLine.getBoundingClientRect().bottom - 1, 'Translation overlaps word details');
  }
};
(async () => {
  await ready();
  assert(frame.contentDocument.getElementById('app-version').textContent === expectedVersion, 'Wrong version');
  const words = await (await fetch('/data/words.json')).json();
  const themes = await (await fetch('/data/themes.json')).json();
  assert(Object.keys(words[0].forms || {}).length > 0, 'First fixture needs forms');
  checkCard(words[0]);
  const firstAudio = await checkPlayback(words[0]);
  const replay = await checkPlayback(words[0]);
  assert(firstAudio.paused, 'Repeated playback overlaps');
  const media = frame.contentWindow.HTMLMediaElement.prototype;
  const play = media.play;
  try {
    media.play = () => Promise.reject(new DOMException('Playback blocked', 'NotAllowedError'));
    pressListen();
    await pause();
    const warning = frame.contentDocument.getElementById('notice');
    assert(!warning.hidden && warning.textContent.includes('Не удалось воспроизвести аудио'), 'Playback failure notice missing');
  } finally {
    media.play = play;
  }
  assert(replay.paused, 'Restarting failed to stop the previous recording');
  for (const width of [320, 760]) {
    frame.style.width = width + 'px';
    await pause();
    checkExample(words[0]);
  }
  frame.contentDocument.getElementById('theme-toggle').click();
  assert(frame.contentDocument.documentElement.dataset.theme === 'dark', 'Dark theme failed');
  checkCard(words[0]);
  checkExample(words[0]);
  click('translate');
  const beforeNext = await checkPlayback(words[0]);
  click('add');
  assert(beforeNext.paused, 'Audio continued after leaving the card');
  assert(state().words[words[0].id], 'First word not saved');
  assert(state().position === 1 && counter().startsWith('2 '), 'Study did not advance');
  assert(frame.contentDocument.querySelector('.example-translation').hidden, 'Translation not reset');
  click('next');
  assert(state().position === 2 && Object.keys(state().words).length === 1, 'Next changed study progress');
  click('previous');
  assert(state().position === 1, 'Previous failed');
  frame.contentDocument.querySelector('[data-view="review"]').click();
  assert(!frame.contentDocument.querySelector('.word-forms'), 'Forms reveal the answer too early');
  assert(!frame.contentDocument.querySelector('.example'), 'Example reveals the answer too early');
  click('reveal');
  checkCard(words[0], '.answer h2', false);
  await checkPlayback(words[0]);
  checkExample(words[0]);
  click('translate');
  frame.contentDocument.querySelector('[data-choice="again"]').click();
  assert(!frame.contentDocument.querySelector('.example'), 'Next review exposes the example before reveal');
  click('reveal');
  checkExample(words[0]);
  frame.contentDocument.querySelector('[data-view="new"]').click();
  await reload();
  assert(counter().startsWith('2 '), 'Position not restored');
  assert(frame.contentDocument.documentElement.dataset.theme === 'dark', 'Theme not restored');
  checkCard(words[1]);
  const raktasIndex = words.findIndex(word => word.id === 'raktas');
  assert(raktasIndex >= 0, 'Raktas fixture missing');
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state(), position: raktasIndex }));
  await reload();
  checkCard(words[raktasIndex]);
  const pairIndex = words.findIndex(word => word.id === 'senelis');
  assert(pairIndex >= 0 && words[pairIndex].forms.f, 'Paired noun fixture missing');
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state(), position: pairIndex }));
  await reload();
  for (const width of [320, 760]) {
    frame.style.width = width + 'px';
    await pause();
    checkCard(words[pairIndex]);
    const doc = frame.contentDocument;
    assert(doc.documentElement.scrollWidth <= doc.documentElement.clientWidth, 'Paired noun card overflows');
  }
  const emptyFormsIndex = words.findIndex(word => !Object.keys(word.forms || {}).length);
  assert(emptyFormsIndex >= 0, 'Empty forms fixture missing');
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state(), position: emptyFormsIndex }));
  await reload();
  checkCard(words[emptyFormsIndex]);
  const progressBeforeCatalog = localStorage.getItem(STORAGE_KEY);
  const checkCatalog = () => {
    const doc = frame.contentDocument;
    const rows = [...doc.querySelectorAll('.catalog-word')];
    assert(rows.length === words.length, 'Catalog must show the entire dictionary');
    rows.forEach((row, index) => {
      const word = words[index];
      assert(row.dataset.id === word.id, 'Catalog entry has an incorrect id');
      assert(row.querySelector('strong').textContent === (word.displayWord || word.word), 'Catalog displayWord is missing');
      assert(row.querySelector('small').textContent === word.partOfSpeech, 'Catalog partOfSpeech is missing');
      assert(row.querySelector('.catalog-translation').textContent === word.translation, 'Catalog translation is missing');
    });
    assert(doc.querySelector('[data-view="all"]').getAttribute('aria-current') === 'page', 'Catalog tab is not active');
  };
  frame.contentDocument.querySelector('[data-view="all"]').click();
  checkCatalog();
  assert(localStorage.getItem(STORAGE_KEY) === progressBeforeCatalog, 'Opening catalog changed progress');
  const searchCatalog = query => {
    const input = frame.contentDocument.getElementById('all-search');
    input.focus();
    input.value = query;
    input.dispatchEvent(new frame.contentWindow.Event('input', { bubbles: true }));
    assert(frame.contentDocument.activeElement === input, 'Typing in search lost focus');
    assert(frame.contentDocument.getElementById('all-search') === input, 'Search replaced its input while typing');
    return [...frame.contentDocument.querySelectorAll('.catalog-word')];
  };
  assert(frame.contentDocument.querySelector('.section-title').nextElementSibling.id === 'all-search', 'Search must follow catalog heading');
  let searchRows = searchCatalog('ap');
  assert(searchRows.length > 0 && searchRows.length < words.length, 'Search did not filter the catalog');
  assert(searchRows.some(row => row.dataset.id === 'apsirengti'), 'Search missed a matching word prefix');
  assert(searchRows.every(row => words.find(word => word.id === row.dataset.id).word.startsWith('ap')), 'Search matched a substring instead of a prefix');
  const prefixIds = searchRows.map(row => row.dataset.id).join('|');
  assert(searchCatalog('AP').map(row => row.dataset.id).join('|') === prefixIds, 'Search is case-sensitive');
  const translatedPrefix = String.fromCodePoint(0x434, 0x43e, 0x43c);
  searchRows = searchCatalog(translatedPrefix.toUpperCase());
  assert(searchRows.some(row => row.dataset.id === 'namas'), 'Search missed a translation prefix');
  assert(searchRows.every(row => words.find(word => word.id === row.dataset.id).translation.toLowerCase().startsWith(translatedPrefix)), 'Translation search matched outside the prefix');
  searchRows = searchCatalog(words[0].displayWord.slice(0, 2).normalize('NFD').toUpperCase());
  assert(searchRows.some(row => row.dataset.id === words[0].id), 'Search missed a displayWord prefix with stress marks');
  const queryBeforeCard = frame.contentDocument.getElementById('all-search').value;
  searchRows.find(row => row.dataset.id === words[0].id).click();
  checkCard(words[0]);
  click('back-to-all');
  assert(frame.contentDocument.getElementById('all-search').value === queryBeforeCard, 'Returning from card lost the search query');
  assert(frame.contentDocument.querySelectorAll('.catalog-word').length === searchRows.length, 'Returning from card lost the filter');
  assert(searchCatalog('zzzz-no-such-word').length === 0 && frame.contentDocument.querySelector('.catalog-empty'), 'Empty search result is not shown');
  assert(searchCatalog('<img src=x onerror=alert(1)>').length === 0 && !frame.contentDocument.querySelector('.catalog-list img'), 'Search query was interpreted as HTML');
  searchCatalog('');
  checkCatalog();
  const themeCheckboxes = () => [...frame.contentDocument.querySelectorAll('[data-theme-id]')];
  const checkThemes = (ids, query = '') => {
    const expected = words.filter(word => ids.includes(word.theme) && ['word', 'displayWord', 'translation'].some(field => String(word[field] || '').normalize('NFC').toLowerCase().startsWith(query)));
    const actual = [...frame.contentDocument.querySelectorAll('.catalog-word')];
    assert(actual.map(row => row.dataset.id).join('|') === expected.map(word => word.id).join('|'), 'Theme filter returned incorrect words');
    assert(frame.contentDocument.getElementById('all-word-count').textContent.includes(String(expected.length)), 'Filtered count is incorrect');
  };
  assert(themeCheckboxes().length === themes.length, 'Catalog does not list every theme');
  const themeFilter = frame.contentDocument.querySelector('.catalog-theme-filter');
  assert(!themeFilter.open, 'Theme list must be collapsed by default');
  themeFilter.querySelector('summary').click();
  assert(themeFilter.open, 'Theme list did not expand');
  themeCheckboxes().forEach((checkbox, index) => {
    assert(checkbox.checked && checkbox.dataset.themeId === themes[index].id, 'Themes must initially be selected');
    assert(checkbox.parentElement.textContent.trim() === themes[index].nameRu, 'Theme label is incorrect');
  });
  frame.contentDocument.getElementById('all-themes').click();
  checkThemes([]);
  assert(frame.contentDocument.querySelector('.catalog-empty'), 'No-theme selection needs an empty state');
  const firstTheme = themeCheckboxes()[0];
  firstTheme.focus();
  firstTheme.click();
  assert(frame.contentDocument.activeElement === firstTheme, 'Theme selection lost keyboard focus');
  checkThemes([themes[0].id]);
  assert(frame.contentDocument.getElementById('all-themes').indeterminate, 'Partial selection is not indicated');
  themeCheckboxes()[1].click();
  const selectedThemeIds = themes.slice(0, 2).map(theme => theme.id);
  checkThemes(selectedThemeIds);
  themeFilter.querySelector('summary').click();
  assert(!themeFilter.open, 'Theme list did not collapse');
  checkThemes(selectedThemeIds);
  themeFilter.querySelector('summary').click();
  const filteredWord = words.find(word => selectedThemeIds.includes(word.theme));
  const themeQuery = filteredWord.word.slice(0, 2).normalize('NFC').toLowerCase();
  searchCatalog(themeQuery);
  checkThemes(selectedThemeIds, themeQuery);
  frame.contentDocument.querySelector('.catalog-word').click();
  click('back-to-all');
  assert(themeCheckboxes().filter(checkbox => checkbox.checked).map(checkbox => checkbox.dataset.themeId).join('|') === selectedThemeIds.join('|'), 'Returning from a card lost selected themes');
  checkThemes(selectedThemeIds, themeQuery);
  frame.contentDocument.querySelector('[data-view="new"]').click();
  frame.contentDocument.querySelector('[data-view="all"]').click();
  checkThemes(selectedThemeIds, themeQuery);
  searchCatalog('');
  themeCheckboxes().filter(checkbox => !checkbox.checked).forEach(checkbox => checkbox.click());
  assert(frame.contentDocument.getElementById('all-themes').checked && !frame.contentDocument.getElementById('all-themes').indeterminate, 'Selecting each theme did not select all themes');
  checkCatalog();
  frame.contentDocument.getElementById('all-themes').click();
  frame.contentDocument.getElementById('all-themes').click();
  assert(themeCheckboxes().every(checkbox => checkbox.checked), 'Select all did not check every theme');
  checkCatalog();
  assert(localStorage.getItem(STORAGE_KEY) === progressBeforeCatalog, 'Searching changed progress');
  for (const width of [320, 760]) {
    frame.style.width = width + 'px';
    await pause();
    const doc = frame.contentDocument;
    assert(doc.documentElement.scrollWidth <= doc.documentElement.clientWidth, 'Catalog overflows the viewport at ' + width + ': ' + doc.documentElement.scrollWidth + ' > ' + doc.documentElement.clientWidth);
    const tabs = [...doc.querySelectorAll('[data-view]')];
    assert(tabs.length === 4 && tabs.every(tab => tab.getBoundingClientRect().right <= doc.documentElement.clientWidth), 'Tabs do not fit at ' + width);
  }
  const missing = words.find(word => !word.audio);
  assert(missing, 'Missing audio fixture unavailable');
  frame.contentDocument.querySelector(`.catalog-word[data-id="${missing.id}"]`).click();
  const notice = frame.contentDocument.getElementById('notice');
  for (const width of [320, 760]) {
    frame.style.width = width + 'px';
    await pause();
    pressListen();
    assert(!notice.hidden && notice.textContent === 'Аудио для этого слова отсутствует.', 'Missing audio notice is incorrect');
    const rect = notice.getBoundingClientRect();
    assert(rect.height > 0 && rect.top >= 0 && rect.bottom <= frame.contentWindow.innerHeight && rect.left >= 0 && rect.right <= width, 'Audio notice is outside the viewport');
  }
  click('back-to-all');
  assert(notice.hidden, 'Audio warning stayed visible on another screen');
  const catalogWord = words.find(word => word.id === 'stotis_verb');
  assert(catalogWord && !state().words[catalogWord.id], 'Catalog fixture must be a separate, unstudied homonym');
  frame.contentWindow.scrollTo(0, 600);
  const catalogScroll = frame.contentWindow.scrollY;
  frame.contentDocument.querySelector(`.catalog-word[data-id="${catalogWord.id}"]`).click();
  checkCard(catalogWord);
  await checkPlayback(catalogWord);
  checkExample(catalogWord);
  assert(frame.contentDocument.querySelector('[data-view="all"]').classList.contains('active'), 'Opening a card left the catalog tab');
  assert(localStorage.getItem(STORAGE_KEY) === progressBeforeCatalog, 'Opening catalog card changed progress');
  click('translate');
  assert(frame.contentDocument.querySelector('.example-translation').textContent.trim() === catalogWord.exampleTranslation, 'Catalog example translation failed');
  click('add');
  assert(state().words[catalogWord.id] && !state().words.stotis, 'Catalog study action added the wrong homonym');
  assert(state().position === emptyFormsIndex, 'Catalog study action moved the new-word position');
  assert(frame.contentDocument.querySelector('[data-action="add"]').disabled, 'Added catalog word can be added again');
  checkCard(catalogWord);
  click('back-to-all');
  checkCatalog();
  assert(Math.abs(frame.contentWindow.scrollY - catalogScroll) <= 1, 'Catalog scroll position was not restored');
  assert(frame.contentDocument.activeElement.dataset.id === catalogWord.id, 'Catalog keyboard focus was not restored');
  frame.contentDocument.querySelector('.catalog-word').click();
  checkCard(words[0]);
  assert(frame.contentDocument.querySelector('[data-action="add"]').disabled, 'Catalog ignores already studied words');
  frame.contentDocument.querySelector('[data-view="new"]').click();
  checkCard(words[emptyFormsIndex]);
  frame.contentWindow.location.hash = 'all';
  await reload('.catalog-word');
  checkCatalog();
  frame.contentWindow.location.hash = '';
  await reload();
  checkCard(words[emptyFormsIndex]);
  const last = state();
  last.position = words.length - 1;
  localStorage.setItem(STORAGE_KEY, JSON.stringify(last));
  await reload();
  click('add');
  assert(state().position === words.length - 1 && state().words[words.at(-1).id], 'Last card failed');
  assert(frame.contentDocument.querySelector('[data-action="next"]').disabled, 'Next enabled on last card');
  const progressBeforeReview = localStorage.getItem(STORAGE_KEY);
  const originalRandom = frame.contentWindow.Math.random;
  frame.contentWindow.Math.random = () => 0.999999;
  const reviewTab = frame.contentDocument.querySelector('[data-view="review"]');
  reviewTab.click();
  const firstReview = frame.contentDocument.querySelector('.review-face').textContent;
  reviewTab.click();
  const secondReview = frame.contentDocument.querySelector('.review-face').textContent;
  assert(firstReview !== secondReview, 'Reopening review did not change word order');
  frame.contentDocument.querySelector('[data-view="new"]').click();
  reviewTab.click();
  assert(frame.contentDocument.querySelector('.review-face').textContent !== secondReview, 'Returning to review did not change word order');
  assert(localStorage.getItem(STORAGE_KEY) === progressBeforeReview, 'Shuffling review changed progress');
  frame.contentWindow.Math.random = originalRandom;
  frame.contentDocument.querySelector('[data-view="new"]').click();
  const registration = await navigator.serviceWorker.ready;
  for (let i = 0; i < 100 && !frame.contentWindow.navigator.serviceWorker.controller; i++) await pause();
  assert(registration.active && frame.contentWindow.navigator.serviceWorker.controller, 'Service worker did not take control');
  const cache = await caches.open('lt-words-v' + expectedVersion);
  for (const path of ['/index.html', '/js/app.js?v=' + expectedVersion, '/styles.css?v=' + expectedVersion, '/data/themes.json']) {
    assert(await cache.match(path), 'Current offline asset missing: ' + path);
  }
  await reload();
  assert(counter().startsWith(String(words.length) + ' '), 'Controlled reload failed');
  checkCard(words.at(-1));
  assert(frame.contentDocument.getElementById('app-version').textContent === expectedVersion, 'Controlled reload uses an old version');
  const savedProgress = localStorage.getItem(STORAGE_KEY);
  const oldDictionary = words.slice(0, Math.min(300, words.length - 1));
  await cache.put('/data/words.json', new Response(JSON.stringify(oldDictionary), { headers: { 'Content-Type': 'application/json' } }));
  await reload();
  assert(counter().startsWith(String(words.length) + ' ') && counter().endsWith(' ' + words.length), 'Old cached dictionary limits the card count');
  assert(localStorage.getItem(STORAGE_KEY) === savedProgress, 'Dictionary refresh changed study progress');
  assert((await (await cache.match('/data/words.json')).json()).length === words.length, 'Offline dictionary was not refreshed');
  await fetch('/__dictionary-offline', { method: 'POST' });
  try {
    await reload();
    assert(counter().startsWith(String(words.length) + ' ') && counter().endsWith(' ' + words.length), 'Updated dictionary is unavailable offline');
    checkCard(words.at(-1));
    frame.contentDocument.querySelector('[data-view="all"]').click();
    checkCatalog();
    assert(searchCatalog('ap').length > 0, 'Catalog search is unavailable offline');
    searchCatalog('');
    frame.contentDocument.getElementById('all-themes').click();
    themeCheckboxes()[0].click();
    checkThemes([themes[0].id]);
    frame.contentDocument.getElementById('all-themes').click();
    frame.contentDocument.querySelector('.catalog-word').click();
    checkCard(words[0]);
    frame.contentDocument.querySelector('[data-view="new"]').click();
    assert(localStorage.getItem(STORAGE_KEY) === savedProgress, 'Offline reload changed study progress');
  } finally {
    await fetch('/__dictionary-online', { method: 'POST' });
  }
  result.textContent = 'PASS: version ' + expectedVersion + ', ' + words.length + ' words, forms layout in light/dark themes and review, randomized review entry, full catalog, live prefix search by word/displayWord/translation, search focus and filter persistence, empty results and clearing, responsive tabs, catalog cards and study actions, catalog scroll/focus restoration, catalog direct link and offline search, raktas, empty forms, navigation, progress persistence, theme persistence, last card, current offline assets, service worker reload, stale dictionary refresh, dictionary fallback when server is unavailable';
})().catch(error => { result.textContent = 'FAIL: ' + (error.stack || String(error)); })
  .then(() => fetch('/__result', { method: 'POST', body: result.textContent }));
</script>'''.encode('utf-8').replace(b'__APP_VERSION__', json.dumps(APP_VERSION).encode('utf-8'))


finished = threading.Event()
summary = ''
dictionary_available = True


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        global summary, dictionary_available
        if self.path in ('/__dictionary-offline', '/__dictionary-online'):
            dictionary_available = self.path == '/__dictionary-online'
            self.send_response(204)
            self.end_headers()
            return
        if self.path != '/__result':
            self.send_error(404)
            return
        summary = self.rfile.read(int(self.headers['Content-Length'])).decode('utf-8')
        self.send_response(204)
        self.end_headers()
        finished.set()

    def do_GET(self):
        if self.path in ('/data/words.json', '/data/themes.json') and not dictionary_available:
            self.send_error(503, 'Dictionary unavailable for offline fallback check')
        elif self.path == '/__smoke':
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(PAGE)
        else:
            super().do_GET()

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(ROOT)))
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    with tempfile.TemporaryDirectory(prefix='lt-words-smoke-') as profile:
        # DOM clicks lack user activation, so allow muted playback in the isolated test profile.
        browser = subprocess.Popen([
            str(BROWSER), '--headless', '--disable-gpu', '--no-first-run',
            '--mute-audio', '--autoplay-policy=no-user-gesture-required',
            '--no-default-browser-check', f'--user-data-dir={profile}',
            '--remote-debugging-port=0', '--disable-background-networking',
            f'http://127.0.0.1:{server.server_port}/__smoke',
        ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            completed = finished.wait(45)
        finally:
            browser.terminate()
            _, errors = browser.communicate(timeout=10)
        if not completed:
            raise SystemExit('Browser test timed out.\n' + errors.decode('utf-8', errors='replace'))
        print(summary)
        if not summary.startswith('PASS:'):
            raise SystemExit(1)
finally:
    server.shutdown()
    server.server_close()
