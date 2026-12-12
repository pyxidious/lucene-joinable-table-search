"""Collect top-ten rankings from the existing frozen MergeList experiment."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from experiments.semantic.collect import search


K = 10
ARMS = ("full", "controlled")
CUTOFFS = (1, 3, 5, K)
FROZEN_FILES = ("protocol.json", "columns.json", "cases.json", "full_rankings.json", "subset.ndjson")


def load(path):
    return json.loads(path.read_bytes())


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def frozen_manifest(run):
    manifest = load(run / "manifest.json")
    actual = {name: sha256(run / name) for name in FROZEN_FILES}
    if manifest["corpus_kind"] != "full" or actual != manifest["files"]:
        raise ValueError("The frozen full Mentor inputs differ from their manifest.")
    return manifest


def key(hit):
    return hit["table_id"], hit["column"]


def collect_arm(java, jar, index, queries, query_file, archived, index_documents, corpus_fingerprint=None):
    results = {}
    for q in queries:
        query_id = q["id"]
        result = search(java, jar, index, q["values"], K, query_file)
        if result["index_documents"] != index_documents:
            raise ValueError(f"{query_id}: index document count changed.")
        if corpus_fingerprint is None:
            corpus_fingerprint = result["corpus_sha256"]
        if not corpus_fingerprint or result["corpus_sha256"] != corpus_fingerprint:
            raise ValueError(f"{query_id}: index corpus fingerprint changed.")
        previous = [{k: v for k, v in hit.items() if k != "case_id"} for hit in archived[query_id]]
        if result["hits"][:5] != previous:
            raise ValueError(f"{query_id}: the new ranking does not reproduce the archived top five.")
        results[query_id] = result
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "profile", "index", "jar", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new rankings output file.")
    manifest = frozen_manifest(args.run)
    profile = load(args.profile)
    if (profile["tables"] != manifest["corpus_counts"]["tables"]
            or profile["indexable_columns"] != manifest["corpus_counts"]["columns"]):
        parser.error("The full profile does not match the frozen corpus counts.")
    protocol = load(args.run / "protocol.json")
    queries = {q["id"]: q for q in protocol["queries"]}
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        work = Path(tmp)
        full = collect_arm(args.java, args.jar, args.index, list(queries.values()), work / "query.json",
                           load(args.run / "full_rankings.json"), profile["indexable_columns"],
                           profile["corpus_sha256"])
        subset_index = work / "subset-index"
        subprocess.run([args.java, "-jar", str(args.jar), "index", str(args.run / "subset.ndjson"),
                        str(subset_index)], check=True)
        controlled = collect_arm(args.java, args.jar, subset_index,
                                 [queries[q] for q in protocol["subset_queries"]], work / "query.json",
                                 load(args.run / "subset_rankings.json"), len(load(args.run / "columns.json")))
    write(args.output, {"k": K, "jar_sha256": sha256(args.jar), "manifest_sha256": sha256(args.run / "manifest.json"),
                        "archived_controlled_rankings_sha256": sha256(args.run / "subset_rankings.json"),
                        "arms": {"full": full, "controlled": controlled}})
    print(f"Retrieved top-{K} for {len(full)} full and {len(controlled)} controlled queries.")


if __name__ == "__main__":
    main()

