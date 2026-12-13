import { translate } from './i18n.js';

const $ = id => document.getElementById(id);
let formatter;
let percent;
const number = value => formatter.format(value);
let milliseconds;
const time = value => milliseconds.format(value) + ' ms';
const state = { modes: [], presets: [], result: null, searching: false, phase: 0, lookup: 0 };
const phaseButtons = Array.from(document.querySelectorAll('#phases h2 button'));
const staticLabels = Array.from(document.querySelectorAll('[data-i18n]'), node => [node, node.textContent]);
const t = (message, values, fallback) => translate(document.documentElement.lang, message, values, fallback);
let currentView;
let playback;
let lineConversion;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, body) {
  let response;
  try {
    response = await fetch('/api/' + path, body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    });
  } catch {
    throw new Error('Could not reach the local server.');
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error, { cause: response.status });
  }
  return response.json();
}

function showView(view, focus = false) {
  if (view === currentView) return;
  currentView = view;
  for (const id of ['search', 'explorer']) $(id).hidden = id !== view;
  for (const link of document.querySelectorAll('.topbar nav a')) {
    if (link.hash === '#' + view) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  if (view === 'explorer') renderExplorer();
  else stopPlayback();
  if (focus) {
    $(view + '-title').focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function updateCorpus() {
  const mode = state.modes.find(item => item.id === $('corpus').value);
  if (!mode) return;
  $('corpus-status').textContent = mode.ready
    ? t('Index available · {tables} tables · {columns} indexable columns',
      { tables: number(mode.tables), columns: number(mode.columns) })
    : t('Index unavailable');
  $('index-details').hidden = mode.ready;
  $('index-message').textContent = t(mode.id === 'full'
    ? 'The server could not open a verified index. Check the configured path or pass an existing index path to the launcher, then restart.'
    : 'The server could not open the bundled index. Check the server output and restart the launcher.');
  $('index-path').textContent = mode.indexPath;
  $('compare-option').hidden = !mode.bruteForce;
  $('compare').disabled = !mode.bruteForce;
  $('run').disabled = !mode.ready || state.searching;
}

function setLines(values) {
  const text = values.filter(value => value !== null).join('\n');
  lineConversion = { text, values };
  $('values').value = text;
}

function updateInputHelp(json) {
  $('input-label').textContent = t(json ? 'Query values as a JSON array' : 'Query values, one per line');
  $('values').placeholder = json ? '["Roma", "Milano"]' : t('Enter a value');
  $('input-help').textContent = t(json
    ? 'Enter an array of strings. Null values are ignored during search.'
    : 'Surrounding whitespace and duplicate values are ignored during search.');
}

function loadPreset() {
  const preset = state.presets.find(item => item.id === $('preset').value);
  if (!preset) return;
  $('corpus').value = preset.corpus;
  $('index-details').open = false;
  $('k').value = preset.k;
  const json = $('json-format').checked || preset.values.some(value => value !== null && /[\r\n]/.test(value));
  $('json-format').checked = json;
  if (json) {
    $('advanced').open = true;
    $('values').value = JSON.stringify(preset.values, null, 2);
  } else {
    setLines(preset.values);
  }
  updateInputHelp(json);
  setError('');
  updateCorpus();
}

function readInput(json) {
  const text = $('values').value;
  if (!json) return text === '' ? [] : text.split('\n');
  let values;
  try { values = JSON.parse(text); }
  catch { throw new Error('Enter a JSON array, for example ["Roma", "Milano"].'); }
  if (!Array.isArray(values) || values.some(value => value !== null && typeof value !== 'string')) {
    throw new Error('A JSON query must be an array of strings and optional null values.');
  }
  return values;
}

function changeFormat() {
  const json = $('json-format').checked;
  try {
    const values = readInput(!json);
    if (json) {
      const original = lineConversion?.text === $('values').value ? lineConversion.values : values;
      $('values').value = JSON.stringify(original, null, 2);
    } else {
      if (values.some(value => value !== null && /[\r\n]/.test(value))) {
        throw new Error('Keep JSON input for query values containing line breaks.');
      }
      setLines(values);
    }
    updateInputHelp(json);
    setError('');
  } catch (problem) {
    $('json-format').checked = !json;
    setError(problem);
  }
}

function setError(problem) {
  state.error = problem;
  const fallback = problem?.cause && t('Request failed ({status}).', { status: problem.cause });
  const message = problem?.message;
  const text = message ? t(message, {}, fallback) : fallback || '';
  $('search-error').textContent = text;
  $('search-error').hidden = !text;
}

async function runSearch(event) {
  event.preventDefault();
  if ($('run').disabled) return;
  setError('');
  let values;
  try { values = readInput($('json-format').checked); }
  catch (problem) {
    setError(problem);
    $('values').focus();
    return;
  }
  const payload = {
    corpus: $('corpus').value, values, k: Number($('k').value), trace: true,
    compare: $('compare').checked && !$('compare').disabled
  };
  state.searching = true;
  updateCorpus();
  updateSearchLabel();
  try {
    const start = performance.now();
    const result = await api('search', payload);
    state.timing = { roundTrip: performance.now() - start };
    stopPlayback();
    state.result = result;
    state.phase = 0;
    state.lookup = 0;
    renderResults(result);
    if (currentView === 'explorer') renderExplorer();
    else $('results-title').focus();
  } catch (problem) {
    setError(problem);
  } finally {
    state.searching = false;
    updateSearchLabel();
    updateCorpus();
  }
}

function modeLabel(id) {
  return t(state.modes.find(mode => mode.id === id)?.label || id);
}

function updateSearchLabel() {
  $('run').textContent = t(state.searching ? 'Searching…' : 'Run search');
}

function metrics(fields) {
  const line = el('p', undefined, 'metrics');
  for (const [label, value] of fields) {
    const item = el('span', t(label) + ' ');
    item.append(el('strong', value));
    line.append(item);
  }
  return line;
}

function code(value) {
  return el('code', value === null ? 'null' : value === '' ? t('(empty string)') : value);
}

function valueList(values) {
  if (!values.length) return el('p', t('None'), 'muted');
  const list = el('ul', undefined, 'values');
  for (const value of values) {
    const item = el('li');
    item.append(code(value));
    list.append(item);
  }
  return list;
}

function table(label, headers, rows, className) {
  const scroller = el('div', undefined, 'table-scroll');
  scroller.tabIndex = 0;
  scroller.setAttribute('role', 'region');
  scroller.setAttribute('aria-label', t(label));
  const grid = el('table', undefined, className);
  const head = grid.createTHead().insertRow();
  for (const label of headers) {
    const cell = el('th', t(label));
    cell.scope = 'col';
    head.append(cell);
  }
  const body = grid.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    for (const value of row) {
      const td = tr.insertCell();
      if (value instanceof Node) td.append(value);
      else td.textContent = value;
    }
  }
  scroller.append(grid);
  return scroller;
}

function columnDetails(row) {
  const content = el('div');
  content.append(code(t('{table} · column {column}', { table: row.tableId, column: row.column })),
    el('h3', t('Shared values')), valueList(row.witnesses));
  if (row.witnessesTruncated) {
    content.append(el('p', t('Showing {shown} of {total} shared values.',
      { shown: number(row.witnesses.length), total: number(row.overlap) }), 'muted'));
  }
  content.append(el('h3', t('Source table preview')));
  if (row.preview) {
    const columns = row.preview.columns.map(column =>
      t(column === row.column ? 'Column {column} (match)' : 'Column {column}', { column }));
    const rows = row.preview.rows.map(cells => cells.map((cell, index) =>
      el(cell.header ? 'strong' : 'span', cell.value || '—',
        row.preview.columns[index] === row.column ? 'candidate-cell' : '')));
    content.append(table(t('Source preview for {table}', { table: row.tableId }), columns, rows));
    if (row.preview.truncated) content.append(el('p', t('Showing an excerpt of the source rows and columns.'), 'muted'));
  } else {
    content.append(el('p', t('Source rows are unavailable for this index.'), 'muted'));
  }
  return content;
}

function rankings(result, openColumns) {
  if (!result.results.length) {
    return el('p', t(result.normalized.length ? 'No column shares a value with this query.'
      : 'The query has no indexable values after normalization.'), 'callout');
  }
  const toggles = [];
  const rows = result.results.map(row => {
    const name = row.table || t('Unnamed table');
    let header = row.header || t('Unlabeled column');
    if (openColumns) {
      const toggle = el('button', header, 'column-toggle');
      toggle.type = 'button';
      toggle.setAttribute('aria-label', t('Inspect column {header} in {table}', { header, table: name }));
      toggles.push(toggle);
      header = toggle;
    }
    return [row.rank, name, header, number(row.overlap), percent.format(row.containment)];
  });
  const grid = table('Ranked columns', ['Rank', 'Table name', 'Column header', 'Overlap', 'Containment'], rows, 'ranking');
  if (openColumns) {
    result.results.forEach((row, index) => {
      const toggle = toggles[index];
      const detailRow = el('tr', undefined, 'detail-row');
      const cell = detailRow.insertCell();
      cell.colSpan = 5;
      detailRow.id = 'column-details-' + row.rank;
      toggle.closest('tr').after(detailRow);
      toggle.setAttribute('aria-controls', detailRow.id);
      function setExpanded(expanded) {
        if (expanded && !cell.hasChildNodes()) cell.append(columnDetails(row));
        detailRow.hidden = !expanded;
        toggle.setAttribute('aria-expanded', String(expanded));
      }
      setExpanded(openColumns.includes(detailRow.id));
      toggle.addEventListener('click', () => setExpanded(detailRow.hidden));
    });
  }
  return grid;
}

function renderResults(result, openColumns = [], timingOpen = false) {
  const start = performance.now();
  const body = $('result-body');
  const explore = el('a', t('Explore this execution'));
  explore.href = '#explorer';
  const heading = el('p', t(result.returned === 1 ? '{corpus} · {count} result (top {k})'
    : '{corpus} · {count} results (top {k})',
  { corpus: modeLabel(result.corpus), count: number(result.returned), k: number(result.k) }), 'result-meta');
  body.replaceChildren(heading, metrics([
    ['Posting entries visited', number(result.postings)],
    ['Candidates', number(result.candidates)],
    ['Retrieval', time(result.retrievalMillis)]
  ]), rankings(result, openColumns));
  if (result.comparison) {
    const comparison = result.comparison;
    const match = value => t(value ? 'match' : 'differ');
    const order = document.documentElement.lang === 'it'
      ? t(comparison.order ? 'order matches' : 'order differs')
      : match(comparison.order);
    const agreement = comparison.exact ? t('Brute force agrees on identities, scores and order')
      : t('Brute-force comparison: identities {identities}, scores {scores}, order {order}',
        { identities: match(comparison.identities), scores: match(comparison.scores), order });
    body.append(el('p', agreement + ' · ' + time(comparison.millis)));
  }
  const timing = el('details');
  timing.open = timingOpen;
  const times = el('dl', undefined, 'timings');
  state.timing.dom ??= performance.now() - start;
  for (const [label, value] of [
    ['MergeList retrieval with trace capture', result.retrievalMillis],
    ['Server response preparation', result.serverMillis],
    ['Browser round trip and parsing', state.timing.roundTrip],
    ['Initial results rendering', state.timing.dom]
  ]) {
    const item = el('div');
    item.append(el('dt', t(label)), el('dd', time(value)));
    times.append(item);
  }
  timing.append(el('summary', t('Timing breakdown')), times);
  const action = el('p');
  action.append(explore);
  body.append(timing, action);
  $('results').hidden = false;
}

function preprocessing(panel, result) {
  panel.append(el('p', t('Java trims surrounding whitespace and normalizes Unicode to NFC. It drops nulls, blanks, values beyond Lucene’s term-size limit and duplicates.')));
  const lists = el('div', undefined, 'query-lists');
  for (const [label, values] of [['Submitted values', result.input], ['Distinct index terms', result.normalized]]) {
    const group = el('div');
    group.append(el('h3', t(label) + ' (' + number(values.length) + ')'), valueList(values));
    lists.append(group);
  }
  panel.append(lists);
}

function indexLookup(panel, result) {
  panel.append(el('p', t('MergeList seeks each distinct term in each Lucene segment that has a value dictionary. A missing term contributes zero posting visits.')));
  const terms = Object.entries(result.trace.terms);
  if (terms.length) {
    panel.append(table('Lookup totals by query term', ['Term', 'Segment lookups', 'Posting entries visited'],
      terms.sort(([a], [b]) => a.localeCompare(b, document.documentElement.lang)).map(([term, counts]) =>
        [code(term), number(counts.lookups), number(counts.postings)])));
  } else {
    panel.append(el('p', t('No term lookups were needed.'), 'muted'));
  }
}

function identity(trace, docId) {
  const id = trace.columns[docId];
  return t('{table} · column {column}', { table: id.table, column: id.position });
}

function updateCounters(target, trace) {
  const lookup = trace.lookups[state.lookup];
  target.replaceChildren(metrics([
    ['Posting entries visited', number(lookup.visited)],
    ['Live counter updates', number(lookup.liveUpdates)]
  ]));
  if (!lookup.updates.length) {
    target.append(el('p', t('This lookup produced no counter updates.'), 'muted'));
    return;
  }
  target.append(table('Counter changes for this lookup', ['Candidate', 'Before', 'After'],
    lookup.updates.map(update => [code(identity(trace, update.docId)), number(update.count - 1),
      el('strong', number(update.count), 'counter-change')])));
  if (lookup.liveUpdates > lookup.updates.length) {
    target.append(el('p', t('Preview shows {shown} of {total} updates. The counters shown are the values recorded by Java.',
      { shown: number(lookup.updates.length), total: number(lookup.liveUpdates) }), 'muted'));
  }
}

function accumulate(panel, result) {
  const trace = result.trace;
  panel.append(el('p', t('Each posting for a live column increments that column’s HashMap counter by one. The updated counter records its running overlap.')));
  if (!trace.lookups.length) {
    panel.append(el('p', t('No posting lists were visited.'), 'muted'));
    return;
  }
  const label = el('label', t('Posting-list lookup'), 'lookup-select');
  const select = el('select');
  trace.lookups.forEach((lookup, index) => {
    const term = lookup.value.length > 70 ? lookup.value.slice(0, 70) + '…' : lookup.value;
    const option = el('option', t('{index}. {term} · segment {segment}',
      { index: index + 1, term, segment: lookup.segment }));
    option.value = index;
    select.append(option);
  });
  select.value = state.lookup;
  const changes = el('div', undefined, 'phase-body-content');
  select.addEventListener('change', () => {
    state.lookup = Number(select.value);
    stopPlayback();
    updateCounters(changes, trace);
    updateControls();
  });
  label.append(select);
  panel.append(label, changes);
  updateCounters(changes, trace);
}

function sortCandidates(panel, result) {
  panel.append(el('p', t('MergeList sorts by overlap from highest to lowest. Equal scores sort by table identifier, then by the original column position, both ascending.')));
  if (result.trace.ranked.length) {
    panel.append(table('Candidate sort order', ['Rank', 'Table identifier', 'Column position', 'Overlap'],
      result.trace.ranked.map(row => {
        const id = result.trace.columns[row.docId];
        return [row.rank, code(id.table), id.position, number(row.overlap)];
      })));
    if (result.trace.ranked.length < result.candidates) {
      panel.append(el('p', t('Showing the first {shown} of {total} sorted candidates.',
        { shown: number(result.trace.ranked.length), total: number(result.candidates) }), 'muted'));
    }
  } else {
    panel.append(el('p', t('There were no candidates to sort.'), 'muted'));
  }
}

function finalResults(panel, result) {
  panel.append(el('p', t('The search returned {count} of up to {k} columns. Containment is overlap divided by the number of distinct query terms.',
    { count: number(result.returned), k: number(result.k) })), rankings(result));
}

const renderPhase = [preprocessing, indexLookup, accumulate, sortCandidates, finalResults];

function renderExplorer() {
  const result = state.result;
  $('trace-replay').hidden = !result;
  $('back-to-search').hidden = !!result;
  if (!result) {
    $('trace-context').textContent = t('Run a search to capture a MergeList execution trace.');
    return;
  }
  const trace = result.trace;
  $('trace-context').textContent = t('{corpus} · Top {k} · Trace from the last completed search',
    { corpus: modeLabel(result.corpus), k: number(result.k) });
  const summary = metrics([
    ['Segment lookups', number(trace.totalLookups)],
    ['Posting entries visited', number(result.postings)],
    ['Live counter updates', number(trace.totalUpdates)],
    ['Candidates', number(result.candidates)]
  ]);
  summary.id = 'trace-summary';
  $('trace-summary').replaceWith(summary);
  const capturedUpdates = trace.lookups.reduce((sum, item) => sum + item.updates.length, 0);
  const bounds = [];
  if (trace.lookups.length < trace.totalLookups) {
    bounds.push(t('{shown} of {total} lookups', { shown: number(trace.lookups.length), total: number(trace.totalLookups) }));
  }
  if (capturedUpdates < trace.totalUpdates) {
    bounds.push(t('{shown} of {total} updates', { shown: number(capturedUpdates), total: number(trace.totalUpdates) }));
  }
  if (trace.ranked.length < result.candidates) {
    bounds.push(t('{shown} of {total} sorted candidates',
      { shown: number(trace.ranked.length), total: number(result.candidates) }));
  }
  $('trace-limit').hidden = !bounds.length;
  $('trace-limit').textContent = t('Trace preview truncated. Showing {bounds}. The totals cover the full search.',
    { bounds: bounds.join(', ') });
  showPhase();
}

function withinLookups() {
  return state.phase === 2 && state.result.trace.lookups.length > 0;
}

function updateControls() {
  $('prev').disabled = state.phase === 0;
  $('next').disabled = state.phase === renderPhase.length - 1;
  $('play').disabled = $('next').disabled;
  $('play').textContent = t(playback ? 'Pause' : 'Play');
  const lookupProgress = withinLookups() ? ' · ' + t('Lookup {lookup} of {total}',
    { lookup: state.lookup + 1, total: state.result.trace.lookups.length }) : '';
  $('progress').textContent = t('Step {step} of {total}', { step: state.phase + 1, total: renderPhase.length }) + lookupProgress;
}

function showPhase() {
  document.querySelector('.phase-body')?.remove();
  phaseButtons.forEach((button, index) => {
    if (index === state.phase) button.setAttribute('aria-current', 'step');
    else button.removeAttribute('aria-current');
  });
  const panel = el('div', undefined, 'phase-body');
  renderPhase[state.phase](panel, state.result);
  phaseButtons[state.phase].closest('li').append(panel);
  updateControls();
}

function stopPlayback() {
  clearInterval(playback);
  playback = null;
  $('play').textContent = t('Play');
}

function goToPhase(phase, lookup = 0) {
  state.phase = phase;
  state.lookup = lookup;
  if (phase === renderPhase.length - 1) stopPlayback();
  showPhase();
}

function advance(direction) {
  const lastLookup = state.result.trace.lookups.length - 1;
  const lookup = state.lookup + direction;
  if (withinLookups() && lookup >= 0 && lookup <= lastLookup) {
    goToPhase(state.phase, lookup);
  } else {
    const phase = state.phase + direction;
    goToPhase(phase, phase === 2 && direction < 0 ? Math.max(lastLookup, 0) : 0);
  }
}

async function init() {
  const [modes, presets] = await Promise.allSettled([api('corpora'), api('presets')]);
  if (modes.status === 'fulfilled') {
    state.modes = modes.value;
    $('corpus').replaceChildren(...state.modes.map(mode => {
      const option = el('option');
      option.value = mode.id;
      return option;
    }));
    $('corpus').disabled = false;
  } else {
    state.corporaUnavailable = true;
  }
  if (presets.status === 'fulfilled') {
    state.presets = presets.value;
    for (const preset of state.presets) {
      const option = el('option');
      option.value = preset.id;
      $('preset').append(option);
    }
    $('preset').disabled = modes.status !== 'fulfilled';
  } else {
    state.presetsUnavailable = true;
  }
  updateDatasetOptions();
}

function updateDatasetOptions() {
  const corpus = $('corpus');
  if (state.modes.length) {
    for (const option of corpus.options) option.textContent = modeLabel(option.value);
    updateCorpus();
  } else {
    corpus.options[0].textContent = t('Loading datasets…');
    if (state.corporaUnavailable) {
      $('corpus-status').textContent = t('Dataset status is unavailable. Reload the page to try again.');
      corpus.options[0].textContent = t('Dataset');
    }
  }
  const options = $('preset').options;
  options[0].textContent = t(state.presetsUnavailable ? 'Predefined queries unavailable' : 'Choose a predefined query (optional)');
  state.presets.forEach((preset, index) => {
    options[index + 1].textContent = t(preset.label) + ' · ' + modeLabel(preset.corpus);
  });
}

function updateFullscreenLabel() {
  $('fullscreen').textContent = t(document.fullscreenElement ? 'Exit fullscreen'
    : state.fullscreenFailed ? 'Fullscreen unavailable' : 'Fullscreen');
}

function applyLanguage(language) {
  document.documentElement.lang = language;
  $('language').value = language;
  formatter = new Intl.NumberFormat(language);
  percent = new Intl.NumberFormat(language, { style: 'percent', maximumFractionDigits: 1 });
  milliseconds = new Intl.NumberFormat(language, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  for (const [node, label] of staticLabels) node.textContent = t(label);
  $('replay-controls').setAttribute('aria-label', t('Trace controls'));
  $('play').textContent = t(playback ? 'Pause' : 'Play');
  $('k').setCustomValidity('');
  updateDatasetOptions();
  updateInputHelp($('json-format').checked);
  updateSearchLabel();
  updateFullscreenLabel();
  setError(state.error);
  if (state.result) {
    const openColumns = Array.from(document.querySelectorAll('.detail-row:not([hidden])'), row => row.id);
    const timingOpen = $('result-body').querySelector(':scope > details').open;
    renderResults(state.result, openColumns, timingOpen);
  }
  renderExplorer();
}

$('search-form').addEventListener('submit', runSearch);
$('corpus').addEventListener('change', () => {
  $('preset').value = '';
  $('index-details').open = false;
  setError('');
  updateCorpus();
});
$('preset').addEventListener('change', loadPreset);
$('values').addEventListener('input', () => {
  $('preset').value = '';
  lineConversion = null;
});
$('json-format').addEventListener('change', changeFormat);
$('k').addEventListener('input', () => $('k').setCustomValidity(''));
$('k').addEventListener('invalid', () => $('k').setCustomValidity(t('Top k must be an integer from 1 to 100.')));
$('language').addEventListener('change', () => {
  const language = $('language').value;
  applyLanguage(language);
  try { localStorage.setItem('mergelist-language', language); }
  catch { /* The current page still uses the selected language. */ }
});
phaseButtons.forEach((button, index) => button.addEventListener('click', () => {
  stopPlayback();
  goToPhase(index);
}));
$('prev').addEventListener('click', () => { stopPlayback(); advance(-1); });
$('next').addEventListener('click', () => { stopPlayback(); advance(1); });
$('reset').addEventListener('click', () => { stopPlayback(); goToPhase(0); });
$('play').addEventListener('click', () => {
  if (playback) stopPlayback();
  else playback = setInterval(() => advance(1), 1600);
  updateControls();
});

if (document.fullscreenEnabled) {
  $('fullscreen').hidden = false;
  $('fullscreen').addEventListener('click', async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
      state.fullscreenFailed = false;
    } catch {
      state.fullscreenFailed = true;
    }
    updateFullscreenLabel();
  });
  document.addEventListener('fullscreenchange', updateFullscreenLabel);
}

window.addEventListener('hashchange', () => {
  const view = location.hash.slice(1);
  if (view === 'search' || view === 'explorer') showView(view, true);
});
let language = 'en';
try {
  if (localStorage.getItem('mergelist-language') === 'it') language = 'it';
} catch { /* English is the default when storage is unavailable. */ }
applyLanguage(language);
showView(location.hash === '#explorer' ? 'explorer' : 'search');
init();
