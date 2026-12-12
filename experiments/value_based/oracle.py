"""Independent Mentor parser and exhaustive set-intersection oracle."""
import argparse
from bisect import insort
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path, PurePosixPath
import tarfile
import unicodedata

from .retrieve import ARMS, K, frozen_manifest, key, load, sha256, write


TRIM = "".join(map(chr, [*range(9, 14), 32, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B),
                         0x2028, 0x2029, 0x202F, 0x205F, 0x3000]))
REPLACEMENTS = dict.fromkeys(range(0xD800, 0xE000), 0xFFFD)


@lru_cache(maxsize=131072)
def index_value(value):
    stripped = value.strip(TRIM)
    if not stripped:
        return None
    cleaned = unicodedata.normalize("NFC", stripped.translate(REPLACEMENTS) if not stripped.isascii() else stripped)
    if len(cleaned) <= 8191 or len(cleaned.encode("utf-8")) <= 32766:
        return cleaned
    return None


def query_set(query):
    if any(v is not None and type(v) is not str for v in query["values"]):
        raise ValueError(f"{query['id']}: expected string or null query values.")
    return {term for v in query["values"] if v is not None and (term := index_value(v)) is not None}


def ndjson(source):
    pending = b""
    while block := source.read(4 << 20):
        rows = (pending + block).split(b"\n")
        pending = rows.pop()
        for row in rows:
            if row.strip():
                yield json.loads(row)
    if pending.strip():
        yield json.loads(pending)


def archive_tables(path):
    with tarfile.open(path, "r|gz", bufsize=1 << 20) as tar:
        for member in tar:
            if member.isfile() and PurePosixPath(member.name).name == "tables.json":
                with tar.extractfile(member) as records:
                    yield from ndjson(records)
                return
    raise ValueError("Mentor archive lacks tables.json.")


def reconstruct_columns(table):
    """Deduplicate coordinates before filtering headers, then form per-column sets."""
    dimensions = table.get("maxDimensions", {})
    max_row = dimensions.get("row", 2**31 - 1)
    max_column = dimensions.get("column", 2**31 - 1)
    occupied = set()
    columns = defaultdict(set)
    for cell in table["cells"]:
        coordinates = cell.get("Coordinates", {})
        row, column = coordinates.get("row"), coordinates.get("column")
        if (type(row) is not int or type(column) is not int or not 0 <= row <= max_row
                or not 0 <= column <= max_column or max(row, column) >= 2**31 - 1):
            continue
        position = row, column
        if position in occupied:
            continue
        occupied.add(position)
        if cell.get("isHeader") is True:
            continue
        value = cell.get("cleanedText")
        if isinstance(value, str) and (term := index_value(value)) is not None:
            columns[column].add(term)
    return columns


def tie_key(item):
    negative, ident, position = item
    return negative, ident.encode("utf-16-be"), position


def result_row(scored):
    score, ident, position = scored
    return {"table_id": ident, "column": position, "overlap": score}


def scan(tables, queries, watched, selected, exhaustive=False, progress=None):
    """Scan every column and directly intersect it with each frozen query set."""
    query_ids = tuple(queries)
    query_values = [query_set(queries[q]) for q in query_ids]
    observed = [set(watched[q]) for q in query_ids]
    histograms = [Counter() for q in query_ids]
    best = [[] for q in query_ids]
    watched_scores = [dict() for q in query_ids]
    selected_values = {}
    seen = set()
    columns = 0
    for table in tables:
        ident = table["_id"]["$oid"]
        if not isinstance(ident, str) or not ident or ident in seen:
            raise ValueError(f"Invalid or duplicate table ID: {ident}")
        seen.add(ident)
        for position, values in reconstruct_columns(table).items():
            column = ident, position
            columns += 1
            if column in selected:
                selected_values[column] = values
            for i, terms in enumerate(query_values):
                overlap = len(values & terms)
                if overlap:
                    histograms[i][overlap] += 1
                    item = (-overlap, ident, position)
                    top = best[i]
                    if len(top) < K or tie_key(item) < tie_key(top[-1]):
                        insort(top, item, key=tie_key)
                        del top[K:]
                if exhaustive or column in observed[i]:
                    watched_scores[i][column] = overlap
        if progress and len(seen) % 50000 == 0:
            progress(len(seen))

    results = {}
    for i, q in enumerate(query_ids):
        counts = histograms[i]
        counts[0] = columns - counts.total()
        captured = watched_scores[i]
        if not observed[i] <= captured.keys():
            raise ValueError(f"{q}: a Lucene result is missing from the source columns.")
        results[q] = {
            "query_size": len(query_values[i]),
            "overlap_histogram": dict(sorted(counts.items())),
            "top": [result_row((-neg, ident, position)) for neg, ident, position in best[i]],
            "observed_scores": [result_row((captured[column], *column)) for column in watched[q]],
        }
        if exhaustive:
            results[q]["all_scores"] = [result_row((score, *column))
                                         for column, score in sorted(captured.items())]
    return {"tables": len(seen), "columns": columns, "queries": results}, selected_values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "archive", "rankings", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new oracle output file.")
    manifest = frozen_manifest(args.run)
    archive_hash = sha256(args.archive)
    if archive_hash != manifest["corpus_sha256"]:
        parser.error("The full Mentor archive differs from the frozen source.")
    protocol = load(args.run / "protocol.json")
    queries = {q["id"]: q for q in protocol["queries"]}
    subset = {q: queries[q] for q in protocol["subset_queries"]}
    rankings = load(args.rankings)
    if rankings["k"] != K or rankings["manifest_sha256"] != sha256(args.run / "manifest.json"):
        parser.error("The Lucene rankings were generated for a different frozen study or cutoff.")
    watched = {arm: {q: [key(hit) for hit in result["hits"]] for q, result in rankings["arms"][arm].items()}
               for arm in ARMS}
    if set(watched["full"]) != set(queries) or set(watched["controlled"]) != set(subset):
        parser.error("Incomplete query coverage in Lucene rankings.")
    selected = {key(col) for col in load(args.run / "columns.json")}
    full, full_projection = scan(archive_tables(args.archive), queries, watched["full"], selected,
                                 progress=lambda n: print(f"Scanned {n:,} full Mentor tables.", flush=True))
    with (args.run / "subset.ndjson").open("rb") as source:
        controlled, controlled_projection = scan(ndjson(source), subset, watched["controlled"], selected,
                                                 exhaustive=True)
    if set(full_projection) != selected or full_projection != controlled_projection:
        parser.error("The controlled column sets do not match their source columns.")
    if ({k: full[k] for k in ("tables", "columns")} != manifest["corpus_counts"]
            or controlled["tables"] != manifest["subset_tables"] or controlled["columns"] != len(selected)):
        parser.error("The independent parser recovered different corpus counts.")
    write(args.output, {"k": K, "archive_sha256": archive_hash, "rankings_sha256": sha256(args.rankings),
                        "controlled_projection_matches_full": True,
                        "arms": {"full": full, "controlled": controlled}})
    print(f"Oracle evaluated {full['columns']:,} full and {controlled['columns']} controlled columns.")


if __name__ == "__main__":
    main()

