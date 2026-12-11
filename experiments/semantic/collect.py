"""Retrieve the frozen semantic workload and reconstruct evidence from Mentor."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import random
import re
import subprocess
import tarfile
import tempfile
import unicodedata


RANK = re.compile(r"^\s*(\d+)\. overlap=(\d+) colonna=(.+?)\[(\d+)\] pagina=")
OID = re.compile(rb'^\s*\{"_id"\s*:\s*\{"\$oid"\s*:\s*"([0-9a-f]{24})"')
DECODER = json.JSONDecoder()
WHITE_SPACE = "\u0009\u000a\u000b\u000c\u000d\u0020\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
SURROGATES = dict.fromkeys(range(0xD800, 0xE000), 0xFFFD)


def normalize(value):
    return unicodedata.normalize("NFC", value.strip(WHITE_SPACE).translate(SURROGATES))


def save(file, value):
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rank(java, jar, index, values, k, query_file):
    save(query_file, values)
    result = subprocess.run([java, "-Xmx1g", "-Dfile.encoding=UTF-8", "-jar", str(jar), "search", str(index),
                             str(query_file), str(k)], check=True, capture_output=True,
                            encoding="utf-8")
    rows = []
    for line in result.stdout.splitlines():
        match = RANK.match(line)
        if not match:
            continue
        page, cursor = DECODER.raw_decode(line, match.end())
        cursor += len(" intestazione=")
        header, cursor = DECODER.raw_decode(line, cursor)
        cursor += len(" valori=")
        witnesses, _ = DECODER.raw_decode(line, cursor)
        position, score, table_id, column = match.groups()
        rows.append({"rank": int(position), "overlap": int(score), "table_id": table_id,
                     "column": int(column), "page": page, "engine_header": header, "witnesses": witnesses})
    if [row["rank"] for row in rows] != list(range(1, len(rows) + 1)) or len(rows) > k:
        raise ValueError("Unexpected CLI ranking.")
    return rows


@contextmanager
def open_records(source):
    if not source.name.endswith(".tar.gz"):
        with source.open("rb") as records:
            yield records
        return
    with tarfile.open(source, "r|gz", bufsize=1 << 20) as tar:
        member = next((file for file in tar if file.isfile() and Path(file.name).name == "tables.json"), None)
        if member is None:
            raise ValueError("The Mentor archive does not contain tables.json.")
        with tar.extractfile(member) as records:
            yield records


def find_tables(archive, wanted):
    if not wanted:
        return {}
    pending = {oid.encode("utf-8") for oid in wanted}
    found = {}
    with open_records(archive) as records:
        for line in ndjson_lines(records):
            if not line.strip():
                continue
            match = OID.match(line[:96])
            if match is None:
                # Fallback for valid NDJSON records with different field order or whitespace.
                table = json.loads(line)
                detected = table["_id"]["$oid"].encode("utf-8")
            else:
                detected = match[1]
                table = None
            if detected in pending:
                found[detected.decode("utf-8")] = table if table is not None else json.loads(line)
                pending.remove(detected)
                if not pending:
                    break
    if missing := wanted - found.keys():
        raise ValueError(f"Missing evidence for tables: {missing}")
    return found


def ndjson_lines(file):
    tail = b""
    while chunk := file.read(4 << 20):
        parts = chunk.split(b"\n")
        if len(parts) == 1:
            tail += parts[0]
            continue
        yield tail + parts[0]
        yield from parts[1:-1]
        tail = parts[-1]
    if tail:
        yield tail


def table_context(table):
    data_rows = defaultdict(dict)
    headers = defaultdict(dict)
    seen = set()
    dimensions = table.get("maxDimensions", {})
    data_row_ids = set()
    for cell in table["cells"]:
        coordinate = cell.get("Coordinates", {})
        i, j = coordinate.get("row"), coordinate.get("column")
        if type(i) is not int or type(j) is not int:
            continue
        if not (0 <= i <= dimensions.get("row", i) and 0 <= j <= dimensions.get("column", j)):
            continue
        if (i, j) in seen:
            continue
        seen.add((i, j))
        value = cell.get("cleanedText")
        if cell.get("isHeader") is True:
            if isinstance(value, str) and (value := normalize(value)):
                headers[i][j] = value
        else:
            data_row_ids.add(i)
            if isinstance(value, str) and (value := normalize(value)) and len(value.encode("utf-8")) <= 32766:
                data_rows[i][j] = value
    column_labels = defaultdict(list)
    for i, labels in sorted(headers.items()):
        if i not in data_row_ids:
            for j, label in labels.items():
                if label not in column_labels[j]:
                    column_labels[j].append(label)
    return data_rows, column_labels


def short(value):
    return value if len(value) <= 135 else value[:134] + "…"


def evidence(table, position, query, maximum_rows=3):
    data_rows, column_labels = table_context(table)
    relevant_columns = sorted({position} | {key for row in data_rows.values() for key in row})
    if len(relevant_columns) > 18:
        relevant_columns = sorted(set(relevant_columns[:12] + [position]
                                      + [col for col in relevant_columns if abs(col - position) <= 2]))
    values = {row[position] for row in data_rows.values() if position in row}
    matched = values.intersection(query)
    shown = []
    used_values = set()
    for i, row in sorted(data_rows.items()):
        value = row.get(position)
        if value in matched and value not in used_values:
            used_values.add(value)
            shown.append({"row": i, "cells": {str(j): short(v) for j, v in sorted(row.items())
                                             if j in relevant_columns}})
            if len(shown) == maximum_rows:
                break
    other = []
    for i, row in sorted(data_rows.items()):
        value = row.get(position)
        if value and value not in matched and value not in other:
            other.append(value)
            if len(other) == maximum_rows:
                break
    return {
        "page": table.get("referenceContext", ""),
        "dbpedia_identifier": table.get("id", ""),
        "column": position,
        "schema": {str(j): short(" / ".join(column_labels[j])) for j in relevant_columns},
        "matched_row_examples": shown,
        "other_values_in_column": [short(value) for value in other]
    }, matched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("index", type=Path)
    parser.add_argument("jar", type=Path)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    args.output.mkdir()
    raw_protocol = args.protocol.read_bytes()
    protocol = json.loads(raw_protocol)
    protocol_hash = hashlib.sha256(raw_protocol).hexdigest()
    diagnostic = protocol["format_diagnostic"]
    k = protocol["k"]
    rankings = []
    diagnostic_rankings = {}
    with tempfile.TemporaryDirectory() as work:
        query_file = Path(work) / "query.json"
        for query in protocol["queries"]:
            hits = rank(args.java, args.jar, args.index, query["values"], k, query_file)
            for hit in hits:
                hit["case_id"] = f'{query["id"]}:{hit["table_id"]}:{hit["column"]}'
                hit["query_id"] = query["id"]
            rankings.extend(hits)
            print(query["id"], len(hits), flush=True)
        for tag, values in (("literal", [pair[0] for pair in diagnostic["pairs"]]),
                            ("crosswalk", [pair[1] for pair in diagnostic["pairs"]])):
            diagnostic_rankings[tag] = rank(args.java, args.jar, args.index, values, k, query_file)
    save(args.output / "rankings.json", {"protocol_sha256": protocol_hash, "k": k, "hits": rankings})

    table_ids = {row["table_id"] for row in rankings} | {diagnostic["table_id"]}
    print(f"Extracting context for {len(table_ids)} tables.", flush=True)
    tables = find_tables(args.archive, table_ids)
    queries = {query["id"]: query for query in protocol["queries"]}
    review = []
    for hit in rankings:
        query = queries[hit["query_id"]]
        context, matches = evidence(tables[hit["table_id"]], hit["column"],
                                    {normalize(value) for value in query["values"]})
        if len(matches) != hit["overlap"] or context["page"] != hit["page"]:
            raise ValueError(f'Raw data and Lucene disagree for {hit["case_id"]}')
        review.append({"case_id": hit["case_id"], "query_id": query["id"],
                       "goal": query["goal"], "query_values": query["values"], **context})
    random.Random(5102026).shuffle(review)
    save(args.output / "review.json", review)

    target = tables[diagnostic["table_id"]]
    if target.get("referenceContext") != diagnostic["page"]:
        raise ValueError("The diagnostic target did not match the specified page.")
    checked = {}
    for i, tag in enumerate(("literal", "crosswalk")):
        context, overlap = evidence(target, diagnostic["column"],
                                    {normalize(pair[i]) for pair in diagnostic["pairs"]}, maximum_rows=5)
        checked[tag] = {"target_overlap": len(overlap), "target_matching_values": sorted(overlap),
                        "target_context": context, "top_k": diagnostic_rankings[tag]}
    save(args.output / "format_diagnostic.json", checked)
    print(f"Verified the overlap on {len(review)} raw column pairs.", flush=True)


if __name__ == "__main__":
    main()
