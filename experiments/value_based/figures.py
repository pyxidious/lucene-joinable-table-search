"""Create publication figures as vector PDF and high-resolution PNG."""
import argparse
from fractions import Fraction
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from .retrieve import ARMS, load


COLORS = {"full": "#245889", "controlled": "#A54F23"}
NAMES = {"full": "Full Mentor", "controlled": "Controlled subset"}
CATEGORIES = {
    "geographic_names": "Geographic names",
    "codes_and_identifiers": "Codes and identifiers",
    "temporal_keys": "Temporal keys",
    "organizations": "Organizations",
    "science_and_technology": "Science and technology",
}


def style():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "text.color": "#192B3B",
        "axes.labelcolor": "#192B3B", "axes.titlecolor": "#192B3B",
        "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9DA9B3",
        "axes.axisbelow": True, "grid.color": "#CED7DF", "grid.alpha": .65,
        "legend.frameon": False, "figure.dpi": 130, "pdf.fonttype": 42,
    })


def percent(axis, y=True):
    if y:
        axis.yaxis.set_major_formatter(PercentFormatter(1))
        axis.set_ylim(0, 1.04)
        axis.grid(axis="y")
    else:
        axis.xaxis.set_major_formatter(PercentFormatter(1))
        axis.set_xlim(0, 1.04)
        axis.grid(axis="x")


def save(figure, directory, name):
    figure.savefig(directory / f"{name}.png", dpi=250, bbox_inches="tight")
    figure.savefig(directory / f"{name}.pdf", bbox_inches="tight",
                   metadata={"CreationDate": None, "ModDate": None})
    plt.close(figure)


def distributions(data, output):
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.75), layout="constrained")
    for axis, title in zip(axes, ("Retrieved columns in the top ten", "Best achievable candidate per query")):
        axis.set_title(title, loc="left")
        percent(axis)
        percent(axis, y=False)
        axis.set_xlabel("Containment")
    for arm in ARMS:
        source = data[arm]
        counts = (source["by_cutoff"]["10"]["containment_distribution"],
                  source["maximum_achievable_containment_distribution"])
        for axis, dist in zip(axes, counts):
            total = sum(dist.values())
            if not total:
                continue
            x, y = [0.0], [0.0]
            accumulated = 0
            for value, n in sorted((Fraction(v), n) for v, n in dist.items()):
                accumulated += n
                x.append(float(value))
                y.append(accumulated / total)
            axis.step([*x, 1.0], [*y, 1.0], where="post", linewidth=2,
                      color=COLORS[arm], label=f"{NAMES[arm]} (n={total})")
        for axis in axes:
            axis.legend(loc="upper left", fontsize=8)
    axes[0].set_ylabel("Cumulative share")
    axes[1].set_yticklabels([])
    save(fig, output, "containment-distributions")


def rank_profile(data, output):
    fig, (ax, bottom) = plt.subplots(2, 1, figsize=(8.6, 5.55), sharex=True, layout="constrained",
                                     gridspec_kw={"height_ratios": [2, 1]})
    ranks = range(1, 11)
    for arm in ARMS:
        rows = data[arm]["by_rank"]
        for field, style_name, label in (("mean_containment_retrieved", "-", "Retrieved"),
                                         ("mean_containment_zero_filled", "--", "Missing slots score zero")):
            ax.plot(ranks, [rows[str(r)][field] for r in ranks], linestyle=style_name, marker="o",
                    markersize=4, color=COLORS[arm], label=f"{NAMES[arm]} · {label}")
        bottom.plot(ranks, [rows[str(r)]["present"] / data[arm]["queries"] for r in ranks],
                    color=COLORS[arm], marker="o", markersize=4, label=NAMES[arm])
    percent(ax)
    percent(bottom)
    ax.set_title("Mean containment and result availability by rank", loc="left")
    ax.set_ylabel("Mean containment")
    ax.legend(ncol=2, fontsize=8, loc="upper right")
    bottom.set_ylabel("Queries with result")
    bottom.set_xlabel("Rank")
    bottom.set_xticks(ranks)
    save(fig, output, "mean-containment-by-rank")


