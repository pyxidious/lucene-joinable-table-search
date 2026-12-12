# Reproduce the value-based evaluation

Use Python 3.11+ and the Matplotlib version in the [semantic requirements](../semantic/requirements.txt). The run uses the existing UTF-8 search-json executable, frozen study, original Mentor archive, and a full index built from that archive. The corrected capitals query is outside this evaluation. [Methodology and results](../../VALUE_BASED_EVALUATION_REPORT.md)

From the repository root, build a new full index if one is unavailable. Use a current JAR with search-json. If the historical and remediated JARs are already available, keep them and use the remediated JAR for this run.

~~~bash
java -Xmx2g -jar target/homework5-remediated.jar index data/mentor/tables.tar.gz indices/mentor-value
mkdir outputs/value-based-replay
python -m experiments.value_based.retrieve outputs/semantic-full-final results/results-full/profile.json indices/mentor-value target/homework5-remediated.jar outputs/value-based-replay/rankings.json
python -m experiments.value_based.oracle outputs/semantic-full-final data/mentor/tables.tar.gz outputs/value-based-replay/rankings.json outputs/value-based-replay/oracle.json
python -m experiments.value_based.evaluate outputs/semantic-full-final outputs/value-based-replay/rankings.json outputs/value-based-replay/oracle.json outputs/value-based-replay
python -m experiments.value_based.verify outputs/semantic-full-final outputs/value-based-replay
python -m experiments.value_based.figures outputs/value-based-replay/summary.json outputs/value-based-replay/figures
python -m unittest experiments.value_based.test_value_based -v
~~~

The oracle streams every archived table and directly intersects every indexable column set with each frozen query. It can take several minutes. Its ranking uses overlap and the existing deterministic tie order. The JSON files preserve full precision. The charts can be regenerated independently from the summary. Use new paths for a second run.

| Output | Contents |
|---|---|
| rankings.json | Up to ten positive-overlap hits per query, CLI counters, provenance, and an exact check against the archived top five during collection |
| oracle.json | Exhaustive overlap histogram including zero, independent top ten, direct source scores for retrieved IDs, and the 200 controlled pair scores |
| summary.json | Per-query and aggregate value metrics, overlap distributions at each rank, categories, tie checks and semantic comparisons |
| semantic_pairs.csv | Historical full top-five and exhaustive controlled labeled pairs with source overlap and containment, including controlled pairs outside retrieval |
| verification.json | Separate verification of raw rankings, aggregate metrics, and exact membership of both judgment populations |
| figures/ | Six publication figures in PNG and vector PDF |

The retrieved macro mean gives one vote to each query and contributes zero for a query with an empty list. The retrieved micro mean gives one vote to each actual hit, while the key-weighted micro metric divides pooled overlap by the sum of query sizes repeated for each actual hit. A separate zero-filled mean uses all requested rank slots. For a rank with no hits, the conditional mean is null and its zero-filled mean is zero. Threshold rates include every frozen query.

