"""Replay the frozen study and isolate the two-value UTF-8 follow-up."""
import argparse
import csv
import json
from math import isclose
from pathlib import Path
from random import Random
import tempfile

from annotations import finalize
from collect import find_tables, normalize, save, search, table_context
from evaluate import load_json, query_metrics, study_metrics
from human_eval import case_id, column_key, digest, retrieve, retrieve_controlled, review_case, verified_run
from plot import plot_follow_up, plot_study


ORIGINAL_ID = "south-american-capitals"
CORRECTED_ID = "south-american-capitals-utf8"
REPLACEMENTS = {"Bogot?": "Bogotá", "Asunci?n": "Asunción"}
JUDGMENT_FIELDS = ("case_id", "label", "judge", "reason")
FOLLOW_UP_FILES = ("protocol.json", "rankings.json", "review.json", "new_judgments_template.csv")


def assert_preserved(archived, replayed, location="metrics"):
    if isinstance(archived, dict):
        for key, value in archived.items():
            assert_preserved(value, replayed[key], f"{location}.{key}")
    elif isinstance(archived, float):
        if not isinstance(replayed, (float, int)) or not isclose(archived, replayed, abs_tol=1e-12):
            raise ValueError(f"Historical result differs at {location}.")
    elif archived != replayed:
        raise ValueError(f"Historical result differs at {location}.")


def corrected_query(original):
    if (original["id"] != ORIGINAL_ID
            or any(original["values"].count(value) != 1 for value in REPLACEMENTS)):
        raise ValueError("The baseline query does not contain the two frozen malformed keys.")
    return {**original, "id": CORRECTED_ID,
            "values": [REPLACEMENTS.get(v, v) for v in original["values"]]}


def attach_ids(query, hits):
    return [{**hit, "case_id": case_id(query["id"], column_key(hit))} for hit in hits]