def thresholds(data, output):
    fig, ax = plt.subplots(figsize=(7.8, 3.95), layout="constrained")
    for arm in ARMS:
        outcomes = data[arm]["by_cutoff"]["10"]["threshold_success"]
        rates = [item["rate"] for item in outcomes.values()]
        positions = range(len(outcomes))
        ax.plot(positions, rates, color=COLORS[arm], marker="o", linewidth=2,
                label=f"{NAMES[arm]} (n={data[arm]['queries']})")
        for x, item in zip(positions, outcomes.values()):
            ax.annotate(f"{item['successful_queries']}/{item['queries']}", (x, item["rate"]),
                        xytext=(0, 7 if arm == "full" else -15), textcoords="offset points",
                        ha="center", color=COLORS[arm], fontsize=8)
    ax.set_xticks(positions, [f"{t}%" for t in outcomes])
    ax.set_xlabel("Minimum containment required")
    ax.set_ylabel("Queries with at least one match")
    ax.set_title("Query success by containment threshold", loc="left")
    percent(ax)
    ax.set_ylim(-.03, 1.12)
    ax.legend(loc="lower left", fontsize=9)
    save(fig, output, "threshold-success")


def categories(data, output):
    fig, axes = plt.subplots(1, 2, figsize=(9.7, 4.1), sharey=True, layout="constrained")
    category_ids = list(CATEGORIES)
    for axis, title in zip(axes, ("Rank-one containment", "Query success at 80% containment")):
        axis.set_title(title, loc="left")
        percent(axis, y=False)
        axis.set_xticks([0, .25, .5, .75, 1])
    for arm, offset in (("full", -.18), ("controlled", .18)):
        source = [data[arm]["by_category"][category] for category in category_ids]
        points = ([row["by_rank"]["1"]["mean_containment_zero_filled"] for row in source],
                  [row["by_cutoff"]["10"]["threshold_success"]["80"]["rate"] for row in source])
        ys = [i + offset for i in range(len(category_ids))]
        for axis, rates in zip(axes, points):
            axis.barh(ys, rates, height=.29, color=COLORS[arm],
                      label=f"{NAMES[arm]} (n={source[0]['queries']} per category)")
    axes[0].set_yticks(range(len(category_ids)), [CATEGORIES[k] for k in category_ids])
    axes[0].invert_yaxis()
    axes[1].legend(loc="lower center", bbox_to_anchor=(.5, -.28), fontsize=8)
    save(fig, output, "effectiveness-by-category")


def semantic_relation(data, output):
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.85), sharey=True, layout="constrained")
    for axis, arm, population in zip(axes, ARMS, ("Historical top five", "All 200 judged pairs")):
        data_bins = data[arm]["semantic_comparison"]["by_containment_bin"]
        axis.set_title(f"{NAMES[arm]} · {population}", loc="left")
        percent(axis)
        axis.set_ylim(0, 1.12)
        for i, count in enumerate(data_bins.values()):
            rate = count["relevance_rate"]
            if rate is not None:
                axis.bar(i, rate, width=.63, color=COLORS[arm])
                axis.annotate(f"{count['relevant']}/{count['judged']}", (i, rate), xytext=(0, 6),
                              textcoords="offset points", ha="center", fontsize=8)
            else:
                axis.text(i, .035, "No cases", ha="center", fontsize=7, color="#526675")
        axis.set_xticks(range(len(data_bins)), ["0%", ">0 to\n<50%", "50 to\n<75%", "75 to\n<100%", "100%"])
        axis.set_xlabel("Containment")
    axes[0].set_ylabel("Relevant share of judged pairs")
    save(fig, output, "semantic-relevance-by-containment")


def paired_success(data, output):
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.8), sharey=True, layout="constrained")
    for axis, arm in zip(axes, ARMS):
        report = data[arm]
        k_values = (1, 3, 5)
        counts = [report["semantic_comparison"]["paired_query_success"][str(k)]["80"] for k in k_values]
        for offset, label, color, name in ((-.17, "Value success (≥80%)", "#245889", "value_only"),
                                            (.17, "Semantic success", "#467361", "semantic_only")):
            rates = [(r["both"] + r[name]) / r["queries"] for r in counts]
            bars = axis.bar([i + offset for i in range(len(k_values))], rates, width=.30, label=label, color=color)
            axis.bar_label(bars, labels=[f"{r['both'] + r[name]}/{r['queries']}" for r in counts], padding=3,
                           fontsize=8)
        axis.set_xticks(range(len(k_values)), [str(k) for k in k_values])
        axis.set_xlabel("Rank cutoff")
        percent(axis)
        axis.set_ylim(0, 1.13)
        axis.set_title(f"{NAMES[arm]} ({report['queries']} queries)", loc="left")
    axes[0].set_ylabel("Share of queries")
    axes[1].legend(loc="lower center", bbox_to_anchor=(.5, -.28), fontsize=8, ncol=2)
    save(fig, output, "value-versus-semantic-success")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    style()
    data = load(args.summary)["arms"]
    for plot in (distributions, rank_profile, thresholds, categories, semantic_relation, paired_success):
        plot(data, args.output)


if __name__ == "__main__":
    main()

