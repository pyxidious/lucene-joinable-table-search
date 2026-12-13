# Joinable Table Search with Apache Lucene

A Java implementation of the **MergeList** algorithm for efficient Joinable Table Search in large-scale data lakes, developed using Apache Lucene.

Developed as part of the Data Engineering course at Roma Tre University.

## Overview

Joinable Table Search aims to discover tables that can enrich an existing dataset through join operations.

Given a query column Q, the system retrieves the top-k columns sharing the highest number of distinct values with Q, using overlap as the ranking metric.

The evaluation covers exactness, value coverage, computational efficiency and semantic relevance.

## Features

- MergeList implementation using Apache Lucene's inverted index.
- Exact top-k overlap similarity search.
- Deterministic ranking and tie-breaking.
- Streaming processing of the Mentor dataset.
- Brute-force baseline for correctness verification.
- Synthetic datasets and automated tests.
- Independent value-based evaluation of overlap, containment and result completeness.
- Performance and scalability benchmarks.
- Semantic evaluation through human relevance judgments.
- Offline demonstration.

## Algorithm

MergeList operates in two main phases:

### Indexing

Each column is represented as a set of distinct values. Apache Lucene builds an inverted index mapping each value to the columns containing it.

### Query processing

1. Initialize an empty hash map.
2. Retrieve the posting list associated with each query value.
3. Increment the overlap counter of every encountered candidate.
4. Sort candidates by descending overlap.
5. Return the top-k results.

The algorithm computes exact overlap scores without directly comparing the query against every column in the dataset.

## Dataset