def prepare_follow_up(out, provenance, source, protocol, original, baseline, corrected, follow_up, ground_truth):
    out.mkdir()
    original_hits, corrected_hits = baseline["hits"], follow_up["hits"]
    cutoffs = protocol["cutoffs"]
    tables = find_tables(source, {hit["table_id"] for hit in original_hits + corrected_hits})
    contexts = {key: table_context(table) for key, table in tables.items()}
    for query, hits in ((original, original_hits), (corrected, corrected_hits)):
        terms = {normalize(v) for v in query["values"]}
        for hit in hits:
            table_id, column = column_key(hit)
            rows, _ = contexts[table_id]
            common = terms.intersection(row.get(column) for row in rows.values())
            if (len(common) != hit["overlap"] or not set(hit["witnesses"]) <= common
                    or tables[table_id].get("referenceContext", "") != hit["page"]):
                raise ValueError("Follow-up Lucene ranking disagrees with source cells.")
    prior = {column_key(hit): hit["case_id"] for hit in original_hits}
    reused = {}
    pending = []
    rng = Random(protocol["seed"])
    for hit in sorted(corrected_hits, key=column_key):
        key = column_key(hit)
        if key in prior:
            old_id = prior[key]
            reused[hit["case_id"]] = {"original_case_id": old_id, "label": ground_truth[old_id]}
        else:
            pending.append(review_case(corrected, key, tables[key[0]], contexts[key[0]], rng))
    rng.shuffle(pending)
    save(out / "protocol.json", {"cutoffs": cutoffs, "original": original, "corrected": corrected})
    rankings = {
        "original": baseline, "corrected": follow_up, "reused_judgments": reused,
        "pending_judgments": [case["case_id"] for case in pending],
        "status": "awaiting_human_judgments" if pending else "all_results_previously_judged",
    }
    save(out / "rankings.json", rankings)
    save(out / "review.json", pending)
    with (out / "new_judgments_template.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, JUDGMENT_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({"case_id": case["case_id"]} for case in pending)
    save(out / "manifest.json", {**provenance, "files": {name: digest(out / name) for name in FOLLOW_UP_FILES}})
    plot_follow_up(rankings, out / "overlap.png")


def read_new_judgments(path, pending):
    labels = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != list(JUDGMENT_FIELDS):
            raise ValueError("Use the follow-up judgment template headers.")
        for row in rows:
            ident = row["case_id"]
            if ident not in pending or ident in labels:
                raise ValueError(f"Unexpected or duplicate follow-up judgment: {ident}")
            if row["label"] not in ("0", "1") or not (row["judge"] or "").strip() or not (row["reason"] or "").strip():
                raise ValueError(f"New human judgment required for {ident}: enter 0 or 1, judge and reason.")
            labels[ident] = int(row["label"])
    if set(labels) != set(pending):
        raise ValueError("New human judgment required for every previously unjudged result.")
    return labels


def score_follow_up(run, judgments, output):
    manifest = load_json(run / "manifest.json")
    if manifest["files"] != {name: digest(run / name) for name in FOLLOW_UP_FILES}:
        raise ValueError("Follow-up inputs changed after preparation.")
    protocol = load_json(run / "protocol.json")
    rankings = load_json(run / "rankings.json")
    pending = set(rankings["pending_judgments"])
    known = {ident: vote["label"] for ident, vote in rankings["reused_judgments"].items()}
    ids = [row["case_id"] for row in rankings["corrected"]["hits"]]
    if pending & known.keys() or set(ids) != pending | known.keys() or len(set(ids)) != len(ids):
        raise ValueError("Follow-up case coverage is invalid.")
    new = read_new_judgments(judgments, pending)
    labels = {**known, **new}
    scores = query_metrics([labels[ident] for ident in ids], protocol["cutoffs"])
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"query_id": CORRECTED_ID, "judgments_sha256": digest(judgments), "metrics": scores},
                  stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def replay(args):
    if args.output.exists():
        raise FileExistsError(f"Replay output already exists: {args.output}")
    manifest, cases = verified_run(args.run)
    if manifest["corpus_kind"] != "full" or digest(args.archive) != manifest["corpus_sha256"]:
        raise ValueError("The Mentor archive does not match the frozen study manifest.")
    profile = load_json(args.profile)
    protocol = load_json(args.run / "protocol.json")
    original = next(q for q in protocol["queries"] if q["id"] == ORIGINAL_ID)
    corrected = corrected_query(original)
    archived_full = load_json(args.run / "full_rankings.json")
    labels = finalize(args.run, cases, manifest["files"]["cases.json"], args.completed, args.resolutions)
    if labels != load_json(args.run / "ground_truth.json"):
        raise ValueError("Replayed workbook judgments differ from the frozen ground truth.")
    cutoff = max(protocol["cutoffs"])
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        work = Path(tmp)
        query_file = work / "query.json"
        baseline = search(args.java, args.jar, args.index, original["values"], cutoff, query_file)
        if (baseline["index_documents"] != manifest["corpus_counts"]["columns"]
                or baseline["corpus_sha256"] != profile["corpus_sha256"]):
            raise ValueError("The supplied full index does not match the historical corpus fingerprint.")
        baseline["hits"] = attach_ids(original, baseline["hits"])
        if baseline["hits"] != archived_full[ORIGINAL_ID]:
            raise ValueError("The original query did not reproduce its frozen ranking.")
        full = retrieve(args.java, args.jar, args.index, protocol["queries"], cutoff, query_file)
        if full != archived_full:
            changed = [q for q in archived_full if full.get(q) != archived_full[q]]
            raise ValueError(f"Full rankings differ: {changed}")
        subset, positive = retrieve_controlled(args.java, args.jar, args.run, manifest, cases, protocol, work)
        if subset != load_json(args.run / "subset_rankings.json"):
            raise ValueError("The restricted rankings did not reproduce.")
        follow_up = search(args.java, args.jar, args.index, corrected["values"], cutoff, query_file)
        follow_up["hits"] = attach_ids(corrected, follow_up["hits"])

        metrics = study_metrics(protocol, "full", full, subset, cases["subset"], labels, positive)
        assert_preserved(load_json(args.run / "metrics.json"), metrics)
        provenance = {
            "historical_manifest_sha256": digest(args.run / "manifest.json"),
            "historical_jar_sha256": manifest["jar_sha256"],
            "replay_jar_sha256": digest(args.jar),
            "archive_sha256": manifest["corpus_sha256"],
            "index_corpus_sha256": profile["corpus_sha256"],
        }
        staged = work / "replay"
        staged.mkdir()
        save(staged / "equivalence.json", {**provenance,
             "full_queries": len(full), "full_hits": sum(map(len, full.values())),
             "controlled_queries": len(subset), "controlled_hits": sum(map(len, subset.values())),
             "judgments_replayed": len(labels), "historical_metrics_reproduced": True,
             "scope": "exact ranking rows, overlap, metadata, witnesses and historical metrics for the frozen workload"})
        save(staged / "metrics.json", metrics)
        save(staged / "subset_positive_candidates.json", positive)
        plot_study(metrics, staged / "metrics.png")
        prepare_follow_up(staged / "corrected-query", provenance, args.archive, protocol,
                          original, baseline, corrected, follow_up, labels)
        staged.rename(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("replay", help="Verify historical rankings and generate the separate follow-up")
    for arg in ("run", "completed", "resolutions", "archive", "index", "profile", "jar", "output"):
        rep.add_argument(arg, type=Path)
    rep.add_argument("--java", default="java")
    score = sub.add_parser("score-corrected", help="Score only after new human judgments are complete")
    for arg in ("run", "judgments", "output"):
        score.add_argument(arg, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "replay":
            replay(args)
        else:
            score_follow_up(args.run, args.judgments, args.output)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()

