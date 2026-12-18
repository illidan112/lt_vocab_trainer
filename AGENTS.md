# Agent guide for Lithuanian Words

Apply these instructions throughout the repository. Lithuanian Words is a static vocabulary trainer for Russian-speaking learners. It uses native JavaScript modules, HTML, CSS, and JSON. The app runs without a build step, backend, or installed dependencies.

## Work within the request

- Read the affected files and inspect `git status`, `git diff`, and `git diff --cached` before editing. Preserve unrelated work, including staged changes.
- Keep the change focused. Use the existing architecture when it can handle the task. Update the relevant documentation alongside the code.
- Keep shared configuration, `package-lock.json`, scripts, and tests tracked by Git. Keep `node_modules/` ignored.
- Create a commit only when the user explicitly requests one. Push, publish, or change repository settings (including GitHub About) only when the user requests the corresponding action.

## Set up the project

Run commands from the repository root. Use Node.js 20.11+ and npm for development. Run `npm ci` to install the pinned local tools. In PowerShell, use `npm.cmd` if the execution policy blocks `npm.ps1`. Leave the policy unchanged.

Use Python 3 to serve the repository at [localhost:8000](http://localhost:8000/). Run `npm run dev` if `python3` is available. On Windows, use `py -m http.server 8000` or `python -m http.server 8000` as needed. Serve the repository as the site root because asset paths start at `/`. Use localhost or HTTPS for service worker testing. Opening `index.html` through `file://` will not work.

Use an isolated browser profile or [demo mode](http://localhost:8000/?demo=1) for manual checks. Protect the user's normal study progress. To simulate tomorrow or a week from today, switch between `?demo=1&day=1` and `?demo=1&day=7` in the same tab. Demo progress lives in session storage. The appearance setting still uses local storage.

## Write code and documentation

- Write repository documentation and code comments in English.
- Write interface labels, messages, and translations in Russian. Keep Lithuanian words, forms, and examples in Lithuanian. Always store and display `partOfSpeech` in English.
- Follow `.editorconfig`, `.gitattributes`, and `.prettierrc.json`. Use UTF-8, LF, and two spaces per indentation level, except for four spaces in Python. Use single quotes and trailing commas in JavaScript as configured by Prettier.
- Format only the files you changed with the local Prettier CLI, for example `node node_modules/prettier/bin/prettier.cjs --write AGENTS.md`. Reserve `npm run format` for intentional repository-wide formatting. Respect `.prettierignore`, including `data/`, `icons/`, `icon.svg`, and `package-lock.json`.

### Comments

- Explain a decision, constraint, or fallback that a reader could miss. Skip comments that restate the code. Update or remove explanations that your change makes inaccurate. Leave unrelated comments alone.
- Write ordinary comments as short English sentences with an initial capital and a final period. Place them directly above the relevant code. Use `//` in JavaScript, `#` in Python, `/* ... */` in CSS, and `<!-- ... -->` in HTML.
- In an otherwise empty JavaScript `catch` block, use a brief `/* ... */` comment to explain the fallback.
- Use JSDoc when a function makes guarantees that its signature leaves unclear, such as preserving its inputs or avoiding repeated results. Document the guarantees, parameters, and return value as in `shuffleIds` in `js/core.js`.
- Preserve tooling annotations exactly. Keep `/* HTML */` immediately before HTML template literals so Prettier formats the markup. Sentence formatting applies only to prose.

## Preserve application behavior

### Progress and backups

- Keep storage, scheduling, and backup validation in `js/core.js` so they can be tested without a DOM. Keep browser interactions in `js/app.js`.
- Preserve the storage key, schema, and word IDs. Include a compatible migration for saved progress and backups if the task changes the key or schema, renames IDs, or merges or removes entries.
- Distinguish missing progress from unreadable data. Report invalid saved data and leave it intact. Never silently replace it with empty progress.
- Use `localDay` and `addDays` for review dates. Count local calendar days. Avoid UTC date slicing and fixed millisecond offsets.

### Dictionary and themes

- Keep IDs unique in `data/words.json`. Give each entry a valid `theme` from `data/themes.json`, which defines the theme IDs and names in both languages.
- Follow the [theme assignment rules](README.md#word-themes). Obtain agreement before adding a theme.
- Preserve entry order, diacritics, stress marks, forms, and example translations unless the task specifically changes them. Inspect edited entries manually. `scripts/check-assets.js` checks file limits, theme definitions, duplicate word IDs, theme references, and local media paths. It cannot verify every field or linguistic accuracy.

### Interface

- Keep the app shell, navigation, and backup dialog in `index.html`. Preserve theme persistence in `js/theme.js` and responsive light and dark layouts in `styles.css`.
- Use the `escape` helper in `js/app.js` when interpolating dictionary values into HTML.
- In «Все слова», combine the selected themes with case-insensitive, NFC-normalized prefix search across `word`, `displayWord`, and `translation`.
- Start with the theme dropdown collapsed and all themes selected. Show an empty list when none are selected. Preserve the search and selection across tabs and cards until reload.
- Leave progress untouched when opening a catalog card. Keep the «Новые слова» position when adding a word from the catalog. Restore focus and scroll position when returning to the list.
- Keep review answers hidden until revealed. Preserve keyboard focus, accessible labels, and usable controls on narrow screens.

### Offline behavior and releases

- Keep PWA metadata in `manifest.webmanifest` and icons in `icons/` and `icon.svg`. Add files required offline to `CORE` in `sw.js`. Install the entire bundle successfully before activating the worker.
- Fetch the dictionary and themes from the network first and retain cached fallbacks. Preserve offline navigation. Never ask users to clear progress or browser storage to fix an update.
- Bump the version once per completed change that affects cached application files, even when the change spans several files. Include dictionary and theme data in this rule. Skip the bump for changes limited to documentation, tests, or development tools.
- Read the current version from `package.json`. Increment the patch number by default, or use the version the user specifies. Run `npm run version:set -- X.Y.Z` with the chosen numeric version before verification.
- Let `scripts/set-version.js` synchronize the package files, displayed version, versioned asset URLs, and service worker cache name. Do not edit version copies manually. The command creates no commit or tag.
- When changing which URLs carry a version, update the script and its tests. Check the expected references in both `index.html` and `sw.js`.

## Maintain tests

- Review both the Node tests and the browser scenario for expectations affected by the change. When the requested behavior changes an expected result, update every affected assertion and fixture in the same change.
- Derive expected results from the requested behavior. If a result changes unexpectedly, investigate and fix the regression. Never weaken, skip, or delete a check just to make the suite pass.
- If no test covers the changed behavior, add one. For a bug fix, include a regression case that fails before the fix and passes afterward.
- Use the [verification table](#verify-the-change) to decide which suites to run. Documentation and formatting alone do not require new tests.

| Test file                | Coverage                                                                                                                    |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------- |
| `tests/core.test.js`     | Local dates, review intervals and queue order, duplicate additions, storage errors, backup validation and restoration       |
| `tests/version.test.js`  | Version synchronization, preservation of unrelated content, idempotence, invalid versions and missing markers               |
| `tests/browser-smoke.py` | Cards, navigation, progress, appearance, search, filters, focus, responsive layouts, service worker updates and cached data |

## Verify the change

Apply every row that matches the final diff, including changes made by the version script. Run each required check once. A version bump changes runtime files and requires the browser smoke test. Editing only the version script and its Node tests does not.

`npm test` runs `tests/*.test.js` with Node's built-in test runner. Run `npm run version:check` whenever you touch versioned assets.

| Change                                             | Additional checks                                                                                              |
| -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Documentation only                                 | Use the [final checks](#finish-the-task) below.                                                                |
| Progress, dates, or backups                        | Run `npm test`. Run the browser smoke test for behavior exposed in the UI.                                     |
| Dictionary, themes, or media                       | Run `npm run check` and `npm test`. Run the browser smoke test if catalog behavior or test fixtures change.    |
| HTML, CSS, browser UI code, PWA, or service worker | Run `npm test`, `npm run check`, `npm run version:check`, and the browser smoke test. Inspect the affected UI. |
| Version script or release version                  | Run `npm test` and `npm run version:check`.                                                                    |
| Asset validation script                            | Run `npm run check` and `npm test`.                                                                            |
| Formatting or tool configuration                   | Run `npm test` and the browser smoke test if runtime code or templates are reformatted.                        |
| Test files                                         | Run each changed suite.                                                                                        |

### Browser smoke test

Run `python tests/browser-smoke.py` separately from `npm test`. Use `py` or `python3` if needed. The script starts its own local server on a free port and runs headless Chromium with a temporary profile. It checks `BROWSER` first, then the configured Windows Chrome and Edge paths. If discovery fails, set `BROWSER` to an installed executable.

```powershell
$env:BROWSER = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
python tests/browser-smoke.py
```

- Look for `PASS` and a successful exit. The first failure or timeout stops the scenario, leaving later assertions untested.
- Inspect changed controls for visibility, focus, and actual keyboard, pointer, or touch access. The script uses DOM `.click()`, which can activate hidden controls. It checks layouts at 320 and 760 pixels.
- Treat the offline result as coverage of dictionary and theme endpoint failures. The rest of the server stays online.

### Finish the task

- Run `npm run format:check` and `git diff --check` for every change. Review the final diff for unrelated edits. Repeat checks after relevant edits or failures.
- Use the environment's permission mechanism when necessary. Keep security protections enabled. Report blocked checks by command and reason.
- Summarize the changes and verification results. Distinguish automated checks from manual inspection and identify anything unverified.
