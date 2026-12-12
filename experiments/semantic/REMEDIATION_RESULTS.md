# Mentor evaluation after remediation

The completed human study contains 40 full-corpus queries and 10 controlled queries over 20 columns. The eight-query AI pilot remains a separate historical experiment. The replay uses the completed study's original 385 labels, candidate identities, query strings and tie rule. The corrected capitals query is a separate follow-up. [Pilot](ESITI.md) · [Frozen full study](../../outputs/semantic-full-final/metrics.json) · [Expanded metrics](../../outputs/semantic-remediation/metrics.json) · [Expanded figure](../../outputs/semantic-remediation/metrics.png)

The [dedicated value-based evaluation](../../VALUE_BASED_EVALUATION_REPORT.md) extends retrieval to rank ten while keeping the frozen query strings and controlled columns. Its relevance comparison uses the original full top-five judgments and the exhaustive controlled judgments. The corrected capitals follow-up remains separate.

| Arm | k | Standard P@k | Retrieved precision, macro / micro | Filled slots | Success@k | MRR@k |
|---|---:|---:|---:|---:|---:|---:|
| Full | 1 | 0.4500 | 0.4500 / 0.4500 | 40 / 40 | 0.4500 | 0.4500 |
| Full | 3 | 0.3833 | 0.3875 / 0.3866 | 119 / 120 | 0.5750 | 0.5042 |
| Full | 5 | 0.3250 | 0.3363 / 0.3316 | 196 / 200 | 0.6000 | 0.5104 |
| Controlled | 1 | 0.5000 | 0.5000 / 0.5000 | 10 / 10 | 0.5000 | 0.5000 |
| Controlled | 3 | 0.2333 | 0.4167 / 0.4375 | 16 / 30 | 0.5000 | 0.5000 |
| Controlled | 5 | 0.1600 | 0.4100 / 0.4444 | 18 / 50 | 0.5000 | 0.5000 |

| Controlled k | Recall, macro / micro | Standard F1, macro / micro | Retrieved F1, macro / micro | Judgment-only ceiling | Positive-overlap ceiling |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.5889 / 0.4167 | 0.3833 / 0.4545 | 0.3833 / 0.4545 | 0.6000 | 0.5000 |
| 3 | 0.6778 / 0.5833 | 0.2667 / 0.3333 | 0.3967 / 0.5000 | 0.3333 | 0.2667 |
| 5 | 0.7111 / 0.6667 | 0.2100 / 0.2581 | 0.4067 / 0.5333 | 0.2400 | 0.1600 |

At k=5, 38 of the 40 full lists and one of the ten controlled lists fill all five slots. Every query returns at least one result. In the controlled arm, six queries have relevant candidates. At k=5 there are eight true positives, ten false positives and four false negatives. The four misses are relevant columns with zero exact overlap. Macro recall averages the six queries with a known positive denominator. The full-corpus ground truth covers the returned pairs, so full-corpus recall, F1 and relevance ceilings remain unmeasured.

## Separate query spelling follow-up

Only the literal strings `Bogot?` and `Asunci?n` change, to `Bogotá` and `Asunción`. The other four values, enrichment goal, index, scoring rule and cutoff stay fixed. The original query has 1,530 visited postings and 1,087 positive-overlap candidates. The corrected one has 2,013 visits and 1,248 candidates. Overlap rises from 4 to 6 at each of the top-five ranks. All five column IDs and their order are identical. The regenerated source contexts were checked for score and witness agreement. [Protocol](../../outputs/semantic-remediation/corrected-query/protocol.json) · [Rankings](../../outputs/semantic-remediation/corrected-query/rankings.json) · [Overlap figure](../../outputs/semantic-remediation/corrected-query/overlap.png)

For each unchanged query–column pair the original label is carried forward by stable column ID, with a reference to its original case ID. The labels at ranks 1–5 remain `0, 1, 1, 0, 0`. P@1/@3/@5 remains 0, 2/3 and 0.40, respectively. MRR@5 is 0.50. The new-judgment template contains only its header because no previously unjudged result entered the top five. For any follow-up with new results, use only its separate review packet for annotation and supply a new binary judgment, reviewer and rationale for every listed case. The scorer rejects missing, stale, duplicate or unknown decisions. [Follow-up metrics](../../outputs/semantic-remediation/corrected-query/metrics.json) · [Judgment template](../../outputs/semantic-remediation/corrected-query/new_judgments_template.csv)

## Reproduction without editing the historical run

Use a Java 17-compatible build of the current source, Python dependencies from [requirements.txt](requirements.txt) and the official Mentor archive with the manifest SHA-256. Build in a scratch source copy if the current `target/` contains historical artifacts. The commands below assume the new executable is available as `target/homework5-remediated.jar`, the archive as `data/mentor/tables.tar.gz`, and the destination paths are new.

~~~bash
python experiments/semantic/human_eval.py verify outputs/semantic-full-final
java -Xmx2g -jar target/homework5-remediated.jar index data/mentor/tables.tar.gz indices/mentor-replay
python experiments/semantic/remediate.py replay outputs/semantic-full-final outputs/semantic-full-final/workbooks outputs/semantic-full-final/resolutions.csv data/mentor/tables.tar.gz indices/mentor-replay results/results-full/profile.json target/homework5-remediated.jar outputs/semantic-replay
python experiments/semantic/remediate.py score-corrected outputs/semantic-replay/corrected-query outputs/semantic-replay/corrected-query/new_judgments_template.csv outputs/semantic-replay/corrected-query/metrics.json
~~~

If there are new cases, supply a filled copy of the CSV to the last command. Keep the template and frozen inputs as originally written. The strict `human_eval.py score` command still requires the manifest-matched executable. The explicit `remediate.py replay` command records both hashes and checks the archive hash, index fingerprint, ranking rows, labels and historical metric values before publishing separate results. [Equivalence record](../../outputs/semantic-remediation/equivalence.json)

Regenerate the efficiency views with `python experiments/analyze.py results outputs/efficiency-replay`. The refreshed plots summarize the archived Linux CSVs. The replay's Windows timings are a reproducibility check described in the remediation report. [Dataset distributions](../../outputs/efficiency-remediation/mentor-distribuzioni.png) · [Scaling](../../outputs/efficiency-remediation/scalabilita.png) · [Posting cost](../../outputs/efficiency-remediation/posting-e-latenza.png)

The historical PDF, slide deck and downloaded submission ZIP retain the eight-query pilot. Use the tables and figures above for any updated submission materials, labelling the pilot and human evaluation separately.

