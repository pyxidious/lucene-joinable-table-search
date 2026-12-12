"""Blind annotation workbooks and coordinator-only agreement and adjudication."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
import random
import re
import textwrap

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from collect import save


LABELS = ("0", "1", "uncertain")
HEADERS = ("Case ID", "Judgment", "Enrichment goal", "Query values", "Mentor table",
           "Candidate column", "Table headers", "Sample rows")
SHEET = "Annotations"
HEADER_ROW = 12
FIRST_ROW = HEADER_ROW + 1
RESOLUTION_FIELDS = ("case_id", "votes", "label", "reason")
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def allocate(full, subset, seed):
    rng = random.Random(seed)
    # Prefer 20 cases in each arm, counting shared-arm cases under the subset.
    full_only = sorted(full - subset)
    full_count = min(20, len(full_only))
    shared = rng.sample(full_only, full_count) + rng.sample(sorted(subset), 40 - full_count)
    exclusive = sorted((full | subset) - set(shared))
    rng.shuffle(exclusive)
    assignments = {}
    for i in range(4):
        batch = shared + exclusive[i::4]
        if len(batch) > 130:
            raise ValueError("An annotator would exceed the 130-case limit.")
        rng.shuffle(batch)
        assignments[f"annotator_{i + 1}"] = batch
    return sorted(shared), assignments


def token(run_hash, annotator):
    return hashlib.sha256(f"{run_hash}:{annotator}".encode()).hexdigest()[:20]


def excerpt(value, limit):
    text = " ".join(INVALID_XML.sub("\ufffd", value).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def display_case(case):
    headers = "\n".join(f"{j}  {excerpt(v, 32) or '[unlabeled]'}" for j, v in case["headers"])
    if case["omitted_columns"]:
        headers += f"\n({case['omitted_columns']} other columns)"
    rows = "\n".join(
        f"Row {row['row']}  " + " | ".join(
            f"{j}={excerpt(v, 46) or '—'}" for (j, _), v in zip(case["headers"], row["cells"]))
        for row in case["rows"])
    return (
        case["case_id"], None, case["goal"], " | ".join(case["query_values"]),
        f"{excerpt(case['page'], 160)}\n{case['table_id']}",
        f"{case['column']}  {excerpt(case['candidate_header'], 80) or '[unlabeled]'}",
        headers, rows,
    )


def export_workbooks(directory, cases, run_hash):
    directory.mkdir()
    widths = (20, 15, 41, 28, 29, 22, 27, 88)
    for annotator, ids in cases["assignments"].items():
        book = Workbook()
        sheet = book.active
        sheet.title = SHEET
        sheet.sheet_view.showGridLines = False
        sheet.column_dimensions["A"].width = 2
        sheet["B2"] = "Join relevance annotation"
        sheet["B3"] = SHEET
        sheet["B5"] = "Review each pair independently and enter one judgment in column C."
        sheet["B6"] = "1 — The column identifies the intended entity at the right granularity and the table supplies a requested attribute."
        sheet["B7"] = "0 — The entity, granularity or attributes do not meet the goal."
        sheet["B8"] = "uncertain — The available context is insufficient to decide."
        sheet["B9"] = "A join can still be useful when the same keys appear in different formats."
        sheet["B10"] = "Workbook token"
        sheet["C10"] = token(run_hash, annotator)
        for row in sheet.iter_rows(min_row=2, max_row=10, min_col=2, max_col=2):
            row[0].font = Font(name="Helvetica Neue", size=10, color="233B50")
        sheet["B2"].font = Font(name="Helvetica Neue", size=14, bold=True, color="233B50")
        for col in range(2, 10):
            sheet.cell(2, col).border = Border(bottom=Side(style="thin", color="B4C7D3"))
        for col, (title, width) in enumerate(zip(HEADERS, widths), start=2):
            sheet.column_dimensions[get_column_letter(col)].width = width
            cell = sheet.cell(HEADER_ROW, col, title)
            cell.fill = PatternFill("solid", fgColor="F2F2F2")
            cell.font = Font(name="Helvetica Neue", size=10, bold=True, color="233B50")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for i, case_id in enumerate(ids, FIRST_ROW):
            values = display_case(cases["pairs"][case_id])
            line_count = 1
            for col, (value, width) in enumerate(zip(values, widths), start=2):
                cell = sheet.cell(i, col, value)
                if value is not None:
                    # Preserve source strings beginning with '=' as text.
                    cell.data_type = "s"
                    line_count = max(line_count, sum(max(1, len(textwrap.wrap(line, width=int(width * .86))))
                                                     for line in value.split("\n")))
                cell.font = Font(name="Helvetica Neue", size=10, color="233B50")
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            sheet.cell(i, 3).fill = PatternFill("solid", fgColor="FFF2CC")
            sheet.row_dimensions[i].height = min(400, 14 * line_count + 5)
        last = FIRST_ROW + len(ids) - 1
        choice = DataValidation(type="list", formula1='"1,0,uncertain"', allow_blank=True, showErrorMessage=True)
        choice.error = "Choose 1, 0 or uncertain."
        sheet.add_data_validation(choice)
        choice.add(f"C{FIRST_ROW}:C{last}")
        sheet.freeze_panes = f"D{FIRST_ROW}"
        sheet.auto_filter.ref = f"B{HEADER_ROW}:I{last}"
        book.save(directory / f"{annotator}.xlsx")


def read_votes(directory, cases, run_hash):
    votes = defaultdict(dict)
    # The workbooks directory can contain both blank templates and human responses.
    # Never fall back to a blank template if a human response is missing.
    suffix = "_human" if directory.name.lower() == "workbooks" else ""
    for annotator, ids in cases["assignments"].items():
        filename = directory / f"{annotator}{suffix}.xlsx"
        book = load_workbook(filename, read_only=True)
        try:
            if SHEET not in book.sheetnames:
                raise ValueError(f"{filename.name} is missing the {SHEET} sheet.")
            sheet = book[SHEET]
            if sheet["C10"].value != token(run_hash, annotator):
                raise ValueError(f"{filename.name} belongs to a different run or annotator.")
            if tuple(c.value for c in sheet[HEADER_ROW][1:9]) != HEADERS:
                raise ValueError(f"Annotation headers changed in {filename.name}.")
            remaining = set(ids)
            for values in sheet.iter_rows(min_row=FIRST_ROW, min_col=2, max_col=9, values_only=True):
                if all(value is None for value in values):
                    continue
                case_id, value, *_ = values
                if case_id not in remaining:
                    raise ValueError(f"Unexpected or duplicate case {case_id!r} in {filename.name}.")
                expected = display_case(cases["pairs"][case_id])
                if (values[0], *values[2:]) != (expected[0], *expected[2:]):
                    raise ValueError(f"Evidence changed for {case_id} in {filename.name}.")
                label = str(value).strip().lower()
                if label not in LABELS:
                    raise ValueError(f"{filename.name} case {case_id}: enter 1, 0 or uncertain.")
                votes[case_id][annotator] = label
                remaining.remove(case_id)
            if remaining:
                raise ValueError(f"{filename.name} is missing {len(remaining)} assigned cases.")
        finally:
            book.close()
    return dict(votes)


def fleiss_kappa(rows):
    """Return three-category Fleiss' kappa for a complete fixed-size rater panel."""
    counts = [Counter(labels) for labels in rows]
    if not counts:
        raise ValueError("Fleiss' kappa requires shared ratings.")
    raters = counts[0].total()
    if raters < 2 or any(count.total() != raters or count.keys() - set(LABELS) for count in counts):
        raise ValueError("Shared cases must have the same valid rater count.")
    totals = sum(counts, Counter())
    observed = sum(n * (n - 1) for count in counts for n in count.values()) / (
        len(counts) * raters * (raters - 1))
    expected = sum((totals[label] / (len(counts) * raters)) ** 2 for label in LABELS)
    return {"shared_cases": len(counts), "raters": raters,
            "category_counts": {label: totals[label] for label in LABELS},
            "observed_agreement": observed, "chance_agreement": expected,
            "fleiss_kappa": (observed - expected) / (1 - expected) if expected < 1 else None}


