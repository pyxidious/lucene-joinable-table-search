import { renderHistory } from './history.js';

const $ = id => document.getElementById(id);
const views = ['search', 'explorer', 'guided', 'history'];
const state = { modes: [], presets: [], scenario: 0, guideRequest: 0, step: 0 };
const fmt = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
const pct = new Intl.NumberFormat('en', { style: 'percent', maximumFractionDigits: 1 });
const time = value => value.toFixed(2) + ' ms';
const pageName = name => name ? name.replaceAll('_', ' ') : 'Unnamed table';

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, fn, className = 'button') {
  const node = el('button', text, className);
  node.type = 'button';
  node.addEventListener('click', fn);
  return node;
}

function notice(text, className = '') {
  return el('p', text, 'notice ' + className);
}

async function api(path, body) {
  const response = await fetch('/api/' + path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error || 'Request failed (' + response.status + ').');
  }
  return path.endsWith('query-medians') ? response.text() : response.json();
}

function navigate(view) {
  if (location.hash === '#' + view) showView(view);
  else location.hash = view;
}

function showView(view) {
  if (!views.includes(view)) return;
  views.forEach(id => $(id).hidden = id !== view);
  document.querySelectorAll('.topbar nav a').forEach(link => {
    if (link.hash === '#' + view) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  if (view !== 'explorer') stopPlayback();
  if (view === 'explorer') renderExplorer();
  if (view === 'guided' && !$('guided-body').childElementCount) showScenario(0);
  if (view === 'history' && !$('history-body').childElementCount) {
    renderHistory($('history-body'), api, { el, notice, table, fmt, pct });
  }
  window.scrollTo(0, 0);
}

function updateCorpus() {
  const mode = state.modes.find(item => item.id === $('corpus').value);
  if (!mode) return;
  const label = el('span', mode.ready ? 'Index open' : 'Index unavailable', 'status ' + (mode.ready ? 'ready' : 'archive'));
  label.prepend(el('i'));
  const stats = mode.ready
    ? fmt.format(mode.tables) + ' tables · ' + fmt.format(mode.columns) + ' columns'
    : mode.message;
  const details = el('details', undefined, 'index-details');
  details.append(el('summary', 'Index details'), el('code', mode.indexPath));
  if (mode.ready) details.append(el('p', fmt.format(mode.segments) + ' Lucene segments'), el('code', mode.fingerprint));
  $('corpus-status').replaceChildren(label, el('p', stats), details);
  if (!mode.bruteForce) $('compare').checked = false;
  $('compare').disabled = !mode.bruteForce;
  $('run').disabled = !mode.ready || state.searching;
}

function loadPreset(id) {
  const preset = state.presets.find(item => item.id === id);
  if (!preset) return;
  $('corpus').value = preset.corpus;
  $('preset').value = id;
  $('k').value = preset.k;
  setInput(preset.values, preset.values.some(value => value === null || /[\r\n]/.test(value)) ? 'json' : 'lines');
  updateCorpus();
}

function setInput(values, format) {
  state.format = format;
  $('format').value = format;
  $('values').value = format === 'json' ? JSON.stringify(values, null, 2) : values.join('\n');
}

function readInput(format = $('format').value) {
  const text = $('values').value;
  if (format === 'lines') return text === '' ? [] : text.split(/\r?\n/);
  let values;
  try { values = JSON.parse(text); }
  catch { throw new Error('Enter a JSON array, for example ["Roma", "Milano"].'); }
  if (!Array.isArray(values) || values.some(value => value !== null && typeof value !== 'string')) {
    throw new Error('A JSON query must be an array of strings and optional null values.');
  }
  return values;
}

function error(text) {
  $('search-error').textContent = text;
  $('search-error').hidden = !text;
}

async function runSearch() {
  if (state.searching) return;
  error('');
  let values;
  try { values = readInput(); }
  catch (problem) { error(problem.message); return; }
  const payload = {
    corpus: $('corpus').value, values, k: Number($('k').value), trace: $('trace').checked,
    compare: $('compare').checked && !$('compare').disabled
  };
  state.searching = true;
  updateCorpus();
  $('run').textContent = 'Searching…';
  try {
    const start = performance.now();
    const result = await api('search', payload);
    const roundTrip = performance.now() - start;
    const renderStart = performance.now();
    const target = $('live-results');
    target.replaceChildren(metrics(result), rankings(result, 'Ranked candidates'));
    if (result.comparison) target.append(comparison(result.comparison));
    const renderMillis = performance.now() - renderStart;
    const timing = el('details', undefined, 'timing');
    const explanation = result.traced ? ' Includes trace capture and witness lookup.' : ' Includes witness lookup.';
    timing.append(el('summary', 'Timing breakdown'),
      el('p', 'MergeList ' + time(result.retrievalMillis) + '.' + explanation),
      el('p', 'Server handling ' + time(result.serverMillis) + ' through response preparation.'),
      el('p', 'Browser round trip ' + time(roundTrip) + ' including response parsing.'),
      el('p', 'Frontend DOM update ' + time(renderMillis) + ' before paint.'));
    target.append(timing);
    setTrace(result.trace ? result : null);
    return result;
  } catch (problem) {
    error(problem.message);
    return null;
  } finally {
    state.searching = false;
    $('run').textContent = 'Run search →';
    updateCorpus();
  }
}

function modeLabel(id) {
  return state.modes.find(mode => mode.id === id)?.label || id;
}

function metrics(result) {
  const row = el('div', undefined, 'metrics');
  const fields = [
    ['Distinct query values', result.normalized.length], ['Postings visited', result.postings],
    ['Distinct candidates', result.candidates], ['Returned results', result.returned + ' / ' + result.k],
    ['MergeList latency', time(result.retrievalMillis)], ['List completeness', result.complete ? 'Complete' : 'Incomplete']
  ];
  for (const [label, value] of fields) {
    const tile = el('div', undefined, 'metric');
    tile.append(el('span', label), el('strong', typeof value === 'number' ? fmt.format(value) : value));
    row.append(tile);
  }
  return row;
}

function chips(items) {
  const row = el('div', undefined, 'chips');
  items.forEach(item => row.append(el('code', item === null ? 'null' : item === '' ? '""' : item)));
  if (!items.length) row.append(el('span', 'None', 'muted'));
  return row;
}

function table(headers, rows, className = '') {
  const scroller = el('div', undefined, 'table-scroll');
  const grid = el('table', undefined, className);
  const head = grid.createTHead().insertRow();
  for (const label of headers) {
    const cell = el('th', label);
    cell.scope = 'col';
    head.append(cell);
  }
  const body = grid.createTBody();
  for (const values of rows) {
    const tr = body.insertRow();
    for (const value of values) {
      const td = tr.insertCell();
      if (value instanceof Node) td.append(value);
      else td.textContent = value;
    }
  }
  scroller.append(grid);
  return scroller;
}

function resultDisclosure(row) {
  const details = el('details', undefined, 'result-details');
  details.append(el('summary', 'Inspect column'), el('p', row.tableId + ' · column ' + row.column, 'fine mono'),
    el('h3', row.witnessesTruncated ? 'Shared values · ' + row.witnesses.length + ' of ' + row.overlap : 'Shared values'),
    chips(row.witnesses));
  if (row.witnessesTruncated) details.append(el('p', 'Witness list truncated. The overlap score includes all matches.', 'fine'));
  details.append(el('h3', 'Source table preview'));
  if (row.preview) {
    details.append(table(row.preview.columns.map(col => 'Column ' + col), row.preview.rows.map(cells =>
      cells.map((cell, index) => el(cell.header ? 'strong' : 'span', cell.value || '—',
        row.preview.columns[index] === row.column ? 'candidate-cell' : ''))), 'preview-table'));
    if (row.preview.truncated) details.append(el('p', 'Showing a bounded excerpt of the source rows and columns.', 'fine'));
  } else {
    details.append(el('p', 'Source rows are unavailable for this index. The index supplies column metadata and witnesses.', 'fine'));
  }
  return details;
}

function rankings(result, title, compact = false) {
  const panel = el('section', undefined, 'panel ranking');
  const bar = el('div', undefined, 'panel-heading');
  bar.append(el('div'), el('span', modeLabel(result.corpus), 'status archive'));
  bar.firstChild.append(el('h2', title));
  if (!compact) {
    bar.firstChild.append(el('p', 'Sorted by exact overlap · ' + result.expected + ' eligible result' +
      (result.expected === 1 ? '' : 's') + ' within top ' + result.k, 'muted'));
  }
  panel.append(bar);
  if (!result.results.length) {
    panel.append(el('p', result.normalized.length ? 'No column shares a value with this query.'
      : 'The query has no indexable values after normalization.', 'empty'));
    return panel;
  }
  for (const row of result.results) {
    const entry = el('article', undefined, 'result-row');
    const identity = el('div', undefined, 'identity');
    identity.append(el('h3', pageName(row.table)),
      el('p', (row.header || 'Unlabeled column') + ' · column ' + row.column, 'muted'),
      el('code', row.tableId, 'table-id'), resultDisclosure(row));
    const score = el('div', undefined, 'score');
    score.append(el('strong', String(row.overlap)), el('span', 'Overlap'));
    const containment = el('div', undefined, 'score containment');
    containment.append(el('strong', pct.format(row.containment)), el('span', 'Containment'));
    entry.append(el('span', String(row.rank), 'rank-number'), identity, score, containment);
    panel.append(entry);
  }
  return panel;
}

function comparison(data) {
  const block = el('section', undefined, 'notice comparison');
  block.append(el('strong', data.exact ? 'Exact agreement with brute force' : 'Brute-force discrepancy'),
    el('p', ['Identities ' + check(data.identities), 'Scores ' + check(data.scores),
      'Order ' + check(data.order), 'Brute force ' + time(data.millis)].join(' · ')));
  const details = el('details');
  details.append(el('summary', 'Inspect brute-force ranking'), table(['Rank', 'Candidate', 'Overlap'],
    data.hits.map((hit, index) => [index + 1, hit.id.table + '[' + hit.id.position + ']', hit.overlap])));
  block.append(details);
  return block;
}

function check(value) { return value ? 'match' : 'differ'; }

function setTrace(result) {
  stopPlayback();
  state.trace = result;
  state.steps = null;
  state.step = 0;
  renderExplorer();
}

function stopPlayback() {
  clearInterval(state.timer);
  state.timer = null;
}

function traceSteps(result) {
  const trace = result.trace;
  const steps = [];
  const add = (title, explain, content) => steps.push({ title, explain, content });
  add('Normalize & deduplicate', 'Values uses Unicode NFC and trims surrounding whitespace. It discards nulls, blanks and values that exceed Lucene’s term limit.', () => {
    const block = el('div', undefined, 'step-grid');
    for (const [label, values] of [['Raw input', result.input], ['Distinct terms', result.normalized]]) {
      const lane = el('div', undefined, 'lane');
      lane.append(el('h3', label + ' · ' + values.length), chips(values.map(value => value === null ? null : JSON.stringify(value))));
      block.append(lane);
    }
    return block;
  });
  const identity = id => trace.columns[id].table + '[' + trace.columns[id].position + ']';
  const counters = new Map();
  trace.lookups.forEach(lookup => {
    const summary = fmt.format(lookup.postingCount) + ' posting entries in Lucene segment ' + lookup.segment + '.';
    add('Look up ' + JSON.stringify(lookup.value), summary, () => {
      const block = el('div');
      block.append(chips(lookup.updates.map(update => identity(update.docId))));
      if (lookup.postingCount > lookup.updates.length) {
        block.append(el('p', 'Showing ' + lookup.updates.length + ' captured live-document IDs. Additional entries may be outside the preview.', 'fine'));
      }
      return block;
    });
    for (const update of lookup.updates) counters.set(update.docId, update.count);
    if (lookup.updates.length) {
      const snapshot = Array.from(counters);
      add('Update the HashMap', 'Increment each live candidate once for this distinct value. The numbers below come from the actual counter updates.', () => {
        const block = el('div');
        block.append(table(['Candidate', 'Counter change'], lookup.updates.map(update =>
          [identity(update.docId), (update.count - 1) + ' → ' + update.count])),
        el('h3', 'Latest captured counters', 'counter-heading'),
        chips(snapshot.map(([id, count]) => identity(id) + ' = ' + count)));
        return block;
      });
    }
  });
  add('Summarize posting visits', 'Totals include every recorded segment lookup, including entries outside the playback preview.', () => {
    const block = el('div');
    const captured = trace.lookups.reduce((sum, lookup) => sum + lookup.updates.length, 0);
    block.append(el('p', trace.lookups.length + ' of ' + fmt.format(trace.totalLookups) + ' lookups and ' +
      captured + ' of ' + fmt.format(trace.totalUpdates) + ' counter updates shown in playback.', 'fine'),
    table(['Distinct term', 'Segment lookups', 'Posting entries visited'], Object.entries(trace.terms).map(
      ([value, term]) => [JSON.stringify(value), fmt.format(term.lookups), fmt.format(term.postings)])));
    if (!trace.totalLookups) block.append(el('p', 'No dictionary lookups were needed.', 'fine'));
    return block;
  });
  add('Read final candidate scores', 'Each final counter is the number of distinct query terms found in the candidate column.', () => {
    const rows = [...trace.ranked].sort((a, b) => a.docId - b.docId);
    const block = el('div');
    block.append(table(['Candidate', 'Final score'], rows.map(row => [identity(row.docId), row.overlap])));
    if (rows.length < result.candidates) block.append(el('p', 'Score preview for ' + rows.length + ' of ' + fmt.format(result.candidates) + ' candidates.', 'fine'));
    return block;
  });
  add('Sort and resolve ties', 'Sort by overlap descending, then by table identifier and numeric column position ascending.', () => {
    const block = el('div');
    block.append(table(['Sorted rank', 'Candidate', 'Exact overlap'], trace.ranked.map(row => [row.rank, identity(row.docId), row.overlap])));
    if (trace.ranked.length < result.candidates) block.append(el('p', 'Showing the first ' + trace.ranked.length + ' of ' + fmt.format(result.candidates) + ' sorted candidates.', 'fine'));
    return block;
  });
  add('Select top k', 'Return the first min(k, positive candidates) entries in the sorted ranking.', () =>
    rankings(result, 'Top ' + result.k, true));
  return steps;
}

function renderExplorer() {
  const body = $('explorer-body');
  if (!state.trace) {
    body.replaceChildren(el('div', 'Run a search with tracing enabled, or load the synthetic example.', 'panel empty'));
    return;
  }
  const steps = state.steps ||= traceSteps(state.trace);
  const step = steps[state.step];
  const panel = el('section', undefined, 'panel step-panel');
  const bar = el('div', undefined, 'panel-heading');
  bar.append(el('span', modeLabel(state.trace.corpus), 'status ready'),
    el('span', 'Step ' + (state.step + 1) + ' of ' + steps.length, 'eyebrow'));
  const progress = el('progress');
  progress.max = steps.length;
  progress.value = state.step + 1;
  progress.setAttribute('aria-label', 'Trace progress');
  const previous = button('← Previous', () => moveTrace(-1));
  previous.disabled = state.step === 0;
  const next = button('Next step →', () => moveTrace(1), 'button primary');
  next.disabled = state.step === steps.length - 1;
  const play = button(state.timer ? 'Pause' : 'Play', () => {
    if (state.timer) stopPlayback();
    else {
      if (state.step === steps.length - 1) state.step = 0;
      state.timer = setInterval(() => moveTrace(1, true), 1350);
    }
    renderExplorer();
    $('trace-play').focus({ preventScroll: true });
  });
  play.id = 'trace-play';
  previous.id = 'trace-prev';
  next.id = 'trace-next';
  const reset = button('Reset', () => { stopPlayback(); state.step = 0; renderExplorer(); $('trace-reset').focus(); });
  reset.id = 'trace-reset';
  const actions = el('div', undefined, 'actions trace-actions');
  actions.append(previous, play, reset, next);
  panel.append(bar, progress, actions, el('h2', step.title), el('p', step.explain, 'muted'), step.content());
  body.replaceChildren(panel);
}

function moveTrace(direction, autoplay = false) {
  const focus = document.activeElement?.id;
  if (!autoplay) stopPlayback();
  state.step = Math.max(0, Math.min(state.steps.length - 1, state.step + direction));
  if (state.step === state.steps.length - 1) stopPlayback();
  renderExplorer();
  if (focus?.startsWith('trace-')) ($(focus).disabled ? $('trace-play') : $(focus)).focus({ preventScroll: true });
}

const scenarios = [
  ['correctness', 'Synthetic correctness', 'Use the four-table corpus to check exact overlap and deterministic ties. Expected scores are 3, 2, 2.'],
  ['years', 'Accidental overlap', 'Use the years 2008–2015 from an unemployment query. Look at the subject of the tables sharing all eight values.'],
  ['representation', 'Representation mismatch', 'Search for the same cities in two formats. Look for the City column in List of museum ships.']
];

async function showScenario(index) {
  state.scenario = index;
  const latest = ++state.guideRequest;
  const [id, title, prompt] = scenarios[index];
  $('scenario-nav').replaceChildren(...scenarios.map((scenario, i) => {
    const tab = button((i + 1) + '. ' + scenario[1], () => {
      showScenario(i);
      $('scenario-' + i).focus();
    });
    tab.id = 'scenario-' + i;
    if (i === index) tab.setAttribute('aria-current', 'step');
    return tab;
  }));
  $('prev-demo').disabled = index === 0;
  $('next-demo').disabled = index === scenarios.length - 1;
  const heading = el('section', undefined, 'panel scenario');
  heading.append(el('h2', title), el('p', prompt, 'muted'));
  $('guided-body').replaceChildren(heading, el('p', 'Running the live scenario…', 'panel empty'));
  try {
    const data = await api('guided/' + id, {});
    if (latest !== state.guideRequest) return;
    const results = el('div', undefined, data.runs.length > 1 ? 'guide-grid' : 'guide-single');
    data.runs.forEach((result, i) => {
      const block = el('div', undefined, 'guide-run');
      const labels = data.runs.length > 1 ? ['Cities with state abbreviations', 'Equivalent city names'] : ['Ranked candidates'];
      block.append(chips(result.normalized), rankings(result, labels[i], data.runs.length > 1));
      if (result.comparison) block.append(comparison(result.comparison));
      results.append(block);
    });
    if (id === 'representation') {
      const equivalent = data.museumEquivalent;
      heading.append(notice('Museum ships City overlap with state abbreviations: ' + data.museumLiteralOverlap +
        '. With the equivalent names: ' + (equivalent ? equivalent.overlap + ', rank ' + equivalent.rank : 'outside the displayed top five') + '.', 'comparison'));
    } else {
      const result = data.runs[0];
      heading.append(metrics(result));
      if (result.trace) heading.append(button('Open this trace', () => { setTrace(result); navigate('explorer'); }));
    }
    $('guided-body').replaceChildren(heading, results);
  } catch (problem) {
    if (latest === state.guideRequest) $('guided-body').replaceChildren(heading, notice(problem.message, 'error'));
  }
}

function changeScenario(offset) {
  showScenario(state.scenario + offset);
  $('scenario-' + state.scenario).focus();
}

$('search-form').addEventListener('submit', event => { event.preventDefault(); runSearch(); });
$('corpus').addEventListener('change', () => { $('preset').value = ''; error(''); updateCorpus(); });
$('preset').addEventListener('change', () => { error(''); loadPreset($('preset').value); });
$('format').addEventListener('change', () => {
  const next = $('format').value;
  try {
    const values = readInput(state.format);
    if (next === 'lines' && values.some(value => value === null || /[\r\n]/.test(value))) {
      throw new Error('Use JSON array format for nulls or values containing line breaks.');
    }
    setInput(values, next);
    error('');
  } catch (problem) { $('format').value = state.format; error(problem.message); }
});
$('synthetic-trace').addEventListener('click', async () => {
  if (state.searching || !state.presets.length) return;
  const control = $('synthetic-trace');
  control.disabled = true;
  loadPreset('correctness');
  $('trace').checked = true;
  const result = await runSearch();
  control.disabled = false;
  if (!result) $('explorer-body').replaceChildren(notice($('search-error').textContent, 'error'));
});
$('prev-demo').addEventListener('click', () => changeScenario(-1));
$('next-demo').addEventListener('click', () => changeScenario(1));
$('reset-demo').addEventListener('click', () => showScenario(0));
$('fullscreen').addEventListener('click', async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    $('fullscreen').textContent = 'Use browser fullscreen (F11)';
  }
});
document.addEventListener('fullscreenchange', () => {
  $('fullscreen').textContent = document.fullscreenElement ? 'Exit fullscreen' : '⛶ Fullscreen';
});
window.addEventListener('hashchange', () => showView(location.hash.slice(1) || 'search'));

async function initialize() {
  try {
    [state.modes, state.presets] = await Promise.all([api('corpora'), api('presets')]);
    for (const mode of state.modes) {
      const item = el('option', mode.label);
      item.value = mode.id;
      $('corpus').append(item);
    }
    for (const preset of state.presets) {
      const item = el('option', preset.label + ' · ' + modeLabel(preset.corpus));
      item.value = preset.id;
      $('preset').append(item);
    }
    loadPreset('correctness');
    $('live-results').replaceChildren(el('div', 'Run a query to see ranked columns.', 'panel empty'));
    showView(views.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'search');
    if (!$('run').disabled) await runSearch();
  } catch (problem) {
    $('live-results').replaceChildren();
    error(problem.message);
  }
}

initialize();
