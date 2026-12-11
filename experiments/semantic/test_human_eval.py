"""Pipeline regression tests. All labels below belong to synthetic fixtures."""
from collections import Counter
import csv
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from types import SimpleNamespace
import unittest

from openpyxl import load_workbook

from annotations import (FIRST_ROW, HEADERS, allocate, consolidate, export_workbooks, finalize,
                         fleiss_kappa, read_votes)
from collect import find_tables, save
from evaluate import load_json, study_metrics
from human_eval import HERE, case_id, column_key, digest, project_subset, score, validate_protocol


ROOT = HERE.parent.parent
JAR = ROOT / "target/homework5.jar"


def hit(rank, case):
    return {"rank": rank, "case_id": case}


def fixture_case(case_id):
    return {"case_id": case_id, "goal": "Find a fixture attribute.",
            "query_values": ["=1+1"], "page": "Fixture", "table_id": "test",
            "column": 0, "candidate_header": "Key", "headers": [[0, "Key"], [1, "Attribute"]],
            "rows": [{"row": 1, "cells": ["=1+1", "test"]}], "omitted_columns": 0}


class HumanEvaluationTest(unittest.TestCase):
    def test_frozen_design_and_worst_case_workload(self):
        protocol = load_json(HERE / "human_protocol.json")
        columns = load_json(HERE / "subset_columns.json")
        self.assertEqual(len(validate_protocol(protocol, columns)), 40)
        full = {f"full{i}" for i in range(200)}
        subset = {f"subset{i}" for i in range(200)}
        shared, assignments = allocate(full, subset, protocol["seed"])
        self.assertEqual((shared, assignments), allocate(full, subset, protocol["seed"]))
        self.assertEqual(len(set(shared) & full), 20)
        self.assertEqual(len(set(shared) & subset), 20)
        self.assertEqual([len(ids) for ids in assignments.values()], [130] * 4)
        frequencies = Counter(case for ids in assignments.values() for case in ids)
        self.assertEqual(frequencies, Counter({case: 4 if case in shared else 1 for case in full | subset}))
        self.assertEqual(len(allocate(set(), subset, protocol["seed"])[0]), 40)

    def test_fleiss_three_categories_and_degenerate_panel(self):
        result = fleiss_kappa([["1"] * 4, ["0"] * 2 + ["uncertain"] * 2])
        self.assertAlmostEqual(result["observed_agreement"], 2 / 3)
        self.assertAlmostEqual(result["chance_agreement"], 3 / 8)
        self.assertAlmostEqual(result["fleiss_kappa"], 7 / 15)
        self.assertIsNone(fleiss_kappa([["0"] * 4])["fleiss_kappa"])
        with self.assertRaises(ValueError):
            fleiss_kappa([["0"] * 4, ["1"]])

    def test_workbooks_and_adjudication(self):
        shared, assignments = allocate({"full"}, {str(i) for i in range(40)}, 7)
        cases = {"shared": shared, "assignments": assignments,
                 "pairs": {case: fixture_case(case) for ids in assignments.values() for case in ids}}
        contested = shared[0]
        with tempfile.TemporaryDirectory() as work:
            run = Path(work)
            sheets = run / "inputs"
            export_workbooks(sheets, cases, "fixture")
            self.assertEqual(len(list(sheets.glob("*.xlsx"))), 4)
            with self.assertRaisesRegex(ValueError, "enter 1, 0 or uncertain"):
                read_votes(sheets, cases, "fixture")
            for name, ids in assignments.items():
                path = sheets / f"{name}.xlsx"
                book = load_workbook(path)
                sheet = book["Annotations"]
                self.assertEqual(sheet.freeze_panes, "D13")
                self.assertEqual(tuple(c.value for c in sheet[FIRST_ROW - 1][1:9]), HEADERS)
                self.assertEqual(list(sheet.data_validations.dataValidation)[0].formula1, '"1,0,uncertain"')
                self.assertEqual(sheet[f"E{FIRST_ROW}"].data_type, "s")
                self.assertIsNone(sheet[f"C{FIRST_ROW}"].value)
                for i, case in enumerate(ids, FIRST_ROW):
                    sheet.cell(i, 3, "uncertain" if case == contested and name == "annotator_1" else 1)
                book.save(path)
                book.close()
            consolidate(run, cases, "fixture", sheets)
            before = (run / "agreement.json").read_bytes()
            self.assertEqual(load_json(run / "agreement.json")["category_counts"]["uncertain"], 1)
            with self.assertRaisesRegex(ValueError, "adjudication CSV"):
                finalize(run, cases, "fixture", sheets, None)
            with (run / "resolution_template.csv").open(newline="", encoding="utf-8-sig") as file:
                decisions = list(csv.DictReader(file))
            self.assertEqual([row["case_id"] for row in decisions], [contested])
            resolutions = run / "decisions.csv"
            with resolutions.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, decisions[0].keys())
                writer.writeheader()
                writer.writerow({**decisions[0], "label": "0", "reason": "Synthetic resolution."})
            self.assertEqual(finalize(run, cases, "fixture", sheets, resolutions)[contested], 0)
            self.assertEqual((run / "agreement.json").read_bytes(), before)
            with self.assertRaisesRegex(ValueError, "different run or annotator"):
                read_votes(sheets, cases, "wrong study")
            path = sheets / "annotator_1.xlsx"
            book = load_workbook(path)
            book["Annotations"][f"D{FIRST_ROW}"] = "Edited fixture"
            book.save(path)
            book.close()
            with self.assertRaisesRegex(ValueError, "Evidence changed"):
                read_votes(sheets, cases, "fixture")

    def test_metrics_missing_positions_and_zero_relevant_candidates(self):
        protocol = {"cutoffs": [1, 3, 5], "subset_queries": ["a", "b"],
                    "queries": [{"id": q, "category": "fixture"} for q in "ab"]}
        candidates = {q: [f"{q}{i}" for i in range(20)] for q in "ab"}
        labels = {case: int(case in ("a1", "a19")) for ids in candidates.values() for case in ids}
        full = {"a": [hit(1, "a0"), hit(2, "a1")], "b": []}
        subset = {"a": [hit(1, "a1")], "b": [hit(1, "b0")]}
        result = study_metrics(protocol, "demo", full, subset, candidates, labels)
        overall = result["full_retrieval"]["macro"]
        controlled = result["controlled_subset"]["macro"]
        self.assertAlmostEqual(overall["precision_at_3"], 1 / 6)
        self.assertAlmostEqual(overall["precision_at_5"], 1 / 10)
        self.assertEqual(overall["mrr_at_5"], .25)
        self.assertEqual(controlled["precision_at_1"], .5)
        self.assertEqual(controlled["recall_at_5"], .5)
        self.assertAlmostEqual(controlled["f1_at_5"], 1 / 7)
        self.assertIsNone(result["controlled_subset"]["per_query"]["b"]["recall_at_5"])
        with self.assertRaisesRegex(ValueError, "finalized binary judgment"):
            study_metrics(protocol, "demo", full, subset, candidates, {**labels, "a19": "uncertain"})
        with self.assertRaisesRegex(ValueError, "20 distinct judged candidates"):
            study_metrics(protocol, "demo", full, {**subset, "a": [hit(1, "b0")]}, candidates, labels)

    def test_extract_context_from_ndjson_and_archive(self):
        source = ROOT / "demo/mentor-estratto.ndjson"
        columns = load_json(HERE / "subset_columns.json")
        ids = {candidate["table_id"] for candidate in columns}
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / "fixture.tar.gz"
            with tarfile.open(archive, "w:gz") as stream:
                stream.add(source, arcname="mentor/tables.json")
            tables = find_tables(source, ids)
            self.assertEqual(tables, find_tables(archive, ids))
            projected = Path(work) / "subset.ndjson"
            self.assertEqual(project_subset(tables, columns, projected), len(ids))
            self.assertEqual({(table["_id"]["$oid"], cell["Coordinates"]["column"])
                              for line in projected.read_text(encoding="utf-8").splitlines()
                              for table in [json.loads(line)] for cell in table["cells"]},
                             {column_key(c) for c in columns})

    @unittest.skipUnless(os.environ.get("MERGELIST_JAVA_TEST") == "1" and JAR.is_file() and shutil.which("java"),
                         "requires opt-in and a runnable MergeList JAR")
    def test_restricted_index_and_plot_with_synthetic_data(self):
        protocol = {"cutoffs": [1, 3, 5], "subset_queries": ["q"],
                    "queries": [{"id": "q", "category": "fixture", "values": ["key"]}]}
        candidates = [{"table_id": "test", "column": i, "header": f"Key {i}"} for i in range(20)]
        table = {"_id": {"$oid": "test"}, "referenceContext": "Fixture", "cells": [
            {"Coordinates": {"row": row, "column": i}, "isHeader": row == 0,
             "cleanedText": f"Key {i}" if row == 0 else "key" if i < 5 else "other"}
            for row in range(2) for i in range(21)]}
        ids = [case_id("q", column_key(c)) for c in candidates]
        extra = "full-only"
        tested_cases = {
            "shared": ids[:2], "subset": {"q": ids},
            "pairs": {case: fixture_case(case) for case in [*ids, extra]},
            "assignments": {"annotator_1": [*ids, extra], "annotator_2": ids[:2],
                            "annotator_3": ids[:2], "annotator_4": ids[:2]},
        }
        with tempfile.TemporaryDirectory(dir=ROOT / "target") as work:
            run = Path(work)
            project_subset({"test": table}, candidates, run / "subset.ndjson")
            save(run / "protocol.json", protocol)
            save(run / "full_rankings.json", {"q": [hit(1, extra)]})
            export_workbooks(run / "inputs", tested_cases, "fixture")
            args = SimpleNamespace(run=run, completed=run / "inputs", jar=JAR,
                                   resolutions=None, java="java")
            manifest = {"jar_sha256": digest(JAR), "files": {"cases.json": "fixture"},
                        "subset_tables": 1, "corpus_kind": "demo"}
            with self.assertRaisesRegex(ValueError, "enter 1, 0 or uncertain"):
                score(args, manifest, tested_cases)
            self.assertFalse((run / "subset_rankings.json").exists())
            for name, assignment in tested_cases["assignments"].items():
                path = args.completed / f"{name}.xlsx"
                book = load_workbook(path)
                for i, case in enumerate(assignment, FIRST_ROW):
                    book.active.cell(i, 3, int(case in (ids[0], ids[19])))
                book.save(path)
                book.close()
            consolidate(run, tested_cases, "fixture", args.completed)
            score(args, manifest, tested_cases)
            self.assertEqual([row["column"] for row in load_json(run / "subset_rankings.json")["q"]],
                             list(range(5)))
            result = load_json(run / "metrics.json")
            self.assertEqual(result["controlled_subset"]["macro"]["recall_at_5"], .5)
            self.assertGreater((run / "metrics.png").stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
