export async function renderHistory(target, api, ui) {
  const { el, notice, table, fmt, pct } = ui;
  const number = value => fmt.format(value);
  const ms = value => Number(value).toFixed(3);
  const msLabel = value => ms(value) + ' ms';
  const section = (title, description) => {
    const block = el('section', undefined, 'panel study');
    block.append(el('h2', title), el('p', description, 'muted'));
    return block;
  };
  const bars = (rows, max = Math.max(1, ...rows.map(row => row[1])), format = number) => {
    const list = el('div', undefined, 'bars');
    for (const [label, value] of rows) {
      const line = el('div', undefined, 'bar');
      const meter = el('meter');
      meter.min = 0;
      meter.max = max;
      meter.value = value;
      meter.setAttribute('aria-label', label);
      line.append(el('span', label), meter, el('strong', format(value)));
      list.append(line);
    }
    return list;
  };
  const source = (block, ...names) => block.append(el('p', names.join(' · '), 'fine mono artifact'));
  const chart = (title, content) => {
    const block = el('div', undefined, 'chart');
    block.append(el('h3', title), content);
    return block;
  };
  const sideBySide = (...blocks) => {
    const row = el('div', undefined, 'study-grid');
    row.append(...blocks);
    return row;
  };

  const blocks = [
    { key: 'efficiency', async render(data) {
      const profile = data.profile;
      const corpus = section('Mentor corpus profile', 'Descriptive statistics saved during the full-corpus benchmark.');
      const summary = el('div', undefined, 'metrics profile-metrics');
      for (const [name, value] of [['Tables', profile.tables], ['Indexable columns', profile.indexable_columns],
        ['Distinct terms', profile.distinct_terms], ['Value–column pairs', profile.distinct_value_column_pairs]]) {
        const tile = el('div', undefined, 'metric');
        tile.append(el('span', name), el('strong', number(value)));
        summary.append(tile);
      }
      corpus.append(summary);
      const distributions = section('Dataset distributions', 'Counts by declared dimensions, column cardinality and term frequency. The tail groups all remaining sizes.');
      const histogram = (values, limit) => {
        const first = Object.entries(values).slice(0, limit);
        const tail = Object.values(values).slice(limit).reduce((sum, value) => sum + value, 0);
        return bars(tail ? [...first, ['Later sizes', tail]] : first);
      };
      const d = await api('history/profile');
      distributions.append(sideBySide(
        chart('Rows per table', histogram(d.declared_rows_histogram, 8)),
        chart('Columns per table', histogram(d.declared_columns_histogram, 8)),
        chart('Distinct values per column', histogram(d.distinct_values_per_declared_column_histogram, 8)),
        chart('Columns per term', histogram(d.document_frequency_histogram, 8))));
      const scaling = section('Scalability and latency', 'Median times across the archived frequency workload. Speedups are medians of paired measurements.');
      scaling.append(table(['Scale', 'MergeList', 'Brute force', 'Paired speedup'], Object.entries(data.scales).map(
        ([scale, row]) => [scale, msLabel(row.merge_ms), msLabel(row.brute_ms), number(row.paired_speedup) + '×'])));
      scaling.append(sideBySide(
        chart('MergeList median by scale', bars(Object.entries(data.scales).map(([label, row]) => [label, row.merge_ms]), undefined, msLabel)),
        chart('Brute-force median by scale', bars(Object.entries(data.scales).map(([label, row]) => [label, row.brute_ms]), undefined, msLabel))));
      const frequency = section('Posting frequency and latency', 'Historical medians for the rare, medium and frequent groups on Full Mentor.');
      frequency.append(table(['Query group', 'Queries', 'Postings visited', 'Candidates', 'MergeList latency'],
        Object.entries(data.frequency_on_full).map(([group, row]) =>
          [group, row.queries, number(row.postings), number(row.candidates), msLabel(row.merge_ms)])));
      source(corpus, 'results/figures/summary.json');
      source(distributions, 'results/results-full/profile.json');
      source(scaling, 'results/figures/summary.json');
      source(frequency, 'results/figures/summary.json');
      return [corpus, distributions, scaling, frequency];
    }},
    { key: 'query-medians', render(csv) {
      const [head, ...lines] = csv.trim().split(/\r?\n/);
      const columns = head.split(',');
      const rows = lines.map(line => Object.fromEntries(line.split(',').map((value, i) => [columns[i], value])));
      const block = section('Query cardinality and top k', 'Per-query median timings on Full Mentor. The size workload uses two query families. The k workload keeps the same query.');
      for (const [group, title] of [['query-size', 'Vary distinct query values'], ['k', 'Vary the result cutoff']]) {
        const samples = rows.filter(row => row.scale === 'full' && row.group === group)
          .sort((a, b) => Number(a.k) - Number(b.k) || a.query.localeCompare(b.query));
        block.append(chart(title, table(['Workload', 'Distinct values', 'k', 'Postings', 'MergeList', 'Brute force'],
          samples.map(row => [row.query, row.distinct_terms, row.k, number(row.postings), msLabel(row.merge_ms), msLabel(row.brute_ms)]))));
      }
      source(block, 'results/figures/query_medians.csv');
      return [block];
    }},
    { key: 'value', render(data) {
      const block = section('Value-based effectiveness', 'Containment uses distinct literal query values. Historical slot fill is retrieved rows divided by queries × k.');
      block.append(...Object.entries(data.arms).map(([arm, results]) => chart(
        (arm === 'full' ? 'Full Mentor' : 'Controlled subset') + ' · ' + results.queries + ' queries',
        table(['k', 'Mean containment, missing slots as zero', 'Slots filled', 'Queries reaching ≥80% containment'],
          data.cutoffs.map(k => {
            const row = results.by_cutoff[k];
            return [k, pct.format(row.macro_zero_filled_mean_containment), pct.format(row.slot_completeness),
              pct.format(row.threshold_success['80'].rate)];
          })))));
      source(block, 'outputs/value-based/summary.json');
      return [block];
    }},
    { key: 'semantic', render(data) {
      const full = data.full_retrieval;
      const subset = data.controlled_subset;
      const block = section('Semantic effectiveness', 'Human judgments on the completed study. Recall and F1 use the exhaustively judged subset.');
      block.append(sideBySide(
        chart('Full retrieval · ' + full.queries + ' queries', bars([
          ['Precision @ 1', full.macro.precision_at_1], ['Precision @ 3', full.macro.precision_at_3],
          ['Precision @ 5', full.macro.precision_at_5], ['MRR @ 5', full.macro.mrr_at_5]], 1, pct.format)),
        chart('Controlled subset · ' + subset.columns + ' columns', bars([
          ['Precision @ 5', subset.macro.precision_at_5], ['Recall @ 5', subset.macro.recall_at_5],
          ['F1 @ 5', subset.macro.f1_at_5]], 1, pct.format))));
      source(block, 'outputs/semantic-full-final/metrics.json');
      return [block];
    }},
    { key: 'agreement', render(data) {
      const block = section('Human annotation agreement', 'Shared cases independently assessed by multiple raters.');
      block.append(table(['Shared cases', 'Raters', 'Observed agreement', 'Chance agreement', 'Fleiss’ κ'],
        [[data.shared_cases, data.raters, pct.format(data.observed_agreement), pct.format(data.chance_agreement),
          data.fleiss_kappa.toFixed(3)]]));
      source(block, 'outputs/semantic-full-final/agreement.json');
      return [block];
    }}
  ];

  target.replaceChildren(notice('Times in this dashboard come from saved experiments. Live timings appear in Search.', 'context'));
  const results = await Promise.allSettled(blocks.map(async block => block.render(await api('history/' + block.key))));
  results.forEach((result, i) => {
    if (result.status === 'fulfilled') target.append(...result.value);
    else target.append(notice('Could not load ' + blocks[i].key + '. ' + result.reason.message, 'error'));
  });
}
