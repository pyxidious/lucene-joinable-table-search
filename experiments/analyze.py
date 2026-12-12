"""Generate descriptive tables and figures from the Mentor benchmark outputs."""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, quantiles

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter


SCALES = ("25k", "100k", "full")
GROUPS = ("rare", "medium", "frequent")
COLORS = ("#0072B2", "#E69F00", "#009E73")
TEAL = "#007A76"
BLUE = "#2454A4"
GRAY = "#6B7280"


def load_runs(folder):
    profiles, runs = {}, []
    for scale in SCALES:
        run = folder / f"results-{scale}"
        profile = json.loads((run / "profile.json").read_text(encoding="utf-8"))
        profile["scale"] = scale
        log = (folder / f"build-{scale}.txt").read_text(encoding="utf-8")
        match = re.search(r"Durata build: (\d+\.\d+) s", log)
        if not match:
            raise ValueError(f"Missing build duration for {scale}")
        profile["build_seconds"] = float(match[1])
        profiles[scale] = profile
        with (run / "measurements.csv").open(newline="", encoding="utf-8") as stream:
            seen = set()
            for item in csv.DictReader(stream):
                row = {field: value if field in ("group", "query", "first") else int(value)
                       for field, value in item.items()}
                key = (row["query"], row["repeat"])
                if key in seen or row["tables"] != profile["tables"] or row["columns"] != profile["indexable_columns"]:
                    raise ValueError(f"Inconsistent benchmark data for {scale}: {key}")
                if row["merge_ns"] <= 0 or row["brute_ns"] <= 0:
                    raise ValueError(f"Invalid elapsed time: {key}")
                seen.add(key)
                runs.append(dict(row, scale=scale))
    return profiles, runs


def percentile_hist(histogram, fraction):
    total = sum(histogram.values())
    target = max(1, total * fraction)
    cumulative = 0
    for value, count in sorted((int(key), count) for key, count in histogram.items()):
        cumulative += count
        if cumulative >= target:
            return value
    return 0


def descriptive_hist(histogram):
    total = sum(histogram.values())
    return {
        "count": total,
        "mean": sum(int(key) * count for key, count in histogram.items()) / total,
        "median": percentile_hist(histogram, 0.5),
        "p95": percentile_hist(histogram, 0.95),
        "p99": percentile_hist(histogram, 0.99),
        "max": max(map(int, histogram)),
    }


def query_summary(runs, profiles):
    grouped = defaultdict(list)
    for row in runs:
        grouped[(row["scale"], row["query"])].append(row)
    result = []
    for (scale, query), rows in grouped.items():
        first = rows[0]
        if len(rows) != profiles[scale]["measured_rounds"]:
            raise ValueError(f"Missing repetitions for {scale}: {query}")
        for field in ("group", "k", "distinct_terms", "matched_terms", "postings", "candidates"):
            if len({row[field] for row in rows}) != 1:
                raise ValueError(f"Unexpected variation for {scale}: {query}, {field}")
        values = {key: first[key] for key in ("scale", "tables", "columns", "group", "query", "k",
                                              "distinct_terms", "matched_terms", "postings", "candidates")}
        values["merge_ms"] = median(row["merge_ns"] for row in rows) / 1e6
        values["brute_ms"] = median(row["brute_ns"] for row in rows) / 1e6
        values["paired_speedup"] = median(row["brute_ns"] / row["merge_ns"] for row in rows)
        result.append(values)
    return sorted(result, key=lambda row: (row["tables"], row["group"], row["query"]))


def aggregate(rows):
    if not rows:
        raise ValueError("Empty group")
    result = {"queries": len(rows)}
    for field in ("merge_ms", "brute_ms", "paired_speedup", "postings", "candidates"):
        values = [row[field] for row in rows]
        result[field] = median(values)
        if len(values) > 1:
            quartiles = quantiles(values, n=4, method="inclusive")
            result[field + "_q1"] = quartiles[0]
            result[field + "_q3"] = quartiles[2]
    return result


def survival(axis, histogram, color, label=None, dashed=False):
    items = sorted((int(key), count) for key, count in histogram.items() if int(key) > 0)
    total = sum(histogram.values())
    tail = sum(count for _, count in items)
    x, y = [], []
    for key, count in items:
        x.append(key)
        y.append(tail / total)
        tail -= count
    axis.step(x, y, where="pre", color=color, label=label, linewidth=1.8,
              linestyle="--" if dashed else "-")
    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.set_ylabel("Quota con valore ≥ x")
    axis.set_ylim(top=1.3)


