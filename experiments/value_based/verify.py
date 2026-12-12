"""Independently verify the published statistics from the ranking and oracle rows."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from math import isclose, sqrt
from pathlib import Path

from .retrieve import load, sha256, write


def check(expected, actual, label):
    if isinstance(expected, (float, Fraction)) and type(actual) in (float, int):
        ok = isclose(expected, actual, rel_tol=1e-12, abs_tol=1e-12)
    else:
        ok = expected == actual
    if not ok:
        raise ValueError(f"{label}: expected {expected!r}, found {actual!r}")


def compute_checks(rows, reported):
    n = len(rows)
    check(n, reported["queries"], "query count")
    for field in ("query_size", "maximum_achievable_overlap"):
        check({str(x): count for x, count in Counter(q[field] for q in rows).items()},
              reported[field + "_distribution"], field)
    check(dict(Counter(str(Fraction(q["maximum_achievable_overlap"], q["query_size"]))
                       for q in rows if q["query_size"])), reported["maximum_achievable_containment_distribution"],
          "attainable maximum containment distribution")
    hits = [(q, h) for q in rows for h in q["hits"]]
    for rank in range(1, 11):
        same_rank = [(q, h) for q, h in hits if h["rank"] == rank]
        containment = [Fraction(h["overlap"], q["query_size"]) for q, h in same_rank]
        derived = reported["by_rank"][str(rank)]
        check(len(containment), derived["present"], "rank count")
        check(n - len(containment), derived["missing"], "absent rank count")
        check(dict(Counter(str(h["overlap"]) for _, h in same_rank)), derived["overlap_distribution"], "rank overlap")
        check(dict(Counter(map(str, containment))), derived["containment_distribution"], "rank containment")
        check(sum(containment) / len(containment) if containment else None,
              derived["mean_containment_retrieved"], "rank mean among retrieved")
        check(Fraction(sum(containment), n), derived["mean_containment_zero_filled"], "rank mean over slots")
    for cutoff, derived in reported["by_cutoff"].items():
        k = int(cutoff)
        sums = Counter()
        lengths = Counter()
        scores = []
        raw_total = key_total = 0
        for q, h in hits:
            if h["rank"] <= k:
                fraction = Fraction(h["overlap"], q["query_size"])
                scores.append(fraction)
                sums[q["query_id"]] += fraction
                lengths[q["query_id"]] += 1
                raw_total += h["overlap"]
                key_total += q["query_size"]
        expected = {
            "retrieved": len(scores), "capacity": n*k, "slot_completeness": Fraction(len(scores), n*k),
            "complete_lists": sum(length == k for length in lengths.values()), "empty_lists": n-len(lengths),
            "macro_retrieved_mean_containment": sum(sums[q]/length for q, length in lengths.items())/n,
            "micro_retrieved_mean_containment": sum(scores)/len(scores) if scores else None,
            "macro_zero_filled_mean_containment": Fraction(sum(scores), n*k),
            "containment_distribution": dict(Counter(map(str, scores))),
            "micro_key_weighted_containment": Fraction(raw_total, key_total) if key_total else None,
            "pooled_overlap": raw_total, "pooled_query_key_slots": key_total,
        }
        for field, value in expected.items():
            check(value, derived[field], f"k={k} {field}")
        for threshold, reported_success in derived["threshold_success"].items():
            successful = {q["query_id"] for q, h in hits if h["rank"] <= k
                          and Fraction(h["overlap"], q["query_size"]) >= Fraction(int(threshold), 100)}
            check(len(successful), reported_success["successful_queries"], "threshold success count")
            check(n, reported_success["queries"], "threshold denominator")
            check(Fraction(len(successful), n), reported_success["rate"], "threshold success rate")


def semantic_checks(arm, atoms, rows, reported, historical):
    check(len(atoms), reported["judged"], "judged pair count")
    check(sum(r["relevant"] for r in atoms), reported["relevant"], "relevant pair count")
    cut_points = [Fraction(0), Fraction(1, 2), Fraction(3, 4), Fraction(1)]
    bins = {name: [] for name in reported["by_containment_bin"]}
    samples = [(Fraction(a["overlap"], a["query_size"]), a["relevant"]) for a in atoms if a["query_size"]]
    for x, label in samples:
        idx = 4 if x == 1 else sum(x >= bound for bound in cut_points) - (x == 0)
        bins[list(bins)[idx]].append(label)
    for name, labels in bins.items():
        group = reported["by_containment_bin"][name]
        check(len(labels), group["judged"], f"{name} denominator")
        check(sum(labels), group["relevant"], f"{name} relevant")
        check(Fraction(sum(labels), len(labels)) if labels else None, group["relevance_rate"], f"{name} share")
    xs, ys = zip(*samples)
    x_bar, y_bar = sum(xs)/len(xs), Fraction(sum(ys), len(ys))
    dx, dy = [x-x_bar for x in xs], [y-y_bar for y in ys]
    denominator = sqrt(sum(x*x for x in dx) * sum(y*y for y in dy))
    check(sum(x*y for x,y in zip(dx,dy))/denominator if denominator else None,
          reported["point_biserial_correlation"], "containment-label correlation")
    for rule, cut in (("high_containment_at_least_80", Fraction(4, 5)),
                      ("low_containment_below_50", Fraction(1, 2))):
        flags = [label for x, label in samples if ((x >= cut) if rule.startswith("high") else (x < cut))]
        check(len(flags), reported[rule]["judged"], rule)
        check(sum(flags), reported[rule]["relevant"], rule)
    for k in (1, 3, 5):
        relevant = [a for a in atoms if a["relevant"] and a["rank"] is not None and a["rank"] <= k]
        semantic = {a["query_id"] for a in relevant}
        legacy_arm = "full_retrieval" if arm == "full" else "controlled_subset"
        check(Fraction(len(relevant), len(rows)*k), historical[legacy_arm]["macro"][f"precision_at_{k}"],
              "archived semantic precision")
        for threshold, group in reported["paired_query_success"][str(k)].items():
            value = {q["query_id"] for q in rows for h in q["hits"]
                     if h["rank"] <= k and Fraction(h["overlap"], q["query_size"]) >= Fraction(int(threshold), 100)}
            check({"both": len(value & semantic), "value_only": len(value-semantic),
                   "semantic_only": len(semantic-value), "neither": len(rows)-len(value|semantic),
                   "queries": len(rows)}, group, "paired query success")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    directory = args.results
    ranks = load(directory / "rankings.json")["arms"]
    oracle = load(directory / "oracle.json")["arms"]
    summary = load(directory / "summary.json")["arms"]
    labels = load(args.run / "ground_truth.json")
    cases = load(args.run / "cases.json")
    historical = load(args.run / "metrics.json")
    with (directory / "semantic_pairs.csv").open(newline="", encoding="utf-8") as file:
        raw = list(csv.DictReader(file))
    cohort_counts = {}
    for arm, report in summary.items():
        rows = list(report["per_query"].values())
        for q in rows:
            ident = q["query_id"]
            found = ranks[arm][ident]["hits"]
            truth = oracle[arm]["queries"][ident]
            project = lambda hs: [(h["table_id"], h["column"], h["overlap"]) for h in hs]
            check(project(truth["top"]), project(found), "strict top-ten agreement")
            check(project(truth["observed_scores"]), project(found), "direct source score for each hit")
            check(found, q["hits"], "published ranking")
            hist = {int(score): n for score, n in truth["overlap_histogram"].items()}
            check(sum(hist.values()), report["indexable_columns"], "histogram population")
            check(max(s for s, n in hist.items() if n), q["maximum_achievable_overlap"], "attainable overlap")
            check(sum(n for s, n in hist.items() if s), q["positive_candidates"], "positive candidate count")
            for cutoff, a in q["agreement"].items():
                boundary = found[int(cutoff)-1]["overlap"] if len(found) >= int(cutoff) else None
                check(boundary is not None and sum(n for s,n in hist.items() if s >= boundary) > int(cutoff),
                      a["tie_crosses_cutoff"], "boundary ties")
                check(True, a["strict_agreement"] and a["tie_aware_agreement"], "oracle verdict")
        compute_checks(rows, report)
        for category, group in report["by_category"].items():
            compute_checks([q for q in rows if q["category"] == category], group)
        atoms = []
        actual_ids = Counter()
        for row in (r for r in raw if r["arm"] == arm):
            case = cases["pairs"][row["case_id"]]
            actual_ids[row["case_id"]] += 1
            q = row["query_id"]
            check((case["query_id"], case["table_id"], case["column"]),
                  (q, row["table_id"], int(row["column"])), "judged identity")
            check(labels[row["case_id"]], int(row["relevant"]), "historical label")
            oq = oracle[arm]["queries"][q]
            population = oq["top"][:5] if arm == "full" else oq["all_scores"]
            score = next(h["overlap"] for h in population if h["table_id"] == row["table_id"]
                         and h["column"] == int(row["column"]))
            check(score, int(row["overlap"]), "judged source overlap")
            rank = next((h["rank"] for h in ranks[arm][q]["hits"] if h["table_id"] == row["table_id"]
                         and h["column"] == int(row["column"])), None)
            check(rank, int(row["rank"]) if row["rank"] else None, "judged result rank")
            check(oq["query_size"], int(row["query_size"]), "judged query denominator")
            atoms.append({**row, "overlap": score, "query_size": oq["query_size"],
                          "relevant": labels[row["case_id"]], "rank": rank})
        if arm == "full":
            eligible = [hit["case_id"] for hits in load(args.run / "full_rankings.json").values() for hit in hits]
        else:
            eligible = [case for ids in cases["subset"].values() for case in ids]
        check(Counter(eligible), actual_ids, "exact historical judgment population")
        semantic_checks(arm, atoms, rows, report["semantic_comparison"], historical)
        cohort_counts[arm] = {"queries": len(rows), "judged_pairs": len(atoms)}
    write(directory / "verification.json", {"status": "passed", "cohorts": cohort_counts,
                                           "summary_sha256": sha256(directory / "summary.json"),
                                           "semantic_pairs_sha256": sha256(directory / "semantic_pairs.csv")})
    print("Independent ranking, containment, category and human-label checks passed.")


if __name__ == "__main__":
    main()