Experiments are conducted on the [Mentor dataset](https://gitlab.com/Rm3UofA/Mentor/Datasets), a collection of approximately 550,000 tables extracted from Wikipedia.

| Statistic | Value |
|---|---:|
| Tables | 550,271 |
| Indexable columns | 2,355,380 |
| Distinct values | 9,357,154 |
| Value-column associations | 25,174,434 |

Download `tables.tar.gz` from the official repository and place it under `data/mentor/`.

## Technologies

- Java 17
- Apache Lucene 9.12.3
- Apache Maven
- Jackson
- Apache Commons Compress
- JUnit 5
- Python

## Getting Started

### Requirements

- Java 17 or later
- Maven 3.9 or later
- Python 3 for experimental analysis

### Build and test

```bash
mvn clean verify
```

In an existing checkout, the build recreates `target/`. Preserve any archived
executable by building in a separate source copy. The remediation executable used
for the verified replay is `target/homework5-remediated.jar`.

### Run the synthetic experiment

Build the index:

```bash
java -jar target/homework5.jar index data/synthetic/tables.ndjson indices/synthetic
```

Execute a query:

```bash
java -jar target/homework5.jar search indices/synthetic data/synthetic/query.json 3
```

Compare the results against the brute-force baseline:

```bash
java -jar target/homework5.jar compare indices/synthetic data/synthetic/tables.ndjson data/synthetic/query.json 3
```

### Index the Mentor dataset

```bash
java -Xmx2g -jar target/homework5.jar index data/mentor/tables.tar.gz indices/mentor-full
```

### Search the Mentor dataset

```bash
java -jar target/homework5.jar search indices/mentor-full data/queries/mentor-cities.json 5
```

Use a new index directory when rebuilding an index.

Python integrations use `search-json` with the same arguments as `search`.
It writes one UTF-8 JSON object directly to stdout, including result rows and
retrieval counters. The terminal-oriented `search` command remains available.

## Experimental Evaluation

The experimental methodology distinguishes four dimensions.

| Evaluation | Methodology | Metrics |
|---|---|---|
| Algorithmic correctness | Purpose-built synthetic tables and independent direct intersections on both Mentor arms | Exact top-k identities, scores, order, and tie-aware agreement |
| Value-based effectiveness | Frozen queries on full Mentor and the 20-column controlled subset, through rank 10 | Overlap distributions, containment, threshold success, completeness, and achievable maximum |
| Computational efficiency | Benchmarks at different dataset scales | Latency, speedup, index size, indexing time, scalability |
| Semantic effectiveness | Human judgments on the full top five for 40 queries and exhaustive judgments for 10 queries over 20 controlled columns | Judged usefulness, precision, Success, and MRR, with recall and F1 scoped to the controlled subset |

Containment measures the fraction of a query's distinct normalized values that
a candidate shares. Human relevance is evaluated separately. Subset semantic
recall uses the number of judged relevant columns among the 20 controlled candidates.
The [value-based report](VALUE_BASED_EVALUATION_REPORT.md) analyzes agreement and
disagreement between the signals without extending labels to unjudged results.
The [reproduction guide](experiments/value_based/README.md) documents the full run,
its independent verification and the figures.

The [human evaluation guide](experiments/semantic/HUMAN_EVALUATION.md) explains how
to prepare, consolidate and score a new study. The [completed run](outputs/semantic-full-final/metrics.json)
and the [expanded replay](outputs/semantic-remediation/metrics.json) use the original
human judgments. The earlier eight-query pilot remains separately documented.
The [remediation results and replay commands](experiments/semantic/REMEDIATION_RESULTS.md)
also describe the separate corrected-query experiment and its judgment gate.

To regenerate efficiency summaries and figures from the saved measurements:

```bash
python experiments/analyze.py results outputs/efficiency-replay
```

The [original efficiency report](experiments/RISULTATI.md) documents the benchmark
design. Use the same frozen workload and separate output directories for new timing runs.

## Project Structure

```text
.
├── src/
│   ├── main/
│   └── test/
├── data/
│   ├── synthetic/
│   ├── queries/
│   └── mentor/
├── experiments/
│   └── semantic/
├── results/
├── demo/
├── pom.xml
└── README.md
```

## Offline Demo

### Interactive web demo

Run these commands from the repository root with Java 17+ and Maven 3.9+.
Build once before presenting. When Maven's dependencies are cached, the build
also works with `mvn -o package`. The built app runs offline.

On Windows, run or double-click the launcher. It checks Java, builds the JAR
if it is missing, and opens the default browser once the server is ready.

```cmd
mvn package
demo\web-demo.cmd
```

On Linux or macOS, use the same shaded JAR.

```sh
mvn package
java -Xmx2g -jar target/homework5.jar web --open
```

The app binds to [127.0.0.1:8080](http://127.0.0.1:8080/) by default.
Leave the terminal open and use Ctrl+C to stop the server. Pass a port after
`web` or to the Windows launcher to use a different port. Omit `--open` when
starting the JAR to skip opening a browser, or pass `--no-browser` as the first
launcher argument.

Synthetic and Mentor Extract are indexed from their bundled demo files at
startup. Full Mentor opens a prebuilt index at `indices/mentor-full` or at
the path supplied after the port.

```sh
java -Xmx2g -jar target/homework5.jar web 8080 /path/to/mentor-full
```

If you have the full Mentor archive and need to build the index, run the
separate indexing command below with a **new** output directory. Restart
the web server after the index is ready.

```sh
java -Xmx2g -jar target/homework5.jar index data/mentor/tables.tar.gz indices/mentor-full
```

In **Search**, select a dataset, enter values one per line or choose a preset,
then select **Search**. Use **Explore this execution** to replay the same
query in **Algorithm Explorer**. The search response contains the trace,
including exact totals when the preview is truncated.

Use the language selector in the header to switch between English and Italian.
The browser remembers your choice, and switching keeps the current results
and your position in the trace.

The [live demonstration guide](demo/WEB_DEMO_GUIDE.md) covers the classroom
scenarios. The [web UI refinement report](WEB_UI_REFINEMENT_REPORT.md)
records the verification scope and links to screenshots. The original
experimental outputs remain in [results](results/) and [outputs](outputs/).

### Terminal demo

Build the project before running the demo.

Linux and macOS:

```bash
sh demo/demo.sh
```

Windows:

```cmd
demo\demo.cmd
```

The demonstration uses synthetic tables and a small extract of the Mentor dataset, without requiring the full dataset.

## Limitations

Overlap-based retrieval does not necessarily guarantee semantic joinability. Identical values may describe unrelated entities, while different representations may refer to the same entity.

The semantic evaluation investigates these limitations through human relevance judgments.

## References

- Zhu et al. (2019). *JOSIE: Overlap Set Similarity Search for Finding Joinable Tables in Data Lakes*. ACM SIGMOD.
- [Apache Lucene](https://lucene.apache.org/)
- [Mentor Dataset](https://gitlab.com/Rm3UofA/Mentor/Datasets)