def decision_rows(votes):
    agreed, pending = {}, {}
    for case_id, annotations in sorted(votes.items()):
        distinct = set(annotations.values())
        if len(distinct) == 1 and "uncertain" not in distinct:
            agreed[case_id] = int(next(iter(distinct)))
        else:
            pending[case_id] = json.dumps(annotations, sort_keys=True)
    return agreed, pending


def consolidate(run, cases, run_hash, completed):
    votes = read_votes(completed, cases, run_hash)
    agreement = fleiss_kappa([votes[case].values() for case in cases["shared"]])
    save(run / "agreement.json", agreement)
    save(run / "raw_votes.json", votes)
    _, pending = decision_rows(votes)
    # The template can be regenerated. Keep the filled resolution CSV under a different name.
    with (run / "resolution_template.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, RESOLUTION_FIELDS)
        writer.writeheader()
        writer.writerows({"case_id": case_id, "votes": notes} for case_id, notes in pending.items())
    print(f"Pre-resolution Fleiss' kappa: {agreement['fleiss_kappa']}; {len(pending)} cases need adjudication.")


def finalize(run, cases, run_hash, completed, resolutions):
    votes = read_votes(completed, cases, run_hash)
    if (votes != json.loads((run / "raw_votes.json").read_text(encoding="utf-8"))
            or fleiss_kappa([votes[c].values() for c in cases["shared"]])
            != json.loads((run / "agreement.json").read_text(encoding="utf-8"))):
        raise ValueError("Completed judgments changed. Run consolidate before adjudication.")
    agreed, pending = decision_rows(votes)
    if not resolutions:
        if pending:
            raise ValueError("Complete the adjudication CSV and pass it with --resolutions.")
        return agreed
    with resolutions.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != list(RESOLUTION_FIELDS):
            raise ValueError("Use the generated resolution template headers.")
        for row in reader:
            case_id = row["case_id"]
            if case_id not in pending or row["votes"] != pending[case_id]:
                raise ValueError(f"Unexpected, duplicate or stale adjudication for {case_id!r}.")
            if row["label"] not in ("0", "1") or not (row["reason"] or "").strip():
                raise ValueError(f"Adjudication for {case_id} needs a binary label and a reason.")
            agreed[case_id] = int(row["label"])
            del pending[case_id]
    if pending:
        raise ValueError(f"{len(pending)} cases still need adjudication.")
    return agreed
