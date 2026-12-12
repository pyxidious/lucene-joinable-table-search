"""Plot the assessed top-five results for each semantic query."""
import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

LABELS = {
    "iso-paesi": "Codici ISO dei paesi",
    "citta-usa": "Geografia delle città USA",
    "aeroporti-iata": "Codici IATA degli aeroporti",
    "elementi": "Simboli degli elementi",
    "pianeti": "Proprietà dei pianeti",
    "linguaggi": "Proprietà dei linguaggi",
    "anni-disoccupazione": "Anni e disoccupazione USA",
    "sigle-stati-usa": "Sigle postali degli stati USA",
}

def plot_legacy(data, output):
    queries = data["queries"]
    fig, axis = plt.subplots(figsize=(9.4, 5), layout="constrained")
    positions = list(range(len(queries)))
    left = [0] * len(queries)
    for key, label, color in (("utile", "Utile", "#007A76"), ("non_utile", "Non utile", "#B55B1D"),
                             ("incerto", "Incerto", "#5A667D")):
        widths = [item[key] for item in queries]
        axis.barh(positions, widths, left=left, height=0.61, color=color, label=label)
        for position, width, offset in zip(positions, widths, left):
            if width:
                axis.text(offset + width / 2, position, str(width), color="white", ha="center",
                          va="center", fontweight="bold")
        left = [a + b for a, b in zip(left, widths)]
    axis.set_yticks(positions, [LABELS[item["query_id"]] for item in queries])
    axis.invert_yaxis()
    axis.set_xticks(range(data["k"] + 1))
    axis.set_xlim(0, data["k"] + 0.02)
    axis.set_xlabel("Numero di colonne nel top-5")
    axis.set_title("Utilità dei join per obiettivo", loc="left", fontsize=18, fontweight="bold", color="#192437")
    axis.legend(ncol=3, loc="upper right", bbox_to_anchor=(1, 1.12), frameon=False)
    for spine in ("top", "right", "left"):
        axis.spines[spine].set_visible(False)
    axis.tick_params(axis="y", length=0)
    axis.set_axisbelow(True)
    axis.grid(axis="x", alpha=0.22)
    fig.savefig(output, dpi=185, bbox_inches="tight")
    plt.close(fig)


def plot_study(data, output):
    if "micro" not in data["full_retrieval"]:
        plot_legacy_study(data, output)
        return
    cutoffs = data["cutoffs"]
    full = data["full_retrieval"]
    subset = data["controlled_subset"]
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), layout="constrained")
    (full_precision, subset_precision), (coverage, subset_recall) = axes
    source = "Mentor demo extract" if data["corpus_kind"] == "demo" else "Full Mentor"
    fig.suptitle("Semantic retrieval on the frozen workload", fontsize=16, fontweight="bold")

    def line(axis, arm, metric, label, color, group="macro", style="-"):
        values = [arm[group][f"{metric}_at_{k}"] for k in cutoffs]
        if any(value is not None for value in values):
            axis.plot(cutoffs, values, label=label, color=color, linestyle=style, marker="o")

    blue, teal, purple, orange = "#2454A4", "#007A76", "#6D4C91", "#A45614"
    full_precision.set_title(f"{source} precision ({full['queries']} queries)")
    subset_precision.set_title("Controlled precision and ceilings (20 columns)")
    for axis, arm in ((full_precision, full), (subset_precision, subset)):
        line(axis, arm, "precision", "Standard P@k", blue)
        line(axis, arm, "retrieved_precision", "Retrieved precision, macro", teal)
        line(axis, arm, "retrieved_precision", "Retrieved precision, micro", purple, "micro", "--")
    line(subset_precision, subset, "theoretical_precision_ceiling", "Judgment-only ceiling", orange, style="--")
    line(subset_precision, subset, "positive_overlap_precision_ceiling", "Positive-overlap ceiling",
         "#535D6A", style=":")

    coverage.set_title("Slot completeness and Success@k")
    line(coverage, full, "slot_completeness", "Full slots filled", blue)
    line(coverage, subset, "slot_completeness", "Controlled slots filled", teal)
    line(coverage, full, "success", "Full queries with a relevant hit", blue, style="--")
    line(coverage, subset, "success", "Controlled queries with a relevant hit", teal, style="--")

    subset_recall.set_title("Controlled recall and F1")
    line(subset_recall, subset, "recall", "Recall, macro (R > 0)", blue)
    line(subset_recall, subset, "recall", "Recall, micro", blue, "micro", "--")
    line(subset_recall, subset, "f1", "Standard F1, macro", orange)
    line(subset_recall, subset, "f1", "Standard F1, micro", orange, "micro", "--")
    line(subset_recall, subset, "retrieved_f1", "Retrieved F1, macro", teal)
    line(subset_recall, subset, "retrieved_f1", "Retrieved F1, micro", teal, "micro", "--")

    for axis in axes.flat:
        axis.set_ylim(0, 1.05)
        axis.set_xticks(cutoffs)
        axis.set_xlabel("Rank cutoff")
        axis.yaxis.set_major_formatter(PercentFormatter(1))
        axis.set_axisbelow(True)
        axis.grid(axis="y", alpha=.22)
        handles, labels = axis.get_legend_handles_labels()
        if handles:
            axis.legend(handles, labels, frameon=False, loc="upper center", bbox_to_anchor=(.5, -.18),
                        ncol=2, fontsize=8)
    fig.savefig(output, dpi=185, bbox_inches="tight")
    plt.close(fig)


