"""Combine retrieved pairs and the semantic judgments for the fixed Mentor audit."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

from collect import normalize


LABELS = ("utile", "non_utile", "incerto")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def study_metrics(protocol, corpus_kind, full, subset, candidates, labels):
    """Score only finalized binary judgments and use the controlled denominator for recall."""
    cutoffs = protocol["cutoffs"]
    query_ids = [q["id"] for q in protocol["queries"]]
    if set(full) != set(query_ids) or set(subset) != set(candidates) or set(subset) != set(protocol["subset_queries"]):
        raise ValueError("Rankings and candidate sets must cover the frozen queries.")
    all_hits = list(full.values()) + list(subset.values())
    required = {hit["case_id"] for hits in all_hits for hit in hits}
    required.update(case for ids in candidates.values() for case in ids)
    if set(labels) != required or any(type(label) is not int or label not in (0, 1) for label in labels.values()):
        raise ValueError("Every study case needs a finalized binary judgment.")

    def per_query(hits, eligible=None):
        ids = [hit["case_id"] for hit in hits]
        if ([hit["rank"] for hit in hits] != list(range(1, len(ids) + 1))
                or len(ids) != len(set(ids)) or len(ids) > max(cutoffs)):
            raise ValueError("Invalid ranking positions or duplicate results.")
        if eligible is not None and (len(eligible) != 20 or len(set(eligible)) != 20
                                     or not set(ids) <= set(eligible)):
            raise ValueError("Controlled ranking must come from 20 distinct judged candidates.")
        scores = [labels[case] for case in ids]
        metrics = {"retrieved": len(scores)}
        positive = sum(labels[case] for case in eligible) if eligible is not None else None
        if eligible is None:
            metrics["reciprocal_rank_at_5"] = next((1 / i for i, label in enumerate(scores, 1) if label), 0.0)
        else:
            metrics["relevant_candidates"] = positive
        for k in cutoffs:
            tp = sum(scores[:k])
            metrics[f"precision_at_{k}"] = tp / k
            if eligible is not None:
                metrics[f"recall_at_{k}"] = tp / positive if positive else None
                metrics[f"f1_at_{k}"] = 2 * tp / (k + positive) if positive else None
        return metrics

    full_rows = {q: per_query(full[q]) for q in query_ids}
    subset_rows = {q: per_query(subset[q], candidates[q]) for q in protocol["subset_queries"]}

    def macro(rows, fields):
        result = {}
        for field in fields:
            values = [row[field] for row in rows if row[field] is not None]
            result[field] = mean(values) if values else None
        return result

    precision = [f"precision_at_{k}" for k in cutoffs]
    full_fields = precision + ["reciprocal_rank_at_5"]
    subset_fields = precision + [f"{metric}_at_{k}" for metric in ("recall", "f1") for k in cutoffs]
    category_members = {}
    for query in protocol["queries"]:
        category_members.setdefault(query["category"], []).append(query["id"])
    full_macro = macro(full_rows.values(), full_fields)
    full_macro["mrr_at_5"] = full_macro.pop("reciprocal_rank_at_5")
    by_category = {}
    for category, ids in category_members.items():
        category_macro = macro([full_rows[q] for q in ids], full_fields)
        category_macro["mrr_at_5"] = category_macro.pop("reciprocal_rank_at_5")
        by_category[category] = category_macro
    return {
        "corpus_kind": corpus_kind,
        "cutoffs": cutoffs,
        "full_retrieval": {
            "queries": len(full_rows), "macro": full_macro, "by_category": by_category,
            "per_query": full_rows,
        },
        "controlled_subset": {
            "queries": len(subset_rows), "columns": 20,
            "queries_with_relevant_candidates": sum(row["relevant_candidates"] > 0 for row in subset_rows.values()),
            "macro": macro(subset_rows.values(), subset_fields), "per_query": subset_rows,
        },
    }


def compute(protocol_path, results, judgments):
    protocol = load_json(protocol_path)
    rankings = load_json(results / "rankings.json")
    if hashlib.sha256(protocol_path.read_bytes()).hexdigest() != rankings["protocol_sha256"]:
        raise ValueError("The audit does not match the specified protocol.")
    hit_by_id = {hit["case_id"]: hit for hit in rankings["hits"]}
    if len(hit_by_id) != len(rankings["hits"]):
        raise ValueError("Duplicate retrieved pairs.")
    review = load_json(results / "review.json")
    if {case["case_id"] for case in review} != set(hit_by_id) or len(review) != len(hit_by_id):
        raise ValueError("Review context does not match the retrieved pairs.")
    with judgments.open(newline="", encoding="utf-8") as file:
        labels = list(csv.DictReader(file))
    by_id = {row["case_id"]: row for row in labels}
    if set(by_id) != set(hit_by_id) or len(by_id) != len(labels):
        raise ValueError("Every retrieved pair must have exactly one judgment.")
    if any(row["judgment"] not in LABELS or not row["reason"].strip() for row in labels):
        raise ValueError("Every judgment must use the rubric and include a reason.")

    k = protocol["k"]
    rounds = []
    merged = []
    full_overlap = Counter()
    for query in protocol["queries"]:
        hits = sorted((row for row in rankings["hits"] if row["query_id"] == query["id"]),
                      key=lambda row: row["rank"])
        counts = Counter(by_id[row["case_id"]]["judgment"] for row in hits)
        rounds.append({"query_id": query["id"], "goal": query["goal"], "retrieved": len(hits),
                       **{label: counts[label] for label in LABELS},
                       "precision_at_k_min": counts["utile"] / k,
                       "precision_at_k_max": (counts["utile"] + counts["incerto"]) / k})
        for row in hits:
            merged.append({**row, **by_id[row["case_id"]]})
        query_size = len({normalize(value) for value in query["values"] if normalize(value)})
        full_overlap.update(by_id[row["case_id"]]["judgment"]
                            for row in hits if row["overlap"] == query_size)
    total = Counter(row["judgment"] for row in labels)
    reasons_non_useful = Counter(row["category"] for row in labels if row["judgment"] == "non_utile")
    denominator = len(rounds) * k
    summary = {"k": k, "queries": rounds, "retrieved": len(merged), "positions": denominator,
               **{label: total[label] for label in LABELS},
               "precision_at_k_min": total["utile"] / denominator,
               "precision_at_k_max": (total["utile"] + total["incerto"]) / denominator,
               "full_overlap_labels": {label: full_overlap[label] for label in LABELS},
               "non_utile_categories": dict(reasons_non_useful)}
    return summary, merged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("judgments", type=Path)
    args = parser.parse_args()
    summary, merged = compute(args.protocol, args.results, args.judgments)
    with (args.results / "assessed_rankings.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, merged[0].keys())
        writer.writeheader()
        writer.writerows(merged)
    (args.results / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "queries"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
