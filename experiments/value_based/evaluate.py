"""Aggregate exact-overlap rankings and separately compare existing human judgments."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
from statistics import correlation

from pathlib import Path
from .retrieve import ARMS, CUTOFFS, K, frozen_manifest, key, load, sha256, write


THRESHOLDS = (25, 50, 75, 80, 100)


def ratio(num, den):
    return num / den if den else None


def distribution(values):
    return dict(sorted(Counter(values).items()))


def coverage(hit, qsize):
    return Fraction(hit["overlap"], qsize)


def fractional_distribution(fractions):
    return {str(value): count for value, count in sorted(Counter(fractions).items())}


def passed(hit, qsize, threshold):
    return qsize > 0 and 100 * hit["overlap"] >= threshold * qsize


def identity_score(hit):
    return (*key(hit), hit["overlap"])


def check_query(result, oracle):
    """Check deterministic order, relaxed ties, result cardinality, and source score evidence."""
    ranking = result["hits"]
    expected = oracle["top"]
    watched = oracle["observed_scores"]
    query_size = oracle["query_size"]
    hist = {int(score): n for score, n in oracle["overlap_histogram"].items()}
    candidates = sum(n for score, n in hist.items() if score > 0)
    if (result["distinct_terms"] != query_size or result["candidates"] != candidates
            or result["postings"] != sum(score * n for score, n in hist.items())):
        raise ValueError("Lucene term, candidate or posting counts disagree with direct intersections.")
    if (len(ranking) != min(K, candidates) or len(expected) != min(K, candidates)
            or [hit["rank"] for hit in ranking] != list(range(1, len(ranking) + 1))):
        raise ValueError("A result list has an invalid number of hits or rank positions.")
    source_verified = (
        len({key(hit) for hit in ranking}) == len(ranking)
        and [identity_score(hit) for hit in ranking] == [identity_score(hit) for hit in watched]
        and all(0 < hit["overlap"] <= query_size for hit in ranking)
    )
    comparisons = {}
    for k in CUTOFFS:
        official = expected[:k]
        actual = ranking[:k]
        boundary = official[-1]["overlap"] if official else None
        comparisons[str(k)] = {
            "strict_agreement": source_verified and [identity_score(h) for h in actual]
            == [identity_score(h) for h in official],
            "tie_aware_agreement": source_verified and [h["overlap"] for h in actual]
            == [h["overlap"] for h in official],
            "short_by_availability": candidates < k,
            "tie_crosses_cutoff": len(official) == k and sum(n for score, n in hist.items() if score >= boundary) > k,
            "boundary_overlap": boundary,
            "boundary_tie_group_size": hist[boundary] if boundary is not None else 0,
        }
    return comparisons


def summarize(queries):
    """Aggregate rank-specific, query-macro, hit-micro and pooled-key coverage."""
    n = len(queries)
    result = {
        "queries": n,
        "empty_queries": sum(q["query_size"] == 0 for q in queries),
        "empty_result_lists": sum(not q["hits"] for q in queries),
        "query_size_distribution": distribution(q["query_size"] for q in queries),
        "maximum_achievable_overlap_distribution": distribution(q["maximum_achievable_overlap"] for q in queries),
        "maximum_achievable_containment_distribution": fractional_distribution(
            Fraction(q["maximum_achievable_overlap"], q["query_size"]) for q in queries if q["query_size"]),
        "maximum_containment_undefined_queries": sum(not q["query_size"] for q in queries),
        "by_rank": {},
        "by_cutoff": {},
    }
    for rank in range(1, K + 1):
        observations = [(q["hits"][rank - 1], q["query_size"]) for q in queries if len(q["hits"]) >= rank]
        values = [coverage(hit, size) for hit, size in observations]
        result["by_rank"][str(rank)] = {
            "present": len(values),
            "missing": n - len(values),
            "overlap_distribution": distribution(hit["overlap"] for hit, _ in observations),
            "containment_distribution": fractional_distribution(values),
            "mean_containment_retrieved": float(sum(values) / len(values)) if values else None,
            "mean_containment_zero_filled": float(sum(values) / n),
        }
    for k in CUTOFFS:
        lists = [[coverage(hit, q["query_size"]) for hit in q["hits"][:k]] for q in queries]
        hits = sum(map(len, lists))
        total_containment = sum(sum(values) for values in lists)
        overlap_sum = sum(hit["overlap"] for q in queries for hit in q["hits"][:k])
        key_slots = sum(q["query_size"] * len(q["hits"][:k]) for q in queries)
        successes = {}
        for threshold in THRESHOLDS:
            successful = sum(any(passed(hit, q["query_size"], threshold) for hit in q["hits"][:k]) for q in queries)
            successes[str(threshold)] = {"successful_queries": successful, "queries": n,
                                         "rate": successful / n}
        result["by_cutoff"][str(k)] = {
            "queries": n,
            "retrieved": hits,
            "capacity": n * k,
            "slot_completeness": hits / (n * k),
            "complete_lists": sum(len(values) == k for values in lists),
            "empty_lists": sum(not values for values in lists),
            "macro_retrieved_mean_containment": float(sum(sum(v) / len(v) if v else 0 for v in lists) / n),
            "micro_retrieved_mean_containment": float(total_containment / hits) if hits else None,
            "macro_zero_filled_mean_containment": float(total_containment / (n * k)),
            "micro_key_weighted_containment": ratio(overlap_sum, key_slots),
            "pooled_overlap": overlap_sum,
            "pooled_query_key_slots": key_slots,
            "containment_distribution": fractional_distribution(value for values in lists for value in values),
            "threshold_success": successes,
            "strict_agreement_queries": sum(q["agreement"][str(k)]["strict_agreement"] for q in queries),
            "tie_aware_agreement_queries": sum(q["agreement"][str(k)]["tie_aware_agreement"] for q in queries),
            "tie_crosses_cutoff_queries": sum(q["agreement"][str(k)]["tie_crosses_cutoff"] for q in queries),
        }
    return result


def semantic_records(run, query_rows, raw_oracle):
    cases = load(run / "cases.json")
    labels = load(run / "ground_truth.json")
    if set(labels) != set(cases["pairs"]) or any(type(v) is not int or v not in (0, 1) for v in labels.values()):
        raise ValueError("Missing or invalid historical judgments.")
    output = {"full": [], "controlled": []}
    for arm in ARMS:
        if arm == "full":
            pairs = {q: [h["case_id"] for h in hits]
                     for q, hits in load(run / "full_rankings.json").items()}
        else:
            pairs = cases["subset"]
        for q, case_ids in pairs.items():
            row = query_rows[arm][q]
            hit_by_key = {key(hit): hit for hit in row["hits"]}
            observed = hit_by_key if arm == "full" else {
                key(hit): hit for hit in raw_oracle[arm]["queries"][q]["all_scores"]}
            if len(set(case_ids)) != len(case_ids):
                raise ValueError("A judged pair occurs twice in one query.")
            for case_id in case_ids:
                case = cases["pairs"][case_id]
                column = key(case)
                if case["query_id"] != q or column not in observed:
                    raise ValueError(f"{case_id}: historical judgment could not be joined to the original pair.")
                hit = observed[column]
                output[arm].append({
                    "arm": arm, "query_id": q, "case_id": case_id, "table_id": column[0], "column": column[1],
                    "page": case["page"], "header": case["candidate_header"],
                    "query_size": row["query_size"], "overlap": hit["overlap"],
                    "containment": float(coverage(hit, row["query_size"])) if row["query_size"] else None,
                    "relevant": labels[case_id], "rank": hit_by_key.get(column, {}).get("rank"),
                })
    return output


BINS = ("0%", ">0 to <50%", "50 to <75%", "75 to <100%", "100%")


def containment_bin(value):
    if value == 0:
        return BINS[0]
    if value < Fraction(1, 2):
        return BINS[1]
    if value < Fraction(3, 4):
        return BINS[2]
    return BINS[3] if value < 1 else BINS[4]


def semantic_summary(rows, queries):
    eligible = [r for r in rows if r["query_size"]]
    groups = {label: [] for label in BINS}
    for row in eligible:
        groups[containment_bin(coverage(row, row["query_size"]))].append(row)

    def label_summary(group):
        relevant = sum(r["relevant"] for r in group)
        return {"judged": len(group), "relevant": relevant, "nonrelevant": len(group) - relevant,
                "relevance_rate": ratio(relevant, len(group))}

    coverages = [r["containment"] for r in eligible]
    judged = [r["relevant"] for r in eligible]
    buckets = {label: label_summary(group) for label, group in groups.items()}
    ranked = defaultdict(dict)
    for row in rows:
        if row["rank"] is not None:
            ranked[row["query_id"]][row["rank"]] = row["relevant"]
    comparison = {}
    for k in (1, 3, 5):
        threshold_rows = {}
        for threshold in THRESHOLDS:
            flags = Counter()
            for query in queries:
                prefix = query["hits"][:k]
                identity = query["query_id"]
                if any(i not in ranked[identity] for i in range(1, len(prefix) + 1)):
                    raise ValueError("Semantic comparison would include an unjudged retrieved result.")
                semantic = any(ranked[identity][i] for i in range(1, len(prefix) + 1))
                value = any(passed(h, query["query_size"], threshold) for h in prefix)
                flags[value, semantic] += 1
            threshold_rows[str(threshold)] = {
                "both": flags[True, True], "value_only": flags[True, False],
                "semantic_only": flags[False, True], "neither": flags[False, False],
                "queries": len(queries),
            }
        comparison[str(k)] = threshold_rows

    means = {}
    for label in (0, 1):
        values = [r["containment"] for r in eligible if r["relevant"] == label]
        means[str(label)] = {"judged_with_containment": len(values),
                             "mean_containment": ratio(sum(values), len(values))}
    return {
        **label_summary(rows),
        "undefined_containment_pairs": len(rows) - len(eligible),
        "by_containment_bin": buckets,
        "by_relevance": means,
        "high_containment_at_least_80": label_summary([r for r in eligible if passed(r, r["query_size"], 80)]),
        "low_containment_below_50": label_summary([r for r in eligible if 2 * r["overlap"] < r["query_size"]]),
        "point_biserial_correlation": correlation(coverages, judged) if len(set(coverages)) > 1
        and len(set(judged)) > 1 else None,
        "paired_query_success": comparison,
    }


def evaluate(run, rankings, oracle):
    protocol = load(run / "protocol.json")
    definition = {q["id"]: q for q in protocol["queries"]}
    groups = {"full": list(definition), "controlled": protocol["subset_queries"]}
    per_arm = {}
    for arm, ids in groups.items():
        queries = {}
        for q in ids:
            actual = rankings[arm][q]
            truth = oracle[arm]["queries"][q]
            agreement = check_query(actual, truth)
            positive = sum(n for score, n in truth["overlap_histogram"].items() if int(score) > 0)
            maximum = max((int(score) for score, n in truth["overlap_histogram"].items() if n), default=0)
            queries[q] = {
                "query_id": q, "category": definition[q]["category"], "query_size": truth["query_size"],
                "positive_candidates": positive, "maximum_achievable_overlap": maximum,
                "maximum_overlap_tie_count": truth["overlap_histogram"].get(str(maximum), 0),
                "hits": actual["hits"], "agreement": agreement,
            }
        per_arm[arm] = queries

    pairs = semantic_records(run, per_arm, oracle)
    summary = {}
    for arm, query_rows in per_arm.items():
        rows = list(query_rows.values())
        categories = sorted({q["category"] for q in rows})
        summary[arm] = {**summarize(rows), "per_query": query_rows, "tables": oracle[arm]["tables"],
                        "indexable_columns": oracle[arm]["columns"],
                        "by_category": {c: summarize([q for q in rows if q["category"] == c]) for c in categories},
                        "semantic_comparison": semantic_summary(pairs[arm], rows)}
    return summary, [row for arm in ARMS for row in pairs[arm]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "rankings", "oracle", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    manifest = frozen_manifest(args.run)
    rankings = load(args.rankings)
    oracle = load(args.oracle)
    if (rankings["manifest_sha256"] != sha256(args.run / "manifest.json") or rankings["k"] != K or oracle["k"] != K
            or oracle["rankings_sha256"] != sha256(args.rankings)
            or oracle["archive_sha256"] != manifest["corpus_sha256"]
            or rankings["archived_controlled_rankings_sha256"] != sha256(args.run / "subset_rankings.json")):
        parser.error("Input provenance does not match the frozen study and ranking replay.")
    summary, rows = evaluate(args.run, rankings["arms"], oracle["arms"])
    evidence = {"cutoffs": list(CUTOFFS), "thresholds_percent": list(THRESHOLDS),
                "inputs": {
                    "frozen_manifest_sha256": sha256(args.run / "manifest.json"),
                    "ground_truth_sha256": sha256(args.run / "ground_truth.json"),
                    "rankings_sha256": sha256(args.rankings), "oracle_sha256": sha256(args.oracle),
                },
                "arms": summary}
    write(args.output / "summary.json", evidence)
    with (args.output / "semantic_pairs.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for arm in ARMS:
        report = summary[arm]["by_cutoff"][str(K)]
        print(f"{arm}: {report['strict_agreement_queries']}/{report['queries']} exact top-{K} lists, "
              f"{report['retrieved']}/{report['capacity']} slots.")
    if any(not c["strict_agreement"] for arm in summary.values()
           for query in arm["per_query"].values() for c in query["agreement"].values()):
        parser.exit(1, "A ranking differs from the deterministic oracle. See summary.json.\n")


if __name__ == "__main__":
    main()