def plot_legacy_study(data, output):
    full = data["full_retrieval"]["macro"]
    subset = data["controlled_subset"]["macro"]
    cutoffs = data["cutoffs"]
    names = [f"P@{k}" for k in cutoffs] + [f"MRR@{max(cutoffs)}"]
    scores = [full[f"precision_at_{k}"] for k in cutoffs] + [full[f"mrr_at_{max(cutoffs)}"]]
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    left.bar(names, scores, color="#336B87", width=.55)
    source = "Mentor demo extract" if data["corpus_kind"] == "demo" else "Full Mentor dataset"
    left.set_title(f"{source} ({data['full_retrieval']['queries']} queries)")
    for metric, color, marker in (("precision", "#336B87", "o"), ("recall", "#A05C43", "s"),
                                  ("f1", "#445E59", "^")):
        values = [subset[f"{metric}_at_{k}"] for k in cutoffs]
        if any(value is not None for value in values):
            right.plot(cutoffs, values, label=metric.upper() if metric == "f1" else metric.title(),
                       color=color, marker=marker)
    right.set_title("Controlled subset (20 columns)")
    right.set_xlabel("Rank cutoff")
    right.set_xticks(cutoffs)
    right.legend(frameon=False)
    for axis in (left, right):
        axis.set_ylim(0, 1.05)
        axis.set_ylabel("Macro average")
        axis.set_axisbelow(True)
        axis.grid(axis="y", alpha=.22)
    fig.savefig(output, dpi=185)
    plt.close(fig)


def plot_follow_up(data, output):
    fig, axis = plt.subplots(figsize=(8, 4), layout="constrained")
    labels = ("Original query", "Corrected Bogotá and Asunción")
    for (key, color, shift), label in zip(
            (("original", "#535D6A", -.18), ("corrected", "#007A76", .18)), labels):
        hits = data[key]["hits"]
        bars = axis.bar([hit["rank"] + shift for hit in hits], [hit["overlap"] for hit in hits],
                        width=.34, color=color, label=label)
        axis.bar_label(bars, padding=3)
    maximum = max(data["original"]["distinct_terms"], data["corrected"]["distinct_terms"])
    cutoff = max(len(data["original"]["hits"]), len(data["corrected"]["hits"]))
    axis.set_xticks(range(1, cutoff + 1))
    axis.set_yticks(range(maximum + 1))
    axis.set_ylim(0, maximum + 1.4)
    axis.set_xlabel("Rank")
    axis.set_ylabel("Distinct matching values")
    axis.set_title("Literal overlap after correcting two query keys", loc="left")
    axis.legend(frameon=False, loc="upper center", bbox_to_anchor=(.5, -.18), ncol=2)
    axis.set_axisbelow(True)
    axis.grid(axis="y", alpha=.22)
    fig.savefig(output, dpi=185, bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.summary.read_text(encoding="utf-8"))
    if "corrected" in data and "original" in data:
        plot = plot_follow_up
    else:
        plot = plot_study if "controlled_subset" in data else plot_legacy
    plot(data, args.output)


if __name__ == "__main__":
    main()
