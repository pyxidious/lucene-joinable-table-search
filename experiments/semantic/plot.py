"""Plot the assessed top-five results for each semantic query."""
import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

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
    full = data["full_retrieval"]["macro"]
    subset = data["controlled_subset"]["macro"]
    cutoffs = data["cutoffs"]
    names = [f"P@{k}" for k in cutoffs] + ["MRR@5"]
    scores = [full[f"precision_at_{k}"] for k in cutoffs] + [full["reciprocal_rank_at_5"]]
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    left.bar(names, scores, color="#336B87", width=.55)
    source = "Mentor demo extract" if data["corpus_kind"] == "demo" else "Full Mentor dataset"
    left.set_title(f"{source} ? {data['full_retrieval']['queries']} queries")
    for metric, color, marker in (("precision", "#336B87", "o"), ("recall", "#A05C43", "s"),
                                  ("f1", "#445E59", "^")):
        values = [subset[f"{metric}_at_{k}"] for k in cutoffs]
        if any(value is not None for value in values):
            right.plot(cutoffs, values, label=metric.upper() if metric == "f1" else metric.title(),
                       color=color, marker=marker)
    right.set_title("Controlled subset ? 20 columns")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.summary.read_text(encoding="utf-8"))
    plot = plot_study if "controlled_subset" in data else plot_legacy
    plot(data, args.output)


if __name__ == "__main__":
    main()
