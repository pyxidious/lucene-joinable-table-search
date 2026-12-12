"""Regression coverage for independent scoring, tie rules, and metric denominators."""
import unittest

from .evaluate import check_query, semantic_summary, summarize
from .oracle import index_value, reconstruct_columns, scan


def cell(row, column, value, header=False):
    return {"Coordinates": {"row": row, "column": column}, "isHeader": header, "cleanedText": value}


def table(ident, *cells):
    return {"_id": {"$oid": ident}, "maxDimensions": {"row": 10, "column": 4}, "cells": cells}


def observed(oracle, keys):
    scores = list(oracle["observed_scores"])
    assert [(h["table_id"], h["column"]) for h in scores] == keys
    hist = oracle["overlap_histogram"]
    return {"distinct_terms": oracle["query_size"],
            "candidates": sum(hist.values()) - hist[0],
            "postings": sum(score * n for score, n in hist.items()),
            "hits": [{"rank": i, **h} for i, h in enumerate(scores, 1)]}


class ValueEvaluationTest(unittest.TestCase):
    def test_parser_and_independent_overlap(self):
        tables = [
            table("t01", cell(0, 0, "Roma", True), cell(0, 0, "Bologna"),
                  cell(1, 0, " Cafe\u0301 "), cell(2, 0, "Café"),
                  cell(3, 0, None), cell(4, 0, "\u00a0"), cell(1, 1, "Roma"), cell(1, 5, "Roma")),
            table("t02", cell(1, 0, "Café"), cell(2, 0, "Roma"), cell(4, -1, "Roma")),
        ]
        self.assertEqual(reconstruct_columns(tables[0]), {0: {"Café"}, 1: {"Roma"}})
        self.assertIsNone(index_value("😀" * 8192))
        self.assertEqual(index_value("\u00a0\ud800\u0085"), "\ufffd")
        queries = {"q": {"id": "q", "values": ["Café", " Cafe\u0301 ", "Roma", "Missing", None]},
                   "empty": {"id": "empty", "values": ["\u00a0"]},
                   "absent": {"id": "absent", "values": ["Missing"]}}
        keys = [("t02", 0), ("t01", 0), ("t01", 1)]
        out, projection = scan(tables, queries, {"q": keys, "empty": [], "absent": []}, {("t01", 0)}, exhaustive=True)
        self.assertEqual(projection, {("t01", 0): {"Café"}})
        self.assertEqual(out["columns"], 3)
        ordinary = out["queries"]["q"]
        self.assertEqual(ordinary["query_size"], 3)
        self.assertEqual(ordinary["overlap_histogram"], {0: 0, 1: 2, 2: 1})
        self.assertEqual(ordinary["top"], ordinary["observed_scores"])
        comparison = check_query(observed(ordinary, keys), ordinary)
        self.assertTrue(comparison["10"]["strict_agreement"])
        self.assertTrue(comparison["10"]["short_by_availability"])
        for ident, length in (("empty", 0), ("absent", 1)):
            q = out["queries"][ident]
            self.assertEqual(q["query_size"], length)
            self.assertEqual(q["overlap_histogram"], {0: 3})
            self.assertTrue(check_query(observed(q, []), q)["10"]["tie_aware_agreement"])

    def test_tied_alternative_and_wrong_source_score(self):
        tables = [table(f"t{i:02}", cell(1, 0, "A")) for i in range(11)]
        queries = {"q": {"id": "q", "values": ["A"]}}
        alternative = [(f"t{i:02}", 0) for i in [*range(9), 10]]
        out, _ = scan(tables, queries, {"q": alternative}, set())
        q = out["queries"]["q"]
        actual = observed(q, alternative)
        agreement = check_query(actual, q)
        self.assertTrue(agreement["10"]["tie_crosses_cutoff"])
        self.assertFalse(agreement["10"]["strict_agreement"])
        self.assertTrue(agreement["10"]["tie_aware_agreement"])
        actual["hits"][-1] = {**actual["hits"][-1], "overlap": 2}
        self.assertFalse(check_query(actual, q)["10"]["tie_aware_agreement"])

    def test_java_utf16_tie_order(self):
        queries = {"q": {"id": "q", "values": ["A"]}}
        tables = [table("\ue000", cell(1, 0, "A")), table("😀", cell(1, 0, "A"))]
        out, _ = scan(tables, queries, {"q": []}, set())
        self.assertEqual([h["table_id"] for h in out["queries"]["q"]["top"]], ["😀", "\ue000"])

    def test_denominators_include_empty_queries(self):
        queries = []
        for i, (size, scores) in enumerate(((2, [2, 1]), (4, [1]), (0, []))):
            queries.append({"query_id": str(i), "query_size": size,
                            "maximum_achievable_overlap": max(scores, default=0),
                            "agreement": {str(k): {"strict_agreement": True, "tie_aware_agreement": True,
                                                   "tie_crosses_cutoff": False} for k in (1, 3, 5, 10)},
                            "hits": [{"overlap": score} for score in scores]})
        metrics = summarize(queries)
        top = metrics["by_cutoff"]["3"]
        self.assertEqual(top["retrieved"], 3)
        self.assertEqual(top["capacity"], 9)
        self.assertEqual(top["empty_lists"], 1)
        self.assertAlmostEqual(top["macro_retrieved_mean_containment"], 1 / 3)
        self.assertAlmostEqual(top["micro_retrieved_mean_containment"], 7 / 12)
        self.assertAlmostEqual(top["macro_zero_filled_mean_containment"], 7 / 36)
        self.assertEqual(top["micro_key_weighted_containment"], 1 / 2)
        self.assertAlmostEqual(top["threshold_success"]["25"]["rate"], 2 / 3)
        self.assertEqual(metrics["by_rank"]["2"]["overlap_distribution"], {1: 1})
        self.assertIsNone(metrics["by_rank"]["3"]["mean_containment_retrieved"])
        self.assertEqual(metrics["by_rank"]["3"]["mean_containment_zero_filled"], 0)

    def test_semantic_pair_population_and_unjudged_guard(self):
        query = {"query_id": "q", "query_size": 5, "hits": [{"overlap": 4}]}
        high = {"query_id": "q", "query_size": 5, "overlap": 4, "containment": 0.8, "rank": 1, "relevant": 0}
        zero = {"query_id": "q", "query_size": 5, "overlap": 0, "containment": 0.0, "rank": None, "relevant": 1}
        report = semantic_summary([high, zero], [query])
        self.assertEqual(report["high_containment_at_least_80"]["nonrelevant"], 1)
        self.assertEqual(report["low_containment_below_50"]["relevant"], 1)
        self.assertEqual(report["paired_query_success"]["5"]["80"]["value_only"], 1)
        self.assertAlmostEqual(report["point_biserial_correlation"], -1)
        with self.assertRaisesRegex(ValueError, "unjudged"):
            semantic_summary([zero], [query])


if __name__ == "__main__":
    unittest.main()

