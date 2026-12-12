"""Prepare, consolidate and score the blinded Mentor human study."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import re
import subprocess
import tempfile

from annotations import allocate, export_workbooks, consolidate, finalize
from collect import find_tables, ndjson_lines, normalize, rank, save, table_context
from evaluate import load_json, study_metrics


HERE = Path(__file__).resolve().parent
FILES = ("protocol.json", "columns.json", "cases.json", "full_rankings.json", "subset.ndjson")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_index(java, jar, source, index):
    command = [java, "-Dfile.encoding=UTF-8", "-jar", str(jar), "index", str(source), str(index)]
    result = subprocess.run(command, capture_output=True)
    if result.returncode:
        raise ValueError(f"Index build failed ({result.returncode}): "
                         f"{result.stderr.decode('utf-8', errors='replace').strip()}")
    counts = re.search(rb"Tabelle lette: (\d+) \| Colonne indicizzate: (\d+)", result.stdout)
    if not counts:
        raise ValueError("Unexpected index statistics from the MergeList CLI.")
    return dict(zip(("tables", "columns"), map(int, counts.groups())))


def validate_protocol(protocol, candidates):
    queries = protocol["queries"]
    query_ids = {q["id"]: q for q in queries}
    categories = Counter(q["category"] for q in queries)
    if (len(queries) != 40 or len(query_ids) != 40 or sorted(categories.values()) != [8] * 5
            or any(not q["goal"].strip() or not q["values"] for q in queries)):
        raise ValueError("Expected 40 distinct queries, eight per category, with goals and values.")
    subset = protocol["subset_queries"]
    if (len(subset) != 10 or len(set(subset)) != 10 or not set(subset) <= query_ids.keys()
            or Counter(query_ids[q]["category"] for q in subset) != dict.fromkeys(categories, 2)):
        raise ValueError("The subset needs two of the frozen queries per category.")
    if (len(candidates) != 20 or len({column_key(c) for c in candidates}) != 20
            or {c["selection_role"] for c in candidates}
            != {"meaningful_join", "accidental_overlap", "format_mismatch", "unrelated"}):
        raise ValueError("Expected 20 distinct candidates covering the four selection roles.")
    if protocol["cutoffs"] != [1, 3, 5]:
        raise ValueError("Expected cutoffs 1, 3 and 5.")
    return query_ids


def column_key(item):
    return item["table_id"], item["column"]


def case_id(query_id, key):
    identity = json.dumps([query_id, *key], ensure_ascii=False)
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


def project_subset(tables, candidates, output):
    positions = defaultdict(set)
    for candidate in candidates:
        table_id, column = column_key(candidate)
        rows, headers = table_context(tables[table_id])
        if (not any(column in row for row in rows.values())
                or " / ".join(headers[column]) != candidate["header"]):
            raise ValueError(f"Selected column has no indexed values or a different header: {candidate}")
        positions[table_id].add(column)
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        for table_id, columns in sorted(positions.items()):
            table = tables[table_id]
            cells = [cell for cell in table["cells"]
                     if type(cell.get("Coordinates", {}).get("column")) is int
                     and cell["Coordinates"]["column"] in columns]
            stream.write(json.dumps({**table, "cells": cells}, ensure_ascii=True) + "\n")
    return len(positions)


def retrieve(java, jar, index, queries, k, query_file):
    results = {}
    for query in queries:
        hits = rank(java, jar, index, query["values"], k, query_file)
        results[query["id"]] = [{**hit, "case_id": case_id(query["id"], column_key(hit))}
                                for hit in hits]
    return results


def review_case(query, key, table, data, rng):
    table_id, column = key
    rows, headers = data
    # Show several exact witnesses and ordinary rows, in table order without overlap markers.
    values = {normalize(value) for value in query["values"]}
    candidates = sorted(i for i, row in rows.items() if column in row)
    exact = list(dict.fromkeys(rows[i][column] for i in candidates if rows[i][column] in values))
    witness_rows = {}
    for i in candidates:
        witness_rows.setdefault(rows[i][column], i)
    chosen = {witness_rows[v] for v in exact[:3]}
    ordinary = [i for i in candidates if i not in chosen]
    chosen.update(rng.sample(ordinary, min(5 - len(chosen), len(ordinary))))
    # Retain the candidate and a bounded set of adjacent/leading context columns.
    schema = set(headers) | {j for row in rows.values() for j in row}
    nearby = sorted(schema, key=lambda j: (abs(j - column), j))[:8]
    context = sorted(nearby)
    return {
        "case_id": case_id(query["id"], key), "query_id": query["id"], "table_id": table_id,
        "column": column, "goal": query["goal"], "query_values": query["values"],
        "page": table.get("referenceContext", ""), "candidate_header": " / ".join(headers[column]),
        "headers": [[j, " / ".join(headers[j])] for j in context],
        "rows": [{"row": i, "cells": [rows[i].get(j, "") for j in context]} for i in sorted(chosen)],
        "omitted_columns": len(schema) - len(context),
    }


def prepare(args):
    protocol = load_json(args.protocol)
    candidates = load_json(args.columns)
    queries = validate_protocol(protocol, candidates)
    source_hash = digest(args.corpus)
    engine_hash = digest(args.jar)
    args.run.mkdir(parents=True)
    table_ids = {c["table_id"] for c in candidates}
    tables = find_tables(args.corpus, table_ids)
    subset_tables = project_subset(tables, candidates, args.run / "subset.ndjson")
    subset_keys = {q: [column_key(c) for c in candidates] for q in protocol["subset_queries"]}
    with tempfile.TemporaryDirectory(dir=args.run) as temporary:
        work = Path(temporary)
        full_index = work / "full-index"
        counts = build_index(args.java, args.jar, args.corpus, full_index)
        expected = {"tables": 15, "columns": 63} if args.demo else protocol["full_corpus"]
        if counts != expected:
            raise ValueError(f"Unexpected corpus counts {counts}, expected {expected}.")
        full = retrieve(args.java, args.jar, full_index, queries.values(), 5, work / "query.json")
    extra_tables = {hit["table_id"] for hits in full.values() for hit in hits} - table_ids
    tables.update(find_tables(args.corpus, extra_tables))
    contexts = {table_id: table_context(table) for table_id, table in tables.items()}
    for query_id, hits in full.items():
        query = {normalize(v) for v in queries[query_id]["values"]}
        for hit in hits:
            table_id, column = column_key(hit)
            rows, _ = contexts[table_id]
            overlap = len(query.intersection(row.get(column) for row in rows.values()))
            if overlap != hit["overlap"] or tables[table_id].get("referenceContext", "") != hit["page"]:
                raise ValueError(f"Source and full index disagree for {hit['case_id']}.")
    rng = random.Random(protocol["seed"])
    all_pairs = {(q, key) for q, keys in subset_keys.items() for key in keys}
    all_pairs.update((q, column_key(hit)) for q, hits in full.items() for hit in hits)
    cases = {}
    for query_id, key in sorted(all_pairs):
        row = review_case(queries[query_id], key, tables[key[0]], contexts[key[0]], rng)
        if row["case_id"] in cases:
            raise ValueError("Case identifier collision.")
        cases[row["case_id"]] = row
    subset = {q: [case_id(q, key) for key in keys] for q, keys in subset_keys.items()}
    full_ids = {hit["case_id"] for hits in full.values() for hit in hits}
    shared, assignments = allocate(full_ids, {case for ids in subset.values() for case in ids}, protocol["seed"])
    case_data = {"pairs": cases, "subset": subset, "shared": shared, "assignments": assignments}
    for filename, value in (("protocol.json", protocol), ("columns.json", candidates),
                            ("cases.json", case_data), ("full_rankings.json", full)):
        save(args.run / filename, value)
    manifest = {
        "corpus_kind": "demo" if args.demo else "full",
        "corpus_sha256": source_hash, "corpus_counts": counts,
        "jar_sha256": engine_hash, "subset_tables": subset_tables,
        "files": {name: digest(args.run / name) for name in FILES},
    }
    export_workbooks(args.run / "workbooks", case_data, manifest["files"]["cases.json"])
    save(args.run / "manifest.json", manifest)
    print(f"{len(full_ids)} retrieved pairs, 200 subset pairs, {len(cases)} distinct annotation cases.")
    print("Workbook counts:", ", ".join(str(len(ids)) for ids in assignments.values()))


def verified_run(run):
    manifest = load_json(run / "manifest.json")
    if set(manifest["files"]) != set(FILES):
        raise ValueError("Unexpected frozen file list in the study manifest.")
    changed = [name for name in FILES if digest(run / name) != manifest["files"].get(name)]
    if changed:
        raise ValueError(f"Frozen study checksum mismatch: {', '.join(changed)}. Restore its exact bytes.")
    return manifest, load_json(run / "cases.json")


def retrieve_controlled(java, jar, run, manifest, cases, protocol, work):
    index = work / "subset-index"
    counts = build_index(java, jar, run / "subset.ndjson", index)
    if counts != {"tables": manifest["subset_tables"], "columns": 20}:
        raise ValueError(f"Restricted index must contain exactly the 20 selected columns: {counts}")
    queries = {q["id"]: q for q in protocol["queries"]}
    columns = defaultdict(set)
    with (run / "subset.ndjson").open("rb") as source:
        for line in ndjson_lines(source):
            if line.strip():
                table = json.loads(line)
                rows, _ = table_context(table)
                for cells in rows.values():
                    for position, value in cells.items():
                        columns[table["_id"]["$oid"], position].add(value)
    exhaustive = retrieve(java, jar, index, (queries[q] for q in cases["subset"]), 20, work / "query.json")
    cutoff = max(protocol["cutoffs"])
    for q, hits in exhaustive.items():
        terms = {normalize(v) for v in queries[q]["values"]}
        if {case_id(q, key) for key in columns} != set(cases["subset"][q]):
            raise ValueError(f"Restricted columns differ from the annotated candidate set for {q}.")
        overlaps = [(len(terms & values), *key) for key, values in columns.items()]
        direct = sorted(((-score, table, column) for score, table, column in overlaps if score),
                        key=lambda item: (item[0], item[1].encode("utf-16-be"), item[2]))
        actual = [(-hit["overlap"], *column_key(hit)) for hit in hits]
        if actual != direct or any(hit["case_id"] not in cases["subset"][q] for hit in hits):
            raise ValueError(f"Restricted positive-overlap results differ from direct intersection for {q}.")
    return ({q: hits[:cutoff] for q, hits in exhaustive.items()},
            {q: [hit["case_id"] for hit in hits] for q, hits in exhaustive.items()})


def score(args, manifest, cases):
    if digest(args.jar) != manifest["jar_sha256"]:
        raise ValueError("Use the same MergeList JAR used to prepare the study.")
    # Re-validate the original ratings and adjudications before creating the restricted index.
    labels = finalize(args.run, cases, manifest["files"]["cases.json"], args.completed, args.resolutions)
    if set(labels) != cases["pairs"].keys():
        raise ValueError("Final judgments must cover every frozen case.")
    protocol = load_json(args.run / "protocol.json")
    with tempfile.TemporaryDirectory(dir=args.run) as temporary:
        subset, positive = retrieve_controlled(args.java, args.jar, args.run, manifest, cases, protocol,
                                               Path(temporary))
    full = load_json(args.run / "full_rankings.json")
    summary = study_metrics(protocol, manifest["corpus_kind"], full, subset, cases["subset"], labels, positive)
    from plot import plot_study
    save(args.run / "ground_truth.json", labels)
    save(args.run / "subset_rankings.json", subset)
    save(args.run / "subset_positive_candidates.json", positive)
    save(args.run / "metrics.json", summary)
    plot_study(summary, args.run / "metrics.png")
    print(f"Metrics and plot saved in {args.run}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare", help="Freeze cases, retrieve full top five and export workbooks")
    prep.add_argument("corpus", type=Path)
    prep.add_argument("jar", type=Path)
    prep.add_argument("run", type=Path, help="New run directory")
    prep.add_argument("--demo", action="store_true", help="Use the 15-table Mentor extract")
    prep.add_argument("--protocol", type=Path, default=HERE / "human_protocol.json")
    prep.add_argument("--columns", type=Path, default=HERE / "subset_columns.json")
    prep.add_argument("--java", default="java")
    verify = commands.add_parser("verify", help="Check all frozen input hashes without writing files")
    verify.add_argument("run", type=Path)
    for command in ("consolidate", "score"):
        stage = commands.add_parser(command)
        stage.add_argument("run", type=Path)
        stage.add_argument("completed", type=Path, help="Directory holding the four completed workbooks")
        if command == "score":
            stage.add_argument("jar", type=Path)
            stage.add_argument("--resolutions", type=Path)
            stage.add_argument("--java", default="java")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args)
        else:
            manifest, cases = verified_run(args.run)
            if args.command == "verify":
                print(f"Verified the {len(FILES)} frozen files for {args.run}.")
            elif args.command == "consolidate":
                consolidate(args.run, cases, manifest["files"]["cases.json"], args.completed)
            else:
                score(args, manifest, cases)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        if getattr(error, "stderr", None):
            parser.exit(2, f"{error}\n{error.stderr}")
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