def save_distributions(profile, path):
    figure, axes = plt.subplots(2, 2, figsize=(10.5, 6.7), layout="constrained")
    survival(axes[0, 0], profile["declared_rows_histogram"], BLUE)
    axes[0, 0].set_title("Righe dichiarate per tabella", loc="left")
    survival(axes[0, 1], profile["declared_columns_histogram"], BLUE, "Dichiarata")
    survival(axes[0, 1], profile["data_width_histogram"], TEAL, "Osservata nelle righe dati", True)
    axes[0, 1].set_title("Larghezza delle tabelle", loc="left")
    axes[0, 1].legend(loc="upper right")
    survival(axes[1, 0], profile["distinct_values_per_declared_column_histogram"], BLUE)
    axes[1, 0].set_title("Valori distinti per colonna dichiarata", loc="left")
    axes[1, 0].set_xlabel("Valori distinti utili, x ≥ 1")
    survival(axes[1, 1], profile["document_frequency_histogram"], TEAL)
    axes[1, 1].set_title("Lunghezza delle posting list", loc="left")
    axes[1, 1].set_xlabel("Colonne contenenti il valore, x")
    figure.suptitle("Mentor • Distribuzioni sul corpus completo", fontsize=17, fontweight="bold")
    figure.savefig(path, dpi=185, bbox_inches="tight")
    plt.close(figure)


def save_scale(scales, profiles, path):
    figure, axis = plt.subplots(figsize=(8.8, 4.65), layout="constrained")
    x = [profiles[scale]["indexable_columns"] for scale in SCALES]
    for metric, color, label in (("merge_ms", TEAL, "MergeList"), ("brute_ms", BLUE, "Brute force")):
        y = [scales[scale][metric] for scale in SCALES]
        q1 = [scales[scale][metric + "_q1"] for scale in SCALES]
        q3 = [scales[scale][metric + "_q3"] for scale in SCALES]
        axis.plot(x, y, color=color, label=label, linewidth=2.3, marker="o")
        axis.fill_between(x, q1, q3, color=color, alpha=0.15)
    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.set_xticks(x, [f"{value:,}".replace(",", " ") for value in x])
    axis.set_xlabel("Colonne indicizzate")
    axis.set_ylabel("Latenza mediana [ms]")
    axis.set_title("Scalabilità sui tre prefissi di Mentor", loc="left", fontsize=16, fontweight="bold")
    axis.legend(title="Mediana su 12 query · fascia Q1–Q3")
    figure.savefig(path, dpi=185, bbox_inches="tight")
    plt.close(figure)


def save_postings(rows, path):
    figure, axis = plt.subplots(figsize=(8.8, 4.65), layout="constrained")
    labels = {"rare": "Rari", "medium": "Intermedi", "frequent": "Frequenti"}
    for group, color in zip(GROUPS, COLORS):
        selected = [row for row in rows if row["group"] == group]
        axis.scatter([row["postings"] for row in selected], [row["merge_ms"] for row in selected],
                     label=labels[group], c=color, s=68, edgecolors="white", linewidths=0.65)
    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}".replace(",", " ")))
    axis.set_yticks([0.4, 0.6, 1, 2, 4], ["0,4", "0,6", "1", "2", "4"])
    axis.set_xlabel("Posting visitate per query")
    axis.set_ylabel("Latenza mediana di MergeList [ms]")
    axis.set_title("Stesso numero di valori, costi diversi", loc="left", fontsize=16, fontweight="bold")
    axis.legend(title="12 query · |Q| = 6, k = 10")
    figure.savefig(path, dpi=185, bbox_inches="tight")
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    profiles, runs = load_runs(args.run_folder)
    queries = query_summary(runs, profiles)
    main_rows = [row for row in queries if row["group"] in GROUPS]
    full_rows = [row for row in queries if row["scale"] == "full"]
    counts = Counter((row["scale"], row["group"]) for row in main_rows)
    if any(counts[(scale, group)] != 4 for scale in SCALES for group in GROUPS):
        raise ValueError("Expected 4 queries in each frequency stratum and at each corpus scale.")
    scales = {scale: aggregate([row for row in main_rows if row["scale"] == scale]) for scale in SCALES}
    frequency = {group: aggregate([row for row in full_rows if row["group"] == group]) for group in GROUPS}
    full = profiles["full"]
    summary = {
        "profile": {key: value for key, value in full.items() if not key.endswith("_histogram")},
        "distributions": {key: descriptive_hist(full[key]) for key in
                          ("declared_rows_histogram", "declared_columns_histogram", "data_width_histogram",
                           "distinct_values_per_declared_column_histogram", "document_frequency_histogram")},
        "index_construction": [
            {"tables": profile["tables"], "columns": profile["indexable_columns"],
             "seconds": profile["build_seconds"], "bytes": profile["index_bytes"],
             "segments": profile["index_segments"]}
            for profile in profiles.values()
        ],
        "measured_pairs": len(runs),
        "scales": scales,
        "frequency_on_full": frequency,
        "ancillary_queries_on_full": [row for row in full_rows if row["group"] not in GROUPS],
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n",
                                              encoding="utf-8", newline="\n")
    with (args.output / "query_medians.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, queries[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(queries)

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.alpha": 0.2, "text.color": "#192437",
        "axes.labelcolor": "#192437", "axes.titlecolor": "#192437", "legend.frameon": False,
        "axes.axisbelow": True, "xtick.color": GRAY, "ytick.color": GRAY,
    })
    save_distributions(full, args.output / "mentor-distribuzioni.png")
    save_scale(scales, profiles, args.output / "scalabilita.png")
    save_postings(full_rows, args.output / "posting-e-latenza.png")


if __name__ == "__main__":
    main()
