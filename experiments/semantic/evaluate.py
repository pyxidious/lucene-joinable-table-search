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


def ratio(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def query_metrics(labels, cutoffs, relevant=None, eligible_relevant=None):
    """Compute one query's metrics. An empty list has retrieved precision and Success@k zero."""
    result = {"retrieved": len(labels)}
    if relevant is not None:
        result.update(relevant_candidates=relevant, positive_overlap_relevant_candidates=eligible_relevant)
    first = next((i for i, label in enumerate(labels, 1) if label), None)
    for k in cutoffs:
        n = len(labels[:k])
        tp = sum(labels[:k])
        result.update({
            f"retrieved_at_{k}": n,
            f"true_positives_at_{k}": tp,
            f"false_positives_at_{k}": n - tp,
            f"missing_slots_at_{k}": k - n,
            f"slot_completeness_at_{k}": n / k,
            f"complete_list_at_{k}": int(n == k),
            f"empty_list_at_{k}": int(n == 0),
            f"precision_at_{k}": tp / k,
            f"retrieved_precision_at_{k}": ratio(tp, n),
            f"success_at_{k}": int(tp > 0),
            f"reciprocal_rank_at_{k}": 1 / first if first is not None and first <= k else 0.0,
        })
        if relevant is not None:
            result.update({
                f"false_negatives_at_{k}": relevant - tp,
                f"recall_at_{k}": tp / relevant if relevant else None,
                f"f1_at_{k}": ratio(2 * tp, k + relevant),
                f"retrieved_f1_at_{k}": ratio(2 * tp, n + relevant),
                f"theoretical_precision_ceiling_at_{k}": min(k, relevant) / k,
                f"positive_overlap_precision_ceiling_at_{k}": min(k, eligible_relevant) / k,
            })
    return result


def summarize(rows, cutoffs, controlled=False):
    """Aggregate one arm or category with explicit count, macro and micro denominators."""
    macro, micro, totals = {}, {}, {}
    for k in cutoffs:
        keys = ["precision", "retrieved_precision", "slot_completeness", "complete_list",
                "empty_list", "success", "reciprocal_rank"]
        if controlled:
            keys += ["recall", "f1", "retrieved_f1", "theoretical_precision_ceiling",
                     "positive_overlap_precision_ceiling"]
        for key in keys:
            field = f"{key}_at_{k}"
            values = [row[field] for row in rows if row[field] is not None]
            name = f"mrr_at_{k}" if key == "reciprocal_rank" else field
            macro[name] = mean(values) if values else None

        def total(key):
            return sum(row[f"{key}_at_{k}"] for row in rows)

        tp, n, slots = total("true_positives"), total("retrieved"), len(rows) * k
        counts = {"true_positives": tp, "false_positives": total("false_positives"),
                  "retrieved": n, "slots": slots, "missing_slots": slots - n,
                  "complete_lists": total("complete_list"), "empty_lists": total("empty_list"),
                  "successful_queries": total("success")}
        micro.update({f"precision_at_{k}": ratio(tp, slots),
                      f"retrieved_precision_at_{k}": ratio(tp, n)})
        if controlled:
            r = sum(row["relevant_candidates"] for row in rows)
            counts.update(relevant_candidates=r, false_negatives=r - tp)
            micro.update({f"recall_at_{k}": tp / r if r else None,
                          f"f1_at_{k}": ratio(2 * tp, slots + r),
                          f"retrieved_f1_at_{k}": ratio(2 * tp, n + r)})
        totals[str(k)] = counts
    return {"macro": macro, "micro": micro, "totals_by_cutoff": totals}


def study_metrics(protocol, corpus_kind, full, subset, candidates, labels, positive_candidates):
    """Score only finalized judgments, with exhaustively verified eligibility in the subset."""
    cutoffs = protocol["cutoffs"]
    query_ids = [q["id"] for q in protocol["queries"]]
    if (set(full) != set(query_ids) or set(subset) != set(candidates)
            or set(subset) != set(protocol["subset_queries"]) or set(positive_candidates) != set(subset)):
        raise ValueError("Rankings and candidate sets must cover the frozen queries.")
    cutoff = max(cutoffs)
    all_hits = list(full.values()) + list(subset.values())
    required = {hit["case_id"] for hits in all_hits for hit in hits}
    required.update(case for ids in candidates.values() for case in ids)
    if set(labels) != required or any(type(label) is not int or label not in (0, 1) for label in labels.values()):
        raise ValueError("Every study case needs a finalized binary judgment.")

    def ranking_ids(hits):
        ids = [hit["case_id"] for hit in hits]
        if ([hit["rank"] for hit in hits] != list(range(1, len(ids) + 1))
                or len(ids) != len(set(ids)) or len(ids) > cutoff):
            raise ValueError("Invalid ranking positions or duplicate results.")
        return ids

    full_rows = {q: query_metrics([labels[i] for i in ranking_ids(full[q])], cutoffs) for q in query_ids}
    subset_rows = {}
    for q in protocol["subset_queries"]:
        ordered = ranking_ids(subset[q])
        eligible = set(candidates[q])
        positive = set(positive_candidates[q])
        if len(candidates[q]) != 20 or len(eligible) != 20 or not set(ordered) <= eligible:
            raise ValueError("Controlled ranking must come from 20 distinct judged candidates.")
        if (len(positive) != len(positive_candidates[q]) or not set(ordered) <= positive <= eligible
                or len(ordered) != min(cutoff, len(positive))):
            raise ValueError("Controlled ranking must fill the cutoff from the exhaustive positive-overlap set.")
        subset_rows[q] = query_metrics([labels[i] for i in ordered], cutoffs,
                                       sum(labels[i] for i in eligible), sum(labels[i] for i in positive))

    category_members = {}
    for query in protocol["queries"]:
        category_members.setdefault(query["category"], []).append(query["id"])
    by_category = {category: summarize([full_rows[q] for q in ids], cutoffs)["macro"]
                   for category, ids in category_members.items()}
    return {
        "corpus_kind": corpus_kind,
        "cutoffs": cutoffs,
        "full_retrieval": {
            "queries": len(full_rows), **summarize(list(full_rows.values()), cutoffs),
            "by_category": by_category, "per_query": full_rows,
        },
        "controlled_subset": {
            "queries": len(subset_rows), "columns": 20,
            "queries_with_relevant_candidates": sum(row["relevant_candidates"] > 0 for row in subset_rows.values()),
            **summarize(list(subset_rows.values()), cutoffs, controlled=True), "per_query": subset_rows,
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
    parser.add_argument("--output", type=Path, help="Write derived files separately from the input rankings")
    args = parser.parse_args()
    summary, merged = compute(args.protocol, args.results, args.judgments)
    output = args.output or args.results
    output.mkdir(parents=True, exist_ok=True)
    with (output / "assessed_rankings.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, merged[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(merged)
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in summary.items() if key != "queries"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
