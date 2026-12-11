# Joinable Table Search with Apache Lucene

A Java implementation of the **MergeList** algorithm for efficient Joinable Table Search in large-scale data lakes, developed using Apache Lucene.

Developed as part of the Data Engineering course at Roma Tre University.

## Overview

Joinable Table Search aims to discover tables that can enrich an existing dataset through join operations.

Given a query column Q, the system retrieves the top-k columns sharing the highest number of distinct values with Q, using overlap as the ranking metric.

The project investigates both the computational efficiency and the semantic effectiveness of value-based table discovery.

## Features

- MergeList implementation using Apache Lucene's inverted index.
- Exact top-k overlap similarity search.
- Deterministic ranking and tie-breaking.
- Streaming processing of the Mentor dataset.
- Brute-force baseline for correctness verification.
- Synthetic datasets and automated tests.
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

## Experimental Evaluation

The experimental methodology distinguishes three aspects.

| Evaluation | Methodology | Metrics |
|---|---|---|
| Correctness | Synthetic tables and brute-force comparison | Exact ranking and score agreement |
| Effectiveness on full Mentor | Human judgments on the top five results for 40 queries | Precision@1, @3, @5 and MRR@5 |
| Effectiveness on the controlled subset | Exhaustive human judgments for 10 queries crossed with 20 Mentor columns | Precision@k, Recall@k and F1@k at k = 1, 3, 5 |
| Efficiency | Benchmarks at different dataset scales | Latency, speedup, index size, indexing time, scalability |

Full-dataset precision measures the usefulness of retrieved results. Subset recall
uses the number of human-judged relevant columns among the 20 controlled candidates
as its denominator, so its scope is the restricted index.

The [human evaluation guide](experiments/semantic/HUMAN_EVALUATION.md) explains how
to generate the four annotation workbooks, consolidate ratings and compute metrics.
The [implementation report](IMPLEMENTATION_REPORT.md) records validation on the
Mentor demo extract and the work that still requires human judgments.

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
